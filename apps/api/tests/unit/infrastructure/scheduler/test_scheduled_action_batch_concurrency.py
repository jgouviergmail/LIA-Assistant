"""A batch of LLM-bound actions must not serialise into the next tick.

``process_scheduled_actions`` runs every 60s and used to execute its batch strictly one
action at a time. Each action is an LLM call, so the tick's duration was the SUM of the
batch.

Measured on the production instance (373 ticks in one day): median 0.01s, p90 0.03s — and
a tail at 26.6s, 51.6s, 81.8s, 187.3s. Over the audited week APScheduler logged 34
``Execution of job "Process scheduled actions" skipped: maximum number of running
instances reached (1)``: every tick falling inside a long batch was dropped, so actions due
in that window waited for the next free tick instead of firing on time.

Executing the batch concurrently makes the tick cost the SLOWEST action instead of their
sum. It is safe here because each ``execute_single_action`` opens its OWN database session.
Concurrency stays BOUNDED by the worker's places (ADR-265 amendment 2026-12-26): ticks
overlap, a tick claims no more due routines than the places it took, and each run gives
its place back as it ends.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any
from uuid import uuid4

import pytest

from src.core.config import settings
from src.infrastructure.scheduler import scheduled_action_budget as budget
from src.infrastructure.scheduler import scheduled_action_executor as executor_module

pytestmark = pytest.mark.unit

#: The worker's places in these cases, set so that each case states what it holds
#: against it; every expectation reads it back from the setting.
PLACES = 4


class _Harness:
    """Replaces the DB and the per-action executor, keeping the batch logic.

    ``due`` is what the database would claim: a claim takes at most ``limit`` of them,
    under ``FOR UPDATE SKIP LOCKED``, so what one tick claimed no other claims again.
    """

    def __init__(self, count: int) -> None:
        self.refs = [(uuid4(), uuid4(), uuid4()) for _ in range(count)]
        self.due = list(self.refs)
        self.limits: list[int] = []
        self.claim_error: BaseException | None = None
        self.tokens: dict[Any, Any] = {}
        self.recovery_kwargs: dict[str, Any] = {}
        self.started = 0
        self.peak_concurrency = 0
        self._in_flight = 0
        self.executed: list[Any] = []
        self.behaviour: dict[Any, str] = {}
        self.delay = 0.0

    def make_due(self) -> Any:
        """One more routine falls due; its id."""
        ref = (uuid4(), uuid4(), uuid4())
        self.refs.append(ref)
        self.due.append(ref)
        return ref[0]

    def claim(self, limit: int) -> list[Any]:
        self.limits.append(limit)
        if self.claim_error is not None:
            raise self.claim_error
        claimed, self.due = self.due[:limit], self.due[limit:]
        return [
            type("A", (), {"id": a, "user_id": u, "execution_token": t})() for a, u, t in claimed
        ]

    async def execute(self, *, action_id: Any, user_id: Any, execution_token: Any) -> Any:
        self.tokens[action_id] = execution_token
        self._in_flight += 1
        self.started += 1
        self.peak_concurrency = max(self.peak_concurrency, self._in_flight)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            self.executed.append(action_id)
            outcome = self.behaviour.get(action_id, "success")
            if outcome == "raise":
                raise RuntimeError("action blew up")
            return "" if outcome == "skip" else "done"
        finally:
            self._in_flight -= 1


@pytest.fixture(autouse=True)
def _known_places(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every case starts with the worker's places all free, and a known number of them."""
    monkeypatch.setattr(settings, "scheduled_actions_max_concurrency", PLACES)
    monkeypatch.setattr(budget, "_places", None)


@pytest.fixture()
def harness(monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201 - pytest fixture
    def _make(count: int) -> _Harness:
        h = _Harness(count)

        class _Repo:
            def __init__(self, _db: Any) -> None: ...

            async def close_finished(self) -> int:
                return 0

            async def recover_stale_executing(self, **kwargs: Any) -> int:
                h.recovery_kwargs = kwargs
                return 0

            async def get_and_lock_due_actions(self, *, limit: int) -> list[Any]:
                return h.claim(limit)

        class _RunRepo:
            def __init__(self, _db: Any) -> None: ...

            async def purge_older_than(self, _cutoff: datetime) -> int:
                return 0

        class _Db:
            async def commit(self) -> None: ...

        class _Ctx:
            async def __aenter__(self) -> Any:
                return _Db()

            async def __aexit__(self, *_a: Any) -> bool:
                return False

        import src.domains.scheduled_actions.repository as repo_module
        import src.domains.scheduled_actions.run_repository as run_repo_module
        import src.infrastructure.database.session as session_module

        monkeypatch.setattr(repo_module, "ScheduledActionRepository", _Repo)
        monkeypatch.setattr(run_repo_module, "ScheduledActionRunRepository", _RunRepo)
        monkeypatch.setattr(session_module, "get_db_context", lambda: _Ctx())
        monkeypatch.setattr(executor_module, "execute_single_action", h.execute)
        return h

    return _make


class TestTheBatchRunsConcurrently:
    """The tick must cost the slowest action, not the sum of the batch."""

    async def test_wall_clock_is_not_the_sum(self, harness: Any) -> None:
        places = settings.scheduled_actions_max_concurrency
        h = harness(places)
        h.delay = 0.05

        started = asyncio.get_running_loop().time()
        stats = await executor_module.process_scheduled_actions()
        elapsed = asyncio.get_running_loop().time() - started

        assert stats["processed"] == places
        sequential = places * h.delay
        assert elapsed < sequential * 0.8, (
            f"the batch took {elapsed:.3f}s for {places} actions of {h.delay}s each — still "
            f"serialised. A long batch drops the ticks that follow it (34 skips measured "
            f"in a week)."
        )

    async def test_concurrency_is_bounded_by_the_setting(self, harness: Any) -> None:
        """Unbounded fan-out trades a delay for a burst on the provider and the pool."""
        places = settings.scheduled_actions_max_concurrency
        h = harness(3 * places)
        h.delay = 0.05

        await executor_module.process_scheduled_actions()

        assert h.peak_concurrency == places
        assert h.limits == [places]
        assert len(h.due) == 2 * places, "what found no place stays due, never claimed"


class TestEveryActionIsAccountedFor:
    """Concurrency must not lose an action, nor mis-count an outcome."""

    async def test_all_actions_execute(self, harness: Any) -> None:
        places = settings.scheduled_actions_max_concurrency
        h = harness(places)

        stats = await executor_module.process_scheduled_actions()

        assert len(h.executed) == places
        assert stats["processed"] == places
        assert stats["success"] == places

    async def test_one_failure_does_not_abort_the_batch(self, harness: Any) -> None:
        h = harness(4)
        h.behaviour[h.refs[1][0]] = "raise"

        stats = await executor_module.process_scheduled_actions()

        assert h.started == 4, "a raising action must not cancel its siblings"
        assert stats["processed"] == 4
        assert stats["failed"] == 1
        assert stats["success"] == 3
        assert budget.places_held() == 0, "a failed run gives its place back too"

    async def test_a_skipped_action_is_counted_as_skipped(self, harness: Any) -> None:
        h = harness(3)
        h.behaviour[h.refs[0][0]] = "skip"

        stats = await executor_module.process_scheduled_actions()

        assert stats["skipped"] == 1
        assert stats["success"] == 2
        assert stats["failed"] == 0

    async def test_an_empty_batch_returns_immediately(self, harness: Any) -> None:
        h = harness(0)

        stats = await executor_module.process_scheduled_actions()

        assert stats["processed"] == 0
        assert h.started == 0
        assert budget.places_held() == 0


class TestOverlappingTicksShareOneBound:
    """Ticks overlap; their actions never add their bounds up (production, 2026-12-26).

    A tick waited for the slowest action of its batch: three ticks were skipped that day
    and the routines due meanwhile fired up to two minutes late. A tick now claims only
    what finds a free place: a routine claimed to wait in a queue would be stranded in
    'executing' by a deployment until the recovery.
    """

    async def test_a_routine_due_during_a_long_batch_starts_without_waiting_for_it(
        self, harness: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        h = harness(1)
        long_action = h.refs[0][0]
        started_at: dict[Any, float] = {}
        loop = asyncio.get_running_loop()
        execute = h.execute

        async def timed(*, action_id: Any, user_id: Any, execution_token: Any) -> Any:
            started_at[action_id] = loop.time()
            h.delay = 0.3 if action_id == long_action else 0.0
            return await execute(
                action_id=action_id, user_id=user_id, execution_token=execution_token
            )

        monkeypatch.setattr(executor_module, "execute_single_action", timed)
        first = asyncio.create_task(executor_module.process_scheduled_actions())
        await asyncio.sleep(0.05)
        due_meanwhile = h.make_due()

        await executor_module.process_scheduled_actions()
        await first

        assert started_at[due_meanwhile] - started_at[long_action] < 0.2

    async def test_overlapping_ticks_never_exceed_the_workers_bound(self, harness: Any) -> None:
        places = settings.scheduled_actions_max_concurrency
        h = harness(places + 2)
        h.delay = 0.05

        await asyncio.gather(
            executor_module.process_scheduled_actions(),
            executor_module.process_scheduled_actions(),
        )

        assert h.peak_concurrency == places
        assert len(h.due) == 2, "the overlapping tick found no place and claimed nothing"
        assert budget.places_held() == 0

    async def test_a_tick_claims_no_more_routines_than_free_places(self, harness: Any) -> None:
        places = settings.scheduled_actions_max_concurrency
        h = harness(places)
        assert budget.reserve_places(places - 1) == places - 1  # long runs hold them

        await executor_module.process_scheduled_actions()

        assert h.limits == [1]
        assert len(h.executed) == 1 and len(h.due) == places - 1
        budget.release_places(places - 1)
        assert budget.places_held() == 0

    async def test_with_every_place_taken_a_tick_claims_nothing(self, harness: Any) -> None:
        places = settings.scheduled_actions_max_concurrency
        h = harness(2)
        assert budget.reserve_places(places) == places

        stats = await executor_module.process_scheduled_actions()

        assert h.limits == [], "no claim is made when no place is free"
        assert stats["processed"] == 0 and len(h.due) == 2
        budget.release_places(places)

    async def test_each_run_gives_its_place_back_as_it_ends(
        self, harness: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        h = harness(2)
        long_action = h.refs[0][0]
        execute = h.execute

        async def uneven(*, action_id: Any, user_id: Any, execution_token: Any) -> Any:
            h.delay = 0.3 if action_id == long_action else 0.0
            return await execute(
                action_id=action_id, user_id=user_id, execution_token=execution_token
            )

        monkeypatch.setattr(executor_module, "execute_single_action", uneven)
        tick = asyncio.create_task(executor_module.process_scheduled_actions())
        await asyncio.sleep(0.1)

        assert budget.places_held() == 1, "the quick run's place is free before the batch ends"
        await tick
        assert budget.places_held() == 0

    async def test_a_failed_claim_gives_every_place_back(self, harness: Any) -> None:
        h = harness(3)
        h.claim_error = RuntimeError("database gone")

        with pytest.raises(RuntimeError):
            await executor_module.process_scheduled_actions()

        assert budget.places_held() == 0

    async def test_a_cancelled_tick_gives_every_place_back(self, harness: Any) -> None:
        h = harness(3)
        h.delay = 5.0
        tick = asyncio.create_task(executor_module.process_scheduled_actions())
        await asyncio.sleep(0.05)
        assert budget.places_held() == 3

        tick.cancel()
        with pytest.raises(asyncio.CancelledError):
            await tick

        assert budget.places_held() == 0

    def test_as_many_ticks_may_overlap_as_a_live_run_spans(self) -> None:
        lifetime = budget.reservation_lifetime_seconds()

        ticks = budget.ticks_in_flight()

        assert ticks == -(-lifetime // 60) + 1
        assert ticks >= 2


class TestThePlacesAreCounted:
    """The worker's places: taken atomically on the loop, never below zero."""

    async def test_no_more_places_are_given_than_exist(self) -> None:
        places = settings.scheduled_actions_max_concurrency

        assert budget.reserve_places(places + 3) == places
        assert budget.reserve_places(1) == 0
        budget.release_places(places)
        assert budget.places_held() == 0

    async def test_giving_back_more_than_held_is_said_and_never_goes_below_zero(self) -> None:
        from structlog.testing import capture_logs

        budget.reserve_places(1)
        with capture_logs() as logs:
            budget.release_places(3)

        assert budget.places_held() == 0
        assert [e["event"] for e in logs] == ["scheduled_action_places_over_released"]
        assert budget.reserve_places(settings.scheduled_actions_max_concurrency + 1) == (
            settings.scheduled_actions_max_concurrency
        )


class TestEachRunCarriesItsReservation:
    """Point 19: a tick runs, and settles, under the token it reserved with."""

    async def test_every_action_is_handed_the_token_it_was_reserved_under(
        self, harness: Any
    ) -> None:
        h = harness(3)

        await executor_module.process_scheduled_actions()

        assert h.tokens == {action: token for action, _user, token in h.refs}

    async def test_the_recovery_never_frees_a_run_younger_than_its_worst_case(
        self, harness: Any
    ) -> None:
        """Freeing a live run's routine hands it to the next tick: two runs."""
        from datetime import UTC, datetime

        from src.core.constants import (
            SCHEDULED_ACTIONS_MAX_RETRIES,
            SCHEDULED_ACTIONS_RETRY_DELAY_SECONDS,
        )
        from src.infrastructure.scheduler.out_of_turn_run import worst_case_run_seconds

        h = harness(1)
        before = datetime.now(UTC)
        await executor_module.process_scheduled_actions()

        worst = worst_case_run_seconds(
            budget.attempt_bound_seconds(),
            SCHEDULED_ACTIONS_MAX_RETRIES + 1,
            SCHEDULED_ACTIONS_RETRY_DELAY_SECONDS,
        )
        lifetime = max(settings.scheduled_actions_stale_timeout_minutes * 60, worst)
        age = before - h.recovery_kwargs["older_than"]
        assert age.total_seconds() >= lifetime - 1
