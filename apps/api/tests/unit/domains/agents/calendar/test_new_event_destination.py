"""Where a new event goes: settled before its card, from ONE reading of the calendars.

The card names the calendar and a correction may name another one, so what the creation
reads once has to answer both: the calendar the event goes in, and the ones it could go in
instead (ADR-132, amendment 2026-12-25). What nobody can write in is refused before anyone
is asked to confirm it.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.constants import CALENDAR_LIST_PAGE_MAX
from src.domains.agents.calendar.draft_target import (
    AMBIGUOUS_CALENDAR,
    NO_MAIN_CALENDAR,
    READ_ONLY_CALENDAR,
    UNKNOWN_CALENDAR,
    EventDestination,
    new_event_destination,
)
from src.domains.agents.draft_destination import DraftDestination
from src.domains.connectors.clients.calendar_targets import CalendarTargetUnresolvedError
from src.domains.connectors.models import ConnectorType

pytestmark = pytest.mark.unit

_OWNER = uuid4()
_GOOGLE = ConnectorType.GOOGLE_CALENDAR
_PREFERENCE = "src.domains.agents.calendar.draft_target.configured_owner_container"

_MAIN = {
    "id": "me@example.com",
    "summary": "me@example.com",
    "primary": True,
    "accessRole": "owner",
}
_WORK = {"id": "work@group.example.com", "summary": "Work", "accessRole": "owner"}
_CLUB = {
    "id": "club@group.example.com",
    "summary": "Club 2027 (shared)",
    "summaryOverride": "Tennis",
    "accessRole": "writer",
}
_HOLIDAYS = {"id": "holidays@group.example.com", "summary": "Holidays", "accessRole": "reader"}


class _Calendars:
    """An account's calendars, counting how often they are listed."""

    def __init__(self, *items: dict[str, Any], truncated: bool = False) -> None:
        self.list_calendars = AsyncMock(
            return_value={"items": [dict(item) for item in items], "truncated": truncated}
        )


async def _destination(
    client: _Calendars,
    requested: str | None,
    *,
    preferred: str | None = None,
    provider: ConnectorType = _GOOGLE,
) -> EventDestination:
    with patch(_PREFERENCE, AsyncMock(return_value=preferred)):
        return await new_event_destination(client, _OWNER, provider, requested)  # type: ignore[arg-type]


class TestNobodyNamedACalendar:
    @pytest.mark.parametrize("requested", [None, "", "primary"])
    async def test_with_no_preference_it_is_the_main_one(self, requested: str | None) -> None:
        client = _Calendars(_WORK, _MAIN)

        found = await _destination(client, requested)

        assert (found.calendar_id, found.name) == ("me@example.com", "me@example.com")
        client.list_calendars.assert_awaited_once_with(max_results=CALENDAR_LIST_PAGE_MAX)

    @pytest.mark.parametrize(
        "preferred", ["Work", "work ", "work@group.example.com"], ids=["exact", "loose", "id"]
    )
    async def test_the_settings_one_is_taken_whatever_its_case(self, preferred: str) -> None:
        client = _Calendars(_MAIN, _WORK)

        found = await _destination(client, None, preferred=preferred)

        assert (found.calendar_id, found.name) == ("work@group.example.com", "Work")
        assert client.list_calendars.await_count == 1

    @pytest.mark.parametrize(
        "preferred", ["Gone", "Holidays"], ids=["no longer there", "only read"]
    )
    async def test_a_preference_nothing_can_be_written_in_gives_way_to_the_main_one(
        self, preferred: str
    ) -> None:
        """The card names where the event goes: the person sees it is not the one they set."""
        found = await _destination(_Calendars(_MAIN, _WORK, _HOLIDAYS), None, preferred=preferred)

        assert found.calendar_id == "me@example.com"

    @pytest.mark.parametrize(
        "items", [(_WORK,), (_MAIN, {**_WORK, "primary": True})], ids=["none", "two"]
    )
    async def test_an_account_whose_main_calendar_cannot_be_told_is_asked_for_its_exact_id(
        self, items: tuple[dict[str, Any], ...]
    ) -> None:
        with pytest.raises(CalendarTargetUnresolvedError) as refused:
            await _destination(_Calendars(*items), None)

        assert str(refused.value) == NO_MAIN_CALENDAR

    async def test_a_calendar_its_provider_does_not_name_is_shown_by_its_address(self) -> None:
        unnamed = {key: value for key, value in _MAIN.items() if key != "summary"}

        found = await _destination(_Calendars(unnamed, _WORK), None)

        assert (found.calendar_id, found.name) == ("me@example.com", "me@example.com")

    async def test_a_listing_nothing_can_be_read_of_is_no_empty_account(self) -> None:
        client = _Calendars()
        client.list_calendars.return_value = {"items": None}

        with pytest.raises(CalendarTargetUnresolvedError):
            await _destination(client, None)

    async def test_the_preference_is_read_before_the_provider_is_asked(self) -> None:
        """Its session is closed by then: nothing is held across a network call (ADR-304)."""
        order: list[str] = []
        client = _Calendars(_MAIN)

        async def preference(*_asked: Any, **_named: Any) -> None:
            order.append("preference")

        async def listing(**_asked: Any) -> dict[str, Any]:
            order.append("provider")
            return {"items": [_MAIN]}

        client.list_calendars = AsyncMock(side_effect=listing)
        with patch(_PREFERENCE, preference):
            await new_event_destination(client, _OWNER, _GOOGLE, None)  # type: ignore[arg-type]

        assert order == ["preference", "provider"]


class TestACalendarWasNamed:
    @pytest.mark.parametrize(
        ("requested", "calendar_id", "name"),
        [
            ("work@group.example.com", "work@group.example.com", "Work"),
            ("Work", "work@group.example.com", "Work"),
            (" WORK", "work@group.example.com", "Work"),
            ("Tennis", "club@group.example.com", "Tennis"),
            ("club 2027 (shared)", "club@group.example.com", "Tennis"),
        ],
        ids=["id", "exact", "loose", "the person's own name for it", "the name it was shared with"],
    )
    async def test_it_is_found_by_its_id_or_by_either_of_its_names(
        self, requested: str, calendar_id: str, name: str
    ) -> None:
        client = _Calendars(_MAIN, _WORK, _CLUB)

        found = await _destination(client, requested, preferred="never read")

        assert (found.calendar_id, found.name) == (calendar_id, name)
        assert client.list_calendars.await_count == 1

    async def test_the_settings_are_not_read_for_a_calendar_that_was_named(self) -> None:
        with patch(_PREFERENCE, AsyncMock(side_effect=AssertionError("not asked"))):
            found = await new_event_destination(
                _Calendars(_MAIN, _WORK),  # type: ignore[arg-type]
                _OWNER,
                _GOOGLE,
                "Work",
            )

        assert found.calendar_id == "work@group.example.com"

    @pytest.mark.parametrize(
        ("items", "requested", "refusal"),
        [
            ((_MAIN, _WORK), "Travail", UNKNOWN_CALENDAR),
            ((_MAIN, _WORK, {**_WORK, "id": "other@example.com"}), "Work", AMBIGUOUS_CALENDAR),
            ((_MAIN, _HOLIDAYS), "Holidays", READ_ONLY_CALENDAR),
            ((_MAIN, _HOLIDAYS), "holidays@group.example.com", READ_ONLY_CALENDAR),
        ],
        ids=["unknown", "two of that name", "only read", "only read, by its id"],
    )
    async def test_what_cannot_hold_the_event_is_refused_before_any_card(
        self, items: tuple[dict[str, Any], ...], requested: str, refusal: str
    ) -> None:
        with pytest.raises(CalendarTargetUnresolvedError) as refused:
            await _destination(_Calendars(*items), requested)

        assert str(refused.value) == refusal
        assert requested not in refusal, "no value the person wrote is echoed (ADR-256)"

    async def test_of_two_of_that_name_the_one_that_can_be_written_in_is_meant(self) -> None:
        read_only = {**_WORK, "id": "theirs@example.com", "accessRole": "reader"}

        found = await _destination(_Calendars(_MAIN, read_only, _WORK), "Work")

        assert found.calendar_id == "work@group.example.com"

    async def test_the_exact_name_wins_over_one_that_differs_by_its_case(self) -> None:
        lower = {**_WORK, "id": "lower@example.com", "summary": "work"}

        found = await _destination(_Calendars(_MAIN, lower, _WORK), "Work")

        assert found.calendar_id == "work@group.example.com"

    async def test_an_address_the_listing_does_not_hold_is_passed_as_it_is(self) -> None:
        """A person may write in a calendar they took out of their list."""
        found = await _destination(_Calendars(_MAIN, _WORK), "unlisted@group.example.com")

        assert (found.calendar_id, found.name) == ("unlisted@group.example.com",) * 2

    @pytest.mark.parametrize("requested", ["AAMkOpaque", "someone@example.com"])
    async def test_a_provider_that_lists_them_all_holds_no_other(self, requested: str) -> None:
        """Graph lists every calendar of the account: what it does not list is nobody's."""
        with pytest.raises(CalendarTargetUnresolvedError) as refused:
            await _destination(
                _Calendars(_MAIN), requested, provider=ConnectorType.MICROSOFT_CALENDAR
            )

        assert str(refused.value) == UNKNOWN_CALENDAR

    async def test_past_a_cut_listing_nobody_can_say_it_does_not_exist(self) -> None:
        found = await _destination(
            _Calendars(_MAIN, truncated=True),
            "AAMkOpaque",
            provider=ConnectorType.MICROSOFT_CALENDAR,
        )

        assert found.calendar_id == "AAMkOpaque"


class TestWhatACorrectionMayName:
    async def test_every_calendar_that_can_be_written_in_and_the_main_one_said(self) -> None:
        found = await _destination(_Calendars(_WORK, _MAIN, _HOLIDAYS, _CLUB), None)

        assert found.choices == (
            DraftDestination(id="work@group.example.com", name="Work"),
            DraftDestination(id="me@example.com", name="me@example.com", main=True),
            DraftDestination(id="club@group.example.com", name="Tennis"),
        )

    async def test_a_calendar_with_no_id_or_no_name_is_no_choice(self) -> None:
        nameless = {"id": "nameless@example.com", "accessRole": "owner"}

        found = await _destination(_Calendars(_MAIN, {"summary": "No id"}, nameless), None)

        assert [choice.id for choice in found.choices] == ["me@example.com"]


class TestAnAppleAccount:
    """Its listing publishes no role, and marks its first calendar as the main one."""

    _HOME = {"id": "https://caldav.example.com/home/", "summary": "Home", "primary": True}
    _FAMILY = {"id": "https://caldav.example.com/family/", "summary": "Family", "primary": False}

    @pytest.mark.parametrize(
        ("requested", "expected"),
        [(None, _HOME["id"]), ("family", _FAMILY["id"]), (_FAMILY["id"], _FAMILY["id"])],
        ids=["none named", "by its name", "by its address"],
    )
    async def test_the_event_goes_to_a_durable_address(
        self, requested: str | None, expected: str
    ) -> None:
        found = await _destination(
            _Calendars(self._HOME, self._FAMILY),
            requested,
            provider=ConnectorType.APPLE_CALENDAR,
        )

        assert found.calendar_id == expected
        assert [choice.name for choice in found.choices] == ["Home", "Family"]

    async def test_an_address_the_account_does_not_hold_is_refused_before_the_card(self) -> None:
        """The client would only find out once the event was confirmed."""
        with pytest.raises(CalendarTargetUnresolvedError) as refused:
            await _destination(
                _Calendars(self._HOME),
                "https://caldav.example.com/someone-else/",
                provider=ConnectorType.APPLE_CALENDAR,
            )

        assert str(refused.value) == UNKNOWN_CALENDAR

    async def test_an_unknown_name_is_never_taken_for_an_address(self) -> None:
        """Even past a cut listing: a CalDAV address is a URL, and a name is not one."""
        with pytest.raises(CalendarTargetUnresolvedError):
            await _destination(
                _Calendars(self._HOME, truncated=True),
                "Family",
                provider=ConnectorType.APPLE_CALENDAR,
            )
