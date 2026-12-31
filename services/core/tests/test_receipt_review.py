from fastapi.testclient import TestClient

from core_api.main import app

RECEIPT_ID = "1c68b6b4-0136-4f2d-b77e-963c63d40947"
URL = f"/api/v1/receipts/{RECEIPT_ID}/review"


def receipt_data() -> dict:
    return {
        "merchant": "Example Café",
        "date": "12/20/2026",
        "category": "Food & drink",
        "printed_subtotal": "$10.00",
        "printed_total": "$12.00",
        "items": [
            {
                "description": "Produce by weight",
                "quantity": "2.5",
                "unit_price": "2.35",
                "line_total": "$5.88",
            },
            {"description": "Coffee", "line_total": "$4.12"},
        ],
        "adjustments": [
            {"kind": "tax", "amount": "0.90"},
            {"kind": "tip", "amount": "$2.00"},
            {"kind": "fee", "amount": ".10"},
            {"kind": "discount", "amount": "($1.00)"},
        ],
    }


def test_receipt_reconciles_exactly_and_needs_explicit_confirmation():
    receipt = receipt_data()
    with TestClient(app) as client:
        checked = client.post(URL, json=receipt)
        confirmed = client.post(URL, json={**receipt, "confirm": True})

    assert checked.status_code == 200
    assert checked.json() == {
        "receipt_id": RECEIPT_ID,
        "subtotal_minor": 1000,
        "adjustments_minor": 200,
        "total_minor": 1200,
        "difference_minor": 0,
        "issues": [],
        "warnings": [],
        "confirmed": False,
        "receipt": None,
    }
    assert confirmed.json()["confirmed"] is True
    snapshot = confirmed.json()["receipt"]
    assert snapshot["total_minor"] == 1200
    assert [line["amount_minor"] for line in snapshot["items"]] == [588, 412]
    assert [line["amount_minor"] for line in snapshot["adjustments"]] == [90, 200, 10, -100]


def test_line_math_mismatch_cannot_be_confirmed_even_when_sum_matches():
    receipt = receipt_data()
    receipt["items"][0]["unit_price"] = "2.36"
    with TestClient(app) as client:
        response = client.post(URL, json={**receipt, "confirm": True}).json()

    assert response["difference_minor"] == 0
    assert response["issues"] == ["Item 1: quantity × unit price does not match the line total."]
    assert response["confirmed"] is False


def test_one_cent_difference_blocks_confirmation():
    with TestClient(app) as client:
        response = client.post(
            URL, json={**receipt_data(), "printed_total": "$12.01", "confirm": True}
        ).json()
    assert response["difference_minor"] == -1
    assert response["issues"] == ["The calculated total does not match the receipt total."]
    assert response["confirmed"] is False


def test_missing_total_and_invalid_charge_are_reported():
    receipt = receipt_data()
    receipt["printed_total"] = ""
    receipt["adjustments"][0]["amount"] = "-$0.90"
    with TestClient(app) as client:
        response = client.post(URL, json={**receipt, "confirm": True}).json()
    assert response["total_minor"] is None
    assert response["difference_minor"] is None
    assert len(response["issues"]) == 2
    assert response["confirmed"] is False


def test_two_identical_items_are_flagged_without_removing_them():
    receipt = {
        **receipt_data(),
        "items": [{"description": "Coffee", "line_total": "4.12"}] * 2,
        "printed_subtotal": "8.24",
        "printed_total": "10.24",
    }
    with TestClient(app) as client:
        response = client.post(URL, json={**receipt, "confirm": True}).json()
    assert response["subtotal_minor"] == 824
    assert response["warnings"] == ["Item 2 looks like an earlier line. Check the receipt."]
    assert response["confirmed"] is True
