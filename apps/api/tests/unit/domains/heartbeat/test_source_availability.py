"""Every source the panel can switch has an availability probe — 13 of 13.

The probe used to know eight sources; the frontend computed
« unavailable = every source − the connected ones », so Habitudes, Workboard,
Engagements, Anniversaires and Heure de départ read « Non connecté » on every
account — measured 2026-09-11 on an account with an active learned profile.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.domains.heartbeat import source_availability
from src.domains.heartbeat.source_availability import (
    SOURCE_AVAILABILITY_PROBES,
    assert_availability_probes_complete,
    compute_available_sources,
)
from src.domains.heartbeat.source_policy import HEARTBEAT_SOURCE_KEYS

pytestmark = pytest.mark.unit

_MODULE = "src.domains.heartbeat.source_availability"


class TestCompleteness:
    def test_every_published_source_has_a_probe_and_nothing_else(self) -> None:
        assert set(SOURCE_AVAILABILITY_PROBES) == set(HEARTBEAT_SOURCE_KEYS)
        assert_availability_probes_complete()

    def test_the_assert_refuses_a_missing_probe(self, monkeypatch: pytest.MonkeyPatch) -> None:
        trimmed = dict(SOURCE_AVAILABILITY_PROBES)
        trimmed.pop("habits")
        monkeypatch.setattr(source_availability, "SOURCE_AVAILABILITY_PROBES", trimmed)
        with pytest.raises(RuntimeError, match="habits"):
            assert_availability_probes_complete()

    def test_the_assert_refuses_a_probe_for_no_source(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        extended = dict(SOURCE_AVAILABILITY_PROBES)
        extended["ghost"] = SOURCE_AVAILABILITY_PROBES["habits"]
        monkeypatch.setattr(source_availability, "SOURCE_AVAILABILITY_PROBES", extended)
        with pytest.raises(RuntimeError, match="ghost"):
            assert_availability_probes_complete()


def _user(**overrides: Any) -> Any:
    base = {
        "id": uuid.uuid4(),
        "interests_enabled": False,
        "memory_enabled": False,
        "journals_enabled": False,
        "health_metrics_agents_enabled": False,
        "sms_preferences": None,
        "habits_enabled": True,
        "home_location_encrypted": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _settings(**overrides: Any) -> Any:
    base = {
        "journals_enabled": False,
        "health_metrics_enabled": False,
        "habits_enabled": True,
        "open_loops_enabled": True,
        "workboard_enabled": True,
        "heartbeat_departure_enabled": True,
        "google_api_key": "k",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _no_connectors() -> Any:
    repo = MagicMock()
    repo.get_by_user_and_type = AsyncMock(return_value=None)
    return repo


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch) -> set[Any]:
    """The operator's switches, read from the instance: all off unless a test opens one.

    Read from the environment, four probes (Focus, Theatre, Media, News) answered whatever
    the machine running the suite had switched on.
    """
    opened: set[Any] = set()

    async def is_capability_enabled(capability: Any) -> bool:
        return capability in opened

    monkeypatch.setattr(source_availability, "is_capability_enabled", is_capability_enabled)
    return opened


class TestTheFiveSourcesThatWereNeverAvailable:
    async def test_a_learned_profile_makes_habits_available(self) -> None:
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=True)),
        ):
            available = await compute_available_sources(_user(), MagicMock())
        assert "habits" in available

    async def test_habits_needs_the_switch_and_a_profile(self) -> None:
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
        ):
            assert "habits" not in await compute_available_sources(_user(), MagicMock())
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=True)),
        ):
            assert "habits" not in await compute_available_sources(
                _user(habits_enabled=False), MagicMock()
            )

    async def test_workboard_and_open_loops_follow_their_deployment_flags(self) -> None:
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
        ):
            available = await compute_available_sources(_user(), MagicMock())
        assert {"workboard", "open_loops"} <= set(available)
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(
                f"{_MODULE}.settings", _settings(workboard_enabled=False, open_loops_enabled=False)
            ),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
        ):
            available = await compute_available_sources(_user(), MagicMock())
        assert not {"workboard", "open_loops"} & set(available)

    @pytest.mark.parametrize(
        "provider", ["GOOGLE_CONTACTS", "APPLE_CONTACTS", "MICROSOFT_CONTACTS"]
    )
    async def test_birthdays_needs_the_contacts_connector_whichever_provider(
        self, provider: str
    ) -> None:
        """The birthdays are read from the ACTIVE contacts provider, whichever it is."""
        from src.domains.connectors.models import ConnectorType

        repo = MagicMock()

        async def _get(user_id: Any, ct: Any) -> Any:
            if ct == ConnectorType[provider]:
                return SimpleNamespace(status=SimpleNamespace(value="active"))
            return None

        repo.get_by_user_and_type = _get
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=repo),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
        ):
            available = await compute_available_sources(_user(), MagicMock())
        assert "birthdays" in available and "calendar" not in available

    async def test_departure_needs_the_flag_the_key_and_a_calendar(self) -> None:
        from src.domains.connectors.models import CONNECTOR_FUNCTIONAL_CATEGORIES

        calendar_type = next(iter(CONNECTOR_FUNCTIONAL_CATEGORIES["calendar"]))
        repo = MagicMock()

        async def _get(user_id: Any, ct: Any) -> Any:
            if ct == calendar_type:
                return SimpleNamespace(status=SimpleNamespace(value="active"))
            return None

        repo.get_by_user_and_type = _get
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=repo),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
        ):
            available = await compute_available_sources(_user(), MagicMock())
        assert {"calendar", "departure"} <= set(available)
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=repo),
            patch(f"{_MODULE}.settings", _settings(google_api_key="")),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
        ):
            assert "departure" not in await compute_available_sources(_user(), MagicMock())

    async def test_the_order_is_the_published_display_order(self) -> None:
        from src.domains.heartbeat.source_policy import HEARTBEAT_SOURCE_ORDER

        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(f"{_MODULE}.settings", _settings(journals_enabled=True)),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=True)),
        ):
            available = await compute_available_sources(
                _user(memory_enabled=True, journals_enabled=True), MagicMock()
            )
        assert available == [s for s in HEARTBEAT_SOURCE_ORDER if s in available]


class TestMediaAndNewsFollowTheInstanceAndThePerson:
    """A switch that yields nothing for ever is what the panel must never show."""

    async def _available(self, follows: bool = False) -> list[str]:
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=_no_connectors()),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
            patch(f"{_MODULE}.follows_a_source", AsyncMock(return_value=follows)),
        ):
            return await compute_available_sources(_user(), MagicMock())

    async def test_media_follows_the_instances_switch(self, switched_on: set[Any]) -> None:
        from src.domains.feature_switches.registry import PlatformCapability

        assert "media" not in await self._available()

        switched_on.add(PlatformCapability.MEDIA)

        assert "media" in await self._available()

    async def test_news_needs_the_switch_and_a_followed_source(self, switched_on: set[Any]) -> None:
        from src.domains.feature_switches.registry import PlatformCapability

        # A followed source the instance no longer serves: nothing to read from.
        assert "news" not in await self._available(follows=True)

        switched_on.add(PlatformCapability.NEWS)

        # News offered to a person who follows no source: a switch with nothing behind it.
        assert "news" not in await self._available(follows=False)
        assert "news" in await self._available(follows=True)


class TestWeatherIsTheInstancesGoogleWeather:
    """ADR-307: Google Weather is the instance's, so a place and the instance's
    answer decide — no per-account row (OpenWeatherMap retired 2026-11-20)."""

    async def _weather_available(self, repo: Any, *, instance_provides: bool, **user: Any) -> bool:
        with (
            patch(f"{_MODULE}.ConnectorRepository", return_value=repo),
            patch(f"{_MODULE}.settings", _settings()),
            patch(f"{_MODULE}._has_habit_profile", AsyncMock(return_value=False)),
            patch(
                f"{_MODULE}.is_keyless_available", AsyncMock(return_value=instance_provides)
            ) as keyless,
        ):
            available = "weather" in await compute_available_sources(_user(**user), MagicMock())
        self.keyless = keyless
        return available

    async def test_the_instance_default_makes_weather_available(self) -> None:
        assert await self._weather_available(
            _no_connectors(), instance_provides=True, home_location_encrypted="enc"
        )

    async def test_no_place_or_no_provider_means_unavailable(self) -> None:
        assert not await self._weather_available(_no_connectors(), instance_provides=True)
        self.keyless.assert_not_awaited()
        assert not await self._weather_available(
            _no_connectors(), instance_provides=False, home_location_encrypted="enc"
        )
