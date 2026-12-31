from datetime import UTC, datetime

import pytest

from receipt_worker.health import build_health_report


def test_build_health_report_is_stable_and_utc() -> None:
    now = datetime(2026, 12, 23, 12, 30, tzinfo=UTC)

    report = build_health_report(now)

    assert report.service == "receipt-worker"
    assert report.status == "ok"
    assert report.timestamp == now


def test_build_health_report_rejects_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="must include a timezone"):
        build_health_report(datetime(2026, 12, 23, 12, 30))
