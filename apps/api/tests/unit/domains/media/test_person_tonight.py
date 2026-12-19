"""Tonight for ONE person: the Media section's own door (home card, heartbeat).

What must hold: the operator's switch is read at call time (off: nothing is read); the
person's choices and kept titles are read on a session closed before the guide, the cinema
or the catalogue are asked (ADR-304); a country no longer served is said, never guessed
around; and the door notes no read of the guide — a reader nobody is looking through (a
heartbeat tick) must not keep a guide refreshed for a screen nobody has open.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.media import tv_airings, tv_ingestion
from src.domains.media.person_tonight import NotServed, PersonTonight, read_person_tonight
from src.domains.media.works import WorkRef
from tests.unit.domains.media.tonight_doubles import (
    ARTE,
    NOW,
    broadcast,
    guide,
    install_person_reads,
)

pytestmark = pytest.mark.unit

USER = uuid4()


@pytest.fixture
def evening(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The door's own reads doubled: the switch, the person's choices, their kept titles."""
    return install_person_reads(monkeypatch)


async def _read(language: str = "fr") -> PersonTonight | NotServed:
    return await read_person_tonight(USER, language)


async def test_a_section_switched_off_reads_nothing(evening: dict[str, Any]) -> None:
    evening["enabled"] = False

    assert await _read() is NotServed.SWITCHED_OFF
    assert (evening["sessions"], evening["queries"], evening["stream_asked"]) == ([], [], [])


async def test_a_country_no_longer_served_is_said_and_reads_no_section(
    evening: dict[str, Any],
) -> None:
    evening["preferences"] = SimpleNamespace(country="ZZ", favorite_channels=[])

    assert await _read() is NotServed.COUNTRY
    assert evening["queries"] == [] and evening["stream_asked"] == []


async def test_the_person_s_choices_decide_the_evening_read_after_their_session_closed(
    evening: dict[str, Any],
) -> None:
    kept = [WorkRef(kind="movie", tmdb_id=7), WorkRef(kind="tv", tmdb_id=42)]
    evening["kept"] = kept
    evening["preferences"] = SimpleNamespace(country="FR", favorite_channels=["arte.fr"])
    evening["favorites"] = guide([(ARTE, [broadcast("arte.fr", title="Le film du soir")])])

    tonight = await _read()

    assert isinstance(tonight, PersonTonight)
    assert (tonight.place.code, tonight.place.zone.key) == ("FR", "Europe/Paris")
    assert tonight.now == NOW
    assert [pick.broadcast.title for pick in tonight.picks.broadcasts] == ["Le film du soir"]
    assert tonight.picks.pool == "favorites"
    # The kept titles travel with the picks: the home card asks the airings door for them,
    # and the catalogue prefers them — typed, a series never taken for a film.
    assert tonight.kept_refs == tuple(kept)
    ((code, _language, preferred, _choices),) = evening["stream_asked"]
    assert (code, preferred) == ("FR", tuple(kept))


async def test_a_person_who_never_chose_reads_their_language_s_country(
    evening: dict[str, Any],
) -> None:
    tonight = await _read("de")

    assert isinstance(tonight, PersonTonight)
    assert tonight.place.code == "DE"


async def test_the_door_notes_no_read_of_the_guide(
    evening: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The airings door is the home card's to ask: it is what records that someone looks."""
    airings = AsyncMock()
    noted = AsyncMock()
    monkeypatch.setattr(tv_airings, "airings_of", airings)
    monkeypatch.setattr(tv_ingestion, "note_read_and_refresh", noted)
    evening["kept"] = [WorkRef(kind="movie", tmdb_id=7)]

    assert isinstance(await _read(), PersonTonight)

    airings.assert_not_awaited()
    noted.assert_not_awaited()
