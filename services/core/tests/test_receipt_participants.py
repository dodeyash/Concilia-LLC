import pytest
from fastapi.testclient import TestClient

from core_api.config import Settings, get_settings
from core_api.main import create_app

RECEIPT_ID = "1c68b6b4-0136-4f2d-b77e-963c63d40947"
URL = f"/api/v1/receipts/{RECEIPT_ID}/participants"


@pytest.fixture
def participant_client():
    app = create_app()
    settings = Settings(environment="local")
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        yield client, settings


def test_normalizes_numbers_and_includes_the_host_by_default(participant_client):
    client, _ = participant_client
    response = client.post(URL, json={"phone_numbers": ["(202) 555-0142", "+44 20 7946 0182"]})

    assert response.status_code == 200
    assert response.json() == {
        "receipt_id": RECEIPT_ID,
        "guests": [
            {"number": "+12025550142", "display": "+1 202-555-0142"},
            {"number": "+442079460182", "display": "+44 20 7946 0182"},
        ],
        "include_host": True,
        "total_participants": 3,
        "confirmed": False,
    }


def test_rejects_the_same_number_in_two_formats(participant_client):
    client, _ = participant_client
    response = client.post(URL, json={"phone_numbers": ["202.555.0142", "+1 202-555-0142"]})
    assert response.status_code == 422
    assert response.json()["detail"] == "That phone number is already on the list."


@pytest.mark.parametrize("number", ["555-0123", "+12025550142 ext 7", "+0 123 456"])
def test_rejects_invalid_or_extension_numbers(participant_client, number):
    client, _ = participant_client
    response = client.post(URL, json={"phone_numbers": [number]})
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Number 1 is invalid.")


def test_confirmation_can_exclude_the_host(participant_client):
    client, _ = participant_client
    response = client.post(
        URL, json={"phone_numbers": ["202-555-0142"], "include_host": False, "confirm": True}
    )
    assert response.status_code == 200
    assert response.json()["total_participants"] == 1
    assert response.json()["include_host"] is False
    assert response.json()["confirmed"] is True


def test_confirmation_requires_a_guest(participant_client):
    client, _ = participant_client
    response = client.post(URL, json={"phone_numbers": [], "confirm": True})
    assert response.status_code == 422
    assert response.json()["detail"] == "Add at least one guest before confirming participants."
