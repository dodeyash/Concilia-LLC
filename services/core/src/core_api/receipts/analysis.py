from base64 import b64encode
from io import BytesIO

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
from pydantic import BaseModel

register_heif_opener(thumbnails=False)

# Textract's Document.Bytes reference specifies a 5 MB payload limit.
MAX_TEXTRACT_BYTES = 5_000_000
MAX_PHOTO_PIXELS = 50_000_000
MAX_PHOTO_EDGE = 6_000
REVIEW_CONFIDENCE = 80

SUMMARY_FIELDS = {
    "VENDOR_NAME": "Merchant",
    "INVOICE_RECEIPT_DATE": "Receipt date",
    "SUBTOTAL": "Subtotal",
    "TAX": "Tax",
    "GRATUITY": "Tip",
    "SERVICE_CHARGE": "Service charge",
    "SHIPPING_HANDLING_CHARGE": "Shipping and handling",
    "DISCOUNT": "Discount",
    "TOTAL": "Total",
}
ITEM_FIELDS = {
    "ITEM": "Item",
    "QUANTITY": "Quantity",
    "UNIT_PRICE": "Unit price",
    "PRICE": "Line total",
}


class PhotoPreparationError(ValueError):
    """The stored file cannot be prepared for Textract."""


class ExtractedField(BaseModel):
    type: str
    label: str
    text: str
    confidence: float | None
    needs_review: bool


class ExtractedReceipt(BaseModel):
    summary: list[ExtractedField]
    items: list[list[ExtractedField]]


class ReceiptPhotoPreview(BaseModel):
    jpeg_base64: str
    width: int
    height: int


class PhotoAnalysis(ExtractedReceipt):
    preview: ReceiptPhotoPreview


def make_review_preview(prepared: bytes) -> ReceiptPhotoPreview:
    with Image.open(BytesIO(prepared)) as image, BytesIO() as buffer:
        image.thumbnail((1400, 2200), Image.Resampling.LANCZOS)
        image.save(buffer, format="JPEG", quality=85, optimize=True)
        return ReceiptPhotoPreview(
            jpeg_base64=b64encode(buffer.getvalue()).decode("ascii"),
            width=image.width,
            height=image.height,
        )


def prepare_receipt_photo(content: bytes) -> bytes:
    try:
        with Image.open(BytesIO(content), formats=["JPEG", "PNG", "WEBP", "HEIF"]) as source:
            if source.width * source.height > MAX_PHOTO_PIXELS:
                raise PhotoPreparationError(
                    "This photo is too large to decode. Choose a smaller copy."
                )
            # The HEIF decoder applies container rotation and resets its EXIF tag.
            image = ImageOps.exif_transpose(source)
            image.thumbnail((MAX_PHOTO_EDGE, MAX_PHOTO_EDGE), Image.Resampling.LANCZOS)
            if image.has_transparency_data:
                foreground = image.convert("RGBA")
                image = Image.new("RGB", foreground.size, "white")
                image.paste(foreground, mask=foreground.getchannel("A"))
            else:
                image = image.convert("RGB")
            image.info.clear()
    except PhotoPreparationError:
        raise
    except (OSError, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        raise PhotoPreparationError("This photo could not be decoded. Try another copy.") from exc

    with BytesIO() as encoded:
        image.save(encoded, format="PNG")
        if encoded.tell() <= MAX_TEXTRACT_BYTES:
            return encoded.getvalue()

    for _ in range(3):
        with BytesIO() as encoded:
            image.save(encoded, format="JPEG", quality=92, optimize=True)
            if encoded.tell() <= MAX_TEXTRACT_BYTES:
                return encoded.getvalue()
        smaller = (max(1, image.width * 3 // 4), max(1, image.height * 3 // 4))
        image.thumbnail(smaller, Image.Resampling.LANCZOS)

    raise PhotoPreparationError("This photo exceeds the OCR size limit. Choose a smaller copy.")


def extract_fields(fields: list[dict], labels: dict[str, str]) -> list[ExtractedField]:
    extracted = []
    for field in fields:
        detected_type = field.get("Type", {})
        field_type = detected_type.get("Text")
        value = field.get("ValueDetection", {})
        text = value.get("Text", "").strip()
        if field_type not in labels or not text:
            continue
        scores = [
            score
            for score in (detected_type.get("Confidence"), value.get("Confidence"))
            if score is not None
        ]
        confidence = min(scores) if scores else None
        extracted.append(
            ExtractedField(
                type=field_type,
                label=labels[field_type],
                text=text,
                confidence=confidence,
                needs_review=confidence is None or confidence < REVIEW_CONFIDENCE,
            )
        )
    return extracted


def parse_expense_response(response: dict) -> ExtractedReceipt:
    summary = []
    items = []
    for document in response.get("ExpenseDocuments", []):
        summary.extend(extract_fields(document.get("SummaryFields", []), SUMMARY_FIELDS))
        for group in document.get("LineItemGroups", []):
            for line in group.get("LineItems", []):
                fields = extract_fields(line.get("LineItemExpenseFields", []), ITEM_FIELDS)
                if fields:
                    items.append(fields)
    return ExtractedReceipt(summary=summary, items=items)
