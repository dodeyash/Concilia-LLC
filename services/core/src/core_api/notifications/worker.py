import asyncio
import logging
import re
from typing import Any

import asyncpg
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from core_api.config import Settings, get_settings
from core_api.notifications.history import initialize_history, notification_history
from core_api.notifications.sms import public_app_origin, send_with_twilio

logger = logging.getLogger(__name__)
NOTIFICATION_ID = re.compile(r"[0-9a-f]{64}")


async def publish_next(connection: asyncpg.Connection, sqs: Any, queue_url: str) -> bool:
    async with connection.transaction():
        notification_id = await connection.fetchval(
            """
            SELECT id FROM sms_notifications
            WHERE status = 'pending'
            ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED
            """
        )
        if notification_id is None:
            return False
        await asyncio.to_thread(sqs.send_message, QueueUrl=queue_url, MessageBody=notification_id)
        await connection.execute(
            "UPDATE sms_notifications SET status = 'queued', updated_at = now() WHERE id = $1",
            notification_id,
        )
        return True


async def process_message(
    connection: asyncpg.Connection, settings: Settings, notification_id: str
) -> None:
    if not NOTIFICATION_ID.fullmatch(notification_id):
        return
    row = await connection.fetchrow(
        """
        UPDATE sms_notifications SET status = 'sending', updated_at = now()
        WHERE id = $1 AND status IN ('pending', 'queued')
        RETURNING destination, body
        """,
        notification_id,
    )
    if row is None:
        return
    # A lost response can mean Twilio accepted the message. Avoid a second submission.
    result = await asyncio.to_thread(send_with_twilio, settings, row["destination"], row["body"])
    await connection.execute(
        """
        UPDATE sms_notifications SET status = $2, provider_id = $3,
            failure_code = $4, body = NULL, updated_at = now()
        WHERE id = $1 AND status = 'sending'
        """,
        notification_id,
        result.status,
        result.provider_id,
        result.failure_code,
    )


async def run_worker(settings: Settings) -> None:
    queue_url = settings.sms_queue_url
    if not queue_url:
        raise SystemExit("Set SMS_QUEUE_URL to the URL of a standard SQS queue.")
    public_app_origin(settings)
    if not all(
        (
            settings.twilio_account_sid,
            settings.twilio_api_key_sid,
            settings.twilio_api_key_secret,
            settings.twilio_messaging_service_sid,
        )
    ):
        raise SystemExit("Configure the Twilio account, API key, secret and Messaging Service SID.")

    sqs = boto3.Session(profile_name=settings.sms_aws_profile).client(
        "sqs",
        region_name=settings.sms_aws_region,
        config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}),
    )
    while True:
        try:
            async with notification_history(settings) as connection:
                await initialize_history(connection)
                while True:
                    for _ in range(10):
                        if not await publish_next(connection, sqs, queue_url):
                            break
                    queued = await asyncio.to_thread(
                        sqs.receive_message,
                        QueueUrl=queue_url,
                        MaxNumberOfMessages=5,
                        WaitTimeSeconds=2,
                        VisibilityTimeout=90,
                    )
                    for message in queued.get("Messages", []):
                        await process_message(connection, settings, message["Body"])
                        await asyncio.to_thread(
                            sqs.delete_message,
                            QueueUrl=queue_url,
                            ReceiptHandle=message["ReceiptHandle"],
                        )
                    await connection.execute(
                        """
                        UPDATE sms_notifications SET status = 'unknown', body = NULL,
                            failure_code = 'interrupted', updated_at = now()
                        WHERE status = 'sending' AND updated_at < now() - interval '5 minutes'
                        """
                    )
        except (
            asyncpg.PostgresError,
            asyncpg.InterfaceError,
            BotoCoreError,
            ClientError,
            OSError,
        ) as error:
            logger.warning("SMS worker paused after %s. Retrying.", type(error).__name__)
            await asyncio.sleep(5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker(get_settings()))
