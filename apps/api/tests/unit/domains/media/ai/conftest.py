"""Doubles of what the Media section's AI door touches: ceilings, billing, the kept answers.

Every door test runs on these, so none reaches a real Redis, a real ledger or a real model:
a test that forgets to double the model call fails on ``ask_media_slot`` being unset.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.core.llm_usage import LLMUsage
from src.domains.media.ai import door


class FakeRedis:
    """What the door asks of Redis: get, and set with an expiry."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expiries: dict[str, int] = {}
        self.failing = False

    async def get(self, key: str) -> str | None:
        if self.failing:
            from redis.exceptions import RedisError

            raise RedisError("down")
        return self.values.get(key)

    async def set(self, key: str, value: str, *, ex: int) -> None:
        if self.failing:
            from redis.exceptions import RedisError

            raise RedisError("down")
        self.values[key] = value
        self.expiries[key] = ex


@dataclass
class DoorDoubles:
    """What the door did: the ceilings asked, the bills, the store."""

    redis: FakeRedis
    ceilings: AsyncMock
    bills: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    spent: dict[str, int] = field(default_factory=lambda: {"in": 120, "out": 40})


USAGE = LLMUsage(tokens_in=120, tokens_out=40, cost_eur=0.0012)


@pytest.fixture
def doubles(monkeypatch: pytest.MonkeyPatch) -> DoorDoubles:
    redis = FakeRedis()
    found = DoorDoubles(redis=redis, ceilings=AsyncMock(return_value=None))

    async def cache() -> FakeRedis:
        return redis

    async def bill(capture: Any, **billed: Any) -> None:
        found.bills.append(("billed", billed))

    @asynccontextmanager
    async def on_failure(capture: Any, **billed: Any) -> AsyncIterator[None]:
        try:
            yield
        except BaseException:
            found.bills.append(("failed", billed))
            raise

    class Capture:
        """The capture a model call fills: what the doubles say was spent."""

        def __init__(self, model_name: str | None = None) -> None:
            self.model_name = model_name
            self.tokens_in = found.spent["in"]
            self.tokens_out = found.spent["out"]
            self.tokens_cache = 0
            self.tokens_cache_write = 0

    monkeypatch.setattr(door, "get_redis_cache", cache)
    monkeypatch.setattr(door, "enforce_usage_limit", found.ceilings)
    monkeypatch.setattr(door, "bill_captured_usage", bill)
    monkeypatch.setattr(door, "capture_spend_on_failure", on_failure)
    monkeypatch.setattr(door, "TokenCaptureHandler", Capture)
    monkeypatch.setattr(door, "captured_usage", lambda capture, model: USAGE)
    monkeypatch.setattr(door, "slot_model", lambda slot: f"model-of-{slot}")
    return found


def outcome_count(feature: str, outcome: str) -> float:
    """How many clicks of a feature ended so (the process-wide counter)."""
    return float(door.media_ai_requests_total.labels(feature=feature, outcome=outcome)._value.get())
