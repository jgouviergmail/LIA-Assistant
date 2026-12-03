"""A labelling pass files its decision whatever happens to the filing of its read."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.infrastructure.scheduler import news_decisions

pytestmark = pytest.mark.unit


async def test_a_cancellation_while_the_read_is_filed_never_costs_the_decision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The decision is the run's spine: a late cancellation may lose the read, never the act."""

    def cancelled(**_row: Any) -> None:
        raise asyncio.CancelledError

    decided = AsyncMock()
    monkeypatch.setattr(news_decisions, "record_surface_consultations", cancelled)
    monkeypatch.setattr(news_decisions, "record_decision_once", decided)

    with pytest.raises(asyncio.CancelledError):
        await news_decisions.file_label_run(uuid4(), "news_labels:run", datetime.now(UTC), True)

    [call] = decided.await_args_list
    assert (call.args[0].run_id, call.args[0].route) == ("news_labels:run", "news_labels")
