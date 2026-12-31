from base64 import b64decode
from hashlib import sha256
from io import BytesIO
from random import Random
from unittest.mock import MagicMock, Mock

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from core_api.config import Settings, get_settings
from core_api.main import create_app
from core_api.receipts import analysis, router

RECEIPT_ID = "1c68b6b4-0136-4f2d-b77e-963c63d40947"
URL = f"/api/v1/receipts/{RECEIPT_ID}/analysis"


def photo_bytes(format: str) -> bytes:
    with BytesIO() as buffer, Image.new("RGB", (96, 64), (255, 255, 255)) as image:
        image.save(buffer, format=format)
        return buffer.getvalue()


def field(code: str, text: str, confidence: float) -> dict:
    return {
        "Type": {"Text": code, "Confidence": 99},
        "ValueDetection": {"Text": text, "Confidence": confidence},
    }


@pytest.mark.parametrize("format", ["JPEG", "HEIF"])
def test_photo_orientation_is_applied_and_metadata_is_removed(format):
    with BytesIO() as buffer, Image.new("RGB", (96, 64), "white") as image:
        exif = image.getexif()
        exif[274] = 6
        image.save(buffer, format=format, exif=exif.tobytes())
        prepared = analysis.prepare_receipt_photo(buffer.getvalue())
    with Image.open(BytesIO(prepared)) as opened:
        assert opened.format == "PNG"
        assert opened.size == (64, 96)
        assert not opened.getexif()


def test_large_png_uses_jpeg_fallback(monkeypatch):
    limit = 26_000
    monkeypatch.setattr(analysis, "MAX_TEXTRACT_BYTES", limit)
    size = (144, 128)
    pixels = Random(17).randbytes(size[0] * size[1] * 3)
    with BytesIO() as buffer, Image.frombytes("RGB", size, pixels) as image:
        image.save(buffer, format="PNG")
        image_data = buffer.getvalue()
    assert len(image_data) > limit
    prepared = analysis.prepare_receipt_photo(image_data)
    with Image.open(BytesIO(prepared)) as opened:
        assert opened.format == "JPEG"
        assert len(prepared) <= limit


def test_invalid_photo_returns_preparation_error():
    with pytest.raises(analysis.PhotoPreparationError, match="could not be decoded"):
        analysis.prepare_receipt_photo(b"fake receipt")


def test_saved_heic_is_converted_and_sent_to_textract(monkeypatch):
    original = photo_bytes("HEIF")
    key = f"receipts/{RECEIPT_ID}/{sha256(original).hexdigest()}.heic"
    original_stream = BytesIO(original)
    s3 = MagicMock()
    s3.get_object.return_value = {"Body": original_stream}
    textract = Mock()
    textract.analyze_expense.return_value = {
        "ExpenseDocuments": [
            {
                "SummaryFields": [
                    field("VENDOR_NAME", "Example Bakery", 95),
                    field("TOTAL", "$12.00", 67),
                    field("VENDOR_ADDRESS", "unneeded address", 95),
                ],
                "LineItemGroups": [
                    {
                        "LineItems": [
                            {
                                "LineItemExpenseFields": [
                                    field("ITEM", "Bread", 91),
                                    field("PRICE", "$12.00", 92),
                                ]
                            }
                        ]
                    }
                ],
            }
        ]
    }
    monkeypatch.setattr(router, "s3_client", lambda *_: s3)
    monkeypatch.setattr(router, "textract_client", lambda *_: textract)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="local", receipt_s3_bucket="test-receipts"
    )

    with TestClient(app) as client:
        response = client.post(URL, json={"object_key": key})

    assert response.status_code == 200
    s3.get_object.assert_called_once_with(Bucket="test-receipts", Key=key)
    s3.put_object.assert_not_called()
    assert original_stream.closed
    sent = textract.analyze_expense.call_args.kwargs["Document"]["Bytes"]
    with Image.open(BytesIO(sent)) as opened:
        assert opened.format == "PNG"
        assert opened.size == (96, 64)
    result = response.json()
    preview = result["preview"]
    with Image.open(BytesIO(b64decode(preview["jpeg_base64"]))) as opened:
        assert opened.format == "JPEG"
        assert opened.size == (preview["width"], preview["height"])
    assert [value["text"] for value in result["summary"]] == ["Example Bakery", "$12.00"]
    assert result["summary"][1]["needs_review"] is True
    assert result["items"][0][0]["text"] == "Bread"


@pytest.mark.parametrize(
    ("key", "status"),
    [
        (f"receipts/elsewhere/{'0' * 64}.heic", 400),
        (f"receipts/{RECEIPT_ID}/{'0' * 64}.pdf", 415),
    ],
)
def test_unrelated_objects_and_pdfs_never_reach_aws(monkeypatch, key, status):
    s3_client = Mock()
    textract_client = Mock()
    monkeypatch.setattr(router, "s3_client", s3_client)
    monkeypatch.setattr(router, "textract_client", textract_client)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="local", receipt_s3_bucket="test-receipts"
    )
    with TestClient(app) as client:
        assert client.post(URL, json={"object_key": key}).status_code == status
    s3_client.assert_not_called()
    textract_client.assert_not_called()
