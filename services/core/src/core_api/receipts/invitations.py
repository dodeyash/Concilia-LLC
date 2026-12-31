import json
import os
import sqlite3
from base64 import urlsafe_b64encode
from contextlib import closing
from hashlib import sha256
from hmac import digest
from pathlib import Path
from time import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import UUID4, BaseModel, Field

from core_api.receipts.participants import check_participants
from core_api.receipts.review import AdjustmentKind, ConfirmedItem, ItemID
from core_api.receipts.split import (
    PersonalShare,
    SplitConfiguration,
    SplitMode,
    calculate_split,
    check_split,
)

INVITE_LIFETIME_SECONDS = 30 * 24 * 60 * 60
InviteToken = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]
HostKey = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class PrepareInvitations(BaseModel):
    request_key: HostKey
    configuration: SplitConfiguration


class InvitationLink(BaseModel):
    number: str
    display: str
    token: InviteToken


class PreparedInvitations(BaseModel):
    receipt_id: UUID4
    invites: list[InvitationLink]


class GuestRequest(BaseModel):
    token: InviteToken
    item_ids: list[ItemID] | None = Field(default=None, max_length=500)


class ReceiptAdjustmentAmount(BaseModel):
    kind: AdjustmentKind
    amount_minor: int


class GuestSplit(BaseModel):
    merchant: str
    total_minor: int
    receipt_adjustments: list[ReceiptAdjustmentAmount]
    mode: SplitMode
    assigned_items: list[ConfirmedItem]
    claimable_items: list[ConfirmedItem]
    claimed_item_ids: list[ItemID]
    share_minor: int
    breakdown: PersonalShare
    received_minor: int
    estimated: bool


class PendingInvitation(BaseModel):
    state: Literal["pending"] = "pending"


def open_invitation_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS invitation_batches (
                id TEXT PRIMARY KEY,
                receipt_id TEXT NOT NULL,
                configuration TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS invitations (
                token_hash TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL REFERENCES invitation_batches(id),
                phone_number TEXT NOT NULL,
                claims TEXT NOT NULL DEFAULT '[]',
                UNIQUE (batch_id, phone_number)
            );
            CREATE TABLE IF NOT EXISTS invitation_activity (
                token_hash TEXT PRIMARY KEY REFERENCES invitations(token_hash),
                opened_at INTEGER,
                choices_saved_at INTEGER,
                received_minor INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS early_invitations (
                token_hash TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );
            """
        )
    except sqlite3.Error:
        connection.close()
        raise
    return connection


def hash_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def invitation_batch_id(receipt_id: UUID4, request_key: HostKey) -> str:
    return digest(bytes.fromhex(request_key), f"batch:{receipt_id}".encode(), "sha256").hex()


def guest_token(receipt_id: UUID4, request_key: HostKey, phone_number: str) -> str:
    secret = bytes.fromhex(request_key)
    return (
        urlsafe_b64encode(digest(secret, f"guest:{receipt_id}:{phone_number}".encode(), "sha256"))
        .decode()
        .rstrip("=")
    )


def save_early_invite(
    db_path: Path, receipt_id: UUID4, request_key: HostKey, phone_number: str
) -> str:
    token = guest_token(receipt_id, request_key, phone_number)
    batch_id = invitation_batch_id(receipt_id, request_key)
    with closing(open_invitation_db(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM invitation_batches WHERE id = ?", (batch_id,)).fetchone():
            raise HTTPException(409, "This split already has finalized invitations.")
        db.execute(
            "INSERT OR IGNORE INTO early_invitations VALUES (?, ?, ?)",
            (hash_token(token), batch_id, int(time()) + INVITE_LIFETIME_SECONDS),
        )
    return token


def remove_early_invite(db_path: Path, token_hash: str) -> None:
    with closing(open_invitation_db(db_path)) as db, db:
        db.execute("DELETE FROM early_invitations WHERE token_hash = ?", (token_hash,))


def current_split_configuration(
    configuration: SplitConfiguration, guests: list[sqlite3.Row]
) -> SplitConfiguration:
    assignments = {item_id: people.copy() for item_id, people in configuration.assignments.items()}
    for guest in guests:
        for item_id in json.loads(guest["claims"]):
            assignments.setdefault(item_id, []).append(guest["phone_number"])
    mode = "hybrid" if configuration.mode == "self_claim" else configuration.mode
    return configuration.model_copy(update={"assignments": assignments, "mode": mode})


def create_invitations(
    db_path: Path, receipt_id: UUID4, request: PrepareInvitations
) -> PreparedInvitations:
    configuration = request.configuration
    checked = check_split(receipt_id, configuration)
    if not checked.confirmed:
        detail = checked.issues[0] if checked.issues else "Confirm the split first."
        raise HTTPException(422, detail)

    selection = check_participants(receipt_id, configuration.participants)
    batch_id = invitation_batch_id(receipt_id, request.request_key)
    invitations = [
        InvitationLink(
            number=guest.number,
            display=guest.display,
            token=guest_token(receipt_id, request.request_key, guest.number),
        )
        for guest in selection.guests
    ]
    snapshot = json.dumps(configuration.model_dump(mode="json"), sort_keys=True)
    now = int(time())
    with closing(open_invitation_db(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        batch = db.execute(
            "SELECT configuration, expires_at FROM invitation_batches WHERE id = ?", (batch_id,)
        ).fetchone()
        if batch is not None:
            if batch["configuration"] != snapshot:
                raise HTTPException(409, "The split changed. Create a fresh set of links.")
            if batch["expires_at"] <= now:
                raise HTTPException(410, "These links have expired.")
        else:
            db.execute(
                "INSERT INTO invitation_batches VALUES (?, ?, ?, ?)",
                (batch_id, str(receipt_id), snapshot, now + INVITE_LIFETIME_SECONDS),
            )
            db.executemany(
                "INSERT INTO invitations (token_hash, batch_id, phone_number) VALUES (?, ?, ?)",
                [(hash_token(invite.token), batch_id, invite.number) for invite in invitations],
            )
            db.execute("DELETE FROM early_invitations WHERE batch_id = ?", (batch_id,))
    return PreparedInvitations(receipt_id=receipt_id, invites=invitations)


def open_guest_split(db_path: Path, request: GuestRequest) -> GuestSplit | PendingInvitation:
    token_hash = hash_token(request.token)
    with closing(open_invitation_db(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time())
        invite = db.execute(
            """
            SELECT invitations.batch_id, phone_number, claims, receipt_id, configuration,
                   COALESCE(received_minor, 0) AS received_minor
            FROM invitations JOIN invitation_batches ON invitations.batch_id = invitation_batches.id
            LEFT JOIN invitation_activity USING (token_hash)
            WHERE invitations.token_hash = ? AND expires_at > ?
            """,
            (token_hash, now),
        ).fetchone()
        if invite is None:
            pending = db.execute(
                "SELECT 1 FROM early_invitations WHERE token_hash = ? AND expires_at > ?",
                (token_hash, now),
            ).fetchone()
            if pending:
                return PendingInvitation()
            raise HTTPException(404, "This invitation is invalid or has expired.")

        configuration = SplitConfiguration.model_validate_json(invite["configuration"])
        number = invite["phone_number"]
        claimable = [
            item
            for item in configuration.receipt.items
            if not configuration.assignments.get(item.id)
        ]
        if request.item_ids is not None:
            if not claimable:
                raise HTTPException(422, "This split has no open items to claim.")
            selected = set(request.item_ids)
            if len(selected) != len(request.item_ids) or selected - {item.id for item in claimable}:
                raise HTTPException(422, "Choose distinct items open for claims.")
            claimed_ids = [item.id for item in claimable if item.id in selected]
            db.execute(
                "UPDATE invitations SET claims = ? WHERE token_hash = ?",
                (json.dumps(claimed_ids), token_hash),
            )
        else:
            claimed_ids = json.loads(invite["claims"])

        db.execute(
            """
            INSERT INTO invitation_activity (token_hash, opened_at, choices_saved_at)
            VALUES (?, ?, ?)
            ON CONFLICT(token_hash) DO UPDATE SET
                opened_at = COALESCE(invitation_activity.opened_at, excluded.opened_at),
                choices_saved_at = COALESCE(
                    excluded.choices_saved_at, invitation_activity.choices_saved_at
                )
            """,
            (token_hash, now, now if request.item_ids is not None else None),
        )

        guests = db.execute(
            "SELECT phone_number, claims FROM invitations WHERE batch_id = ?", (invite["batch_id"],)
        ).fetchall()
        checked, breakdown = calculate_split(
            UUID(invite["receipt_id"]), current_split_configuration(configuration, guests), number
        )
        own_share = next(share for share in checked.shares if share.participant_id == number)
        assert breakdown is not None

    return GuestSplit(
        merchant=configuration.receipt.merchant,
        total_minor=configuration.receipt.total_minor,
        receipt_adjustments=[
            ReceiptAdjustmentAmount(kind=adjustment.kind, amount_minor=adjustment.amount_minor)
            for adjustment in configuration.receipt.adjustments
        ],
        mode=configuration.mode,
        assigned_items=[
            item
            for item in configuration.receipt.items
            if number in configuration.assignments.get(item.id, [])
        ],
        claimable_items=claimable,
        claimed_item_ids=claimed_ids,
        share_minor=own_share.amount_minor,
        breakdown=breakdown,
        received_minor=invite["received_minor"],
        estimated=bool(claimable),
    )
