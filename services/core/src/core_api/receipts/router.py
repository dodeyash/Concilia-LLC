import logging
import re
from base64 import b64encode
from functools import lru_cache
from hashlib import sha256
from typing import Annotated

import asyncpg
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import UUID4, BaseModel, Field
from starlette.concurrency import run_in_threadpool

from core_api.config import Settings, get_settings
from core_api.notifications.history import sms_statuses
from core_api.notifications.invitations import (
    CheckedParticipantsWithSms,
    ParticipantsWithSms,
    update_invitation_sms,
)
from core_api.receipts.analysis import (
    PhotoAnalysis,
    PhotoPreparationError,
    make_review_preview,
    parse_expense_response,
    prepare_receipt_photo,
)
from core_api.receipts.invitations import (
    GuestRequest,
    GuestSplit,
    PendingInvitation,
    PreparedInvitations,
    PrepareInvitations,
    create_invitations,
    guest_token,
    hash_token,
    open_guest_split,
)
from core_api.receipts.participants import check_participants
from core_api.receipts.review import CheckedReceipt, ReceiptReview, check_receipt
from core_api.receipts.split import CheckedSplit, SplitConfiguration, check_split
from core_api.receipts.tracking import TrackedSplit, TrackingRequest, track_split

router = APIRouter(prefix="/receipts", tags=["receipts"])
logger = logging.getLogger(__name__)
MAX_RECEIPT_BYTES = 10 * 1024 * 1024
FILE_SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"%PDF-", "application/pdf", "pdf"),
)
HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx"}
HEIF_BRANDS = {b"mif1", b"msf1", b"heim", b"heis", b"hevm", b"hevs"}


class StoredReceipt(BaseModel):
    receipt_id: UUID4
    object_key: str


class ReceiptReference(BaseModel):
    object_key: str = Field(max_length=120)


def require_receipt_settings(settings: Annotated[Settings, Depends(get_settings)]) -> Settings:
    # These draft routes are local until receipt ownership can be authenticated.
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    if not settings.receipt_s3_bucket:
        raise HTTPException(503, "Receipt storage is not configured.")
    return settings


ReceiptSettings = Annotated[Settings, Depends(require_receipt_settings)]


def match_receipt_object(receipt_id: UUID4, key: str) -> tuple[str, str]:
    pattern = rf"receipts/{receipt_id}/([a-f0-9]{{64}})\.(jpg|png|webp|heic|heif|pdf)"
    match = re.fullmatch(pattern, key)
    if not match:
        raise HTTPException(400, "The receipt reference does not match this upload.")
    return match[1], match[2]


def receipt_file_type(content: bytes) -> tuple[str, str]:
    for signature, media_type, extension in FILE_SIGNATURES:
        if content.startswith(signature) and len(content) > len(signature):
            return media_type, extension
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp", "webp"
    if len(content) >= 16 and content[4:8] == b"ftyp":
        box_size = int.from_bytes(content[:4], "big")
        if 16 <= box_size <= len(content):
            brands = {content[8:12]}
            brands.update(content[i : i + 4] for i in range(16, box_size, 4))
            if not brands & {b"avif", b"avis"}:
                if brands & HEIC_BRANDS:
                    return "image/heic", "heic"
                if brands & HEIF_BRANDS:
                    return "image/heif", "heif"
    raise HTTPException(415, "Choose a JPG, PNG, HEIC, HEIF, WebP, or PDF receipt.")


@lru_cache
def s3_client(region: str, profile: str | None):
    session = boto3.Session(profile_name=profile)
    return session.client(
        "s3",
        region_name=region,
        config=Config(
            connect_timeout=5,
            read_timeout=15,
            retries={"mode": "standard", "total_max_attempts": 2},
        ),
    )


@lru_cache
def textract_client(region: str, profile: str | None):
    return boto3.Session(profile_name=profile).client(
        "textract",
        region_name=region,
        config=Config(
            connect_timeout=5,
            read_timeout=25,
            retries={"mode": "standard", "total_max_attempts": 1},
        ),
    )


def store_receipt(settings: Settings, receipt_id: UUID4, content: bytes) -> StoredReceipt:
    media_type, extension = receipt_file_type(content)
    digest = sha256(content)
    key = f"receipts/{receipt_id}/{digest.hexdigest()}.{extension}"
    try:
        s3_client(settings.receipt_aws_region, settings.receipt_aws_profile).put_object(
            Bucket=settings.receipt_s3_bucket,
            Key=key,
            Body=content,
            ContentType=media_type,
            ContentDisposition="attachment",
            ChecksumSHA256=b64encode(digest.digest()).decode("ascii"),
            IfNoneMatch="*",
        )
    except ClientError as exc:
        status = exc.response["ResponseMetadata"]["HTTPStatusCode"]
        if status != 412:
            logger.warning("Receipt storage failed (%s)", exc.response["Error"]["Code"])
            raise HTTPException(503, "Could not save the receipt to S3. Try again.") from exc
        # A retry of this ID and identical bytes already saved the same object.
    except BotoCoreError as exc:
        logger.warning("Receipt storage failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Receipt storage is unavailable. Check AWS sign-in.") from exc
    return StoredReceipt(receipt_id=receipt_id, object_key=key)


@router.put("/{receipt_id}", response_model=StoredReceipt)
async def upload_receipt(
    receipt_id: UUID4,
    request: Request,
    settings: ReceiptSettings,
) -> StoredReceipt:
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_RECEIPT_BYTES:
            raise HTTPException(413, "Choose a receipt file of 10 MB or less.")
        content.extend(chunk)
    if not content:
        raise HTTPException(400, "This file is empty. Choose another receipt.")

    return await run_in_threadpool(store_receipt, settings, receipt_id, bytes(content))


@router.delete("/{receipt_id}", status_code=204, response_class=Response)
def delete_receipt(
    receipt_id: UUID4, request: ReceiptReference, settings: ReceiptSettings
) -> Response:
    match_receipt_object(receipt_id, request.object_key)
    try:
        s3 = s3_client(settings.receipt_aws_region, settings.receipt_aws_profile)
        s3.delete_object(
            Bucket=settings.receipt_s3_bucket,
            Key=request.object_key,
            IfMatch="*",
        )
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        # A repeat request is successful when the original is already absent.
        if code not in {"PreconditionFailed", "NoSuchKey", "NotFound", "404", "412"}:
            logger.warning("Receipt deletion failed (%s)", code)
            raise HTTPException(503, "Could not delete the receipt from S3. Try again.") from exc
    except BotoCoreError as exc:
        logger.warning("Receipt deletion failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Receipt storage is unavailable. Check AWS sign-in.") from exc
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


def read_receipt_photo(settings: Settings, key: str, checksum: str) -> bytes:
    try:
        s3 = s3_client(settings.receipt_aws_region, settings.receipt_aws_profile)
        original = s3.get_object(Bucket=settings.receipt_s3_bucket, Key=key)
        with original["Body"] as body:
            content = body.read(MAX_RECEIPT_BYTES + 1)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"NoSuchKey", "NotFound"}:
            raise HTTPException(404, "The saved receipt could not be found.") from exc
        logger.warning("Receipt read failed (%s)", exc.response["Error"]["Code"])
        raise HTTPException(503, "Could not read the saved receipt from S3.") from exc
    except BotoCoreError as exc:
        logger.warning("Receipt read failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Receipt storage is unavailable. Check AWS sign-in.") from exc
    if len(content) > MAX_RECEIPT_BYTES or sha256(content).hexdigest() != checksum:
        raise HTTPException(409, "The saved receipt failed its integrity check.")
    return content


@router.post("/{receipt_id}/analysis", response_model=PhotoAnalysis)
def analyze_receipt(
    receipt_id: UUID4, request: ReceiptReference, settings: ReceiptSettings, response: Response
) -> PhotoAnalysis:
    checksum, extension = match_receipt_object(receipt_id, request.object_key)
    if extension == "pdf":
        raise HTTPException(415, "Extraction is available for receipt photos in this checkpoint.")

    original = read_receipt_photo(settings, request.object_key, checksum)
    try:
        prepared = prepare_receipt_photo(original)
    except PhotoPreparationError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        textract = textract_client(settings.receipt_aws_region, settings.receipt_aws_profile)
        result = textract.analyze_expense(Document={"Bytes": prepared})
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code in {
            "BadDocumentException",
            "UnsupportedDocumentException",
            "DocumentTooLargeException",
        }:
            raise HTTPException(
                422, "Textract could not read this photo. Try a clearer copy."
            ) from exc
        logger.warning("Receipt extraction failed (%s)", code)
        raise HTTPException(503, "Textract could not process this receipt. Try again.") from exc
    except BotoCoreError as exc:
        logger.warning("Receipt extraction failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Textract is unavailable. Check AWS sign-in.") from exc
    extracted = parse_expense_response(result)
    response.headers["Cache-Control"] = "no-store"
    return PhotoAnalysis(
        summary=extracted.summary, items=extracted.items, preview=make_review_preview(prepared)
    )


@router.post("/{receipt_id}/review", response_model=CheckedReceipt)
def review_receipt(
    receipt_id: UUID4,
    review: ReceiptReview,
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> CheckedReceipt:
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    response.headers["Cache-Control"] = "no-store"
    return check_receipt(receipt_id, review)


@router.post(
    "/{receipt_id}/participants",
    response_model=CheckedParticipantsWithSms,
    response_model_exclude_none=True,
)
async def validate_participants(
    receipt_id: UUID4,
    selection: ParticipantsWithSms,
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> CheckedParticipantsWithSms:
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    response.headers["Cache-Control"] = "no-store"
    checked = check_participants(receipt_id, selection)
    status = None
    if selection.sms:
        status = await update_invitation_sms(settings, receipt_id, checked, selection.sms)
    return CheckedParticipantsWithSms(**checked.model_dump(), sms_status=status)


@router.post("/{receipt_id}/split", response_model=CheckedSplit)
def configure_split(
    receipt_id: UUID4,
    configuration: SplitConfiguration,
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> CheckedSplit:
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    response.headers["Cache-Control"] = "no-store"
    return check_split(receipt_id, configuration)


@router.post("/{receipt_id}/invitations", response_model=PreparedInvitations)
def prepare_links(
    receipt_id: UUID4,
    request: PrepareInvitations,
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> PreparedInvitations:
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    response.headers["Cache-Control"] = "no-store"
    return create_invitations(settings.invitation_db_path, receipt_id, request)


@router.post("/invitations/guest", response_model=GuestSplit | PendingInvitation)
def access_guest_split(
    request: GuestRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> GuestSplit | PendingInvitation:
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    response.headers["Cache-Control"] = "no-store"
    return open_guest_split(settings.invitation_db_path, request)


@router.post("/{receipt_id}/tracking", response_model=TrackedSplit)
async def access_tracking_dashboard(
    receipt_id: UUID4,
    request: TrackingRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> TrackedSplit:
    if settings.environment != "local":
        raise HTTPException(404, "Not found.")
    response.headers["Cache-Control"] = "no-store"
    tracked = await run_in_threadpool(track_split, settings.invitation_db_path, receipt_id, request)
    if settings.sms_queue_url:
        guests_by_message = {
            hash_token(guest_token(receipt_id, request.request_key, guest.number)): guest
            for guest in tracked.guests
        }
        try:
            statuses = await sms_statuses(settings, list(guests_by_message))
        except (asyncpg.PostgresError, asyncpg.InterfaceError, TimeoutError, OSError) as error:
            logger.info("SMS status unavailable: %s", type(error).__name__)
        else:
            for notification_id, status in statuses.items():
                guests_by_message[notification_id].sms_status = status
    return tracked
