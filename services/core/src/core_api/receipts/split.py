from decimal import Decimal
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import UUID4, BaseModel, Field

from core_api.allocations.engine import WeightedTarget, allocate_largest_remainder
from core_api.receipts.participants import ParticipantSelection, check_participants
from core_api.receipts.review import (
    AdjustmentID,
    AdjustmentKind,
    ConfirmedItem,
    ConfirmedReceipt,
    ItemID,
)

SplitMode = Literal["self_claim", "host_assigned", "hybrid"]
ParticipantID = Annotated[str, Field(max_length=17)]
AdjustmentMethod = Literal["proportional", "equal", "one_person"]
UNCLAIMED_ITEMS = "unclaimed_items"


class AdjustmentRule(BaseModel):
    method: AdjustmentMethod
    participant_id: ParticipantID | None = None


class SplitConfiguration(BaseModel):
    receipt: ConfirmedReceipt
    participants: ParticipantSelection
    mode: SplitMode
    assignments: dict[ItemID, Annotated[list[ParticipantID], Field(max_length=101)]] = Field(
        default_factory=dict, max_length=500
    )
    adjustment_rules: dict[AdjustmentID, AdjustmentRule] = Field(max_length=100)
    confirm: bool = False


class SplitShare(BaseModel):
    participant_id: ParticipantID
    amount_minor: int


class CheckedSplit(BaseModel):
    receipt_id: UUID4
    mode: SplitMode
    shares: list[SplitShare]
    receipt_total_minor: int
    open_items_minor: int
    open_item_count: int
    pending_adjustments_minor: int
    pending_adjustment_count: int
    issues: list[str]
    confirmed: bool


class AdjustmentShare(BaseModel):
    id: AdjustmentID
    kind: AdjustmentKind
    method: AdjustmentMethod
    amount_minor: int


class PersonalShare(BaseModel):
    items: list[ConfirmedItem]
    subtotal_minor: int
    receipt_subtotal_minor: int
    adjustments: list[AdjustmentShare]


def split_amount(amount: int, weights: dict[str, int]) -> dict[str, int]:
    targets = [
        WeightedTarget(participant_id=participant, weight=Decimal(weight))
        for participant, weight in weights.items()
        if weight > 0
    ]
    return {
        share.participant_id: share.final_minor
        for share in allocate_largest_remainder(amount, targets)
    }


def check_split(receipt_id: UUID4, configuration: SplitConfiguration) -> CheckedSplit:
    checked, _ = calculate_split(receipt_id, configuration)
    return checked


def calculate_split(
    receipt_id: UUID4, configuration: SplitConfiguration, participant: str | None = None
) -> tuple[CheckedSplit, PersonalShare | None]:
    receipt = configuration.receipt
    selection = check_participants(
        receipt_id, configuration.participants.model_copy(update={"confirm": True})
    )
    ids = [guest.number for guest in selection.guests]
    if selection.include_host:
        ids.insert(0, "host")

    items = {item.id: item for item in receipt.items}
    adjustments = {adjustment.id: adjustment for adjustment in receipt.adjustments}
    if len(items) != len(receipt.items) or len(adjustments) != len(receipt.adjustments):
        raise HTTPException(422, "The receipt contains repeated line references.")
    if set(configuration.assignments) - items.keys():
        raise HTTPException(422, "An assignment references an item outside this receipt.")
    if set(configuration.adjustment_rules) != adjustments.keys():
        raise HTTPException(422, "Choose a rule for each receipt adjustment.")
    if any(
        (row.amount_minor > 0 if row.kind == "discount" else row.amount_minor < 0)
        for row in receipt.adjustments
    ):
        raise HTTPException(422, "The adjustment amounts do not match their types.")
    subtotal = sum(item.amount_minor for item in receipt.items)
    if subtotal + sum(row.amount_minor for row in receipt.adjustments) != receipt.total_minor:
        raise HTTPException(422, "The confirmed receipt total does not match its lines.")

    equal = dict.fromkeys(ids, 1)
    item_balances = dict.fromkeys(ids, 0)
    personal_items = []
    personal_adjustments = []
    open_amount = 0
    open_count = 0
    for item in receipt.items:
        assigned = configuration.assignments.get(item.id, [])
        if not assigned:
            open_amount += item.amount_minor
            open_count += 1
            continue
        if configuration.mode == "self_claim":
            raise HTTPException(422, "Self-claim leaves all items open.")
        if len(set(assigned)) != len(assigned) or set(assigned) - equal.keys():
            raise HTTPException(422, "Choose distinct participants from this split.")
        shares = split_amount(item.amount_minor, dict.fromkeys(assigned, 1))
        for person, amount in shares.items():
            item_balances[person] += amount
        if participant is not None and participant in shares:
            personal_items.append(item.model_copy(update={"amount_minor": shares[participant]}))

    balances = item_balances.copy()
    pending_amount = 0
    pending_count = 0
    for adjustment in receipt.adjustments:
        rule = configuration.adjustment_rules[adjustment.id]
        method = rule.method
        if method == "one_person":
            if rule.participant_id is None or rule.participant_id not in equal:
                raise HTTPException(422, "Choose a participant for each one-person adjustment.")
            weights = {rule.participant_id: 1}
        elif method == "proportional":
            if subtotal:
                # Keep the unclaimed portion in the same cent allocation as the guest shares.
                weights = {**item_balances, UNCLAIMED_ITEMS: open_amount}
            elif open_count:
                pending_amount += adjustment.amount_minor
                pending_count += int(adjustment.amount_minor != 0)
                continue
            else:
                weights = equal
                method = "equal"
        else:
            weights = equal
        shares = split_amount(adjustment.amount_minor, weights)
        pending_share = shares.pop(UNCLAIMED_ITEMS, 0)
        pending_amount += pending_share
        pending_count += int(pending_share != 0)
        for person, amount in shares.items():
            balances[person] += amount
        if participant is not None:
            personal_adjustments.append(
                AdjustmentShare(
                    id=adjustment.id,
                    kind=adjustment.kind,
                    method=method,
                    amount_minor=shares.get(participant, 0),
                )
            )

    if sum(balances.values()) + open_amount + pending_amount != receipt.total_minor:
        raise RuntimeError("Split allocations do not reconcile with the receipt total.")

    issues = []
    if configuration.mode == "host_assigned" and open_count:
        issues.append("Assign every item before confirming a host-assigned split.")
    checked = CheckedSplit(
        receipt_id=receipt_id,
        mode=configuration.mode,
        shares=[
            SplitShare(participant_id=participant, amount_minor=balances[participant])
            for participant in ids
        ],
        receipt_total_minor=receipt.total_minor,
        open_items_minor=open_amount,
        open_item_count=open_count,
        pending_adjustments_minor=pending_amount,
        pending_adjustment_count=pending_count,
        issues=issues,
        confirmed=configuration.confirm and not issues,
    )
    breakdown = None
    if participant is not None:
        breakdown = PersonalShare(
            items=personal_items,
            subtotal_minor=item_balances[participant],
            receipt_subtotal_minor=subtotal,
            adjustments=personal_adjustments,
        )
    return checked, breakdown
