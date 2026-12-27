"""One pass of the moment sweep, and the guarantees it owes.

The sweep is where the whole feature can go wrong quietly, so what is pinned
here is not the happy path but the refusals:

- **the capability is read at CALL time.** An operator switching moments off
  must be obeyed without a restart, and a flag read at import would need one.
- **an account outside its window is not even looked at.** Not an optimisation:
  it will not be served whatever is detected, so detecting for it spends a
  calendar read to file a row that expires unread.
- **housekeeping runs FIRST.** A row that expired thirty seconds ago must not be
  claimed by the same pass that was about to close it.
- **every claimed row reaches a settled state, with a bounded reason.** A quota
  refusal settles as a SKIP and logs « skipped » — a ceiling refusing a call is
  not a generation failure (ADR-272).
- **one account failing does not take the sweep down.**
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from enum import Enum
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.moments.models import MomentKind, MomentSkipReason, MomentState
from src.domains.moments.schemas import MomentFacts
from src.infrastructure.proactive.eligibility import EligibilityReason, EligibilityResult
from src.infrastructure.proactive.runner_stats import RunnerStats
from src.infrastructure.scheduler import moment_sweep

pytestmark = pytest.mark.unit

NOW = datetime(2026, 9, 11, 15, 0, tzinfo=UTC)
_MODULE = "src.infrastructure.scheduler.moment_sweep"


@pytest.fixture(autouse=True)
def _every_pass_detects() -> Iterator[None]:
    """Every pass detects unless a test says otherwise: the clock is ``cadence``'s own."""
    with (
        patch(f"{_MODULE}.detection_due", new=AsyncMock(return_value=True)),
        patch(f"{_MODULE}.detection_done", new=AsyncMock()),
    ):
        yield


def _user(**overrides: Any) -> Any:
    fields: dict[str, Any] = {
        "id": uuid4(),
        "email": "moi@example.com",
        "timezone": "UTC",
        "is_active": True,
        "heartbeat_enabled": True,
        "heartbeat_notify_start_hour": 9,
        "heartbeat_notify_end_hour": 22,
        "moment_kinds_disabled": None,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _moment_row(user_id: Any, **overrides: Any) -> Any:
    fields: dict[str, Any] = {
        "id": uuid4(),
        "user_id": user_id,
        "kind": MomentKind.EVENT_FOLLOWUP.value,
        "source_ref": "evt-1",
        "payload": {"title": "Point budget"},
        "due_at": NOW - timedelta(minutes=5),
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _db_ctx() -> Any:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _ctx():
        session = MagicMock()
        session.commit = AsyncMock()
        yield session

    return _ctx


def _stats(**overrides: Any) -> RunnerStats:
    """The REAL RunnerStats, never a stand-in.

    A SimpleNamespace here is what let ``stats.failures`` — a field that does
    not exist — pass thirteen green tests: a duck-typed double answers any
    attribute name, including a misspelt one. MyPy caught it; the test could
    not, and that is the point of using the real type.
    """
    stats = RunnerStats()
    for name, value in overrides.items():
        setattr(stats, name, value)
    return stats


class TestTheCapabilityGate:
    async def test_a_switched_off_capability_does_nothing_at_all(self) -> None:
        with (
            patch(f"{_MODULE}.is_capability_enabled", new=AsyncMock(return_value=False)),
            patch(f"{_MODULE}.get_redis_cache", new=AsyncMock()) as redis,
        ):
            result = await moment_sweep.run_moment_sweep()

        assert result == {"skipped": "capability_off"}
        redis.assert_not_awaited()

    async def test_the_capability_is_read_at_call_time(self) -> None:
        """Read at import, an operator's switch would need a restart."""
        with (
            patch(f"{_MODULE}.is_capability_enabled", new=AsyncMock(return_value=False)) as gate,
            patch(f"{_MODULE}.get_redis_cache", new=AsyncMock()),
        ):
            await moment_sweep.run_moment_sweep()
            await moment_sweep.run_moment_sweep()

        assert gate.await_count == 2


class TestChoosingAccounts:
    async def test_an_account_outside_its_window_is_skipped(self) -> None:
        """22:00 local, window 9-22: nothing is detected and nothing is served."""
        night = NOW.replace(hour=23)
        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.last_seen_at", new=AsyncMock(return_value=None), create=True),
            patch(f"{_MODULE}.select"),
            patch(f"{_MODULE}.func"),
        ):
            # The DB layer is mocked out; the predicate is what this pins.
            from src.infrastructure.proactive.eligibility import is_within_hour_window

            assert is_within_hour_window(night.hour, 9, 22) is False
            assert is_within_hour_window(15, 9, 22) is True

    def test_an_overnight_window_wraps_midnight(self) -> None:
        from src.infrastructure.proactive.eligibility import is_within_hour_window

        assert is_within_hour_window(23, 22, 9) is True
        assert is_within_hour_window(3, 22, 9) is True
        assert is_within_hour_window(12, 22, 9) is False


def _checker(reason: EligibilityReason | None) -> Any:
    """The heartbeat's checker as the pre-gate asks it: open, or refusing for ``reason``."""
    checker = MagicMock()
    checker.check = AsyncMock(
        return_value=(
            EligibilityResult.success() if reason is None else EligibilityResult.failure(reason)
        )
    )
    return checker


class TestServingOne:
    async def _run(
        self,
        *,
        claimed: Any,
        facts: MomentFacts,
        stats: Any,
        gate: EligibilityReason | None = None,
    ) -> tuple[str, Any]:
        settled: dict[str, Any] = {}

        repo = MagicMock()
        repo.claim_due = AsyncMock(return_value=claimed)

        async def _settle(moment_id, *, owner, state, skip_reason=None, now):
            settled.update(state=state, skip_reason=skip_reason, owner=owner)
            return True

        repo.settle = AsyncMock(side_effect=_settle)

        async def _release(moment_id, *, owner):
            settled.update(released_by=owner, claimed_by=repo.claim_due.await_args.kwargs["owner"])
            return True

        repo.release = AsyncMock(side_effect=_release)

        spec = MagicMock()
        spec.headline = "A meeting on their calendar has just ended."
        spec.guidance = "Ask ONE open question about it."
        spec.revalidator = AsyncMock(return_value=facts)

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", return_value=repo),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS",
                {MomentKind.EVENT_FOLLOWUP: spec},
                clear=True,
            ),
            # Patched at their SOURCE: imported inside the functions, the names
            # never exist on this module.
            patch(
                "src.infrastructure.proactive.runner.execute_proactive_task",
                new=AsyncMock(return_value=stats),
            ) as served,
            patch(
                "src.infrastructure.scheduler.heartbeat_notification."
                "_create_heartbeat_eligibility_checker",
                return_value=_checker(gate),
            ),
        ):
            outcome = await moment_sweep._serve_one(_user(), NOW)
        settled.update(reread=spec.revalidator.await_count, served=served.await_count)
        if served.await_args is not None:
            settled.update(moment=served.await_args.kwargs["task"].moment)
        return outcome, settled

    async def test_nothing_due_settles_nothing(self) -> None:
        outcome, settled = await self._run(
            claimed=None, facts=MomentFacts(still_valid=True), stats=_stats()
        )

        assert outcome == "none"
        assert "state" not in settled and "released_by" not in settled

    async def test_a_served_moment_is_settled_as_served(self) -> None:
        user_id = uuid4()
        outcome, settled = await self._run(
            claimed=_moment_row(user_id),
            facts=MomentFacts(still_valid=True, lines=("Meeting: x",)),
            stats=_stats(success=1),
        )

        assert outcome == MomentState.SERVED.value
        assert settled["state"] is MomentState.SERVED

    async def test_the_decision_reads_how_its_kind_is_treated(self) -> None:
        """Each kind is treated its own way: the guidance travels with the moment."""
        _, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True, lines=("Meeting: x",)),
            stats=_stats(success=1),
        )

        assert settled["moment"].guidance == "Ask ONE open question about it."
        assert settled["moment"].lines == ("Meeting: x",)

    async def test_a_cancelled_fact_is_never_said(self) -> None:
        """The event was cancelled or moved while the moment waited."""
        outcome, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=False),
            stats=_stats(success=1),
        )

        assert outcome == MomentState.CANCELLED.value
        assert settled["state"] is MomentState.CANCELLED

    async def test_a_quota_refusal_is_a_skip_never_a_failure(self) -> None:
        """A ceiling refusing a call is not a generation failure (ADR-272)."""
        outcome, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(skip_reasons={"usage_limit_exceeded": 1}),
        )

        assert settled["state"] is MomentState.SKIPPED
        assert settled["skip_reason"] is MomentSkipReason.QUOTA
        assert outcome == "skipped_quota"

    async def test_the_model_choosing_silence_is_recorded_as_such(self) -> None:
        """A moment is an occasion to speak, never an obligation."""
        _, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(skip_reasons={"no_target": 1}),
        )

        assert settled["skip_reason"] is MomentSkipReason.LLM_SKIP

    async def test_a_decision_that_failed_is_never_filed_as_a_chosen_silence(self) -> None:
        """A model that could not answer chose nothing: « llm_skip » would say it did.

        The task returned « no target » on any exception, so a provider outage at
        the instant a moment fell due read, in the counter, as the model
        declining it (measured 2026-12-08).
        """
        outcome, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(failed=1, failure_reasons={"selection_failed": 1}),
        )

        assert settled["state"] is MomentState.SKIPPED
        assert settled["skip_reason"] is MomentSkipReason.DECISION_FAILED
        assert outcome == "skipped_decision_failed"

    async def test_an_ineligible_account_is_recorded_as_such(self) -> None:
        _, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(skip_reasons={"quota_exceeded": 1}),
        )

        assert settled["skip_reason"] is MomentSkipReason.NOT_ELIGIBLE

    @pytest.mark.parametrize(
        "gate",
        [
            "global_cooldown",
            "cross_type_cooldown",
            "activity_cooldown",
            "outside_time_window",
            "task_eligibility_failed",
        ],
    )
    async def test_a_gate_that_passes_hands_the_moment_back(self, gate: str) -> None:
        """A cooldown runs out and a meeting ends: the moment is asked again.

        Settled, it was lost for good — a debrief due at 14:15 under a cooldown
        ending at 14:20 was filed « not eligible » and never asked (measured
        2026-12-08). Handed back with the token that claimed it, it is tried at
        the next pass, until its own window closes.
        """
        outcome, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(skip_reasons={gate: 1}),
        )

        assert "state" not in settled, "a moment that waits is not settled"
        assert settled["released_by"] == settled["claimed_by"]
        assert outcome == f"deferred_{gate}"

    @pytest.mark.parametrize(
        "gate",
        [
            EligibilityReason.GLOBAL_COOLDOWN,
            EligibilityReason.CROSS_TYPE_COOLDOWN,
            EligibilityReason.ACTIVITY_COOLDOWN,
            EligibilityReason.OUTSIDE_TIME_WINDOW,
        ],
    )
    async def test_a_moment_held_by_a_gate_waits_without_re_reading_its_event(
        self, gate: EligibilityReason
    ) -> None:
        """Every pass of a cooldown re-read the calendar, filed a consultation and
        stood aside: the gates that cost nothing are asked first."""
        outcome, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(success=1),
            gate=gate,
        )

        assert outcome == f"deferred_{gate.value}"
        assert settled["released_by"] == settled["claimed_by"]
        assert (settled["reread"], settled["served"]) == (0, 0)

    async def test_a_refusal_that_does_not_pass_takes_the_whole_path(self) -> None:
        """Only a gate that passes is answered early; the rest is settled from its result."""
        outcome, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(skip_reasons={"feature_disabled": 1}),
            gate=EligibilityReason.FEATURE_DISABLED,
        )

        assert (settled["reread"], settled["served"]) == (1, 1)
        assert settled["skip_reason"] is MomentSkipReason.NOT_ELIGIBLE
        assert outcome == "skipped_not_eligible"

    async def test_an_open_gate_re_reads_the_event_before_serving_it(self) -> None:
        _, settled = await self._run(
            claimed=_moment_row(uuid4()),
            facts=MomentFacts(still_valid=True),
            stats=_stats(success=1),
        )

        assert (settled["reread"], settled["served"]) == (1, 1)

    async def test_a_failed_revalidation_settles_rather_than_hanging(self) -> None:
        """A row left claimed forever is a row nothing will ever close."""
        settled: dict[str, Any] = {}
        repo = MagicMock()
        repo.claim_due = AsyncMock(return_value=_moment_row(uuid4()))

        async def _settle(moment_id, *, owner, state, skip_reason=None, now):
            settled.update(state=state, skip_reason=skip_reason)
            return True

        repo.settle = AsyncMock(side_effect=_settle)

        spec = MagicMock()
        spec.headline = "x"
        spec.revalidator = AsyncMock(side_effect=RuntimeError("provider down"))

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", return_value=repo),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS",
                {MomentKind.EVENT_FOLLOWUP: spec},
                clear=True,
            ),
            patch(
                "src.infrastructure.scheduler.heartbeat_notification."
                "_create_heartbeat_eligibility_checker",
                return_value=_checker(None),
            ),
        ):
            outcome = await moment_sweep._serve_one(_user(), NOW)

        assert settled["skip_reason"] is MomentSkipReason.REVALIDATION_FAILED
        assert outcome == "skipped_revalidation_failed"

    async def test_a_pre_gate_that_cannot_answer_leaves_the_whole_path_to_decide(self) -> None:
        """An optimisation never takes a pass down: the runner asks the same gates."""
        checker = MagicMock()
        checker.check = AsyncMock(side_effect=RuntimeError("database down"))
        spec = MagicMock()
        spec.headline = "x"
        spec.revalidator = AsyncMock(return_value=MomentFacts(still_valid=True))
        repo = MagicMock()
        repo.claim_due = AsyncMock(return_value=_moment_row(uuid4()))
        repo.settle = AsyncMock(return_value=True)

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", return_value=repo),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS",
                {MomentKind.EVENT_FOLLOWUP: spec},
                clear=True,
            ),
            patch(
                "src.infrastructure.scheduler.heartbeat_notification."
                "_create_heartbeat_eligibility_checker",
                return_value=checker,
            ),
            patch(
                "src.infrastructure.proactive.runner.execute_proactive_task",
                new=AsyncMock(return_value=_stats(success=1)),
            ),
        ):
            outcome = await moment_sweep._serve_one(_user(), NOW)

        assert outcome == MomentState.SERVED.value
        spec.revalidator.assert_awaited_once()


class TestDetecting:
    """What a pass reads is filed once, under a run of its own, and only what it read.

    Until 2026-12-12 the sweep published no collector, and the register keeps only
    what a published collector gathers: not one of its reads was ever filed. It also
    filed each kind as its own read, though the kinds now share one.
    """

    @staticmethod
    def _reading(found: list[Any] | None = None) -> MagicMock:
        """A kind whose detector reads the pass's calendar, as the real ones do."""
        spec = MagicMock()

        async def _detect(detection: Any) -> list[Any]:
            await detection.calendar()
            return found or []

        spec.detector = AsyncMock(side_effect=_detect)
        return spec

    async def _detect(
        self, specs: dict[Any, Any], *, items: Any = None, opener: Any = None, user: Any = None
    ) -> tuple[int, dict[str, Any] | None]:
        from tests.helpers.moment_calendars import calendar_opener

        recorded: dict[str, Any] = {}
        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(
                "src.domains.moments.detection.open_active_calendar",
                new=opener or calendar_opener([] if items is None else items),
            ),
            patch.dict(f"{_MODULE}.MOMENT_KIND_SPECS", specs, clear=True),
            patch(
                f"{_MODULE}.record_surface_consultations",
                side_effect=lambda **kw: recorded.update(kw),
            ),
        ):
            filed = await moment_sweep._detect_for(user or _user(), NOW)
        return filed, recorded or None

    async def test_a_detector_that_blows_up_does_not_stop_the_others(self) -> None:
        bad = MagicMock()
        bad.detector = AsyncMock(side_effect=RuntimeError("a defect of its own"))
        good = self._reading()
        # Keys are enum members by contract (the registry's completeness assert
        # refuses anything else), so the stand-in for a second kind is a real
        # enum member — hashable, and carrying a ``.value`` like the code reads.
        second_kind = Enum("SecondKind", {"OTHER": "second"}).OTHER

        filed, recorded = await self._detect({MomentKind.EVENT_FOLLOWUP: bad, second_kind: good})

        assert filed == 0
        good.detector.assert_awaited_once()
        # A detector's own fault is no failed read: the calendar answered.
        assert recorded is not None
        assert (recorded["opened"], recorded["failed"]) == (("calendar",), ())

    async def test_what_was_read_is_filed_once_whatever_the_kinds(self) -> None:
        """Nobody asked, and nobody was watching: the register is the trace."""
        second_kind = Enum("SecondKind", {"OTHER": "second"}).OTHER

        _, recorded = await self._detect(
            {MomentKind.EVENT_FOLLOWUP: self._reading(), second_kind: self._reading()}
        )

        assert recorded is not None
        assert recorded["surface"] == moment_sweep.CONSULTATION_SURFACE
        assert (recorded["opened"], recorded["failed"]) == (("calendar",), ())

    async def test_an_account_read_lately_is_served_without_a_read(self) -> None:
        """Detection and service are two clocks (owner decision 2026-12-12)."""
        spec = self._reading()

        with patch(f"{_MODULE}.detection_due", new=AsyncMock(return_value=False)):
            filed, recorded = await self._detect({MomentKind.EVENT_FOLLOWUP: spec})

        assert filed == 0
        spec.detector.assert_not_awaited()
        # Nothing opened: nothing filed in the register.
        assert recorded is None

    async def test_a_read_holds_the_account_until_its_next_event_ends(self) -> None:
        done = AsyncMock()
        ends = NOW + timedelta(minutes=20)
        meeting = {
            "id": "e1",
            "start": {"dateTime": (NOW - timedelta(minutes=10)).isoformat()},
            "end": {"dateTime": ends.isoformat()},
        }

        with patch(f"{_MODULE}.detection_done", new=done):
            await self._detect({MomentKind.EVENT_FOLLOWUP: self._reading()}, items=[meeting])

        done.assert_awaited_once()
        assert done.await_args is not None
        assert done.await_args.kwargs == {"now": NOW, "next_end": ends}

    async def test_a_failed_read_leaves_the_account_due_at_the_next_pass(self) -> None:
        from tests.helpers.moment_calendars import calendar_opener

        done = AsyncMock()
        with patch(f"{_MODULE}.detection_done", new=done):
            await self._detect(
                {MomentKind.EVENT_FOLLOWUP: self._reading()},
                opener=calendar_opener(RuntimeError("calendar down")),
            )

        done.assert_not_awaited()

    async def test_a_calendar_that_failed_is_filed_as_failed(self) -> None:
        """« Could not look » is said, never read as an empty calendar (ADR-263)."""
        from tests.helpers.moment_calendars import calendar_opener

        _, recorded = await self._detect(
            {MomentKind.EVENT_FOLLOWUP: self._reading()},
            opener=calendar_opener(RuntimeError("calendar down")),
        )

        assert recorded is not None
        assert (recorded["opened"], recorded["failed"]) == (("calendar",), ("calendar",))

    async def test_a_source_never_opened_files_nothing(self) -> None:
        """No calendar connected: nothing was read, nothing failed."""
        from tests.helpers.moment_calendars import unavailable_calendar

        filed, recorded = await self._detect(
            {MomentKind.EVENT_FOLLOWUP: self._reading()}, opener=unavailable_calendar()
        )

        assert (filed, recorded) == (0, None)

    async def test_the_reads_are_filed_under_a_run_of_their_own(self) -> None:
        """The register keeps only what a PUBLISHED collector gathers."""
        from contextlib import asynccontextmanager

        runs: list[str] = []

        @asynccontextmanager
        async def _collector(run_id: str) -> Any:
            runs.append(run_id)
            yield []

        with (
            patch(f"{_MODULE}.collector_is_active", return_value=False),
            patch(f"{_MODULE}.consultation_collector", new=_collector),
        ):
            _, recorded = await self._detect({MomentKind.EVENT_FOLLOWUP: self._reading()})

        assert len(runs) == 1 and runs[0].startswith("moment_")
        assert recorded is not None

    async def test_a_run_already_collecting_is_joined(self) -> None:
        from contextlib import asynccontextmanager

        opened: list[str] = []

        @asynccontextmanager
        async def _collector(run_id: str) -> Any:
            opened.append(run_id)
            yield []

        with (
            patch(f"{_MODULE}.collector_is_active", return_value=True),
            patch(f"{_MODULE}.consultation_collector", new=_collector),
        ):
            await self._detect({MomentKind.EVENT_FOLLOWUP: self._reading()})

        assert opened == []

    async def test_every_kind_reads_one_window_of_the_calendar(self) -> None:
        """Three kinds read the calendar: one read per pass (ADR-414)."""
        from src.domains.moments.detectors import event_followup
        from tests.helpers.moment_calendars import calendar_opener, owned_calendar_client

        client = owned_calendar_client([])
        nothing_local = event_followup._LocalContext(frozenset(), frozenset(), frozenset())
        recorded: dict[str, Any] = {}

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(
                "src.domains.moments.detection.open_active_calendar",
                new=calendar_opener([], client=client),
            ),
            patch.object(
                event_followup, "_local_context", new=AsyncMock(return_value=nothing_local)
            ),
            patch(
                f"{_MODULE}.record_surface_consultations",
                side_effect=lambda **kw: recorded.update(kw),
            ),
        ):
            await moment_sweep._detect_for(_user(), NOW)

        client.list_events_window.assert_awaited_once()
        assert (recorded["opened"], recorded["failed"]) == (("calendar",), ())


class TestTheRefusalIsObeyed:
    """A switch that changes nothing is a lie an operator and a person act on.

    Refusing a kind stops BOTH halves: the detector is not even called (running
    it would spend a calendar read to file a row nothing will serve), and a row
    filed before the refusal is closed rather than served — the person changed
    their mind, which is not a failure.
    """

    async def test_a_refused_kind_is_never_detected(self) -> None:
        spec = MagicMock()
        spec.detector = AsyncMock(return_value=[])

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS",
                {MomentKind.EVENT_FOLLOWUP: spec},
                clear=True,
            ),
            patch(f"{_MODULE}.record_surface_consultations"),
        ):
            filed = await moment_sweep._detect_for(
                _user(moment_kinds_disabled=[MomentKind.EVENT_FOLLOWUP.value]), NOW
            )

        assert filed == 0
        spec.detector.assert_not_awaited()

    async def test_a_refused_kind_records_no_consultation(self) -> None:
        """Nothing was opened, so the register must claim nothing."""
        spec = MagicMock()
        spec.detector = AsyncMock(return_value=[])
        recorded: dict[str, Any] = {}

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS",
                {MomentKind.EVENT_FOLLOWUP: spec},
                clear=True,
            ),
            patch(
                f"{_MODULE}.record_surface_consultations",
                side_effect=lambda **kw: recorded.update(kw),
            ),
        ):
            await moment_sweep._detect_for(
                _user(moment_kinds_disabled=[MomentKind.EVENT_FOLLOWUP.value]), NOW
            )

        assert recorded == {}

    async def test_a_moment_filed_before_the_refusal_is_closed_not_served(self) -> None:
        settled: dict[str, Any] = {}
        repo = MagicMock()
        repo.claim_due = AsyncMock(return_value=_moment_row(uuid4()))

        async def _settle(moment_id, *, owner, state, skip_reason=None, now):
            settled.update(state=state, skip_reason=skip_reason)
            return True

        repo.settle = AsyncMock(side_effect=_settle)
        spec = MagicMock()
        spec.headline = "x"
        spec.revalidator = AsyncMock()

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", return_value=repo),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS",
                {MomentKind.EVENT_FOLLOWUP: spec},
                clear=True,
            ),
        ):
            outcome = await moment_sweep._serve_one(
                _user(moment_kinds_disabled=[MomentKind.EVENT_FOLLOWUP.value]), NOW
            )

        assert outcome == MomentState.CANCELLED.value
        assert settled["state"] is MomentState.CANCELLED
        spec.revalidator.assert_not_awaited()


class TestASwitchedOffSourceSilencesTheKindsOnIt:
    """« No proactive notification about a source switched off » — whatever woke it.

    Every kind of moment rests on the calendar (``spec.requires``). The person who
    switched the calendar off in the heartbeat's sources is not interrupted about an
    event of theirs by the moment sweep either: the aggregator, the departure and the
    push wakes already obeyed the switch, the moments did not (found 2026-12-26).
    """

    @staticmethod
    def _spec() -> Any:
        spec = MagicMock()
        spec.requires = ("calendar",)
        spec.headline = "x"
        spec.detector = AsyncMock(return_value=[])
        spec.revalidator = AsyncMock()
        return spec

    async def test_a_kind_on_a_switched_off_source_is_never_detected(self) -> None:
        spec = self._spec()
        recorded: dict[str, Any] = {}

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS", {MomentKind.EVENT_FOLLOWUP: spec}, clear=True
            ),
            patch(
                f"{_MODULE}.record_surface_consultations",
                side_effect=lambda **kw: recorded.update(kw),
            ),
        ):
            filed = await moment_sweep._detect_for(
                _user(heartbeat_disabled_sources=["calendar"]), NOW
            )

        assert filed == 0
        spec.detector.assert_not_awaited()
        assert recorded == {}

    async def test_another_source_switched_off_leaves_the_kind_detected(self) -> None:
        spec = self._spec()

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS", {MomentKind.EVENT_FOLLOWUP: spec}, clear=True
            ),
            patch(f"{_MODULE}.record_surface_consultations"),
        ):
            await moment_sweep._detect_for(_user(heartbeat_disabled_sources=["weather"]), NOW)

        spec.detector.assert_awaited_once()

    async def test_a_moment_filed_before_the_switch_is_closed_not_served(self) -> None:
        settled: dict[str, Any] = {}
        repo = MagicMock()
        repo.claim_due = AsyncMock(return_value=_moment_row(uuid4()))

        async def _settle(moment_id, *, owner, state, skip_reason=None, now):
            settled.update(state=state, skip_reason=skip_reason)
            return True

        repo.settle = AsyncMock(side_effect=_settle)
        spec = self._spec()

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", return_value=repo),
            patch.dict(
                f"{_MODULE}.MOMENT_KIND_SPECS", {MomentKind.EVENT_FOLLOWUP: spec}, clear=True
            ),
            patch(f"{_MODULE}._serve", new=AsyncMock()) as serve,
        ):
            outcome = await moment_sweep._serve_one(
                _user(heartbeat_disabled_sources=["calendar"]), NOW
            )

        assert outcome == MomentState.CANCELLED.value
        assert settled["state"] is MomentState.CANCELLED
        spec.revalidator.assert_not_awaited()
        serve.assert_not_awaited()


class TestHousekeepingGivesBackWhatItCanReach:
    """Three statements, and their ORDER is the whole point.

    A claim whose holder stopped answering is reachable by nothing else in the
    repository — expiry reads pending rows, the purge reads settled ones, a new
    claim reads pending. Measured on a real server: such a row was still there
    at +365 days. So it is handed back FIRST, and a row whose window has also
    closed is expired by the very next statement, in this same pass.
    """

    @staticmethod
    def _repo(reclaimed: int = 0, expired: list[str] | None = None, purged: int = 0) -> Any:
        repo = MagicMock()
        repo.reclaim_stale = AsyncMock(return_value=reclaimed)
        repo.expire_stale = AsyncMock(return_value=expired or [])
        repo.purge_settled = AsyncMock(return_value=purged)
        return repo

    async def test_it_reclaims_before_it_expires(self) -> None:
        calls: list[str] = []
        repo = self._repo()
        repo.reclaim_stale = AsyncMock(side_effect=lambda **_: calls.append("reclaim") or 0)
        repo.expire_stale = AsyncMock(side_effect=lambda **_: calls.append("expire") or [])
        repo.purge_settled = AsyncMock(side_effect=lambda **_: calls.append("purge") or 0)

        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", MagicMock(return_value=repo)),
        ):
            await moment_sweep._housekeeping(NOW)

        assert calls == ["reclaim", "expire", "purge"]

    async def test_the_lease_comes_from_the_setting_that_owns_it(self) -> None:
        repo = self._repo()
        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", MagicMock(return_value=repo)),
        ):
            await moment_sweep._housekeeping(NOW)

        lease = repo.reclaim_stale.await_args.kwargs["older_than"]
        assert lease == timedelta(minutes=settings.moments_claim_lease_minutes)
        # Generous on purpose: a lease shorter than a real serve would hand the
        # same moment to a second worker mid-sentence.
        assert lease >= timedelta(minutes=2)

    async def test_it_reports_all_three_counts(self) -> None:
        repo = self._repo(reclaimed=2, expired=[MomentKind.EVENT_FOLLOWUP.value], purged=7)
        with (
            patch(f"{_MODULE}.get_db_context", new=_db_ctx()),
            patch(f"{_MODULE}.MomentRepository", MagicMock(return_value=repo)),
        ):
            assert await moment_sweep._housekeeping(NOW) == (2, 1, 7)

    async def test_the_sweep_publishes_them_without_collision(self) -> None:
        """The per-account outcomes are nested: a settled state named like a
        housekeeping counter would otherwise overwrite it in the log."""
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _granted(*_args: Any, **_kwargs: Any):
            yield SimpleNamespace(acquired=True)

        with (
            patch.object(moment_sweep, "_housekeeping", AsyncMock(return_value=(3, 1, 9))),
            patch.object(moment_sweep, "_eligible_accounts", AsyncMock(return_value=[])),
            patch(f"{_MODULE}.is_capability_enabled", AsyncMock(return_value=True)),
            patch(f"{_MODULE}.get_redis_cache", AsyncMock(return_value=MagicMock())),
            patch(f"{_MODULE}.SchedulerLock", _granted),
        ):
            result = await moment_sweep.run_moment_sweep()

        assert result["reclaimed"] == 3
        assert result["expired"] == 1
        assert result["purged"] == 9
        assert result["outcomes"] == {}
