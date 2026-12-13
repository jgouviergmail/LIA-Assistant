"""A run's published records belong to its owner, who removes them when the run ends.

Production, seven days to 2026-12-13: 328 ``run_records_evicted`` warnings, every
one an out-of-turn run (News labels, mail analysis, weather alerts, the journal,
briefing acts, routine conditions) whose records nobody would ever read — empty
lists, published by every commit, and the Google calls of runs whose surface had
already ended. The collectors are bounded, so nothing leaked; the warning had
stopped saying anything. Two rules: a commit publishes only what it billed, and
the out-of-turn door, when it owns the run (its first context), removes the run's
records once it ends.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from types import TracebackType
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.domains.chat import run_records
from src.domains.chat.service import TrackingContext
from src.domains.chat.tracking_persistence import acknowledge_usage, freeze_usage
from src.domains.chat.tracking_records import GoogleApiRecord
from src.infrastructure.proactive.tracking import out_of_turn_spend

pytestmark = pytest.mark.unit


async def _bill_tokens(tracker: TrackingContext) -> None:
    await tracker.record_node_tokens(
        "response",
        "model",
        100,
        10,
        0,
        cost_usd=0.01,
        cost_eur=0.009,
        usd_to_eur_rate=Decimal("0.9"),
    )


async def test_a_commit_that_billed_no_google_call_and_no_speech_publishes_nothing() -> None:
    run_id = f"run-{uuid4()}"
    tracker = TrackingContext(run_id, uuid4(), "session", None, auto_commit=False)
    await _bill_tokens(tracker)

    acknowledge_usage(tracker, freeze_usage(tracker))

    assert run_id not in run_records._run_google_api_records
    assert run_id not in run_records._run_tts_records
    TrackingContext.cleanup_run_records(run_id)


async def test_a_commit_that_billed_a_google_call_publishes_it_for_the_run() -> None:
    run_id = f"run-{uuid4()}"
    tracker = TrackingContext(run_id, uuid4(), "session", None, auto_commit=False)
    tracker.record_google_api_call("places", "/places:searchText")

    acknowledge_usage(tracker, freeze_usage(tracker))

    assert len(run_records._run_google_api_records[run_id]) == 1
    TrackingContext.cleanup_run_records(run_id)


_A_PLACES_CALL = GoogleApiRecord(
    "places", "/places:searchText", Decimal("0.032"), Decimal("0.029"), Decimal("0.9")
)


class _CommittingContext:
    """Stands for the tracker: its exit files what the run billed, as a commit does."""

    def __init__(self, run_id: str, *_: object) -> None:
        self.run_id = run_id

    async def __aenter__(self) -> _CommittingContext:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        run_records._run_google_api_records.setdefault(self.run_id, []).append(_A_PLACES_CALL)


@asynccontextmanager
async def _tracker_class() -> AsyncIterator[None]:
    with patch("src.domains.chat.service.TrackingContext", _CommittingContext):
        yield


async def test_the_out_of_turn_door_removes_the_records_of_the_run_it_owns() -> None:
    run_id = f"weather_alerts_sweep_{uuid4().hex}"
    async with _tracker_class():
        async with out_of_turn_spend(run_id, uuid4(), "weather_alerts"):
            pass

    assert run_id not in run_records._run_google_api_records
    assert run_id not in run_records._run_started_at


async def test_a_failed_act_still_leaves_nothing_behind() -> None:
    run_id = f"routine_condition_{uuid4().hex}"
    async with _tracker_class():
        with pytest.raises(RuntimeError):
            async with out_of_turn_spend(run_id, uuid4(), "routine_condition"):
                raise RuntimeError("the act failed")

    assert run_id not in run_records._run_google_api_records


async def test_a_door_opened_on_a_run_another_context_began_removes_nothing() -> None:
    run_id = f"run-{uuid4()}"
    begun = TrackingContext(run_id, uuid4(), "turn", None, auto_commit=False)  # anchors the run
    async with _tracker_class():
        async with out_of_turn_spend(run_id, uuid4(), "jev_decision"):
            pass

    assert len(run_records._run_google_api_records[run_id]) == 1, "the owner reads it later"
    assert run_id in run_records._run_started_at
    TrackingContext.cleanup_run_records(begun.run_id)
