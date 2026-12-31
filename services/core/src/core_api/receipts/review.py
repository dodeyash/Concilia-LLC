import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import UUID4, BaseModel, Field

ShortText = Annotated[str, Field(max_length=200)]
AmountText = Annotated[str, Field(max_length=32)]
Category = Literal["", "Food & drink", "Groceries", "Travel", "Shopping", "Entertainment", "Other"]
AdjustmentKind = Literal["tax", "tip", "fee", "discount"]

USD_AMOUNT = re.compile(
    r"(-?)\s*(?:USD\s*|\$\s*)?((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?|\.[0-9]{1,2})",
    re.IGNORECASE,
)
QUANTITY = re.compile(r"(?:[0-9]+(?:\.[0-9]{1,3})?|\.[0-9]{1,3})")
MAX_LINE_CENTS = 999_999_999
MAX_QUANTITY = Decimal("10000")
ItemID = Annotated[str, Field(pattern=r"^item-[1-9][0-9]{0,2}$")]
AdjustmentID = Annotated[str, Field(pattern=r"^adjustment-[1-9][0-9]{0,2}$")]


class ReviewItem(BaseModel):
    description: ShortText
    quantity: AmountText = ""
    unit_price: AmountText = ""
    line_total: AmountText = ""


class ReviewAdjustment(BaseModel):
    kind: AdjustmentKind
    description: ShortText = ""
    amount: AmountText


class ReceiptReview(BaseModel):
    merchant: ShortText
    date: ShortText = ""
    category: Category = ""
    printed_subtotal: AmountText = ""
    printed_total: AmountText
    items: list[ReviewItem] = Field(max_length=500)
    adjustments: list[ReviewAdjustment] = Field(max_length=100)
    confirm: bool = False


class ConfirmedItem(BaseModel):
    id: ItemID
    description: Annotated[str, Field(min_length=1, max_length=200)]
    amount_minor: int = Field(strict=True, ge=0, le=MAX_LINE_CENTS * int(MAX_QUANTITY))


class ConfirmedAdjustment(BaseModel):
    id: AdjustmentID
    kind: AdjustmentKind
    description: ShortText
    amount_minor: int = Field(strict=True, ge=-MAX_LINE_CENTS, le=MAX_LINE_CENTS)


class ConfirmedReceipt(BaseModel):
    merchant: ShortText
    date: ShortText
    category: Category
    total_minor: int = Field(strict=True, ge=0, le=MAX_LINE_CENTS)
    items: list[ConfirmedItem] = Field(min_length=1, max_length=500)
    adjustments: list[ConfirmedAdjustment] = Field(max_length=100)


class CheckedReceipt(BaseModel):
    receipt_id: UUID4
    subtotal_minor: int | None
    adjustments_minor: int | None
    total_minor: int | None
    difference_minor: int | None
    issues: list[str]
    warnings: list[str]
    confirmed: bool
    receipt: ConfirmedReceipt | None = None


def read_minor(value: str, *, allow_negative: bool = False) -> int:
    text = value.strip()
    parentheses = text.startswith("(") and text.endswith(")")
    match = USD_AMOUNT.fullmatch(text[1:-1].strip() if parentheses else text)
    if not match or (parentheses and match[1]):
        raise ValueError("Enter a dollar amount with up to two decimal places.")
    negative = parentheses or bool(match[1])
    if negative and not allow_negative:
        raise ValueError("Enter a non-negative dollar amount.")
    whole, _, fraction = match[2].replace(",", "").partition(".")
    cents = int(whole or "0") * 100 + int(fraction.ljust(2, "0"))
    if cents > MAX_LINE_CENTS:
        raise ValueError("This dollar amount is too large.")
    return -cents if negative else cents


def amount(
    value: str,
    label: str,
    issues: list[str],
    *,
    required: bool = True,
    allow_negative: bool = False,
) -> int | None:
    if not value.strip() and not required:
        return None
    try:
        return read_minor(value, allow_negative=allow_negative)
    except ValueError as exc:
        issues.append(f"{label}: {exc}")
        return None


def check_item(item: ReviewItem, number: int, issues: list[str]) -> int | None:
    if not item.description.strip():
        issues.append(f"Item {number} needs a description.")
    quantity_text = item.quantity.strip()
    qty = None
    if quantity_text:
        if QUANTITY.fullmatch(quantity_text) and (
            0 < (candidate := Decimal(quantity_text)) <= MAX_QUANTITY
        ):
            qty = candidate
        else:
            issues.append(f"Item {number} needs a quantity from 0.001 to 10,000.")
    price = amount(item.unit_price, f"Item {number} unit price", issues, required=False)
    calculated = None
    if qty is not None and price is not None:
        calculated = int((qty * price).to_integral_value(rounding=ROUND_HALF_UP))
    printed = amount(
        item.line_total, f"Item {number} line total", issues, required=calculated is None
    )
    if printed is not None and calculated is not None and printed != calculated:
        issues.append(f"Item {number}: quantity × unit price does not match the line total.")
    return printed if item.line_total.strip() else calculated


def check_receipt(receipt_id: UUID4, review: ReceiptReview) -> CheckedReceipt:
    issues: list[str] = []
    warnings: list[str] = []
    if not review.merchant.strip():
        issues.append("Enter the merchant or expense name.")
    if not review.category:
        issues.append("Choose a receipt category.")
    if not review.items:
        issues.append("Add at least one line item.")

    item_totals = []
    seen_items: set[tuple[str, int]] = set()
    for index, item in enumerate(review.items, start=1):
        value = check_item(item, index, issues)
        item_totals.append(value)
        name = " ".join(item.description.casefold().split())
        if name and value is not None:
            identity = (name, value)
            if identity in seen_items:
                warnings.append(f"Item {index} looks like an earlier line. Check the receipt.")
            seen_items.add(identity)

    adjustment_totals = []
    for index, adjustment in enumerate(review.adjustments, start=1):
        discount = adjustment.kind == "discount"
        value = amount(adjustment.amount, f"Charge {index}", issues, allow_negative=discount)
        adjustment_totals.append(-abs(value) if discount and value is not None else value)

    subtotal = sum(value for value in item_totals if value is not None)
    charges = sum(value for value in adjustment_totals if value is not None)
    subtotal_minor = subtotal if item_totals and None not in item_totals else None
    adjustments_minor = charges if None not in adjustment_totals else None
    total_minor = (
        subtotal + charges if subtotal_minor is not None and adjustments_minor is not None else None
    )

    printed_subtotal = amount(review.printed_subtotal, "Receipt subtotal", issues, required=False)
    if (
        printed_subtotal is not None
        and subtotal_minor is not None
        and subtotal_minor != printed_subtotal
    ):
        issues.append("The items do not add up to the receipt subtotal.")
    printed_total = amount(review.printed_total, "Receipt total", issues)
    difference = None
    if total_minor is not None and printed_total is not None:
        difference = total_minor - printed_total
        if difference:
            issues.append("The calculated total does not match the receipt total.")

    confirmed = review.confirm and difference == 0 and not issues
    receipt = None
    if confirmed and total_minor is not None:
        receipt = ConfirmedReceipt(
            merchant=review.merchant.strip(),
            date=review.date.strip(),
            category=review.category,
            total_minor=total_minor,
            items=[
                ConfirmedItem(
                    id=f"item-{index}", description=item.description.strip(), amount_minor=value
                )
                for index, (item, value) in enumerate(
                    zip(review.items, item_totals, strict=True), start=1
                )
                if value is not None
            ],
            adjustments=[
                ConfirmedAdjustment(
                    id=f"adjustment-{index}",
                    kind=adjustment.kind,
                    description=adjustment.description.strip(),
                    amount_minor=value,
                )
                for index, (adjustment, value) in enumerate(
                    zip(review.adjustments, adjustment_totals, strict=True), start=1
                )
                if value is not None
            ],
        )

    return CheckedReceipt(
        receipt_id=receipt_id,
        subtotal_minor=subtotal_minor,
        adjustments_minor=adjustments_minor,
        total_minor=total_minor,
        difference_minor=difference,
        issues=issues,
        warnings=warnings,
        confirmed=confirmed,
        receipt=receipt,
    )
