from base64 import b64encode
from dataclasses import dataclass
from json import JSONDecodeError, load
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from core_api.config import Settings


@dataclass(frozen=True)
class Submission:
    status: str
    provider_id: str | None = None
    failure_code: str | None = None


def public_app_origin(settings: Settings) -> str:
    address = urlsplit(settings.sms_public_app_url or "")
    hostname = address.hostname or ""
    if (
        address.scheme != "https"
        or "." not in hostname
        or hostname.endswith((".localhost", ".local"))
        or hostname == "127.0.0.1"
        or address.username is not None
        or address.path not in ("", "/")
        or address.query
        or address.fragment
    ):
        raise ValueError("Set SMS_PUBLIC_APP_URL to the public HTTPS origin for guest invitations.")
    return f"https://{address.netloc}"


def send_with_twilio(settings: Settings, destination: str, body: str) -> Submission:
    secret = settings.twilio_api_key_secret
    if not all(
        (
            settings.twilio_account_sid,
            settings.twilio_api_key_sid,
            secret,
            settings.twilio_messaging_service_sid,
        )
    ):
        raise ValueError("Configure the Twilio account, API key, secret and Messaging Service SID.")
    assert secret is not None
    credentials = b64encode(
        f"{settings.twilio_api_key_sid}:{secret.get_secret_value()}".encode()
    ).decode()
    request = Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json",
        data=urlencode(
            {
                "To": destination,
                "MessagingServiceSid": settings.twilio_messaging_service_sid,
                "Body": body,
            }
        ).encode(),
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            payload = load(response)
    except HTTPError as error:
        if 400 <= error.code < 500:
            return Submission("failed", failure_code=f"http_{error.code}")
        return Submission("unknown", failure_code=f"http_{error.code}")
    except (URLError, TimeoutError, JSONDecodeError, OSError):
        return Submission("unknown", failure_code="no_response")
    provider_id = payload.get("sid") if isinstance(payload, dict) else None
    if not isinstance(provider_id, str) or not provider_id:
        return Submission("unknown", failure_code="missing_message_sid")
    if payload.get("status") in {"failed", "undelivered", "canceled"}:
        return Submission("failed", provider_id=provider_id, failure_code="twilio_rejected")
    return Submission("submitted", provider_id=provider_id)
