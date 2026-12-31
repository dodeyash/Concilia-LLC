import sqlite3
from contextlib import closing
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from core_api.config import Settings, get_settings
from core_api.main import create_app

RECEIPT_ID = "1c68b6b4-0136-4f2d-b77e-963c63d40947"
PREPARE_URL = f"/api/v1/receipts/{RECEIPT_ID}/invitations"
GUEST_URL = "/api/v1/receipts/invitations/guest"
TRACKING_URL = f"/api/v1/receipts/{RECEIPT_ID}/tracking"
PARTICIPANTS_URL = f"/api/v1/receipts/{RECEIPT_ID}/participants"
FIRST = "+12025550142"
SECOND = "+12025550143"


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "invitations.sqlite3"


def make_client(db_path):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="local", invitation_db_path=db_path
    )
    return TestClient(app)


def request_links(mode="hybrid"):
    return {
        "request_key": "0a" * 32,
        "configuration": {
            "receipt": {
                "merchant": "Example Café",
                "date": "",
                "category": "Food & drink",
                "total_minor": 2600,
                "items": [
                    {"id": "item-1", "description": "Pizza", "amount_minor": 1000},
                    {"id": "item-2", "description": "Drink", "amount_minor": 500},
                    {"id": "item-3", "description": "Pasta", "amount_minor": 1100},
                ],
                "adjustments": [],
            },
            "participants": {"phone_numbers": [FIRST, SECOND], "include_host": False},
            "mode": mode,
            "assignments": {} if mode == "self_claim" else {"item-1": [FIRST], "item-2": [SECOND]},
            "adjustment_rules": {},
            "confirm": True,
        },
    }


def test_personal_links_survive_restart_and_only_show_own_assignments(db_path):
    body = request_links()
    with make_client(db_path) as client:
        created = client.post(PREPARE_URL, json=body)
        assert created.status_code == 200
        assert created.headers["cache-control"] == "no-store"
        first, second = created.json()["invites"]
        assert first["token"] != second["token"]

    with make_client(db_path) as client:
        assert client.post(PREPARE_URL, json=body).json() == created.json()
        guest = client.post(GUEST_URL, json={"token": first["token"]})
        assert guest.status_code == 200
        assert guest.headers["cache-control"] == "no-store"
        assert guest.json()["share_minor"] == 1000
        assert [item["description"] for item in guest.json()["assigned_items"]] == ["Pizza"]
        assert [item["description"] for item in guest.json()["claimable_items"]] == ["Pasta"]
        for private in [FIRST, SECOND, second["token"], "Drink"]:
            assert private not in guest.text

        valid_format = client.post(GUEST_URL, json={"token": "A" * 43})
        assert valid_format.status_code == 404
        body["configuration"]["receipt"]["merchant"] = "Different Café"
        assert client.post(PREPARE_URL, json=body).status_code == 409

        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("UPDATE invitation_batches SET expires_at = 0")
        expired = client.post(GUEST_URL, json={"token": first["token"]})
        assert expired.status_code == 404
        assert expired.json() == valid_format.json()


def test_guests_can_change_their_own_claims_and_share_an_item(db_path):
    with make_client(db_path) as client:
        created = client.post(PREPARE_URL, json=request_links())
        first, second = [invite["token"] for invite in created.json()["invites"]]
        claim = {"token": first, "item_ids": ["item-3"]}
        assert client.post(GUEST_URL, json=claim).json()["share_minor"] == 2100
        assert client.post(GUEST_URL, json={**claim, "item_ids": ["item-2"]}).status_code == 422
        assert client.post(GUEST_URL, json={**claim, "token": second}).json()["share_minor"] == 1050
        assert client.post(GUEST_URL, json={"token": first}).json()["share_minor"] == 1550
        assert client.post(GUEST_URL, json={**claim, "item_ids": []}).json()["share_minor"] == 1000
        second_guest = client.post(GUEST_URL, json={"token": second}).json()
        assert second_guest["claimed_item_ids"] == ["item-3"]


def test_host_assigned_requires_completed_assignments_and_disables_claims(db_path):
    with make_client(db_path) as client:
        body = request_links("host_assigned")
        assert client.post(PREPARE_URL, json=body).status_code == 422
        body["configuration"]["assignments"]["item-3"] = [FIRST]
        body["configuration"]["confirm"] = False
        assert client.post(PREPARE_URL, json=body).status_code == 422
        body["configuration"]["confirm"] = True
        created = client.post(PREPARE_URL, json=body)
        token = created.json()["invites"][0]["token"]
        guest = client.post(GUEST_URL, json={"token": token}).json()
        assert guest["share_minor"] == 2100
        assert guest["claimable_items"] == []
        assert guest["estimated"] is False
        assert client.post(GUEST_URL, json={"token": token, "item_ids": []}).status_code == 422


def test_self_claim_link_uses_existing_split_math(db_path):
    with make_client(db_path) as client:
        created = client.post(PREPARE_URL, json=request_links("self_claim"))
        token = created.json()["invites"][0]["token"]
        guest = client.post(GUEST_URL, json={"token": token, "item_ids": ["item-1"]}).json()
        assert guest["mode"] == "self_claim"
        assert guest["assigned_items"] == []
        assert guest["share_minor"] == 1000


def test_adding_an_approved_guest_queues_one_link_that_activates_at_review(db_path, monkeypatch):
    queue = AsyncMock(return_value="pending")
    cancel = AsyncMock()
    monkeypatch.setattr("core_api.notifications.invitations.queue_sms", queue)
    monkeypatch.setattr("core_api.notifications.invitations.cancel_sms", cancel)
    body = request_links()
    key = body["request_key"]
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="local",
        invitation_db_path=db_path,
        sms_queue_url="https://sqs.us-east-2.amazonaws.com/123456789123/test",
        sms_public_app_url="https://guest.example.org",
        sms_allowed_recipients=FIRST,
    )

    with TestClient(app) as client:
        added = client.post(
            PARTICIPANTS_URL,
            json={
                "phone_numbers": ["(202) 555-0142"],
                "sms": {"action": "add", "request_key": key, "phone_number": FIRST},
            },
        )
        assert added.status_code == 200
        assert added.json()["sms_status"] == "pending"
        queue.assert_awaited_once()
        _, notification_id, number, message = queue.await_args.args
        assert number == FIRST
        assert "https://guest.example.org/invite#" in message
        token = message.split("/invite#", 1)[1].split()[0]
        assert client.post(GUEST_URL, json={"token": token}).json() == {"state": "pending"}

        unapproved = client.post(
            PARTICIPANTS_URL,
            json={
                "phone_numbers": [FIRST, SECOND],
                "sms": {"action": "add", "request_key": key, "phone_number": SECOND},
            },
        )
        assert unapproved.json()["sms_status"] == "not_approved"
        queue.assert_awaited_once()

        removed = client.post(
            PARTICIPANTS_URL,
            json={
                "phone_numbers": [],
                "sms": {"action": "remove", "request_key": key, "phone_number": FIRST},
            },
        )
        assert removed.json()["sms_status"] == "removed"
        assert cancel.await_args.args[1] == notification_id
        assert client.post(GUEST_URL, json={"token": token}).status_code == 404

        created = client.post(PREPARE_URL, json=body)
        assert created.json()["invites"][0]["token"] == token
        guest = client.post(GUEST_URL, json={"token": token}).json()
        assert guest["merchant"] == "Example Café"
        queue.assert_awaited_once()


def test_guest_breakdown_charges_tax_on_claimed_items_before_others_finish(db_path):
    body = request_links("self_claim")
    config = body["configuration"]
    config["receipt"]["total_minor"] = 3250
    config["receipt"]["adjustments"] = [
        {"id": "adjustment-1", "kind": "tax", "description": "", "amount_minor": 260},
        {"id": "adjustment-2", "kind": "tip", "description": "", "amount_minor": 390},
    ]
    config["adjustment_rules"] = {
        "adjustment-1": {"method": "proportional"},
        "adjustment-2": {"method": "proportional"},
    }
    with make_client(db_path) as client:
        prepared = client.post(PREPARE_URL, json=body)
        first, second = [invite["token"] for invite in prepared.json()["invites"]]
        claim = {"token": first, "item_ids": ["item-1"]}
        guest = client.post(GUEST_URL, json=claim).json()
        assert guest["breakdown"]["items"] == [
            {"id": "item-1", "description": "Pizza", "amount_minor": 1000}
        ]
        assert guest["breakdown"]["subtotal_minor"] == 1000
        assert guest["breakdown"]["receipt_subtotal_minor"] == 2600
        assert [row["amount_minor"] for row in guest["breakdown"]["adjustments"]] == [100, 150]
        assert guest["share_minor"] == 1250

        tracking = client.post(TRACKING_URL, json={"request_key": body["request_key"]}).json()
        assert tracking["guests"][0]["share_minor"] == 1250
        assert tracking["pending_adjustments_minor"] == 400

        client.post(GUEST_URL, json={**claim, "token": second})
        reopened = client.post(GUEST_URL, json={"token": first}).json()
        assert reopened["breakdown"]["items"][0]["amount_minor"] == 500
        assert [row["amount_minor"] for row in reopened["breakdown"]["adjustments"]] == [50, 75]
        assert reopened["share_minor"] == 625


def test_tracking_balances_include_tax_and_tip_and_keep_recorded_amounts(db_path):
    body = request_links()
    config = body["configuration"]
    config["receipt"]["total_minor"] = 3150
    config["receipt"]["adjustments"] = [
        {"id": "adjustment-1", "kind": "tax", "description": "", "amount_minor": 250},
        {"id": "adjustment-2", "kind": "tip", "description": "", "amount_minor": 300},
    ]
    config["adjustment_rules"] = {
        "adjustment-1": {"method": "equal"},
        "adjustment-2": {"method": "equal"},
    }
    key = {"request_key": body["request_key"]}
    with make_client(db_path) as client:
        prepared = client.post(PREPARE_URL, json=body)
        assert prepared.status_code == 200
        first, second = [invite["token"] for invite in prepared.json()["invites"]]
        assert client.post(TRACKING_URL, json={"request_key": "b" * 64}).status_code == 404
        assert client.post(TRACKING_URL, json={"request_key": first}).status_code == 422

        initial = client.post(TRACKING_URL, json=key).json()
        assert initial["receipt"]["total_minor"] == 3150
        assert initial["outstanding_minor"] == 2050
        assert initial["guests"][0]["status"] == "ready"
        assert initial["open_items"][0]["description"] == "Pasta"

        loaded = client.post(GUEST_URL, json={"token": first}).json()
        assert loaded["receipt_adjustments"] == [
            {"kind": "tax", "amount_minor": 250},
            {"kind": "tip", "amount_minor": 300},
        ]
        opened = client.post(TRACKING_URL, json=key).json()
        assert opened["guests"][0]["status"] == "opened"
        client.post(GUEST_URL, json={"token": first, "item_ids": ["item-3"]})

        repayment = {
            "number": FIRST,
            "action": "record",
            "expected_share_minor": 2375,
            "expected_received_minor": 0,
        }
        recorded = client.post(TRACKING_URL, json={**key, "repayment": repayment})
        assert recorded.status_code == 200
        assert recorded.headers["cache-control"] == "no-store"
        result = recorded.json()
        assert result["guests"][0]["status"] == "choices_saved"
        assert result["guests"][0]["claimed_items"][0]["description"] == "Pasta"
        assert result["open_items"] == []
        assert result["received_minor"] == 2375
        assert result["outstanding_minor"] == 775
        assert client.post(TRACKING_URL, json={**key, "repayment": repayment}).status_code == 409
        client.post(GUEST_URL, json={"token": second, "item_ids": ["item-3"]})

    with make_client(db_path) as client:
        tracked = client.post(TRACKING_URL, json=key).json()
        assert tracked["guests"][0]["share_minor"] == 1825
        assert tracked["guests"][0]["received_minor"] == 2375
        assert tracked["outstanding_minor"] == 1325
        cleared = client.post(
            TRACKING_URL,
            json={
                **key,
                "repayment": {**repayment, "action": "clear", "expected_received_minor": 2375},
            },
        ).json()
        assert cleared["received_minor"] == 0
        assert cleared["outstanding_minor"] == 3150
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("UPDATE invitation_batches SET expires_at = 0")
        expired = client.post(TRACKING_URL, json=key).json()
        assert expired["links_expired"] is True
        assert expired["shares_can_change"] is False
