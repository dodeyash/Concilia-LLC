from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

from core_api.config import Settings


@asynccontextmanager
async def notification_history(settings: Settings) -> AsyncIterator[asyncpg.Connection]:
    dsn = settings.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    connection = await asyncpg.connect(dsn=dsn, timeout=5, command_timeout=10)
    try:
        yield connection
    finally:
        await connection.close()


async def initialize_history(connection: asyncpg.Connection) -> None:
    async with connection.transaction():
        await connection.execute("SELECT pg_advisory_xact_lock(71403052)")
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sms_notifications (
                id TEXT PRIMARY KEY,
                destination TEXT NOT NULL,
                body TEXT,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN (
                        'pending', 'queued', 'sending', 'submitted',
                        'failed', 'unknown', 'cancelled'
                    )),
                provider_id TEXT,
                failure_code TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            CREATE INDEX IF NOT EXISTS sms_notifications_pending_idx
                ON sms_notifications (created_at) WHERE status = 'pending';
            """
        )


async def queue_sms(settings: Settings, notification_id: str, phone_number: str, body: str) -> str:
    async with notification_history(settings) as connection:
        await initialize_history(connection)
        status = await connection.fetchval(
            """
            INSERT INTO sms_notifications (id, destination, body) VALUES ($1, $2, $3)
            ON CONFLICT (id) DO UPDATE SET
                status = 'pending', body = excluded.body, updated_at = now()
            WHERE sms_notifications.status = 'cancelled'
            RETURNING status
            """,
            notification_id,
            phone_number,
            body,
        )
        if status is None:
            status = await connection.fetchval(
                "SELECT status FROM sms_notifications WHERE id = $1", notification_id
            )
        return status


async def cancel_sms(settings: Settings, notification_id: str) -> None:
    async with notification_history(settings) as connection:
        await initialize_history(connection)
        await connection.execute(
            """
            UPDATE sms_notifications SET body = NULL, status = 'cancelled', updated_at = now()
            WHERE id = $1 AND status IN ('pending', 'queued')
            """,
            notification_id,
        )


async def sms_statuses(settings: Settings, notification_ids: list[str]) -> dict[str, str]:
    async with notification_history(settings) as connection:
        rows = await connection.fetch(
            "SELECT id, status FROM sms_notifications WHERE id = ANY($1::text[])",
            notification_ids,
        )
    return {row["id"]: row["status"] for row in rows}
