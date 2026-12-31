from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class WeightedTarget:
    participant_id: str
    weight: Decimal


@dataclass(frozen=True, slots=True)
class AllocatedShare:
    participant_id: str
    exact_minor: Fraction
    base_minor: int
    remainder: Fraction
    remainder_rank: int
    received_remainder_minor: bool
    final_minor: int


def allocate_largest_remainder(
    amount_minor: int,
    targets: list[WeightedTarget],
) -> list[AllocatedShare]:
    """Allocate an integer amount exactly using stable largest-remainder rounding."""
    if not targets:
        raise ValueError("At least one allocation target is required.")
    if any(target.weight <= 0 for target in targets):
        raise ValueError("Allocation weights must be greater than zero.")

    absolute_amount = abs(amount_minor)
    sign = -1 if amount_minor < 0 else 1
    fractional_weights = [Fraction(target.weight) for target in targets]
    total_weight = sum(fractional_weights, start=Fraction())
    exact_shares = [absolute_amount * weight / total_weight for weight in fractional_weights]
    base_shares = [share.numerator // share.denominator for share in exact_shares]
    remainders = [share - base for share, base in zip(exact_shares, base_shares, strict=True)]

    distribution_order = sorted(
        range(len(targets)),
        key=lambda index: (-remainders[index], targets[index].participant_id),
    )
    remainder_minor_units = absolute_amount - sum(base_shares)
    remainder_recipients = set(distribution_order[:remainder_minor_units])
    ranks = {target_index: rank for rank, target_index in enumerate(distribution_order, start=1)}

    return [
        AllocatedShare(
            participant_id=target.participant_id,
            exact_minor=exact_shares[index] * sign,
            base_minor=base_shares[index] * sign,
            remainder=remainders[index],
            remainder_rank=ranks[index],
            received_remainder_minor=index in remainder_recipients,
            final_minor=(base_shares[index] + (index in remainder_recipients)) * sign,
        )
        for index, target in enumerate(targets)
    ]
