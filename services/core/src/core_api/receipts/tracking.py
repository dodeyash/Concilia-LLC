import json
from contextlib import closing
from pathlib import Path
from time import time
from typing import Literal

from fastapi import HTTPException
from pydantic import UUID4, BaseModel, Field

from core_api.receipts.invitations import (
    HostKey,
    current_split_configuration,
    invitation_batch_id,
    open_invitation_db,
)
from core_api.receipts.participants import check_participants
from core_api.receipts.review import ConfirmedItem, ConfirmedReceipt
from core_api.receipts.split import ParticipantID, SplitConfiguration, SplitMode, check_split


class RepaymentUpdate(BaseModel):
    number: ParticipantID
    action: Literal["record", "clear"]
    expected_share_minor: int = Field(strict=True)
    expected_received_minor: int = Field(strict=True, ge=0)


class TrackingRequest(BaseModel):
    request_key: HostKey
    repayment: RepaymentUpdate | None = None


class TrackedGuest(BaseModel):
    number: str
    display: str
    status: Literal["ready", "opened", "choices_saved"]
    sms_status: str | None = None
    assigned_items: list[ConfirmedItem]
    claimed_items: list[ConfirmedItem]
    share_minor: int
    received_minor: int
    outstanding_minor: int


class TrackedSplit(BaseModel):
    receipt_id: UUID4
    receipt: ConfirmedReceipt
    mode: SplitMode
    guests: list[TrackedGuest]
    host_share_minor: int | None
    received_minor: int
    outstanding_minor: int
    open_items: list[ConfirmedItem]
    pending_adjustments_minor: int
    pending_adjustment_count: int
    shares_can_change: bool
    links_expired: bool


def track_split(db_path: Path, receipt_id: UUID4, request: TrackingRequest) -> TrackedSplit:
    batch_id = invitation_batch_id(receipt_id, request.request_key)
    with closing(open_invitation_db(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE" if request.repayment else "BEGIN")
        batch = db.execute(
            "SELECT configuration, expires_at FROM invitation_batches WHERE id = ?", (batch_id,)
        ).fetchone()
        if batch is None:
            raise HTTPException(404, "This tracking dashboard could not be found.")
        configuration = SplitConfiguration.model_validate_json(batch["configuration"])
        receipt = configuration.receipt
        guest_rows = db.execute(
            """
            SELECT invitations.token_hash, phone_number, claims, opened_at, choices_saved_at,
                   COALESCE(received_minor, 0) AS received_minor
            FROM invitations
            LEFT JOIN invitation_activity USING (token_hash)
            WHERE batch_id = ?
            """,
            (batch_id,),
        ).fetchall()
        current = current_split_configuration(configuration, guest_rows)
        checked = check_split(receipt_id, current)
        shares = {share.participant_id: share.amount_minor for share in checked.shares}
        rows_by_number = {guest["phone_number"]: guest for guest in guest_rows}
        received = {guest["phone_number"]: guest["received_minor"] for guest in guest_rows}

        if request.repayment:
            update = request.repayment
            row = rows_by_number.get(update.number)
            if row is None:
                raise HTTPException(422, "Choose a guest from this split.")
            share_minor = shares[update.number]
            received_minor = received[update.number]
            if received_minor != update.expected_received_minor or (
                update.action == "record" and share_minor != update.expected_share_minor
            ):
                raise HTTPException(409, "This balance changed. Refresh tracking and review it.")
            if update.action == "record" and share_minor <= received_minor:
                raise HTTPException(422, "This guest has no outstanding repayment.")
            recorded_minor = share_minor if update.action == "record" else 0
            db.execute(
                """
                INSERT INTO invitation_activity (token_hash, received_minor) VALUES (?, ?)
                ON CONFLICT(token_hash) DO UPDATE SET received_minor = excluded.received_minor
                """,
                (row["token_hash"], recorded_minor),
            )
            received[update.number] = recorded_minor

    tracked_guests = []
    selection = check_participants(receipt_id, configuration.participants)
    for guest in selection.guests:
        number = guest.number
        row = rows_by_number[number]
        claimed_ids = set(json.loads(row["claims"]))
        status: Literal["ready", "opened", "choices_saved"] = "ready"
        if row["choices_saved_at"] is not None or claimed_ids:
            status = "choices_saved"
        elif row["opened_at"] is not None:
            status = "opened"
        tracked_guests.append(
            TrackedGuest(
                number=number,
                display=guest.display,
                status=status,
                assigned_items=[
                    item
                    for item in receipt.items
                    if number in configuration.assignments.get(item.id, [])
                ],
                claimed_items=[item for item in receipt.items if item.id in claimed_ids],
                share_minor=shares[number],
                received_minor=received[number],
                outstanding_minor=max(0, shares[number] - received[number]),
            )
        )

    links_expired = batch["expires_at"] <= int(time())
    return TrackedSplit(
        receipt_id=receipt_id,
        receipt=receipt,
        mode=configuration.mode,
        guests=tracked_guests,
        host_share_minor=shares.get("host"),
        received_minor=sum(guest.received_minor for guest in tracked_guests),
        outstanding_minor=sum(guest.outstanding_minor for guest in tracked_guests),
        open_items=[item for item in receipt.items if not current.assignments.get(item.id)],
        pending_adjustments_minor=checked.pending_adjustments_minor,
        pending_adjustment_count=checked.pending_adjustment_count,
        shares_can_change=not links_expired
        and any(not configuration.assignments.get(item.id) for item in receipt.items),
        links_expired=links_expired,
    )
