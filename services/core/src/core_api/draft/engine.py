from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

from .models import (
    AllocationResult,
    ExpenseDraftInput,
    ExpensePreview,
    LineResult,
    ParticipantBalance,
    ParticipantTotal,
    SettlementSuggestion,
    SplitInput,
    SplitMethod,
)


def _weight(percentage: Decimal | None) -> Fraction:
    if percentage is None:
        return Fraction(1)
    return Fraction(percentage)


def allocate_exactly(amount_minor: int, split: SplitInput) -> list[AllocationResult]:
    """Allocate integer minor units with stable largest-remainder rounding."""
    weighted = [
        (
            share.participant_id,
            Fraction(1) if split.method == SplitMethod.EQUAL else _weight(share.percentage),
        )
        for share in split.shares
    ]
    total_weight = sum((weight for _, weight in weighted), Fraction(0))
    if total_weight <= 0:
        raise ValueError("At least one split share must have a positive weight")

    sign = -1 if amount_minor < 0 else 1
    magnitude = abs(amount_minor)
    exact = [
        (participant_id, Fraction(magnitude) * weight / total_weight)
        for participant_id, weight in weighted
    ]
    floors = {
        participant_id: exact_amount.numerator // exact_amount.denominator
        for participant_id, exact_amount in exact
    }
    remaining = magnitude - sum(floors.values())

    ranked = sorted(
        exact,
        key=lambda entry: (
            -(entry[1] - floors[entry[0]]),
            entry[0],
        ),
    )
    for participant_id, _ in ranked[:remaining]:
        floors[participant_id] += 1

    return [
        AllocationResult(
            participant_id=participant_id,
            amount_minor=sign * floors[participant_id],
        )
        for participant_id, _ in weighted
    ]


def suggest_settlements(
    balances: list[ParticipantBalance],
) -> list[SettlementSuggestion]:
    """Match debtors to creditors in stable ID order without changing totals."""
    debtors = [
        [balance.participant_id, balance.name, -balance.net_minor]
        for balance in balances
        if balance.net_minor < 0
    ]
    creditors = [
        [balance.participant_id, balance.name, balance.net_minor]
        for balance in balances
        if balance.net_minor > 0
    ]
    debtors.sort(key=lambda entry: entry[0])
    creditors.sort(key=lambda entry: entry[0])

    suggestions: list[SettlementSuggestion] = []
    debtor_index = 0
    creditor_index = 0
    while debtor_index < len(debtors) and creditor_index < len(creditors):
        debtor = debtors[debtor_index]
        creditor = creditors[creditor_index]
        amount = min(int(debtor[2]), int(creditor[2]))
        suggestions.append(
            SettlementSuggestion(
                from_participant_id=str(debtor[0]),
                from_name=str(debtor[1]),
                to_participant_id=str(creditor[0]),
                to_name=str(creditor[1]),
                amount_minor=amount,
            )
        )
        debtor[2] = int(debtor[2]) - amount
        creditor[2] = int(creditor[2]) - amount
        if debtor[2] == 0:
            debtor_index += 1
        if creditor[2] == 0:
            creditor_index += 1

    if any(entry[2] for entry in debtors) or any(entry[2] for entry in creditors):
        raise RuntimeError("Settlement invariant failed: balances do not net to zero")
    return suggestions


def preview_expense(draft: ExpenseDraftInput) -> ExpensePreview:
    totals = {participant.id: 0 for participant in draft.participants}
    lines: list[LineResult] = []

    for source in [*draft.items, *draft.adjustments]:
        allocations = allocate_exactly(source.amount_minor, source.split)
        for allocation in allocations:
            totals[allocation.participant_id] += allocation.amount_minor
        lines.append(
            LineResult(
                id=source.id,
                description=source.description,
                amount_minor=source.amount_minor,
                allocations=allocations,
            )
        )

    subtotal = sum(item.amount_minor for item in draft.items)
    adjustments = sum(adjustment.amount_minor for adjustment in draft.adjustments)
    total = subtotal + adjustments
    if sum(totals.values()) != total:
        raise RuntimeError("Allocation invariant failed: participant totals do not balance")

    balances = [
        ParticipantBalance(
            participant_id=participant.id,
            name=participant.name,
            paid_minor=total if participant.id == draft.paid_by_participant_id else 0,
            owes_minor=totals[participant.id],
            net_minor=(total if participant.id == draft.paid_by_participant_id else 0)
            - totals[participant.id],
        )
        for participant in draft.participants
    ]
    if sum(balance.net_minor for balance in balances) != 0:
        raise RuntimeError("Balance invariant failed: net balances do not sum to zero")

    return ExpensePreview(
        title=draft.title,
        currency=draft.currency,
        subtotal_minor=subtotal,
        adjustments_minor=adjustments,
        total_minor=total,
        lines=lines,
        participant_totals=[
            ParticipantTotal(
                participant_id=participant.id,
                name=participant.name,
                amount_minor=totals[participant.id],
            )
            for participant in draft.participants
        ],
        balances=balances,
        suggested_settlements=suggest_settlements(balances),
    )
