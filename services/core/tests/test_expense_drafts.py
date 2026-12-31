from fastapi.testclient import TestClient

from core_api.draft.engine import preview_expense
from core_api.draft.models import ExpenseDraftInput
from core_api.draft_main import app


def sample_payload() -> dict:
    return {
        "title": "Dinner",
        "currency": "usd",
        "paid_by_participant_id": "alex",
        "participants": [
            {"id": "alex", "name": "Alex"},
            {"id": "blair", "name": "Blair"},
            {"id": "casey", "name": "Casey"},
        ],
        "items": [
            {
                "id": "pizza",
                "description": "Pizza",
                "amount_minor": 2000,
                "split": {
                    "method": "equal",
                    "shares": [
                        {"participant_id": "alex"},
                        {"participant_id": "blair"},
                        {"participant_id": "casey"},
                    ],
                },
            },
            {
                "id": "drink",
                "description": "Drink",
                "amount_minor": 500,
                "split": {
                    "method": "percentage",
                    "shares": [
                        {"participant_id": "alex", "percentage": 100},
                    ],
                },
            },
        ],
        "adjustments": [
            {
                "id": "tip",
                "description": "Tip",
                "amount_minor": 501,
                "split": {
                    "method": "equal",
                    "shares": [
                        {"participant_id": "alex"},
                        {"participant_id": "blair"},
                        {"participant_id": "casey"},
                    ],
                },
            },
            {
                "id": "discount",
                "description": "Discount",
                "amount_minor": -2,
                "split": {
                    "method": "equal",
                    "shares": [
                        {"participant_id": "alex"},
                        {"participant_id": "blair"},
                        {"participant_id": "casey"},
                    ],
                },
            },
        ],
    }


def test_preview_balances_every_cent() -> None:
    result = preview_expense(ExpenseDraftInput.model_validate(sample_payload()))

    assert result.currency == "USD"
    assert result.subtotal_minor == 2500
    assert result.adjustments_minor == 499
    assert result.total_minor == 2999
    assert sum(total.amount_minor for total in result.participant_totals) == 2999
    assert [total.amount_minor for total in result.participant_totals] == [1333, 833, 833]
    assert [balance.net_minor for balance in result.balances] == [1666, -833, -833]
    assert [settlement.amount_minor for settlement in result.suggested_settlements] == [
        833,
        833,
    ]
    assert {settlement.from_participant_id for settlement in result.suggested_settlements} == {
        "blair",
        "casey",
    }
    assert {settlement.to_participant_id for settlement in result.suggested_settlements} == {"alex"}


def test_preview_rejects_unknown_participant() -> None:
    payload = sample_payload()
    payload["items"][0]["split"]["shares"][0]["participant_id"] = "missing"

    response = TestClient(app).post("/api/v1/expenses/preview", json=payload)

    assert response.status_code == 422
    assert "unknown participants" in response.text


def test_create_then_read_draft() -> None:
    client = TestClient(app)

    created = client.post("/api/v1/expenses", json=sample_payload())
    assert created.status_code == 201
    expense_id = created.json()["id"]

    fetched = client.get(f"/api/v1/expenses/{expense_id}")
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Dinner"
    assert fetched.json()["total_minor"] == 2999


def test_percentage_split_must_total_one_hundred() -> None:
    payload = sample_payload()
    payload["items"][1]["split"]["shares"][0]["percentage"] = 99

    response = TestClient(app).post("/api/v1/expenses/preview", json=payload)

    assert response.status_code == 422
    assert "total exactly 100" in response.text
