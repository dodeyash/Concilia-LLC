from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel


class HealthReport(BaseModel):
    service: Literal["receipt-worker"] = "receipt-worker"
    status: Literal["ok"] = "ok"
    timestamp: datetime


def build_health_report(now: datetime | None = None) -> HealthReport:
    timestamp = now or datetime.now(UTC)
    if timestamp.tzinfo is None:
        raise ValueError("health report timestamps must include a timezone")
    return HealthReport(timestamp=timestamp)
