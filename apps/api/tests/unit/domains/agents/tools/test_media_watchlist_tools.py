"""The watch list's tools — the page's doors, as the assistant reads them (lot G, 2026-11-27).

The doors themselves (``media.watchlist`` on PostgreSQL, ``tv_airings`` on the guide)
are proven by the Media domain's own suites. Here the TOOLS are: the list is read whole
up to its page, its total exact and its cut said (ADR-185); where a film airs is read in
the person's country, and « not read » is never « airs nowhere » (ADR-292); keeping a
film reads TMDB only when the list does not hold it yet, within the published ceiling;
taking one out says whether the list held it; a TMDB failure is said by its kind
(ADR-303); acting on one film keeps the list it was picked from.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy.exc import OperationalError

from src.core.constants import MEDIA_TMDB_ID_MAX, MEDIA_WATCHLIST_MAX
from src.domains.agents.constants import AGENT_FILM, CONTEXT_DOMAIN_FILMS
from src.domains.agents.context.manager import ToolContextManager
from src.domains.agents.context.registry import ContextTypeRegistry
from src.domains.agents.data_registry.models import RegistryItemType

# The catalogue loader imports this aggregate at boot, which registers the context types
# (the ``health`` precedent): importing the watch list's manifests alone would not.
from src.domains.agents.media.catalogue_manifests import MEDIA_TOOL_MANIFESTS
from src.domains.agents.media.watchlist_manifests import (
    WATCHLIST_TOOL_MANIFESTS,
    update_watchlist_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import REASON_UNDONE_BY_ONE_CALL
from src.domains.agents.tools import media_watchlist_tools as tools
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.connectors.clients.tmdb_client import (
    REASON_RATE_LIMITED,
    REASON_TRANSPORT,
    TmdbError,
)
from src.domains.media import tv_guide
from src.domains.media.cinema import Film, FilmDetail
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.models import MediaWatchlistItem
from src.domains.media.schemas import TvAiringResponse, TvBroadcastResponse, TvChannelResponse
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.watchlist import WatchlistFull
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

ADDED = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)
#: 19:55 UTC is 20:55 on the clock of the person's guide (France, Germany: UTC+1 in winter).
AIRS = datetime(2026, 11, 28, 19, 55, tzinfo=UTC)
#: Where the doubled guide's days end.
COVERED = datetime(2026, 12, 3, 23, 0, tzinfo=UTC)


@asynccontextmanager
async def _a_session() -> AsyncIterator[object]:
    yield object()


@pytest.fixture(autouse=True)
def _no_real_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """A door a test forgot to double opens no session on a real database."""

    def refuse() -> Any:
        raise AssertionError("a unit test opened a real database session")

    for module in (tools, tv_guide):
        monkeypatch.setattr(module, "get_db_context", refuse)


def _runtime(language: str = "fr", store: InMemoryStore | None = None) -> Any:
    return make_tool_runtime(store=store or InMemoryStore(), language=language)


def _kept(tmdb_id: int) -> MediaWatchlistItem:
    item = MediaWatchlistItem(
        user_id=uuid.UUID(int=1),
        tmdb_id=tmdb_id,
        title=f"Film {tmdb_id}",
        original_title=None,
        release_date=date(2024, 2, 28),
        poster_path="/poster.jpg",
    )
    item.id = uuid.UUID(int=tmdb_id)
    item.created_at = ADDED
    return item


def _airing() -> TvAiringResponse:
    return TvAiringResponse(
        channel=TvChannelResponse(source_id="arte.fr", name="Arte"),
        broadcast=TvBroadcastResponse(
            channel_id="arte.fr",
            start_at=AIRS,
            stop_at=AIRS + timedelta(hours=2),
            title="Film 7",
            genre=TvGenre.MOVIE,
        ),
    )


def _refused(output: UnifiedToolOutput, code: ToolErrorCode) -> None:
    assert output.success is False
    assert output.error_code == code.value


class _Shelf:
    """The list's doors, doubled: what the person keeps, what each call was asked."""

    def __init__(
        self,
        rows: list[MediaWatchlistItem] | None = None,
        *,
        total: int | None = None,
        airings: dict[int, FilmAirings] | None = None,
        detail: FilmDetail | Exception | None = None,
        exact: bool = True,
    ) -> None:
        rows = rows or []
        self.read_page = AsyncMock(return_value=(rows, len(rows) if total is None else total))
        self.airings_of = AsyncMock(
            return_value=GuideAirings(
                films=airings or {},
                covered_until=COVERED,
                # Not exact: a broadcast still waits for its identification.
                undecided_from=None if exact else COVERED,
            )
        )
        self.find_kept = AsyncMock(side_effect=lambda _db, _user, tmdb_id: _held(rows, tmdb_id))
        self.keep_film = AsyncMock(side_effect=lambda _db, _user, snapshot: _kept(snapshot.tmdb_id))
        self.drop_film = AsyncMock(return_value=True)
        self.read_film_detail = (
            AsyncMock(side_effect=detail)
            if isinstance(detail, Exception)
            else AsyncMock(return_value=detail)
        )
        self.load_preferences = AsyncMock(return_value=None)

    def patches(self) -> Any:
        return patch.multiple(
            tools,
            get_db_context=_a_session,
            load_preferences=self.load_preferences,
            read_page=self.read_page,
            airings_of=self.airings_of,
            find_kept=self.find_kept,
            keep_film=self.keep_film,
            drop_film=self.drop_film,
            read_film_detail=self.read_film_detail,
        )


def _held(rows: list[MediaWatchlistItem], tmdb_id: int) -> MediaWatchlistItem | None:
    return next((row for row in rows if row.tmdb_id == tmdb_id), None)


async def _read(shelf: _Shelf, language: str = "fr", runtime: Any = None) -> UnifiedToolOutput:
    with shelf.patches():
        return await tools.get_watchlist_tool.coroutine(runtime=runtime or _runtime(language))


async def _update(
    shelf: _Shelf, tmdb_id: int, keep: bool, language: str = "fr", runtime: Any = None
) -> UnifiedToolOutput:
    with shelf.patches():
        return await tools.update_watchlist_tool.coroutine(
            tmdb_id=tmdb_id, keep=keep, runtime=runtime or _runtime(language)
        )


class TestTheList:
    async def test_each_film_says_where_to_see_it_on_its_guide_s_clock(self) -> None:
        shelf = _Shelf([_kept(7), _kept(8)], airings={7: FilmAirings([_airing()], total=3)})

        output = await _read(shelf, language="de")

        assert shelf.airings_of.await_args.args == ("DE", [7, 8])
        assert shelf.airings_of.await_args.kwargs == {"limit": 1}
        first, second = output.structured_data["films"]
        assert first["next_airing"]["channel"] == "Arte"
        assert (first["next_airing"]["start_local"], first["next_airing"]["zone"]) == (
            "20:55",
            "Europe/Berlin",
        )
        assert first["airings_total"] == 3
        # Read, and aired nowhere: exactly none.
        assert (second["next_airing"], second["airings_total"]) == (None, 0)
        assert first["kept"] is True and first["poster_url"]
        assert set(output.registry_updates) == {"film_7", "film_8"}
        assert all(item.type is RegistryItemType.FILM for item in output.registry_updates.values())

    async def test_the_whole_list_is_read_bounded_by_its_ceiling(self) -> None:
        shelf = _Shelf([_kept(7), _kept(8)])

        output = await _read(shelf)

        # « Is it on my list? » is never a « no » for a film kept long ago.
        assert shelf.read_page.await_args.kwargs == {"offset": 0, "limit": MEDIA_WATCHLIST_MAX}
        assert output.structured_data["total"] == 2
        assert "truncated" not in output.structured_data
        assert "2 films on the watch list" in output.message

    async def test_it_says_where_its_guide_s_days_end_on_the_guide_s_clock(self) -> None:
        output = await _read(_Shelf([_kept(8)]))

        assert output.structured_data["tv_guide_until"] == "2026-12-04T00:00:00+01:00"
        assert output.structured_data["films"][0]["airings_total"] == 0

    async def test_a_guide_still_identifying_its_films_gives_no_count(self) -> None:
        shelf = _Shelf(
            [_kept(7), _kept(8)], airings={7: FilmAirings([_airing()], total=None)}, exact=False
        )

        output = await _read(shelf)

        found, unknown = output.structured_data["films"]
        assert found["next_airing"] is not None and found["airings_total"] is None
        assert (unknown["next_airing"], unknown["airings_total"]) == (None, None)
        assert "still identifying" in output.message

    async def test_a_guide_that_could_not_be_read_is_not_known_never_nowhere(self) -> None:
        shelf = _Shelf([_kept(7)])
        shelf.airings_of.return_value = None

        output = await _read(shelf)

        [film] = output.structured_data["films"]
        assert output.success
        assert (film["next_airing"], film["airings_total"]) == (None, None)
        assert output.structured_data["tv_guide_until"] is None
        assert "not known" in output.message

    async def test_an_empty_list_says_so_and_reads_no_guide(self) -> None:
        shelf = _Shelf()

        output = await _read(shelf)

        assert output.success
        assert output.structured_data["films"] == []
        assert output.structured_data["total"] == 0
        assert "no film" in output.message
        shelf.airings_of.assert_not_awaited()

    async def test_a_list_that_cannot_be_read_is_a_failure_never_an_empty_list(self) -> None:
        shelf = _Shelf()
        shelf.read_page.side_effect = OperationalError("SELECT", {}, Exception("down"))

        output = await _read(shelf)

        assert output.success is False


def _detail(tmdb_id: int) -> FilmDetail:
    return FilmDetail(
        film=Film(
            tmdb_id=tmdb_id,
            title=f"Film {tmdb_id}",
            original_title="Original",
            release_date=date(2025, 3, 5),
            poster_path="/p.jpg",
        )
    )


class TestKeepingAFilm:
    async def test_a_film_already_kept_answers_without_reading_tmdb(self) -> None:
        shelf = _Shelf([_kept(7)])

        output = await _update(shelf, 7, keep=True)

        assert output.success and output.structured_data["kept"] is True
        assert output.structured_data["film"]["tmdb_id"] == 7
        shelf.read_film_detail.assert_not_awaited()
        shelf.keep_film.assert_not_awaited()

    async def test_a_film_is_kept_with_tmdb_s_snapshot_in_the_person_s_country(self) -> None:
        shelf = _Shelf(detail=_detail(9))

        output = await _update(shelf, 9, keep=True, language="de")

        assert shelf.read_film_detail.await_args.args == (9,)
        assert shelf.read_film_detail.await_args.kwargs == {"country_code": "DE", "language": "de"}
        snapshot = shelf.keep_film.await_args.args[2]
        assert (snapshot.tmdb_id, snapshot.title, snapshot.original_title) == (
            9,
            "Film 9",
            "Original",
        )
        assert (snapshot.release_date, snapshot.poster_path) == (date(2025, 3, 5), "/p.jpg")
        assert list(output.registry_updates) == ["film_9"]
        # TMDB's words are data: the header the model reads as LIA's names none of them.
        assert "Film 9" not in output.message
        assert output.structured_data["film"]["title"] == "Film 9"

    async def test_the_answer_claims_nothing_of_where_it_airs(self) -> None:
        output = await _update(_Shelf(detail=_detail(9)), 9, keep=True)

        film = output.structured_data["film"]
        assert (film["next_airing"], film["airings_total"]) == (None, None)

    async def test_a_full_list_is_refused_with_its_ceiling(self) -> None:
        shelf = _Shelf(detail=_detail(9))
        shelf.keep_film.side_effect = WatchlistFull()

        output = await _update(shelf, 9, keep=True)

        _refused(output, ToolErrorCode.CONSTRAINT_VIOLATION)
        assert str(MEDIA_WATCHLIST_MAX) in output.message

    async def test_a_film_tmdb_does_not_know_is_not_found_and_not_kept(self) -> None:
        shelf = _Shelf(detail=None)

        output = await _update(shelf, 9, keep=True)

        _refused(output, ToolErrorCode.NOT_FOUND)
        shelf.keep_film.assert_not_awaited()

    @pytest.mark.parametrize(
        ("failure", "code"),
        [
            (CinemaUnavailable("not_configured"), ToolErrorCode.CONFIGURATION_ERROR),
            (TmdbError(REASON_RATE_LIMITED), ToolErrorCode.RATE_LIMIT_EXCEEDED),
            (TmdbError(REASON_TRANSPORT), ToolErrorCode.EXTERNAL_API_ERROR),
        ],
        ids=["not-set-up", "rate-limited", "no-answer"],
    )
    async def test_a_film_tmdb_cannot_give_is_a_failure_of_its_kind(
        self, failure: Exception, code: ToolErrorCode
    ) -> None:
        shelf = _Shelf(detail=failure)

        output = await _update(shelf, 9, keep=True)

        _refused(output, code)
        shelf.keep_film.assert_not_awaited()

    @pytest.mark.parametrize("tmdb_id", [0, -3, MEDIA_TMDB_ID_MAX + 1])
    async def test_an_id_that_is_no_tmdb_id_is_refused_with_the_rule(self, tmdb_id: int) -> None:
        shelf = _Shelf(detail=_detail(9))

        output = await _update(shelf, tmdb_id, keep=True)

        _refused(output, ToolErrorCode.INVALID_INPUT)
        assert str(MEDIA_TMDB_ID_MAX) in output.message
        shelf.find_kept.assert_not_awaited()


class TestTakingAFilmOut:
    @pytest.mark.parametrize(("held", "said"), [(True, "Taken out"), (False, "did not hold")])
    async def test_it_says_whether_the_list_held_it(self, held: bool, said: str) -> None:
        shelf = _Shelf()
        shelf.drop_film.return_value = held

        output = await _update(shelf, 7, keep=False)

        assert output.success and said in output.message
        assert output.structured_data == {"film": {"tmdb_id": 7}, "kept": False}
        shelf.read_film_detail.assert_not_awaited()


async def _listed(runtime: Any, store: InMemoryStore) -> int:
    config = validate_runtime_config(runtime, "media_watchlist_test")
    assert not isinstance(config, UnifiedToolOutput)
    listed = await ToolContextManager().get_list(
        config.user_id, config.session_id, CONTEXT_DOMAIN_FILMS, store
    )
    return len(listed.items) if listed else 0


class TestTheContextTheyLeave:
    async def test_keeping_a_film_keeps_the_list_it_was_picked_from(self) -> None:
        store = InMemoryStore()
        runtime = _runtime(store=store)
        await _read(_Shelf([_kept(7), _kept(8)]), runtime=runtime)
        assert await _listed(runtime, store) == 2

        await _update(_Shelf(detail=_detail(9)), 9, keep=True, runtime=runtime)

        assert await _listed(runtime, store) == 2


class TestTheirManifests:
    def test_the_act_is_reversible_and_publishes_the_bounds_it_enforces(self) -> None:
        manifest = update_watchlist_catalogue_manifest
        assert manifest.mutation_policy == "reversible"
        assert manifest.mutation_policy_reason == REASON_UNDONE_BY_ONE_CALL
        tmdb_id = next(p for p in manifest.parameters if p.name == "tmdb_id")
        bounds = {constraint.kind: constraint.value for constraint in tmdb_id.constraints}
        assert bounds == {"minimum": 1, "maximum": MEDIA_TMDB_ID_MAX}
        keep = next(p for p in manifest.parameters if p.name == "keep")
        assert (keep.type, keep.required) == ("boolean", True)
        assert str(MEDIA_WATCHLIST_MAX) in manifest.description

    def test_both_belong_to_the_film_agent_its_context_and_the_catalogue(self) -> None:
        for manifest in WATCHLIST_TOOL_MANIFESTS:
            assert (manifest.agent, manifest.context_key) == (AGENT_FILM, CONTEXT_DOMAIN_FILMS)
            assert manifest in MEDIA_TOOL_MANIFESTS
        assert CONTEXT_DOMAIN_FILMS in ContextTypeRegistry.list_all()


class TestTheWrappers:
    """The harness drops MEDIA_ENABLED with the developer's environment: the registry
    smoke test never invokes these two, so their LangChain wrappers are invoked here."""

    @pytest.mark.parametrize(
        ("tool", "args"),
        [
            (tools.get_watchlist_tool, {}),
            (tools.update_watchlist_tool, {"tmdb_id": 603, "keep": True}),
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
