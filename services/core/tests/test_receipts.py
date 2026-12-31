from base64 import b64encode
from hashlib import sha256

import boto3
import pytest
from botocore.stub import Stubber
from fastapi.testclient import TestClient

from core_api.config import Settings, get_settings
from core_api.main import create_app
from core_api.receipts import router

RECEIPT_ID = "b64e9a39-111f-4a8e-bcde-77e93a571e62"
URL = f"/api/v1/receipts/{RECEIPT_ID}"
PNG = b"\x89PNG\r\n\x1a\nfixture"


@pytest.fixture
def receipt_app(monkeypatch):
    app = create_app()
    settings = Settings(environment="local", receipt_s3_bucket="test-receipts")
    app.dependency_overrides[get_settings] = lambda: settings
    s3 = boto3.client(
        "s3",
        region_name="us-east-2",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    monkeypatch.setattr(router, "s3_client", lambda *_: s3)
    with TestClient(app) as client, Stubber(s3) as stub:
        yield client, stub, settings
        stub.assert_no_pending_responses()


def test_stores_original_and_reuses_object_key_on_retry(receipt_app):
    client, stub, _ = receipt_app
    digest = sha256(PNG)
    key = f"receipts/{RECEIPT_ID}/{digest.hexdigest()}.png"
    expected = {
        "Bucket": "test-receipts",
        "Key": key,
        "Body": PNG,
        "ContentType": "image/png",
        "ContentDisposition": "attachment",
        "ChecksumSHA256": b64encode(digest.digest()).decode("ascii"),
        "IfNoneMatch": "*",
    }
    stub.add_response("put_object", {}, expected)
    stub.add_client_error(
        "put_object",
        service_error_code="PreconditionFailed",
        http_status_code=412,
        expected_params=expected,
    )

    for _ in range(2):
        response = client.put(URL, content=PNG)
        assert response.status_code == 200
        assert response.json() == {"receipt_id": RECEIPT_ID, "object_key": key}


@pytest.mark.parametrize(
    ("body", "expected_status"),
    [(b"", 400), (b"Not a receipt image", 415)],
)
def test_rejects_invalid_file_even_if_claimed_to_be_an_image(receipt_app, body, expected_status):
    client, _, _ = receipt_app
    response = client.put(URL, content=body, headers={"content-type": "image/png"})
    assert response.status_code == expected_status


def test_limits_streamed_body(receipt_app, monkeypatch):
    client, _, _ = receipt_app
    monkeypatch.setattr(router, "MAX_RECEIPT_BYTES", len(PNG))
    response = client.put(URL, content=iter([PNG, b"extra"]))
    assert response.status_code == 413


@pytest.mark.parametrize(
    ("body", "media_type", "extension"),
    [
        (b"\xff\xd8\xffx", "image/jpeg", "jpg"),
        (b"%PDF-1.7\n", "application/pdf", "pdf"),
        (b"RIFF\x00\x00\x00\x00WEBP", "image/webp", "webp"),
        (b"\x00\x00\x00\x14ftypmif1\x00\x00\x00\x00heic", "image/heic", "heic"),
        (b"\x00\x00\x00\x10ftypmif1\x00\x00\x00\x00", "image/heif", "heif"),
    ],
)
def test_recognizes_supported_file_headers(body, media_type, extension):
    assert router.receipt_file_type(body) == (media_type, extension)


def test_reports_storage_failure_without_exposing_aws_details(receipt_app):
    client, stub, _ = receipt_app
    stub.add_client_error("put_object", service_error_code="AccessDenied", http_status_code=403)
    response = client.put(URL, content=PNG)
    assert response.status_code == 503
    assert response.json()["detail"] == "Could not save the receipt to S3. Try again."


def test_upload_is_disabled_outside_local_development(receipt_app):
    client, _, settings = receipt_app
    settings.environment = "production"
    assert client.put(URL, content=PNG).status_code == 404


def test_delete_targets_the_exact_saved_object_and_can_be_retried(receipt_app):
    client, stub, _ = receipt_app
    key = f"receipts/{RECEIPT_ID}/{sha256(PNG).hexdigest()}.png"
    expected = {"Bucket": "test-receipts", "Key": key, "IfMatch": "*"}
    stub.add_response("delete_object", {}, expected)
    stub.add_client_error(
        "delete_object",
        service_error_code="PreconditionFailed",
        http_status_code=412,
        expected_params=expected,
    )
    for _ in range(2):
        response = client.request("DELETE", URL, json={"object_key": key})
        assert response.status_code == 204
        assert not response.content


@pytest.mark.parametrize(
    "key",
    [
        f"receipts/another-upload/{'a' * 64}.png",
        f"receipts/{RECEIPT_ID}/../{'a' * 64}.png",
        f"receipts/{RECEIPT_ID}/",
    ],
)
def test_delete_rejects_an_unrelated_key_before_contacting_aws(receipt_app, key):
    client, _, _ = receipt_app
    assert client.request("DELETE", URL, json={"object_key": key}).status_code == 400


def test_delete_failure_reports_an_error_instead_of_success(receipt_app):
    client, stub, _ = receipt_app
    key = f"receipts/{RECEIPT_ID}/{sha256(PNG).hexdigest()}.png"
    stub.add_client_error("delete_object", service_error_code="AccessDenied", http_status_code=403)
    response = client.request("DELETE", URL, json={"object_key": key})
    assert response.status_code == 503
    assert response.json()["detail"] == "Could not delete the receipt from S3. Try again."
