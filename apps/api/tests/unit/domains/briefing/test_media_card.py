"""The Media card of the home (lot I): tonight on the person's screens, nothing summarised.

What must hold: the operator's switch is read at call time (off: not configured, nothing read);
the person's country and favourite channels decide the picks, the section's own picks shown as
they are; the kept films airing tonight come through the ONE airings door, which notes the
person's read of the guide even when they keep nothing; each source says why it has nothing;
the person's choices are read on a session closed before any other read (the guide, TMDB,
the airings door: a pooled connection is never held across them, ADR-304).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.domains.briefing import media_card
from src.domains.briefing.card_content import _has_content
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media import person_tonight
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.schemas import GuideState, TvAiringResponse
from src.domains.media.stream_api import work_response
from src.domains.media.stream_tonight import StreamTonight, StreamTonightPick
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.works import WorkRef
from tests.unit.domains.media.test_stream_selection import _work
from tests.unit.domains.media.tonight_doubles import (
    ARTE,
    DAY,
    NOW,
    TF1,
    broadcast,
    guide,
    install_tonight_reads,
    listing,
)

pytestmark = pytest.mark.unit


async def test_stream_keeps_typed_list_and_preferences_without_feeding_series_to_tv(
    card: dict[str, Any],
) -> None:
    series = WorkRef(kind="tv", tmdb_id=42)
    card["series"] = [series]
    card["kept"] = [42]
    card["preferences"] = SimpleNamespace(
        country="FR", favorite_channels=[], stream_kind="tv", favorite_stream_tv_genres=[18]
    )
    card["stream"] = StreamTonight(
        state="used",
        complete=False,
        picks=(StreamTonightPick(work=work_response(_work(42, "tv")), source="kept"),),
    )
    data = await _fetch()
    assert data.stream == card["stream"]
    assert card["airings_asked"] == [("FR", [42])]
    code, lang, refs, preferences = card["stream_asked"][0]
    assert (code, lang, refs) == ("FR", "fr", (WorkRef(kind="movie", tmdb_id=42), series))
    assert preferences.stream_kind == "tv" and preferences.favorite_stream_tv_genres == [18]


async def test_unread_stream_prevents_an_empty_claim(card: dict[str, Any]) -> None:
    card["main"] = guide([])
    card["cinema"] = listing()
    data = await _fetch()
    assert data.stream.state == "not_prepared"
    assert _has_content(data)


async def test_cached_home_never_serves_expired_stream_picks(
    card: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from src.domains.briefing import section_outcomes
    from src.domains.briefing.schemas import CardSection

    card["stream"] = StreamTonight(
        state="used",
        complete=True,
        fresh_until=NOW,
        picks=(StreamTonightPick(work=work_response(_work(42, "tv")), source="selection"),),
    )
    data = await _fetch()
    raw = CardSection(status="ok", data=data, generated_at=NOW).model_dump_json()
    redis = AsyncMock()
    redis.get.return_value = raw
    monkeypatch.setattr(section_outcomes, "get_redis_cache", AsyncMock(return_value=redis))
    restored = await section_outcomes.read_section("test:stream")
    assert restored is not None and type(restored.data) is type(data)
    assert restored.data.stream.state == "stale" and not restored.data.stream.picks
    assert restored.data.film == data.film
    redis.set.assert_not_called()


USER = uuid4()
COVERED = datetime(2026, 11, 30, tzinfo=UTC)


@pytest.fixture
def card(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The card's doors doubled: the switch, the person's choices, the guide, the airings."""
    held = install_tonight_reads(monkeypatch)
    held.update(
        {
            "enabled": True,
            "preferences": None,
            "kept": [],
            "airings": GuideAirings(films={}, covered_until=COVERED),
            "airings_asked": [],
            "sessions": [],
        }
    )

    def choices_closed() -> None:
        # The person's choices were read on a session closed before the section is read.
        assert held["sessions"] == ["open", "closed"]

    held["on_read"] = choices_closed

    async def enabled(capability: object) -> bool:
        return bool(held["enabled"])

    @asynccontextmanager
    async def a_session() -> AsyncIterator[object]:
        held["sessions"].append("open")
        yield object()
        held["sessions"].append("closed")

    async def load_preferences(db: object, user_id: object) -> object:
        return held["preferences"]

    async def kept_work_refs(db: object, user_id: object) -> list[WorkRef]:
        return [WorkRef(kind="movie", tmdb_id=value) for value in held["kept"]] + held.get(
            "series", []
        )

    async def airings_of(code: str, tmdb_ids: list[int], **asked: Any) -> GuideAirings | None:
        choices_closed()
        held["airings_asked"].append((code, list(tmdb_ids)))
        answer: GuideAirings | None = held["airings"]
        return answer

    # The person's evening is the section's own door's to read (``media/person_tonight``);
    # the airings door, which notes that someone looks at the guide, stays the card's.
    monkeypatch.setattr(person_tonight, "is_capability_enabled", enabled)
    monkeypatch.setattr(person_tonight, "get_db_context", a_session)
    monkeypatch.setattr(person_tonight, "load_preferences", load_preferences)
    monkeypatch.setattr(person_tonight, "kept_work_refs", kept_work_refs)
    monkeypatch.setattr(person_tonight, "now_utc", lambda: NOW)
    monkeypatch.setattr(media_card, "airings_of", airings_of)
    return held


async def _fetch(language: str = "fr") -> Any:
    return await media_card.fetch_media(user_id=USER, language=language)


class TestTheSwitch:
    async def test_a_section_switched_off_reads_nothing(self, card: dict[str, Any]) -> None:
        card["enabled"] = False

        with pytest.raises(ConnectorNotConfiguredError):
            await _fetch()

        assert (card["sessions"], card["queries"], card["airings_asked"]) == ([], [], [])


class TestTonight:
    async def test_a_person_who_never_chose_reads_their_language_s_country(
        self, card: dict[str, Any]
    ) -> None:
        data = await _fetch()

        assert (data.country, data.zone, data.day) == ("FR", "Europe/Paris", DAY)
        assert (data.guide_state, data.pool) == (GuideState.READY, "main")
        assert [(p.channel.source_id, p.broadcast.title) for p in data.broadcasts] == [
            ("tf1.fr", "Show")
        ]
        assert data.cinema_state == "used"
        assert data.film is not None and data.film.tmdb_id == 9
        # No film kept: nothing to look for, yet the guide's read is noted through its door.
        assert (data.kept_state, data.kept, data.kept_found) == ("nothing_kept", [], 0)
        assert card["airings_asked"] == [("FR", [])]

    async def test_the_person_s_favourite_channels_are_read_first(
        self, card: dict[str, Any]
    ) -> None:
        card["preferences"] = SimpleNamespace(country="FR", favorite_channels=["arte.fr"])
        card["favorites"] = guide([(ARTE, [broadcast("arte.fr", title="Mine")])])

        data = await _fetch()

        assert data.pool == "favorites"
        assert [p.broadcast.title for p in data.broadcasts] == ["Mine"]
        assert card["queries"][0].channels == frozenset({"arte.fr"})

    async def test_a_guide_being_prepared_says_so_and_dates_nothing(
        self, card: dict[str, Any]
    ) -> None:
        card["main"] = guide([], state=GuideState.PREPARING)
        card["cinema"] = TmdbError("down", 503)

        data = await _fetch()

        assert (data.guide_state, data.day, data.broadcasts, data.pool) == (
            GuideState.PREPARING,
            None,
            [],
            None,
        )
        assert (data.cinema_state, data.film) == ("unavailable", None)
        # Something must be said: the card is never « nothing tonight ».
        assert _has_content(data) is True

    async def test_an_evening_read_whole_with_nothing_in_it_is_empty(
        self, card: dict[str, Any]
    ) -> None:
        card["main"] = guide([])
        card["cinema"] = listing()

        card["stream"] = StreamTonight(state="empty", complete=True)

        data = await _fetch()

        assert (data.broadcasts, data.film, data.cinema_state) == ([], None, "empty")
        assert _has_content(data) is False

    async def test_a_cinema_the_instance_does_not_serve_says_nothing(
        self, card: dict[str, Any]
    ) -> None:
        card["main"] = guide([])
        card["cinema"] = CinemaUnavailable("no_key")
        card["stream"] = StreamTonight(state="empty", complete=True)

        data = await _fetch()

        # Not a failure to tell every load: the instance does not serve the cinema.
        assert (data.cinema_state, data.film) == ("disabled", None)
        assert _has_content(data) is False


class TestTheKeptFilms:
    async def test_the_kept_films_airing_tonight_are_listed_from_their_door(
        self, card: dict[str, Any]
    ) -> None:
        card["kept"] = [7, 8]
        tonight = TvAiringResponse(channel=TF1, broadcast=broadcast("tf1.fr", title="Kept"))
        card["airings"] = GuideAirings(
            films={7: FilmAirings(airings=[tonight], total=1)}, covered_until=COVERED
        )

        data = await _fetch()

        assert card["airings_asked"] == [("FR", [7, 8])]
        assert (data.kept_state, data.kept_found, data.kept_exact) == ("used", 1, True)
        assert [airing.broadcast.title for airing in data.kept] == ["Kept"]

    async def test_what_a_guide_still_identifying_found_is_said_as_at_least(
        self, card: dict[str, Any]
    ) -> None:
        card["kept"] = [7]
        tonight = TvAiringResponse(channel=TF1, broadcast=broadcast("tf1.fr", title="Kept"))
        card["airings"] = GuideAirings(
            films={7: FilmAirings(airings=[tonight], total=None)},
            covered_until=COVERED,
            undecided_from=NOW,
        )

        data = await _fetch()

        assert (data.kept_state, data.kept_found, data.kept_exact) == ("used", 1, False)

    async def test_a_guide_the_door_could_not_read_is_unavailable_never_empty(
        self, card: dict[str, Any]
    ) -> None:
        card["kept"] = [7]
        card["airings"] = None

        data = await _fetch()

        assert (data.kept_state, data.kept, data.kept_exact) == ("unavailable", [], False)
        assert _has_content(data) is True


class TestACountryNoLongerServed:
    async def test_is_no_card_rather_than_a_guess(self, card: dict[str, Any]) -> None:
        card["preferences"] = SimpleNamespace(country="ZZ", favorite_channels=[])

        with pytest.raises(ConnectorNotConfiguredError):
            await _fetch()

        assert card["queries"] == []
