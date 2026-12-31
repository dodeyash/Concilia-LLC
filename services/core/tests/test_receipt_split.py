import pytest
from fastapi.testclient import TestClient

from core_api.config import Settings, get_settings
from core_api.main import create_app

RECEIPT_ID = "1c68b6b4-0136-4f2d-b77e-963c63d40947"
GUEST = "+12025550142"
URL = f"/api/v1/receipts/{RECEIPT_ID}/split"


@pytest.fixture
def local_client():
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(environment="local")
    with TestClient(app) as client:
        yield client


def configuration() -> dict:
    return {
        "receipt": {
            "merchant": "Example Café",
            "date": "",
            "category": "Food & drink",
            "total_minor": 1867,
            "items": [
                {"id": "item-1", "description": "Pizza", "amount_minor": 1001},
                {"id": "item-2", "description": "Drink", "amount_minor": 499},
            ],
            "adjustments": [
                {"id": "adjustment-1", "kind": "tax", "description": "", "amount_minor": 151},
                {"id": "adjustment-2", "kind": "tip", "description": "", "amount_minor": 202},
                {"id": "adjustment-3", "kind": "fee", "description": "", "amount_minor": 25},
                {"id": "adjustment-4", "kind": "discount", "description": "", "amount_minor": -11},
            ],
        },
        "participants": {"phone_numbers": [GUEST], "include_host": True},
        "mode": "host_assigned",
        "assignments": {"item-1": ["host", GUEST], "item-2": [GUEST]},
        "adjustment_rules": {
            "adjustment-1": {"method": "proportional"},
            "adjustment-2": {"method": "equal"},
            "adjustment-3": {"method": "one_person", "participant_id": "host"},
            "adjustment-4": {"method": "equal"},
        },
        "confirm": True,
    }


def test_host_assigned_reconciles_odd_cents_and_each_adjustment(local_client):
    response = local_client.post(URL, json=configuration())
    assert response.status_code == 200
    result = response.json()
    assert result["confirmed"] is True
    assert result["open_item_count"] == 0
    assert result["pending_adjustment_count"] == 0
    assert result["shares"] == [
        {"participant_id": "host", "amount_minor": 671},
        {"participant_id": GUEST, "amount_minor": 1196},
    ]
    assert result["receipt_total_minor"] == 1867


@pytest.mark.parametrize(
    ("mode", "assignments", "open_count", "open_amount", "unclaimed_tax", "confirmed"),
    [
        ("self_claim", {}, 2, 1500, 151, True),
        ("hybrid", {"item-1": ["host"]}, 1, 499, 50, True),
        ("host_assigned", {"item-1": ["host"]}, 1, 499, 50, False),
    ],
)
def test_only_the_unclaimed_portion_of_proportional_adjustments_stays_pending(
    local_client, mode, assignments, open_count, open_amount, unclaimed_tax, confirmed
):
    result = local_client.post(
        URL, json={**configuration(), "mode": mode, "assignments": assignments}
    ).json()
    assert result["confirmed"] is confirmed
    assert result["open_item_count"] == open_count
    assert result["open_items_minor"] == open_amount
    assert result["pending_adjustment_count"] == 1
    assert result["pending_adjustments_minor"] == unclaimed_tax
    assert (
        sum(share["amount_minor"] for share in result["shares"]) + open_amount + unclaimed_tax
        == 1867
    )


def test_mode_must_be_explicit(local_client):
    config = configuration()
    del config["mode"]
    assert local_client.post(URL, json=config).status_code == 422


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"mode": "self_claim"}, "Self-claim leaves all items open."),
        (
            {"assignments": {"item-1": [GUEST, GUEST]}},
            "Choose distinct participants from this split.",
        ),
        ({"assignments": {"item-1": ["other"]}}, "Choose distinct participants from this split."),
        ({"adjustment_rules": {}}, "Choose a rule for each receipt adjustment."),
    ],
)
def test_split_rejects_conflicting_rules(local_client, changes, expected):
    response = local_client.post(URL, json={**configuration(), **changes})
    assert response.status_code == 422
    assert response.json()["detail"] == expected


def test_adjustments_cannot_target_an_excluded_host(local_client):
    config = configuration()
    config["participants"]["include_host"] = False
    config["assignments"]["item-1"] = [GUEST]
    response = local_client.post(URL, json=config)
    assert response.status_code == 422
    assert response.json()["detail"] == "Choose a participant for each one-person adjustment."
