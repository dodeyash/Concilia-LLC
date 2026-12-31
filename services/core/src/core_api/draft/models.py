from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class SplitMethod(StrEnum):
    EQUAL = "equal"
    PERCENTAGE = "percentage"


class ParticipantInput(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)


class SplitShareInput(BaseModel):
    participant_id: str = Field(min_length=1, max_length=80)
    percentage: Decimal | None = Field(default=None, ge=0, le=100)


class SplitInput(BaseModel):
    method: SplitMethod = SplitMethod.EQUAL
    shares: list[SplitShareInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_shares(self) -> SplitInput:
        participant_ids = [share.participant_id for share in self.shares]
        if len(set(participant_ids)) != len(participant_ids):
            raise ValueError("A participant can only appear once in a split")

        if self.method == SplitMethod.PERCENTAGE:
            if any(share.percentage is None for share in self.shares):
                raise ValueError("Every percentage split share needs a percentage")
            total = sum(
                (share.percentage or Decimal("0") for share in self.shares),
                Decimal("0"),
            )
            if total != Decimal("100"):
                raise ValueError("Percentage shares must total exactly 100")
        return self


class ExpenseLineInput(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=200)
    amount_minor: int = Field(gt=0)
    split: SplitInput


class AdjustmentInput(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=200)
    amount_minor: int
    split: SplitInput

    @model_validator(mode="after")
    def reject_zero_amount(self) -> AdjustmentInput:
        if self.amount_minor == 0:
            raise ValueError("An adjustment cannot be zero")
        return self


class ExpenseDraftInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    paid_by_participant_id: str = Field(min_length=1, max_length=80)
    participants: list[ParticipantInput] = Field(min_length=1)
    items: list[ExpenseLineInput] = Field(min_length=1)
    adjustments: list[AdjustmentInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_identity_and_references(self) -> ExpenseDraftInput:
        participant_ids = [participant.id for participant in self.participants]
        if len(set(participant_ids)) != len(participant_ids):
            raise ValueError("Participant IDs must be unique")

        line_ids = [line.id for line in [*self.items, *self.adjustments]]
        if len(set(line_ids)) != len(line_ids):
            raise ValueError("Item and adjustment IDs must be unique")

        known_participants = set(participant_ids)
        if self.paid_by_participant_id not in known_participants:
            raise ValueError("The payer must be one of the expense participants")

        for line in [*self.items, *self.adjustments]:
            unknown = {share.participant_id for share in line.split.shares} - known_participants
            if unknown:
                unknown_list = ", ".join(sorted(unknown))
                raise ValueError(
                    f"Split for '{line.description}' references unknown participants: "
                    f"{unknown_list}"
                )

        self.currency = self.currency.upper()
        return self


class AllocationResult(BaseModel):
    participant_id: str
    amount_minor: int


class LineResult(BaseModel):
    id: str
    description: str
    amount_minor: int
    allocations: list[AllocationResult]


class ParticipantTotal(BaseModel):
    participant_id: str
    name: str
    amount_minor: int


class ParticipantBalance(BaseModel):
    participant_id: str
    name: str
    paid_minor: int
    owes_minor: int
    net_minor: int


class SettlementSuggestion(BaseModel):
    from_participant_id: str
    from_name: str
    to_participant_id: str
    to_name: str
    amount_minor: int


class ExpensePreview(BaseModel):
    title: str
    currency: str
    subtotal_minor: int
    adjustments_minor: int
    total_minor: int
    lines: list[LineResult]
    participant_totals: list[ParticipantTotal]
    balances: list[ParticipantBalance]
    suggested_settlements: list[SettlementSuggestion]


class ExpenseRecord(ExpensePreview):
    id: str
    status: str = "draft"
    created_at: datetime
