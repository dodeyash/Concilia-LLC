from typing import Literal

import asyncpg
from fastapi import HTTPException
from pydantic import UUID4, BaseModel
from starlette.concurrency import run_in_threadpool

from core_api.config import Settings
from core_api.notifications.history import cancel_sms, queue_sms
from core_api.notifications.sms import public_app_origin
from core_api.receipts.invitations import (
    HostKey,
    guest_token,
    hash_token,
    remove_early_invite,
    save_early_invite,
)
from core_api.receipts.participants import (
    CheckedParticipants,
    ParticipantSelection,
    PhoneInput,
    check_participants,
)


class InvitationSmsAction(BaseModel):
    action: Literal["add", "remove"]
    request_key: HostKey
    phone_number: PhoneInput


class ParticipantsWithSms(ParticipantSelection):
    sms: InvitationSmsAction | None = None


class CheckedParticipantsWithSms(CheckedParticipants):
    sms_status: str | None = None


async def update_invitation_sms(
    settings: Settings,
    receipt_id: UUID4,
    participants: CheckedParticipants,
    request: InvitationSmsAction,
) -> str:
    number = (
        check_participants(receipt_id, ParticipantSelection(phone_numbers=[request.phone_number]))
        .guests[0]
        .number
    )
    is_selected = any(guest.number == number for guest in participants.guests)
    if is_selected != (request.action == "add") or participants.confirmed:
        raise HTTPException(422, "That guest’s SMS action does not match the participant list.")
    if not settings.sms_queue_url:
        return "manual"

    token = guest_token(receipt_id, request.request_key, number)
    notification_id = hash_token(token)
    try:
        if request.action == "remove":
            await run_in_threadpool(
                remove_early_invite, settings.invitation_db_path, notification_id
            )
            await cancel_sms(settings, notification_id)
            return "removed"

        allowed = {entry.strip() for entry in settings.sms_allowed_recipients.split(",")}
        if number not in allowed:
            return "not_approved"
        origin = public_app_origin(settings)
        await run_in_threadpool(
            save_early_invite, settings.invitation_db_path, receipt_id, request.request_key, number
        )
        body = (
            "SplitDraft: You've been invited to split an expense. Open this link once the host "
            f"finishes: {origin}/invite#{token} Reply STOP to opt out."
        )
        return await queue_sms(settings, notification_id, number, body)
    except ValueError as error:
        raise HTTPException(503, str(error)) from error
    except (asyncpg.PostgresError, asyncpg.InterfaceError, TimeoutError, OSError) as error:
        raise HTTPException(503, "Could not save the text invitation. Try again.") from error
