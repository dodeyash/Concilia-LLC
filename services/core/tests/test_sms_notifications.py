from base64 import b64decode
from io import BytesIO
from unittest.mock import AsyncMock, patch
from urllib.error import URLError
from urllib.parse import parse_qs

import pytest

from core_api.config import Settings
from core_api.notifications.sms import Submission, send_with_twilio
from core_api.notifications.worker import process_message


def test_twilio_receives_a_transactional_message_through_the_messaging_service():
    settings = Settings(
        twilio_account_sid="AC" + "1" * 32,
        twilio_api_key_sid="SK" + "2" * 32,
        twilio_api_key_secret="test-secret",
        twilio_messaging_service_sid="MG" + "3" * 32,
    )
    body = "SplitDraft: Your invitation https://guest.example.org/invite#test"
    reply = BytesIO(b'{"sid":"SM123","status":"accepted"}')
    with patch("core_api.notifications.sms.urlopen", return_value=reply) as http:
        result = send_with_twilio(settings, "+12025550142", body)
    request = http.call_args.args[0]
    assert request.get_method() == "POST"
    assert request.full_url.endswith(f"/Accounts/{settings.twilio_account_sid}/Messages.json")
    assert parse_qs(request.data.decode()) == {
        "To": ["+12025550142"],
        "MessagingServiceSid": [settings.twilio_messaging_service_sid],
        "Body": [body],
    }
    assert (
        b64decode(request.get_header("Authorization").split()[1]).decode().endswith(":test-secret")
    )
    assert result == Submission("submitted", "SM123")
    with patch("core_api.notifications.sms.urlopen", side_effect=URLError("lost response")):
        assert send_with_twilio(settings, "+12025550142", body).status == "unknown"


@pytest.mark.asyncio
async def test_worker_uses_postgres_claim_to_skip_duplicate_queue_messages():
    connection = AsyncMock()
    notification = {"destination": "+12025550142", "body": "Invite link"}
    connection.fetchrow.side_effect = [notification, None]
    settings = Settings()
    notification_id = "1" * 64
    with patch(
        "core_api.notifications.worker.send_with_twilio",
        return_value=Submission("submitted", "SM123"),
    ) as submit:
        await process_message(connection, settings, notification_id)
        await process_message(connection, settings, notification_id)
    submit.assert_called_once_with(settings, notification["destination"], notification["body"])
    connection.execute.assert_awaited_once()
    assert connection.execute.await_args.args[1:] == (notification_id, "submitted", "SM123", None)
