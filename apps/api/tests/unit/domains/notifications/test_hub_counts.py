"""The hub's five totals, resolved before anything is unfolded.

The notifications hub shows five folded sections and a badge on each. The badge
was the thing a reader chooses from — "is there anything in there?" — and it
read `—` until the section was opened, because the only source of a total was
the paginated read the fold gated. So the one number that decides whether to
open a section could only be obtained by opening it.

Resolving the five totals costs ONE request, not five and not zero:

- one, because five separate counts at mount is the same client-side scatter
  the capability map was built to remove (ADR-204), with five chances for two
  answers to disagree about the same account;
- not zero, because "no request while folded" was never the goal — "no
  EXPENSIVE request" was. A count is an aggregate over an indexed column; the
  page, with its rows and its joins, still waits for the fold.

Two properties are load-bearing and easy to lose:

- a probe that fails degrades to 0 rather than taking the hub down. A hub that
  refuses to draw because one table was unreachable is worse than a hub with
  one silent badge;
- the counts come from the SAME filters as the pages they describe. A total
  assembled from a different filter is worse than no total at all (ADR-185).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from src.core.local_day import local_day_bounds
from src.domains.notifications.schemas import HubCountsResponse
from src.infrastructure.database.day_tally import DayTally


@asynccontextmanager
async def _fake_session() -> AsyncIterator[MagicMock]:
    """A session the count never really uses: the repository is a double."""
    yield MagicMock()


pytestmark = pytest.mark.unit

_NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
_DAY = (datetime(2026, 12, 18, tzinfo=UTC), datetime(2026, 12, 19, tzinfo=UTC))
_NOTHING = DayTally(total=0, today=0)


def _user() -> MagicMock:
    user = MagicMock()
    user.id = uuid.uuid4()
    return user


async def _counts(today: object = None, **over: object) -> HubCountsResponse:
    """Call the route with every probe stubbed."""
    from src.domains.notifications.hub_counts import HubCounts, HubDayCounts

    defaults: dict[str, object] = {
        "today": today if today is not None else HubDayCounts(),
        "offers": 0,
        "peer_messages": 3,
        "proactive": 7,
        "interests": 2,
        "reminders": 1,
        "scheduled": 4,
        "workboard": 5,
        "weather_alerts": 6,
    }
    defaults.update(over)
    with patch(
        "src.domains.notifications.router.resolve_hub_counts",
        AsyncMock(return_value=HubCounts(**defaults)),  # type: ignore[arg-type]
    ):
        from src.domains.notifications.router import get_hub_counts

        return await get_hub_counts(user=_user())


class TestWhatTheHubPublishes:
    async def test_it_answers_all_five_sections_in_one_payload(self) -> None:
        result = await _counts()

        assert result.peer_messages == 3
        assert result.proactive == 7
        assert result.interests == 2
        assert result.reminders == 1
        assert result.scheduled == 4
        assert result.workboard == 5
        assert result.weather_alerts == 6

    async def test_zero_is_a_real_answer_not_a_missing_one(self) -> None:
        """An empty section must read as empty, never as unknown."""
        result = await _counts(peer_messages=0, proactive=0)

        assert result.peer_messages == 0
        assert result.proactive == 0

    async def test_no_count_is_ever_negative(self) -> None:
        from src.domains.notifications.schemas import HubCountsResponse, HubTodayCounts

        for model in (HubCountsResponse, HubTodayCounts):
            for name, field in model.model_fields.items():
                if name in {"today", "ends_at"}:
                    continue
                assert any(
                    getattr(meta, "ge", None) == 0 for meta in field.metadata
                ), "every count is a cardinality, and a cardinality is >= 0"

    async def test_each_section_publishes_its_day_beside_its_total(self) -> None:
        """The « today » pill (owner request 2026-12-18): one figure per section."""
        from src.domains.notifications.hub_counts import HubDayCounts

        result = await _counts(today=HubDayCounts(proactive=2, reminders=1, sms=None))

        assert result.today.proactive == 2
        assert result.today.reminders == 1
        # Unknown stays unknown: an unread source never reads as « nothing today ».
        assert result.today.sms is None
        assert result.proactive == 7


class TestTheProbesDegradeRatherThanFail:
    async def test_an_unreadable_table_has_no_invented_count(self) -> None:
        """One unreachable table must not blank the whole hub."""
        from src.domains.notifications.hub_counts import _safe_tally

        async def boom() -> DayTally:
            raise RuntimeError("db went away")

        assert await _safe_tally("peer_messages", boom()) is None

    async def test_a_successful_probe_returns_its_value(self) -> None:
        from src.domains.notifications.hub_counts import _safe_tally
        from src.infrastructure.database.day_tally import DayTally

        async def fine() -> DayTally:
            return DayTally(total=12, today=3)

        assert await _safe_tally("reminders", fine()) == DayTally(total=12, today=3)

    async def test_every_probe_runs_on_its_own_session(self) -> None:
        """`AsyncSession` is not safe for concurrent use — one per probe."""
        from pathlib import Path

        source = Path("src/domains/notifications/hub_counts.py").read_text(encoding="utf-8")
        # One context manager per probe that reads a table.
        assert source.count("async with get_db_context()") == 10
        assert "asyncio.gather" in source


class TestADisabledSubsystemIsNotQueried:
    """Gate-keeper (ADR-061): the hub does not render those sections at all.

    Counting them would be two SQL statements per hub load for a badge nobody
    can see — and the section is absent, not empty, so 0 is not even shown.
    """

    async def test_peers_off_returns_zero_without_touching_the_database(self) -> None:
        from src.domains.notifications import hub_counts

        with patch.object(hub_counts.settings, "peers_enabled", False):
            with patch.object(hub_counts, "get_db_context") as db_context:
                assert await hub_counts._peer_messages(uuid.uuid4(), _DAY) == _NOTHING
                db_context.assert_not_called()

    async def test_heartbeat_off_returns_zero_without_touching_the_database(self) -> None:
        from src.domains.notifications import hub_counts

        with patch.object(hub_counts.settings, "heartbeat_enabled", False):
            with patch.object(hub_counts, "get_db_context") as db_context:
                assert await hub_counts._proactive(uuid.uuid4(), _DAY) == _NOTHING
                db_context.assert_not_called()

    async def test_workboard_off_returns_zero_without_touching_the_database(self) -> None:
        from src.domains.notifications import hub_counts

        with patch.object(hub_counts.settings, "workboard_enabled", False):
            with patch.object(hub_counts, "get_db_context") as db_context:
                assert await hub_counts._workboard(uuid.uuid4(), _NOW, _DAY) == _NOTHING
                db_context.assert_not_called()

    async def test_the_workboard_badge_reads_an_aggregate_not_a_page(self) -> None:
        """The badge is read on every dashboard load, and it needs ONE number.

        Asking the section's paged read for it cost a second statement and a
        row nobody looks at, per load, per account.
        """
        from src.domains.notifications import hub_counts

        repository = MagicMock()
        repository.tally_needs_me = AsyncMock(return_value=DayTally(total=7, today=2))
        repository.needs_me = AsyncMock(
            side_effect=AssertionError("the badge must not read a page")
        )
        # The SOURCE module, because the import inside `_workboard` is local and
        # resolves at call time. Never `patch.object(cls, "__new__")`: `__new__`
        # is inherited, so unpatching WRITES `object.__new__` onto the class and
        # every later `WorkboardRepository(db)` in the process raises — invisible
        # under xdist, fatal in the sequential coverage run.
        with patch.object(hub_counts.settings, "workboard_enabled", True):
            with patch.object(hub_counts, "get_db_context", _fake_session):
                with patch(
                    "src.domains.workboard.repository.WorkboardRepository",
                    return_value=repository,
                ):
                    assert await hub_counts._workboard(uuid.uuid4(), _NOW, _DAY) == DayTally(
                        total=7, today=2
                    )
        repository.tally_needs_me.assert_awaited_once()

    async def test_a_section_the_instance_offers_is_still_counted(self) -> None:
        """The guard must not silence an ENABLED subsystem."""
        from src.domains.notifications import hub_counts

        with patch.object(hub_counts.settings, "peers_enabled", True):
            with patch.object(hub_counts, "get_db_context") as db_context:
                db_context.side_effect = RuntimeError("reached the database")
                with pytest.raises(RuntimeError, match="reached the database"):
                    await hub_counts._peer_messages(uuid.uuid4(), _DAY)


class TestTheDayIsThePersons:
    """« Today » is the person's calendar day, never the server's nor UTC's."""

    def test_late_evening_in_the_person_s_zone_is_still_their_today(self) -> None:
        from datetime import date

        from src.domains.notifications.hub_counts import person_day

        user = _user()
        user.timezone = "Pacific/Auckland"
        # 10:30 UTC on the 18th is 23:30 in Auckland: still the 18th there.
        now = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)

        assert person_day(user, now) == local_day_bounds(
            date(2026, 12, 18), ZoneInfo("Pacific/Auckland")
        )

    def test_past_the_person_s_midnight_is_their_next_day_whatever_utc_says(self) -> None:
        from datetime import date

        from src.domains.notifications.hub_counts import person_day

        user = _user()
        user.timezone = "Pacific/Auckland"
        # 11:30 UTC on the 18th is 00:30 on the 19th in Auckland.
        now = datetime(2026, 12, 18, 11, 30, tzinfo=UTC)

        assert person_day(user, now) == local_day_bounds(
            date(2026, 12, 19), ZoneInfo("Pacific/Auckland")
        )

    async def test_the_figures_say_when_their_day_ends(self) -> None:
        """A page left open past midnight must know its « today » became yesterday."""
        from src.domains.notifications import hub_counts

        user = _user()
        user.timezone = "Pacific/Auckland"
        # 09:00 UTC on the 18th is 22:00 in Auckland: the day ends two hours later.
        now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
        probes = {
            name: AsyncMock(return_value=DayTally(total=4, today=1))
            for name in (
                "_peer_messages",
                "_proactive",
                "_interests",
                "_reminders",
                "_scheduled",
                "_offers",
                "_workboard",
                "_discussions",
                "_weather_alerts",
                "_sms",
            )
        }
        with (
            patch.object(hub_counts, "now_utc", return_value=now),
            patch.multiple(hub_counts, **probes),
        ):
            counts = await hub_counts.resolve_hub_counts(user)

        assert counts.today.ends_at == datetime(2026, 12, 18, 11, 0, tzinfo=UTC)
        assert counts.proactive == 4 and counts.today.proactive == 1
        assert counts.sms == 4 and counts.today.sms == 1
