from decimal import Decimal

import httpx
import pytest

from core_api.allocations.engine import WeightedTarget, allocate_largest_remainder
from core_api.main import app


def test_equal_split_distributes_remainder_by_stable_participant_id() -> None:
    shares = allocate_largest_remainder(
        100,
        [
            WeightedTarget("charlie", Decimal(1)),
            WeightedTarget("alice", Decimal(1)),
            WeightedTarget("bob", Decimal(1)),
        ],
    )

    assert {share.participant_id: share.final_minor for share in shares} == {
        "alice": 34,
        "bob": 33,
        "charlie": 33,
    }
    assert sum(share.final_minor for share in shares) == 100


def test_negative_amount_restores_sign_after_rounding() -> None:
    shares = allocate_largest_remainder(
        -10,
        [
            WeightedTarget("alice", Decimal(50)),
            WeightedTarget("bob", Decimal(30)),
            WeightedTarget("charlie", Decimal(20)),
        ],
    )

    assert [share.final_minor for share in shares] == [-5, -3, -2]
    assert sum(share.final_minor for share in shares) == -10


def test_percentage_split_uses_largest_fractional_remainder() -> None:
    shares = allocate_largest_remainder(
        7,
        [
            WeightedTarget("alice", Decimal(50)),
            WeightedTarget("bob", Decimal(30)),
            WeightedTarget("charlie", Decimal(20)),
        ],
    )

    assert [share.final_minor for share in shares] == [4, 2, 1]


@pytest.mark.asyncio
async def test_preview_endpoint_returns_an_exact_split() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/allocations/preview",
            json={
                "amount_minor": 1000,
                "currency": "usd",
                "method": "percentage",
                "targets": [
                    {"participant_id": "alice", "percentage": "62.5"},
                    {"participant_id": "bob", "percentage": "37.5"},
                ],
            },
        )

    assert response.status_code == 200
    assert response.json()["allocated_minor"] == 1000
    assert response.json()["currency"] == "USD"
    assert [share["final_minor"] for share in response.json()["shares"]] == [625, 375]


@pytest.mark.asyncio
async def test_preview_endpoint_rejects_invalid_percentage_total() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/allocations/preview",
            json={
                "amount_minor": 1000,
                "currency": "USD",
                "method": "percentage",
                "targets": [
                    {"participant_id": "alice", "percentage": "50"},
                    {"participant_id": "bob", "percentage": "40"},
                ],
            },
        )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_preview_endpoint_rejects_duplicate_participants() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/allocations/preview",
            json={
                "amount_minor": 1000,
                "currency": "USD",
                "method": "equal",
                "targets": [
                    {"participant_id": "alice"},
                    {"participant_id": "alice"},
                ],
            },
        )

    assert response.status_code == 422
