"""The feed's service: an update registers, a display reads again (ADR-422).

The storage seams (entries, kept answers, preferences, the clock) are in-memory doubles: the
real repository is proven on PostgreSQL (``tests/integration/domains/feed``). What is under test
here is the service's own logic — when an update runs, what a display shows, how a failing,
slow, hidden or withdrawn source reads, and what the register receives.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar
from uuid import UUID, uuid4

import pytest
from prometheus_client import REGISTRY
from pydantic import JsonValue

from src.core.config import settings
from src.core.exceptions import RateLimitError, ResourceNotFoundError
from src.domains.feed import service as service_module
from src.domains.feed.constants import FeedKind
from src.domains.feed.kept import KeptFeed, KeptStoreUnavailable
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.repository import EntryKey, EntryState
from src.domains.feed.schemas import FeedCardDraft, FeedEntryRef
from src.domains.feed.service import FeedService
from src.domains.feed.sources.base import (
    FeedSource,
    LocalSource,
    RemoteSource,
    SourceContext,
    SourceResult,
    capped,
)
from src.domains.users.models import User
from src.infrastructure.utils.shared_flight import SharedFlightResult

pytestmark = pytest.mark.unit

_T0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


@dataclass
class World:
    """Everything the doubles hold, and what the service asked of them."""

    now: datetime = _T0
    preferences: FeedPreferences = field(default_factory=FeedPreferences)
    entries: dict[tuple[UUID, EntryKey], EntryState] = field(default_factory=dict)
    kept: dict[UUID, KeptFeed] = field(default_factory=dict)
    store_down: bool = False
    forced_marks: set[UUID] = field(default_factory=set)
    consultations: list[dict[str, Any]] = field(default_factory=list)


class _Entries:
    def __init__(self, world: World) -> None:
        self.world = world

    async def register(self, user_id: UUID, keys: Sequence[EntryKey], at: datetime) -> None:
        for key in keys:
            self.world.entries.setdefault((user_id, key), EntryState(at, None))

    async def states(self, user_id: UUID, keys: Sequence[EntryKey]) -> dict[EntryKey, EntryState]:
        return {
            key: self.world.entries[(user_id, key)]
            for key in keys
            if (user_id, key) in self.world.entries
        }

    async def dismiss(self, user_id: UUID, ref: FeedEntryRef, at: datetime) -> bool:
        state = self.world.entries.get((user_id, (ref.kind, ref.item_key)))
        if state is None:
            return False
        self.world.entries[(user_id, (ref.kind, ref.item_key))] = EntryState(
            state.added_at, state.dismissed_at or at
        )
        return True

    async def restore(self, user_id: UUID, ref: FeedEntryRef) -> bool:
        state = self.world.entries.get((user_id, (ref.kind, ref.item_key)))
        if state is None:
            return False
        self.world.entries[(user_id, (ref.kind, ref.item_key))] = EntryState(state.added_at, None)
        return True

    async def purge_before(self, user_id: UUID, cutoff: datetime) -> int:
        old = [
            key
            for key, state in self.world.entries.items()
            if key[0] == user_id and state.added_at < cutoff
        ]
        for key in old:
            del self.world.entries[key]
        return len(old)


@asynccontextmanager
async def _a_session() -> AsyncIterator[object]:
    yield object()


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    state = World()

    async def load(_db: object, _user_id: UUID) -> FeedPreferences:
        return state.preferences

    async def read_kept(user_id: UUID) -> KeptFeed | None:
        if state.store_down:
            raise KeptStoreUnavailable
        return state.kept.get(user_id)

    async def write_kept(user_id: UUID, kept: KeptFeed, _ttl: int) -> bool:
        state.kept[user_id] = kept
        return True

    async def forced_too_soon(user_id: UUID, _floor: int) -> bool:
        if user_id in state.forced_marks:
            return True
        state.forced_marks.add(user_id)
        return False

    async def flight(
        _key: str,
        *,
        build: Callable[[], Awaitable[KeptFeed]],
        read_shared: Callable[[], Awaitable[KeptFeed | None]],
        wait_budget_s: float,
    ) -> SharedFlightResult[KeptFeed]:
        return SharedFlightResult(value=await build(), claimed=True, waited=False)

    def record(**kwargs: Any) -> None:
        state.consultations.append(kwargs)

    monkeypatch.setattr(service_module, "get_db_context", _a_session)
    monkeypatch.setattr(service_module, "FeedEntryRepository", lambda _db: _Entries(state))
    monkeypatch.setattr(service_module, "load_feed_preferences", load)
    monkeypatch.setattr(service_module, "read_kept", read_kept)
    monkeypatch.setattr(service_module, "write_kept", write_kept)
    monkeypatch.setattr(service_module, "forced_too_soon", forced_too_soon)
    monkeypatch.setattr(service_module, "run_shared_flight", flight)
    monkeypatch.setattr(service_module, "record_surface_consultations", record)
    monkeypatch.setattr(service_module, "now_utc", lambda: state.now)
    return state


def _draft(kind: FeedKind, key: str) -> FeedCardDraft:
    return FeedCardDraft(kind=kind, item_key=key, title=key)


class _News(LocalSource):
    """A local source whose records the test edits between reads."""

    kind: ClassVar[FeedKind] = FeedKind.NEWS

    def __init__(self, items: list[str], *, offered: bool = True) -> None:
        self.items = items
        self.offered = offered
        self.reads = 0
        self.availability_asks = 0
        self.fail = False
        self.slow = False

    async def available(self, ctx: SourceContext) -> bool:
        self.availability_asks += 1
        return self.offered

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        self.reads += 1
        if self.slow:
            await asyncio.sleep(1)
        if self.fail:
            raise RuntimeError("the source broke")
        drafts = [_draft(self.kind, item) for item in self.items]
        return capped(self.kind, drafts, total=len(drafts), cap=ctx.cap)


class _Sms(_News):
    kind: ClassVar[FeedKind] = FeedKind.SMS


class _Events(RemoteSource):
    """A remote source: its provider is read at an update, its cards drawn from the kept answer."""

    kind: ClassVar[FeedKind] = FeedKind.EVENT

    def __init__(self, items: list[str]) -> None:
        self.items = items
        self.prepares = 0
        self.fail = False

    async def available(self, ctx: SourceContext) -> bool:
        return True

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        self.prepares += 1
        if self.fail:
            raise RuntimeError("the provider refused")
        return list(self.items)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        keys = [str(value) for value in kept] if isinstance(kept, list) else []
        drafts = [_draft(self.kind, key) for key in keys]
        return capped(self.kind, drafts, total=len(drafts), cap=ctx.cap)


def _service(*sources: FeedSource) -> FeedService:
    user = User(id=uuid4(), email="feed@example.test", language="fr", timezone="Europe/Paris")
    return FeedService(user, sources={source.kind: source for source in sources})


def _keys(response_cards: Sequence[Any]) -> set[str]:
    return {card.item_key for card in response_cards}


async def test_the_first_read_runs_an_update_registers_and_shows_its_cards(world: World) -> None:
    news, events = _News(["a1"]), _Events(["e1"])
    feed = await _service(news, events).read()
    assert _keys(feed.cards) == {"a1", "e1"}
    assert events.prepares == 1
    assert feed.built_at == _T0
    assert feed.next_refresh_at == _T0 + timedelta(minutes=world.preferences.refresh_minutes)
    assert {card.added_at for card in feed.cards} == {_T0}


async def test_within_the_interval_no_provider_is_asked_again(world: World) -> None:
    news, events = _News(["a1"]), _Events(["e1"])
    service = _service(news, events)
    await service.read()
    world.now = _T0 + timedelta(minutes=world.preferences.refresh_minutes - 1)
    await service.read()
    assert events.prepares == 1
    assert news.reads == 2  # LIA's own records are read again at every display


async def test_once_the_interval_passed_an_update_runs_and_dates_only_the_new_cards(
    world: World,
) -> None:
    news, events = _News(["a1"]), _Events(["e1"])
    service = _service(news, events)
    await service.read()
    news.items.append("a2")
    world.now = _T0 + timedelta(minutes=world.preferences.refresh_minutes)
    feed = await service.read()
    added = {card.item_key: card.added_at for card in feed.cards}
    assert added["a1"] == _T0
    assert added["a2"] == world.now
    assert events.prepares == 2


async def test_a_card_born_since_the_update_waits_for_the_next_one(world: World) -> None:
    news = _News(["a1"])
    service = _service(news)
    await service.read()
    news.items.append("a2")
    world.now = _T0 + timedelta(minutes=5)
    assert _keys((await service.read()).cards) == {"a1"}


async def test_a_card_whose_item_left_its_source_leaves_at_the_next_display(world: World) -> None:
    news = _News(["a1", "a2"])
    service = _service(news)
    await service.read()
    news.items.remove("a1")
    assert _keys((await service.read()).cards) == {"a2"}


async def test_a_failing_source_reads_as_unavailable_and_the_others_are_served(
    world: World,
) -> None:
    news, events = _News(["a1"]), _Events(["e1"])
    events.fail = True
    feed = await _service(news, events).read()
    totals = {total.kind: total for total in feed.totals}
    assert totals[FeedKind.EVENT].status == "unavailable"
    assert totals[FeedKind.EVENT].total is None
    assert _keys(feed.cards) == {"a1"}


async def test_a_slow_source_reads_as_unavailable(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "feed_source_timeout_seconds", 0.05)
    news = _News(["a1"])
    news.slow = True
    feed = await _service(news, _Sms(["s1"])).read()
    statuses = {total.kind: total.status for total in feed.totals}
    assert statuses == {FeedKind.SMS: "used", FeedKind.NEWS: "unavailable"}


async def test_a_hidden_kind_is_never_asked_anything(world: World) -> None:
    world.preferences = FeedPreferences(hidden_kinds=(FeedKind.NEWS,))
    news = _News(["a1"])
    feed = await _service(news, _Sms(["s1"])).read()
    assert (news.availability_asks, news.reads) == (0, 0)
    assert {total.kind for total in feed.totals} == {FeedKind.SMS}


async def test_a_source_not_offered_brings_neither_card_nor_total(world: World) -> None:
    news = _News(["a1"], offered=False)
    feed = await _service(news, _Sms(["s1"])).read()
    assert news.reads == 0
    assert {total.kind for total in feed.totals} == {FeedKind.SMS}
    assert _keys(feed.cards) == {"s1"}


async def test_a_removal_holds_at_once_and_the_removed_card_can_be_found_and_restored(
    world: World,
) -> None:
    service = _service(_News(["a1", "a2"]))
    await service.read()
    ref = FeedEntryRef(kind=FeedKind.NEWS, item_key="a1")
    await service.dismiss(ref)
    assert _keys((await service.read()).cards) == {"a2"}
    assert _keys((await service.dismissed()).cards) == {"a1"}
    await service.restore(ref)
    assert _keys((await service.read()).cards) == {"a1", "a2"}


async def test_removing_a_card_the_feed_never_met_is_not_found(world: World) -> None:
    with pytest.raises(ResourceNotFoundError):
        await _service(_News([])).dismiss(FeedEntryRef(kind=FeedKind.NEWS, item_key="never"))


async def test_more_cards_than_one_answer_carries_are_cut_and_said(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "feed_response_cards_max", 2)
    feed = await _service(_News(["a1", "a2", "a3"])).read()
    assert len(feed.cards) == 2
    assert feed.cut is True


async def test_with_redis_down_a_display_never_asks_a_provider(world: World) -> None:
    news, events = _News(["a1"]), _Events(["e1"])
    service = _service(news, events)
    await service.read()  # registers a1 and e1
    world.store_down = True
    world.now = _T0 + timedelta(days=1)
    feed = await service.read()
    assert events.prepares == 1
    statuses = {total.kind: total.status for total in feed.totals}
    assert statuses[FeedKind.EVENT] == "unavailable"
    assert _keys(feed.cards) == {"a1"}
    assert feed.built_at is None


async def test_a_forced_refresh_runs_an_update_and_a_second_press_is_refused(world: World) -> None:
    events = _Events(["e1"])
    service = _service(events)
    await service.read()
    await service.refresh()
    assert events.prepares == 2
    with pytest.raises(RateLimitError):
        await service.refresh()
    assert events.prepares == 2


async def test_an_update_files_what_it_read_once_and_a_display_files_nothing(world: World) -> None:
    events = _Events(["e1"])
    events.fail = True
    service = _service(_News(["a1"]), events)
    await service.read()
    await service.read()
    assert len(world.consultations) == 1
    filed = world.consultations[0]
    assert filed["surface"] == "feed"
    assert sorted(filed["opened"]) == ["event", "news"]
    assert filed["failed"] == ["event"]


async def test_the_weather_is_never_filed_by_the_feed(world: World) -> None:
    class _Weather(_Events):
        kind: ClassVar[FeedKind] = FeedKind.WEATHER

    await _service(_News(["a1"]), _Weather(["today"])).read()
    assert world.consultations[0]["opened"] == ["news"]


async def test_a_source_that_cannot_say_whether_it_is_offered_reads_as_unavailable(
    world: World,
) -> None:
    class _Broken(_News):
        async def available(self, ctx: SourceContext) -> bool:
            raise RuntimeError("the switch could not be read")

    broken = _Broken(["a1"])
    feed = await _service(broken, _Sms(["s1"])).read()
    statuses = {total.kind: total.status for total in feed.totals}
    assert statuses == {FeedKind.NEWS: "unavailable", FeedKind.SMS: "used"}
    assert broken.reads == 0
    # Never opened, never filed: the register holds only what was read.
    assert world.consultations[0]["opened"] == ["sms"]


def _sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


async def test_each_update_each_source_answer_and_each_removal_is_counted(world: World) -> None:
    news, events = _News(["a1"]), _Events(["e1"])
    events.fail = True
    service = _service(news, events)
    scheduled = _sample("feed_update_duration_seconds_count", forced="false")
    forced = _sample("feed_update_duration_seconds_count", forced="true")
    unread = _sample("feed_source_status_total", kind="event", status="unavailable")
    used = _sample("feed_source_status_total", kind="news", status="used")
    removed = _sample("feed_dismissals_total", act="dismiss")

    await service.read()
    await service.read()  # a display within the interval runs no update
    await service.refresh()
    await service.dismiss(FeedEntryRef(kind=FeedKind.NEWS, item_key="a1"))

    assert _sample("feed_update_duration_seconds_count", forced="false") == scheduled + 1
    assert _sample("feed_update_duration_seconds_count", forced="true") == forced + 1
    assert _sample("feed_source_status_total", kind="event", status="unavailable") == unread + 2
    assert _sample("feed_source_status_total", kind="news", status="used") == used + 2
    assert _sample("feed_dismissals_total", act="dismiss") == removed + 1


class _Tv(LocalSource):
    """A local source whose records another domain prepares: it asks at an update."""

    kind: ClassVar[FeedKind] = FeedKind.TV

    def __init__(self) -> None:
        self.prepares = 0
        self.fail = False

    async def available(self, ctx: SourceContext) -> bool:
        return True

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        self.prepares += 1
        if self.fail:
            raise RuntimeError("Media could not take the request")
        return None

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        return SourceResult(kind=self.kind, status="empty", total=0, note="preparing")


async def test_an_update_asks_a_local_source_to_prepare_and_keeps_nothing_of_it(
    world: World,
) -> None:
    # The first of the feed and Media's pages to be visited prepares the guide (owner, 2026-12-14).
    tv, events = _Tv(), _Events(["e1"])
    service = _service(tv, events)
    feed = await service.read()

    assert tv.prepares == 1
    assert set(world.kept[service.user.id].answers) == {FeedKind.EVENT}
    assert [total.note for total in feed.totals if total.kind is FeedKind.TV] == ["preparing"]
    # A display within the interval asks nothing of anyone.
    world.now = _T0 + timedelta(minutes=world.preferences.refresh_minutes - 1)
    await service.read()
    assert tv.prepares == 1


async def test_a_local_request_that_fails_changes_no_display(world: World) -> None:
    tv, events = _Tv(), _Events(["e1"])
    tv.fail = True
    feed = await _service(tv, events).read()

    assert tv.prepares == 1
    assert _keys(feed.cards) == {"e1"}
    assert [total.status for total in feed.totals if total.kind is FeedKind.TV] == ["empty"]
