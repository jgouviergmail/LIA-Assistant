"""The feed's weather (ADR-422): today's and tomorrow's days keyed by their role, the warnings
kept or said unread, LIA's alerts beside them."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from src.domains.briefing.schemas import CardStatus, OfficialAlertItem, OfficialAlertsData
from src.domains.briefing.weather_page_schemas import (
    OfficialAlertsPageData,
    OfficialAlertsPageResponse,
    WeatherDaysData,
    WeatherDaysResponse,
    WeatherPageDay,
    WeatherPagePlace,
)
from src.domains.connectors.clients.google_weather_alerts import PublicAlertSeverity
from src.domains.connectors.official_alerts import OfficialAlertsState
from src.domains.feed.constants import SELF_RECORDING_KINDS, FeedKind
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.sources import weather
from src.domains.feed.sources.base import SourceContext, source_context
from src.domains.feed.sources.weather import WeatherSource, WeatherUnreadable
from src.domains.shared.run_cost import RunCost
from src.domains.users.models import User
from src.domains.weather_alerts.models import WeatherAlertFiring

pytestmark = pytest.mark.unit

# 08:00 in Paris on the 14th.
NOW = datetime(2026, 12, 14, 7, tzinfo=UTC)


def _context(now: datetime = NOW) -> SourceContext:
    user = User(email="feed@example.test", hashed_password="x", timezone="Europe/Paris")
    return source_context(user, FeedPreferences(), now)


def _day(iso: str, code: str = "Clear") -> WeatherPageDay:
    return WeatherPageDay(
        date_iso=iso,
        temp_min_c=2.0,
        temp_max_c=9.5,
        condition_code=code,
        description="Ensoleillé",
        precipitation_percent=10,
    )


def _alert(title: str, ends_in_hours: int | None) -> OfficialAlertItem:
    return OfficialAlertItem(
        title=title,
        severity=PublicAlertSeverity.MODERATE,
        event_type="WIND",
        starts_at=NOW,
        ends_at=NOW + timedelta(hours=ends_in_hours) if ends_in_hours is not None else None,
        starts_local="08:00",
        starts_date_iso="2026-12-14",
        in_force=True,
        source_name="Météo-France",
    )


def _install(
    monkeypatch: pytest.MonkeyPatch,
    *,
    days: WeatherDaysResponse,
    alerts: OfficialAlertsPageResponse,
    firings: list[WeatherAlertFiring] | None = None,
) -> None:
    async def read_days(user: User) -> WeatherDaysResponse:
        return days

    async def read_alerts(user: User) -> OfficialAlertsPageResponse:
        return alerts

    class _Repository:
        def __init__(self, db: object) -> None:
            pass

        async def fired_since(
            self, user_id: object, since: datetime, *, limit: int
        ) -> tuple[list[WeatherAlertFiring], int]:
            rows = firings or []
            return rows[:limit], len(rows)

    @asynccontextmanager
    async def session() -> AsyncIterator[None]:
        yield None

    monkeypatch.setattr(weather, "read_weather_days", read_days)
    monkeypatch.setattr(weather, "read_weather_page_alerts", read_alerts)
    monkeypatch.setattr(weather, "WeatherAlertFiringRepository", _Repository)
    monkeypatch.setattr(weather, "get_db_context", session)


def _days(*isos: str, cost: RunCost | None = None) -> WeatherDaysResponse:
    return WeatherDaysResponse(
        status=CardStatus.OK,
        generated_at=NOW,
        cost=cost,
        data=WeatherDaysData(
            place=WeatherPagePlace(lat=48.85, lon=2.35, source="home"),
            days=[_day(iso) for iso in isos],
        ),
    )


def _alerts(
    *alerts: OfficialAlertItem,
    state: OfficialAlertsState = OfficialAlertsState.USED,
    cost: RunCost | None = None,
) -> OfficialAlertsPageResponse:
    return OfficialAlertsPageResponse(
        status=CardStatus.OK,
        generated_at=NOW,
        cost=cost,
        data=OfficialAlertsPageData(
            today_iso="2026-12-14",
            source="home",
            official_alerts=OfficialAlertsData(state=state, alerts=list(alerts)),
        ),
    )


async def test_today_and_tomorrow_are_cards_keyed_by_their_role_and_the_warnings_beside(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    firing = WeatherAlertFiring(
        id=uuid4(), title="Gel cette nuit", severity="moderate", event_at=NOW + timedelta(hours=14)
    )
    _install(
        monkeypatch,
        days=_days("2026-12-14", "2026-12-15", "2026-12-16"),
        alerts=_alerts(_alert("Vent violent", 6), _alert("Déjà levée", -1)),
        firings=[firing],
    )
    kept = await WeatherSource().prepare(_context())

    morning = await WeatherSource().read(_context(), kept)
    keys = [card.item_key for card in morning.cards]
    assert keys[:2] == ["day:2026-12-14:today", "day:2026-12-15:tomorrow"]
    assert keys[2].startswith("official:") and keys[3] == f"lia:{firing.id}"
    assert morning.total == 4  # the lifted warning is no news

    # The same update read again in the afternoon: the same keys, nothing new.
    afternoon = await WeatherSource().read(_context(NOW + timedelta(hours=6)), kept)
    assert [card.item_key for card in afternoon.cards][:2] == keys[:2]
    # A warning's key is a digest: the next update finds the same one.
    again = await WeatherSource().prepare(_context(NOW + timedelta(hours=1)))
    assert (await WeatherSource().read(_context(), again)).cards[2].item_key == keys[2]


async def test_each_card_shows_what_the_read_it_shows_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The days and the warnings are two billed reads: a day's card shows the first, a warning's
    # the second; an alert LIA sent was read from its own records, at no cost.
    days_cost = RunCost(
        tokens_in=0, tokens_out=0, tokens_cache=0, google_requests=1, cost_eur=0.0042
    )
    alerts_cost = RunCost(
        tokens_in=0, tokens_out=0, tokens_cache=0, google_requests=0, cost_eur=0.0
    )
    firing = WeatherAlertFiring(
        id=uuid4(), title="Gel", severity="moderate", event_at=NOW + timedelta(hours=14)
    )
    _install(
        monkeypatch,
        days=_days("2026-12-14", "2026-12-15", cost=days_cost),
        alerts=_alerts(_alert("Vent violent", 6), cost=alerts_cost),
        firings=[firing],
    )
    result = await WeatherSource().read(_context(), await WeatherSource().prepare(_context()))

    by_variant = {card.item_key.split(":")[0]: card.cost for card in result.cards}
    assert [card.cost for card in result.cards[:2]] == [days_cost, days_cost]
    assert by_variant == {"day": days_cost, "official": alerts_cost, "lia": None}


async def test_an_answer_kept_before_costs_were_kept_still_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An update kept before this release holds no cost: its cards read, saying none.
    _install(monkeypatch, days=_days("2026-12-14"), alerts=_alerts())
    kept = await WeatherSource().prepare(_context())
    assert isinstance(kept, dict)
    older = {key: value for key, value in kept.items() if not key.endswith("_cost")}

    result = await WeatherSource().read(_context(), older)
    assert [(card.item_key, card.cost) for card in result.cards] == [("day:2026-12-14:today", None)]


async def test_unread_warnings_say_the_weather_is_partial_and_unread_days_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install(
        monkeypatch,
        days=_days("2026-12-14"),
        alerts=_alerts(state=OfficialAlertsState.UNAVAILABLE),
    )
    result = await WeatherSource().read(_context(), await WeatherSource().prepare(_context()))
    assert [card.item_key for card in result.cards] == ["day:2026-12-14:today"]
    assert result.total is None and result.truncated

    _install(
        monkeypatch,
        days=WeatherDaysResponse(status=CardStatus.ERROR, generated_at=NOW),
        alerts=_alerts(),
    )
    with pytest.raises(WeatherUnreadable):
        await WeatherSource().prepare(_context())


async def test_the_days_and_the_warnings_are_read_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two provider reads an update waits on: one after the other they cost their SUM, the
    # slowest source of the feed on a cold cache (2.4 s measured in dev, 2026-12-19).
    _install(monkeypatch, days=_days("2026-12-14"), alerts=_alerts())
    both_started = asyncio.Event()
    started: list[str] = []

    def meets(name: str, answer: Any) -> Any:
        async def read(user: User) -> Any:
            started.append(name)
            if len(started) == 2:
                both_started.set()
            await both_started.wait()
            return answer

        return read

    monkeypatch.setattr(weather, "read_weather_days", meets("days", _days("2026-12-14")))
    monkeypatch.setattr(weather, "read_weather_page_alerts", meets("alerts", _alerts()))

    async with asyncio.timeout(2):
        kept = await WeatherSource().prepare(_context())

    assert sorted(started) == ["alerts", "days"] and kept is not None


async def test_unreadable_days_stop_the_warnings_read_they_make_useless(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Without its days the weather is not kept at all: its warnings are never awaited.
    _install(monkeypatch, days=_days("2026-12-14"), alerts=_alerts())
    stopped = asyncio.Event()

    async def unread_days(user: User) -> WeatherDaysResponse:
        await asyncio.sleep(0)
        return WeatherDaysResponse(status=CardStatus.ERROR, generated_at=NOW)

    async def endless_alerts(user: User) -> OfficialAlertsPageResponse:
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()
        raise AssertionError("unreachable")

    monkeypatch.setattr(weather, "read_weather_days", unread_days)
    monkeypatch.setattr(weather, "read_weather_page_alerts", endless_alerts)

    async with asyncio.timeout(2):
        with pytest.raises(WeatherUnreadable):
            await WeatherSource().prepare(_context())
    assert stopped.is_set()


def test_the_feed_never_files_the_weather_its_doors_file() -> None:
    assert FeedKind.WEATHER in SELF_RECORDING_KINDS


async def test_a_day_past_is_left_out_of_a_display(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, days=_days("2026-12-14", "2026-12-15"), alerts=_alerts())
    kept: Any = await WeatherSource().prepare(_context())
    next_day = await WeatherSource().read(_context(NOW + timedelta(days=1)), kept)
    assert [card.item_key for card in next_day.cards] == ["day:2026-12-15:tomorrow"]
