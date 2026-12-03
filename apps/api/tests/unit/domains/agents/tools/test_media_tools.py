"""The Media tools — the page's doors, as the assistant reads them (lot F, 2026-11-27).

The doors themselves (``tv_guide``, ``cinema_service``, ``cinema_api``) are proven by
the Media domain's own suites, on PostgreSQL for the guide. Here the TOOLS are: the
person's country is their choice, else their language's, and a country asked for is one
the section serves; a read of the guide is recorded and starts the refresh it is owed;
a source says why it has nothing (a guide being prepared, a country no source serves, a
guide giving no genres, a day it does not cover, TMDB not set up or refusing the key); a
cut keeps whole channels and says how many it showed, and a total is exact or absent
(ADR-185); a value out of bounds is repaired, a value that cannot be read is refused
with the rule, never echoed (ADR-184, ADR-318); reading one item keeps the list the
person picked it from.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langgraph.store.memory import InMemoryStore

from src.core.constants import (
    MEDIA_TOOL_BROADCASTS_MAX,
    MEDIA_TOOL_FILM_SEARCH_MAX,
    MEDIA_TOOL_FILMS_MAX,
)
from src.domains.agents.constants import CONTEXT_DOMAIN_BROADCASTS, CONTEXT_DOMAIN_FILMS
from src.domains.agents.context.manager import ToolContextManager
from src.domains.agents.context.registry import ContextTypeRegistry
from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.media import tool_support
from src.domains.agents.media.catalogue_manifests import MEDIA_TOOL_MANIFESTS
from src.domains.agents.media.wordings import FILM_ORIGIN_DESCRIPTION
from src.domains.agents.tools import media_tools
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.connectors.clients.tmdb_client import (
    REASON_RATE_LIMITED,
    REASON_TRANSPORT,
    REASON_UNAUTHORIZED,
    TmdbError,
)
from src.domains.media import tv_guide
from src.domains.media.cinema import Film, FilmDetail, Person, Trailer
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import CinemaUnavailable, FilmSearch, Genre
from src.domains.media.preferences import effective_views
from src.domains.media.schemas import (
    CinemaFilmResponse,
    CinemaPageResponse,
    CinemaState,
    GuideState,
    SourceAttribution,
    TvAiringResponse,
    TvBroadcastBriefResponse,
    TvBroadcastDetailResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvChannelScheduleResponse,
    TvChannelsResponse,
    TvGuideResponse,
)
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.views import CinemaView, TvView
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

NOW = datetime.now(UTC)
TODAY = NOW.date()
CHANNELS = [
    TvChannelResponse(source_id="france2.fr", name="France 2", rank=2),
    TvChannelResponse(source_id="arte.fr", name="Arte", rank=7),
    TvChannelResponse(source_id="m6.fr", name="M6", rank=6),
]
PUBLISHER = SourceAttribution(name="Guide public", url="https://guide.example.test/")


@asynccontextmanager
async def _a_session() -> AsyncIterator[object]:
    yield object()


@pytest.fixture(autouse=True)
def _no_real_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """A door a test forgot to double opens no session on a real database."""

    def refuse() -> Any:
        raise AssertionError("a unit test opened a real database session")

    for module in (media_tools, tv_guide):
        monkeypatch.setattr(module, "get_db_context", refuse)
    monkeypatch.setattr(
        media_tools, "peek_availability", AsyncMock(return_value=None), raising=False
    )
    monkeypatch.setattr(
        tool_support,
        "read_availability",
        AsyncMock(side_effect=TmdbError(REASON_TRANSPORT)),
        raising=False,
    )


def _runtime(language: str = "fr", store: InMemoryStore | None = None) -> Any:
    return make_tool_runtime(store=store or InMemoryStore(), language=language)


def _broadcasts(channel: str, count: int) -> list[TvBroadcastResponse]:
    start = datetime.combine(TODAY, datetime.min.time(), tzinfo=UTC) + timedelta(hours=5)
    return [
        TvBroadcastResponse(
            channel_id=channel,
            start_at=start + timedelta(minutes=10 * i),
            stop_at=start + timedelta(minutes=10 * (i + 1)),
            title=f"Programme {i}",
            genre=TvGenre.MAGAZINE,
        )
        for i in range(count)
    ]


def _guide(
    *,
    per_channel: Sequence[int] = (3, 3),
    total_channels: int | None = None,
    state: GuideState = GuideState.READY,
    days: list[date] | None = None,
    genres_available: bool = True,
    following: TvBroadcastBriefResponse | None = None,
) -> TvGuideResponse:
    ready = state is GuideState.READY
    schedules = [
        TvChannelScheduleResponse(
            channel=channel,
            broadcasts=_broadcasts(channel.source_id, count),
            following=following,
        )
        for channel, count in zip(CHANNELS, per_channel, strict=False)
    ]
    return TvGuideResponse(
        country="FR",
        zone="Europe/Paris",
        view=TvView.DAY,
        state=state,
        day=TODAY,
        days=[TODAY] if days is None else days,
        window_start=NOW,
        window_end=NOW + timedelta(hours=24),
        now=NOW,
        channels=schedules if ready else [],
        total_channels=(total_channels or len(schedules)) if ready else 0,
        offset=0,
        limit=50,
        genres_available=genres_available,
        source=PUBLISHER,
    )


class _Guide:
    """The guide's doors, doubled; the coroutine the refresh would start is never made."""

    def __init__(self, guide: TvGuideResponse, *, owed_refresh: bool = False) -> None:
        self.read_guide = AsyncMock(return_value=guide)
        self.read_channels = AsyncMock(
            return_value=TvChannelsResponse(
                country="FR", zone="Europe/Paris", state=guide.state, channels=CHANNELS
            )
        )
        self.note_guide_read = AsyncMock(return_value=owed_refresh)
        self.refresh_tv_source = MagicMock(return_value="refresh-started")
        self.safe_fire_and_forget = MagicMock()
        self.load_preferences = AsyncMock(return_value=None)

    def patches(self) -> Any:
        return patch.multiple(
            media_tools,
            get_db_context=_a_session,
            guide_snapshot=_a_session,
            load_preferences=self.load_preferences,
            read_guide=self.read_guide,
            read_channels=self.read_channels,
            note_guide_read=self.note_guide_read,
            refresh_tv_source=self.refresh_tv_source,
            safe_fire_and_forget=self.safe_fire_and_forget,
        )


async def _guide_call(
    doors: _Guide, language: str = "fr", runtime: Any = None, **kwargs: Any
) -> UnifiedToolOutput:
    with doors.patches():
        return await media_tools.get_tv_guide_tool.coroutine(
            runtime=runtime or _runtime(language), **kwargs
        )


def _refused(output: UnifiedToolOutput, code: ToolErrorCode) -> None:
    assert output.success is False
    assert output.error_code == code.value


class TestTheCountry:
    async def test_the_person_s_language_names_their_country_and_view(self) -> None:
        doors = _Guide(_guide())

        output = await _guide_call(doors, language="de")

        query = doors.read_guide.await_args.args[1]
        assert query.country == "DE"
        assert query.view == effective_views(None)[0]
        assert output.success

    async def test_a_country_asked_for_wins_over_the_person_s(self) -> None:
        doors = _Guide(_guide())

        await _guide_call(doors, country=" it ")

        assert doors.read_guide.await_args.args[1].country == "IT"

    @pytest.mark.parametrize("asked", ["UK", "France", "Germany"])
    async def test_a_country_the_section_does_not_serve_is_refused_never_guessed(
        self, asked: str
    ) -> None:
        doors = _Guide(_guide())

        output = await _guide_call(doors, country=asked)

        _refused(output, ToolErrorCode.INVALID_INPUT)
        assert asked not in output.message
        assert "FR" in output.message and "GB" in output.message
        doors.read_guide.assert_not_awaited()

    async def test_the_cinema_refuses_it_the_same_way(self) -> None:
        search = AsyncMock()

        with patch.multiple(media_tools, get_db_context=_a_session, search_films=search):
            output = await media_tools.search_films_tool.coroutine(
                query="Dune", country="UK", runtime=_runtime()
            )

        _refused(output, ToolErrorCode.INVALID_INPUT)
        search.assert_not_awaited()


class TestTheGuide:
    async def test_its_broadcasts_are_filed_and_name_their_guide(self) -> None:
        output = await _guide_call(_Guide(_guide()))

        assert len(output.registry_updates) == 6
        assert all(
            item.type is RegistryItemType.BROADCAST for item in output.registry_updates.values()
        )
        first = output.structured_data["broadcasts"][0]
        assert (first["country"], first["zone"]) == ("FR", "Europe/Paris")
        assert output.structured_data["days"] == [TODAY.isoformat()]
        assert output.structured_data["genres_available"] is True

    async def test_a_read_starts_the_refresh_it_is_owed_and_only_then(self) -> None:
        owed, not_owed = _Guide(_guide(), owed_refresh=True), _Guide(_guide())

        await _guide_call(owed)
        await _guide_call(not_owed)

        owed.refresh_tv_source.assert_called_once_with("FR")
        owed.safe_fire_and_forget.assert_called_once_with("refresh-started")
        not_owed.safe_fire_and_forget.assert_not_called()

    async def test_whole_channels_are_kept_in_the_guide_s_order_and_the_cut_is_said(
        self,
    ) -> None:
        output = await _guide_call(_Guide(_guide(per_channel=(25, 25, 25))))

        data = output.structured_data
        assert len(data["broadcasts"]) == 50
        assert {item["channel"] for item in data["broadcasts"]} == {"France 2", "Arte"}
        assert data["channels_shown"] == 2
        assert data["broadcasts_total"] == 75
        assert data["truncated"] is True
        assert "50 broadcasts on 2 channels" in output.message
        assert "2 of 3 channels shown" in output.message

    async def test_a_first_channel_longer_than_the_bound_is_the_one_cut(self) -> None:
        output = await _guide_call(_Guide(_guide(per_channel=(70, 5))))

        data = output.structured_data
        assert len(data["broadcasts"]) == MEDIA_TOOL_BROADCASTS_MAX
        assert data["channels_shown"] == 1
        assert data["broadcasts_total"] == 75
        assert data["truncated"] is True

    async def test_a_page_of_channels_says_its_total_is_unknown_rather_than_guess(self) -> None:
        data = (await _guide_call(_Guide(_guide(total_channels=90)))).structured_data

        assert data["broadcasts_total"] is None
        assert data["truncated"] is True
        assert data["channels_total"] == 90

    async def test_the_live_view_says_what_follows(self) -> None:
        following = TvBroadcastBriefResponse(
            title="Journal",
            start_at=NOW + timedelta(hours=1),
            stop_at=NOW + timedelta(hours=2),
            genre=TvGenre.NEWS,
        )

        output = await _guide_call(_Guide(_guide(per_channel=(1, 1), following=following)))

        first = output.structured_data["broadcasts"][0]
        assert first["then"]["title"] == "Journal"
        assert first["then"]["start_local"]

    async def test_named_channels_reach_the_read_by_their_ids_and_the_rest_is_counted(
        self,
    ) -> None:
        doors = _Guide(_guide())

        output = await _guide_call(doors, channels=["france2", "TF9"])

        assert doors.read_guide.await_args.args[1].channels == frozenset({"france2.fr"})
        assert output.structured_data["unknown_channels"] == ["TF9"]
        assert "TF9" not in output.message
        assert "1 of the channels asked" in output.message

    async def test_channels_none_of_which_exists_are_refused_without_being_echoed(
        self,
    ) -> None:
        doors = _Guide(_guide())

        output = await _guide_call(doors, channels=["TF9"])

        _refused(output, ToolErrorCode.NOT_FOUND)
        assert "TF9" not in output.message
        doors.read_guide.assert_not_awaited()

    async def test_channels_named_on_a_guide_being_prepared_answer_its_state(self) -> None:
        doors = _Guide(_guide(state=GuideState.PREPARING))

        output = await _guide_call(doors, channels=["TF1"])

        assert output.success
        assert output.structured_data["state"] == "preparing"

    @pytest.mark.parametrize("day", ["tomorrow", (TODAY + timedelta(days=40)).isoformat()])
    async def test_a_day_it_cannot_read_is_refused_with_the_rule(self, day: str) -> None:
        doors = _Guide(_guide())

        output = await _guide_call(doors, day=day)

        _refused(output, ToolErrorCode.INVALID_INPUT)
        assert day not in output.message
        doors.read_guide.assert_not_awaited()

    async def test_a_day_the_guide_does_not_cover_is_said_with_the_days_it_covers(
        self,
    ) -> None:
        covered = [TODAY, TODAY + timedelta(days=1)]
        doors = _Guide(_guide(per_channel=(0, 0), days=covered))

        output = await _guide_call(doors, day=(TODAY + timedelta(days=3)).isoformat())

        _refused(output, ToolErrorCode.INVALID_INPUT)
        assert covered[0].isoformat() in output.message
        assert covered[-1].isoformat() in output.message

    async def test_genres_asked_of_a_guide_that_gives_none_are_refused(self) -> None:
        doors = _Guide(_guide(genres_available=False))

        output = await _guide_call(doors, genres=[TvGenre.MOVIE])

        _refused(output, ToolErrorCode.INVALID_INPUT)
        assert "no genres" in output.message

    async def test_a_guide_being_prepared_says_so_and_files_nothing(self) -> None:
        doors = _Guide(_guide(state=GuideState.PREPARING), owed_refresh=True)

        output = await _guide_call(doors)

        assert output.success
        assert output.structured_data["state"] == "preparing"
        assert not output.registry_updates
        doors.safe_fire_and_forget.assert_called_once()

    async def test_a_country_no_source_serves_says_so(self) -> None:
        output = await _guide_call(_Guide(_guide(state=GuideState.UNAVAILABLE)))

        assert output.structured_data["state"] == "unavailable"
        assert output.message == "No TV guide source serves FR."
        assert not output.registry_updates

    async def test_a_read_that_fails_is_a_failure_never_an_empty_guide(self) -> None:
        doors = _Guide(_guide())
        doors.read_guide.side_effect = RuntimeError("database gone")

        output = await _guide_call(doors)

        assert output.success is False


class TestOneBroadcast:
    @staticmethod
    def _doors(found: TvBroadcastDetailResponse | None) -> Any:
        return patch.multiple(
            media_tools,
            get_db_context=_a_session,
            guide_snapshot=_a_session,
            load_preferences=AsyncMock(return_value=None),
            read_one_broadcast=AsyncMock(return_value=found),
        )

    @staticmethod
    def _found() -> TvBroadcastDetailResponse:
        return TvBroadcastDetailResponse(
            broadcast=_broadcasts("france2.fr", 1)[0],
            channel=CHANNELS[0],
            description="Tout le texte.",
            credits={"director": ["Éric Rochant"]},
            language="fr",
        )

    async def test_it_carries_its_whole_description_its_credits_and_its_guide(self) -> None:
        found = self._found()

        with self._doors(found):
            output = await media_tools.get_tv_broadcast_tool.coroutine(
                channel_id="france2.fr",
                start_at=found.broadcast.start_at.isoformat(),
                runtime=_runtime(),
            )

        payload = output.structured_data["broadcast"]
        assert payload["description"] == "Tout le texte."
        assert payload["credits"] == {"director": ["Éric Rochant"]}
        assert (payload["country"], payload["zone"]) == ("FR", "Europe/Paris")
        assert payload["source_name"]
        assert list(output.registry_updates) == [payload["id"]]

    async def test_a_broadcast_the_guide_has_not_is_not_found(self) -> None:
        with self._doors(None):
            output = await media_tools.get_tv_broadcast_tool.coroutine(
                channel_id="france2.fr", start_at=NOW.isoformat(), runtime=_runtime()
            )

        _refused(output, ToolErrorCode.NOT_FOUND)
        assert "country" in output.message

    @pytest.mark.parametrize("start_at", ["ce soir", "2026-11-27T20:10:00"])
    async def test_an_instant_it_cannot_place_is_refused(self, start_at: str) -> None:
        with self._doors(None):
            output = await media_tools.get_tv_broadcast_tool.coroutine(
                channel_id="france2.fr", start_at=start_at, runtime=_runtime()
            )

        _refused(output, ToolErrorCode.INVALID_INPUT)
        assert start_at not in output.message


def _film(tmdb_id: int = 603, **values: Any) -> Film:
    return Film(tmdb_id=tmdb_id, title=values.pop("title", f"Film {tmdb_id}"), **values)


#: Where the doubled guide's days end.
COVERED = datetime(2026, 12, 3, 23, 0, tzinfo=UTC)


def _film_doors(
    detail: FilmDetail | None,
    airings: dict[int, FilmAirings] | None = None,
    *,
    exact: bool = True,
) -> tuple[Any, AsyncMock]:
    """The doors of one film read whole: TMDB's detail, and where the guide airs it."""
    on_tv = AsyncMock(
        return_value=GuideAirings(
            films=airings or {},
            covered_until=COVERED,
            # Not exact: a broadcast still waits for its identification.
            undecided_from=None if exact else COVERED,
        )
    )
    doors = patch.multiple(
        media_tools,
        get_db_context=_a_session,
        load_preferences=AsyncMock(return_value=None),
        read_film_detail=AsyncMock(return_value=detail),
        airings_of=on_tv,
    )
    return doors, on_tv


def _airing(start: datetime) -> TvAiringResponse:
    return TvAiringResponse(
        channel=TvChannelResponse(source_id="arte.fr", name="Arte"),
        broadcast=TvBroadcastResponse(
            channel_id="arte.fr",
            start_at=start,
            stop_at=start + timedelta(hours=2),
            title="Matrix",
            genre=TvGenre.MOVIE,
        ),
    )


def _page(
    total: int, count: int, state: CinemaState = CinemaState.READY, *, complete: bool = True
) -> CinemaPageResponse:
    return CinemaPageResponse(
        country="FR",
        view=CinemaView.ALL,
        state=state,
        unavailable_reason=None if state is CinemaState.READY else "not_configured",
        items=[CinemaFilmResponse(tmdb_id=i, title=f"Film {i}") for i in range(1, count + 1)],
        total=total,
        limit=count,
        complete=complete,
    )


class TestTheCinema:
    @staticmethod
    def _doors(
        page: CinemaPageResponse | Exception, genres: AsyncMock | None = None
    ) -> tuple[Any, AsyncMock, AsyncMock]:
        read = (
            AsyncMock(side_effect=page)
            if isinstance(page, Exception)
            else AsyncMock(return_value=page)
        )
        named = genres or AsyncMock(
            return_value=(Genre(id=878, name="Science-Fiction"), Genre(id=18, name="Drame"))
        )
        return (
            patch.multiple(
                media_tools,
                get_db_context=_a_session,
                load_preferences=AsyncMock(return_value=None),
                read_cinema_page=read,
                read_genres=named,
            ),
            read,
            named,
        )

    async def test_genres_are_read_by_their_names_and_the_limit_is_repaired(self) -> None:
        doors, read, _named = self._doors(_page(total=42, count=MEDIA_TOOL_FILMS_MAX))

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(
                genres=["science fiction", "drame", "western"], limit=999, runtime=_runtime()
            )

        kwargs = read.await_args.kwargs
        assert kwargs["genre_ids"] == frozenset({878, 18})
        assert kwargs["limit"] == MEDIA_TOOL_FILMS_MAX
        assert kwargs["country_code"] == "FR"
        data = output.structured_data
        assert data["total"] == 42 and data["truncated"] is True
        assert data["unknown_genres"] == ["western"]
        assert "1 of the genres asked" in output.message
        assert "western" not in output.message
        assert all(item.type is RegistryItemType.FILM for item in output.registry_updates.values())

    async def test_genres_none_of_which_tmdb_knows_are_refused_with_its_names(self) -> None:
        doors, read, _named = self._doors(_page(total=1, count=1))

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(
                genres=["western spaghetti"], runtime=_runtime()
            )

        _refused(output, ToolErrorCode.NOT_FOUND)
        assert "Science-Fiction" in output.message
        assert "western spaghetti" not in output.message
        read.assert_not_awaited()

    async def test_an_origin_asked_reaches_the_cinema_and_what_it_could_not_place_is_said(
        self,
    ) -> None:
        page = _page(total=2, count=2).model_copy(
            update={"origin": CinemaOrigin.KR, "origin_unread": 3}
        )
        doors, read, _named = self._doors(page)

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(
                origin=CinemaOrigin.KR, runtime=_runtime()
            )

        assert read.await_args.kwargs["origin"] is CinemaOrigin.KR
        data = output.structured_data
        assert (data["origin"], data["origin_unread"]) == ("kr", 3)
        # Said to the model, never read as « no such film »: the films nobody could place.
        assert "origin of 3 films could not be read" in output.message

    async def test_no_origin_asked_narrows_nothing_and_says_nothing_of_one(self) -> None:
        doors, read, _named = self._doors(_page(total=3, count=3))

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(runtime=_runtime())

        assert read.await_args.kwargs["origin"] is None
        data = output.structured_data
        assert (data["origin"], data["origin_unread"]) == (None, 0)
        assert "origin" not in output.message

    def test_the_planner_and_the_loop_read_the_same_origins(self) -> None:
        """The manifest's choices are the schema's: what one offers the other accepts (ADR-184)."""
        manifest = next(m for m in MEDIA_TOOL_MANIFESTS if m.name == "list_cinema_films_tool")
        declared = next(p for p in manifest.parameters if p.name == "origin")
        offered = [c.value for c in declared.constraints if c.kind == "enum"]
        assert offered == [[origin.value for origin in CinemaOrigin]]
        assert declared.description == FILM_ORIGIN_DESCRIPTION
        # What the loop binds: the tool's call schema, its injected runtime left out.
        schema = media_tools.list_cinema_films_tool.tool_call_schema.model_json_schema()
        accepted = schema["$defs"]["CinemaOrigin"]["enum"]
        assert "origin" in schema["properties"]
        assert accepted == [origin.value for origin in CinemaOrigin]
        # Every code is said with its meaning, so a model names a nationality by its code.
        for origin in CinemaOrigin:
            assert f"{origin.value} = " in FILM_ORIGIN_DESCRIPTION

    async def test_no_genre_asked_reads_no_genre_list(self) -> None:
        failing = AsyncMock(side_effect=TmdbError(REASON_TRANSPORT))
        doors, _read, named = self._doors(_page(total=3, count=3), genres=failing)

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(runtime=_runtime())

        assert output.success
        named.assert_not_awaited()

    async def test_a_listing_tmdb_served_in_part_has_no_exact_total(self) -> None:
        doors, _read, _named = self._doors(_page(total=3, count=3, complete=False))

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(runtime=_runtime())

        data = output.structured_data
        assert data["total"] is None
        assert data["truncated"] is True
        assert data["listing_complete"] is False
        assert "total is unknown" in output.message

    @pytest.mark.parametrize(
        ("failure", "code"),
        [
            (CinemaUnavailable("not_configured"), ToolErrorCode.CONFIGURATION_ERROR),
            (TmdbError(REASON_UNAUTHORIZED, 401), ToolErrorCode.CONFIGURATION_ERROR),
            (TmdbError(REASON_RATE_LIMITED, 429), ToolErrorCode.RATE_LIMIT_EXCEEDED),
            (TmdbError(REASON_TRANSPORT), ToolErrorCode.EXTERNAL_API_ERROR),
        ],
    )
    async def test_a_cinema_it_cannot_read_is_a_failure_of_its_kind(
        self, failure: Exception, code: ToolErrorCode
    ) -> None:
        doors, _read, _named = self._doors(failure)

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(runtime=_runtime())

        _refused(output, code)

    async def test_a_page_that_states_no_tmdb_is_a_configuration_failure(self) -> None:
        doors, _read, _named = self._doors(_page(0, 0, state=CinemaState.UNAVAILABLE))

        with doors:
            output = await media_tools.list_cinema_films_tool.coroutine(runtime=_runtime())

        _refused(output, ToolErrorCode.CONFIGURATION_ERROR)


class TestASearchAndAFilm:
    async def test_offer_failure_keeps_film_metadata_and_is_named(self) -> None:
        doors, _ = _film_doors(FilmDetail(film=_film(603)))
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=603, runtime=_runtime()
            )
        assert output.success
        assert output.structured_data["film"]["availability_unavailable"] is True
        assert output.structured_data["film"]["availability"] is None

    async def test_a_search_keeps_its_bound_and_states_tmdb_s_total(self) -> None:
        found = FilmSearch(films=tuple(_film(i) for i in range(1, 16)), total=118)
        search = AsyncMock(return_value=found)

        with patch.multiple(
            media_tools,
            get_db_context=_a_session,
            load_preferences=AsyncMock(return_value=None),
            search_films=search,
        ):
            output = await media_tools.search_films_tool.coroutine(
                query="Dune", limit=50, runtime=_runtime("en")
            )

        assert search.await_args.kwargs["country_code"] == "GB"
        data = output.structured_data
        assert len(data["films"]) == MEDIA_TOOL_FILM_SEARCH_MAX
        assert data["total"] == 118 and data["truncated"] is True

    @pytest.mark.parametrize("query", ["   ", "x" * 101])
    async def test_a_title_out_of_its_bounds_is_refused(self, query: str) -> None:
        output = await media_tools.search_films_tool.coroutine(query=query, runtime=_runtime())

        _refused(output, ToolErrorCode.INVALID_INPUT)

    async def test_a_film_is_read_whole(self) -> None:
        detail = FilmDetail(
            film=_film(603, title="Matrix", release_date=date(1999, 6, 23)),
            runtime_minutes=136,
            genres=("Action",),
            directors=(Person(name="Lana Wachowski"),),
            cast=(Person(name="Keanu Reeves", role="Neo"),),
            trailer=Trailer(key="vKQi3bBA1y8", kind="Teaser"),
        )

        doors, _on_tv = _film_doors(detail)
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=603, runtime=_runtime()
            )

        film = output.structured_data["film"]
        assert film["runtime_minutes"] == 136
        assert film["cast"] == [{"name": "Keanu Reeves", "role": "Neo"}]
        assert film["trailer_url"] == "https://www.youtube.com/watch?v=vKQi3bBA1y8"
        assert film["trailer_kind"] == "Teaser"
        assert list(output.registry_updates) == ["film_603"]

    async def test_a_film_tmdb_does_not_know_is_not_found(self) -> None:
        doors, on_tv = _film_doors(None)
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=99, runtime=_runtime()
            )

        _refused(output, ToolErrorCode.NOT_FOUND)
        on_tv.assert_not_awaited()

    async def test_a_film_says_where_to_see_it_on_tv_on_its_guide_s_clock(self) -> None:
        start = datetime(2026, 11, 28, 19, 55, tzinfo=UTC)
        doors, on_tv = _film_doors(
            FilmDetail(film=_film(603)), {603: FilmAirings(airings=[_airing(start)], total=3)}
        )
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=603, runtime=_runtime("de")
            )

        film = output.structured_data["film"]
        assert on_tv.await_args.args == ("DE", [603])
        [airing] = film["airings"]
        assert (airing["channel"], airing["start_local"], airing["day_local"]) == (
            "Arte",
            "20:55",
            "2026-11-28",
        )
        assert (airing["zone"], airing["country"]) == ("Europe/Berlin", "DE")
        assert film["airings_total"] == 3

    async def test_a_film_the_guide_airs_nowhere_counts_zero(self) -> None:
        doors, _on_tv = _film_doors(FilmDetail(film=_film(603)), {})
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=603, runtime=_runtime()
            )

        assert (
            output.structured_data["film"]["airings"],
            output.structured_data["film"]["airings_total"],
        ) == ([], 0)

    async def test_a_guide_that_could_not_be_read_is_not_known_never_nowhere(self) -> None:
        doors, on_tv = _film_doors(FilmDetail(film=_film(603)))
        on_tv.return_value = None
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=603, runtime=_runtime()
            )

        assert output.success
        assert output.structured_data["film"]["airings"] == []
        assert output.structured_data["film"]["airings_total"] is None
        assert output.structured_data["film"]["tv_guide_until"] is None
        assert "not known" in output.message

    async def test_a_guide_still_identifying_its_films_gives_no_count(self) -> None:
        doors, _on_tv = _film_doors(FilmDetail(film=_film(603)), {}, exact=False)
        with doors:
            output = await media_tools.get_film_details_tool.coroutine(
                tmdb_id=603, runtime=_runtime()
            )

        film = output.structured_data["film"]
        assert (film["airings"], film["airings_total"]) == ([], None)
        assert "not known" in output.message

    async def test_an_id_that_is_no_tmdb_id_is_refused(self) -> None:
        output = await media_tools.get_film_details_tool.coroutine(tmdb_id=0, runtime=_runtime())

        _refused(output, ToolErrorCode.INVALID_INPUT)


async def _listed(runtime: Any, store: InMemoryStore, domain: str) -> int:
    config = validate_runtime_config(runtime, "media_tools_test")
    assert not isinstance(config, UnifiedToolOutput)
    listed = await ToolContextManager().get_list(config.user_id, config.session_id, domain, store)
    return len(listed.items) if listed else 0


class TestTheContextTheyLeave:
    """« The second one » still means the second of the list after one was read whole.

    The context types are registered with the manifests (the ``health`` precedent), which
    the catalogue loader imports at boot under the same flag as these tools.
    """

    def test_every_tool_saves_into_a_registered_context_type(self) -> None:
        for manifest in MEDIA_TOOL_MANIFESTS:
            assert manifest.context_key in ContextTypeRegistry.list_all(), manifest.name

    async def test_reading_one_broadcast_keeps_the_guide_s_list(self) -> None:
        store = InMemoryStore()
        runtime = _runtime(store=store)
        await _guide_call(_Guide(_guide()), runtime=runtime)
        assert await _listed(runtime, store, CONTEXT_DOMAIN_BROADCASTS) == 6

        found = TestOneBroadcast._found()
        with TestOneBroadcast._doors(found):
            await media_tools.get_tv_broadcast_tool.coroutine(
                channel_id="france2.fr",
                start_at=found.broadcast.start_at.isoformat(),
                runtime=runtime,
            )

        assert await _listed(runtime, store, CONTEXT_DOMAIN_BROADCASTS) == 6

    async def test_reading_one_film_keeps_the_cinema_s_list(self) -> None:
        store = InMemoryStore()
        runtime = _runtime(store=store)
        doors, _read, _named = TestTheCinema._doors(_page(total=5, count=5))
        with doors:
            await media_tools.list_cinema_films_tool.coroutine(runtime=runtime)
        assert await _listed(runtime, store, CONTEXT_DOMAIN_FILMS) == 5

        film_doors, _on_tv = _film_doors(FilmDetail(film=_film(2)))
        with film_doors:
            await media_tools.get_film_details_tool.coroutine(tmdb_id=2, runtime=runtime)

        assert await _listed(runtime, store, CONTEXT_DOMAIN_FILMS) == 5


class TestTheWrappers:
    """The registry smoke test invokes only the families whose flag the test environment
    leaves on, and the harness drops MEDIA_ENABLED with the developer's environment: the
    five LangChain wrappers are invoked here, outside the graph, as that test does."""

    @pytest.mark.parametrize(
        ("tool", "args"),
        [
            (media_tools.get_tv_guide_tool, {}),
            (media_tools.get_tv_broadcast_tool, {"channel_id": "x", "start_at": "x"}),
            (media_tools.list_cinema_films_tool, {}),
            (media_tools.search_films_tool, {"query": "Dune"}),
            (media_tools.get_film_details_tool, {"tmdb_id": 603}),
        ],
        ids=lambda value: getattr(value, "name", ""),
    )
    async def test_a_call_outside_the_graph_is_a_typed_failure(
        self, tool: Any, args: dict[str, Any]
    ) -> None:
        result = await tool.ainvoke(
            args, config={"configurable": {"user_id": "00000000-0000-0000-0000-000000000000"}}
        )

        assert isinstance(result, UnifiedToolOutput)
        assert result.success is False
        assert result.error_code
