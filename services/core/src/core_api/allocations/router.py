from decimal import Decimal
from fractions import Fraction

from fastapi import APIRouter

from core_api.allocations.engine import WeightedTarget, allocate_largest_remainder
from core_api.allocations.schemas import (
    AllocationPreviewRequest,
    AllocationPreviewResponse,
    AllocationShareResponse,
)

router = APIRouter(prefix="/allocations", tags=["allocations"])


def _format_fraction(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


@router.post(
    "/preview",
    response_model=AllocationPreviewResponse,
    summary="Preview an exact deterministic split",
)
async def preview_allocation(request: AllocationPreviewRequest) -> AllocationPreviewResponse:
    targets = [
        WeightedTarget(
            participant_id=target.participant_id,
            weight=target.percentage if target.percentage is not None else Decimal(1),
        )
        for target in request.targets
    ]
    allocated_shares = allocate_largest_remainder(request.amount_minor, targets)
    response_shares = [
        AllocationShareResponse(
            participant_id=share.participant_id,
            exact_minor=_format_fraction(share.exact_minor),
            base_minor=share.base_minor,
            remainder=_format_fraction(share.remainder),
            remainder_rank=share.remainder_rank,
            received_remainder_minor=share.received_remainder_minor,
            final_minor=share.final_minor,
        )
        for share in allocated_shares
    ]
    return AllocationPreviewResponse(
        amount_minor=request.amount_minor,
        allocated_minor=sum(share.final_minor for share in response_shares),
        currency=request.currency,
        method=request.method,
        shares=response_shares,
    )
