"""A chosen platform's own catalogue: windows of the source's listing, offers confirmed.

« All » with one platform chosen is not a selection: it is what the platform offers, as the
source lists it, a page of the screen at a time. A window falls where it must in the films
and in the series, keeps only what the regional offers confirm, and says what it set aside.
"""

from datetime import UTC, datetime, timedelta
from itertools import product
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from src.core.constants import (
    MEDIA_CINEMA_OFFSET_MAX,
    MEDIA_STREAM_CATALOGUE_PAGE_SIZE,
    MEDIA_STREAM_CATALOGUE_PAGES_MAX,
)
from src.domains.connectors.clients.tmdb_admission import AdmissionLost
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media import stream_catalogue, stream_service
from src.domains.media.ranked_works import alternate
from src.domains.media.stream_catalogue import (
    CATALOGUE_GENERATION,
    PlatformCatalogue,
    PlatformWindow,
    read_platform_window,
    split_window,
    window_of,
)
from src.domains.media.stream_jobs import BuildState
from src.domains.media.stream_models import (
    Availability,
    GenreRef,
    StreamQuery,
    StreamWork,
    WatchOffer,
)
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.stream_schemas import StreamRefreshRequest
from src.domains.media.stream_service import read_stream, request_stream_refresh
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 2, 18, tzinfo=UTC)
#: Netflix's subscription offer in France, as the platforms' declaration admits it.
NETFLIX = WatchOffer(provider_id=8, monetization="flatrate")
ELSEWHERE = WatchOffer(provider_id=999_999, monetization="flatrate")


def window(**over: object) -> PlatformWindow:
    return PlatformWindow.model_validate(
        {
            "country": "FR",
            "language": "fr",
            "platform": PlatformKey.NETFLIX,
            "offset": 0,
            "limit": 40,
            **over,
        }
    )


@pytest.mark.parametrize(
    ("first", "second"), [(0, 0), (0, 5), (5, 0), (3, 3), (2, 9), (9, 2), (7, 8), (25, 4)]
)
def test_a_window_falls_in_each_list_exactly_where_the_merged_order_puts_it(
    first: int, second: int
) -> None:
    films = [("movie", index) for index in range(first)]
    series = [("tv", index) for index in range(second)]
    merged = alternate(films, series)
    for offset, limit in product(range(first + second + 3), (1, 2, 5, 40)):
        (film_start, film_count), (series_start, series_count) = split_window(
            offset, limit, first, second
        )
        # Reading each list's slice and merging them is the window itself: nothing is
        # skipped, repeated or taken past either list's end.
        shown = merged[offset : offset + limit]
        assert sorted(
            films[film_start : film_start + film_count]
            + series[series_start : series_start + series_count]
        ) == sorted(shown), (first, second, offset, limit)


def test_a_platform_under_all_asks_for_its_catalogue_and_anything_else_for_a_selection() -> None:
    chosen = StreamQuery(country="FR", language="fr", platform=PlatformKey.NETFLIX)
    asked = window_of(chosen, offset=40, limit=20)
    assert asked is not None and (asked.offset, asked.limit, asked.kinds) == (
        40,
        20,
        ("movie", "tv"),
    )
    # No platform, another view, or an origin the source cannot filter: a selection.
    assert window_of(StreamQuery(country="FR", language="fr"), offset=0, limit=20) is None
    for other in ({"view": "recent"}, {"origin": "french"}):
        query = chosen.model_copy(update=other)
        assert window_of(query, offset=0, limit=20) is None
    # A genre belongs to one type: only the types the genres name are read.
    typed = window(genres=(GenreRef(kind="tv", tmdb_id=18),))
    assert typed.kinds == ("tv",)
    assert window(kind="movie").kinds == ("movie",)
    # A window is one identity: the same filters, the same digest; another page, another.
    assert window().digest == window().digest != window(offset=40).digest
    # The same genres named in another order, or twice, are the same window.
    drama, comedy = GenreRef(kind="tv", tmdb_id=18), GenreRef(kind="tv", tmdb_id=35)
    one = window_of(chosen.model_copy(update={"genres": (drama, comedy)}), offset=0, limit=20)
    again = window_of(
        chosen.model_copy(update={"genres": (comedy, drama, drama)}), offset=0, limit=20
    )
    assert one is not None and again is not None and one.digest == again.digest
    # Films asked for with a series genre alone: nothing can match, and the source, asked
    # without a genre, would list every film. That stays the selection's (empty) answer.
    films = chosen.model_copy(update={"kind": "movie", "genres": (drama,)})
    assert window_of(films, offset=0, limit=20) is None


def _client(totals: dict[str, int], *, failing: frozenset[str] = frozenset()) -> Mock:
    """A source listing ``totals`` works of each kind, most popular first, twenty a page."""
    size = MEDIA_STREAM_CATALOGUE_PAGE_SIZE

    async def get_observed(path: str, params: dict[str, str | int]) -> SimpleNamespace:
        kind = path.rsplit("/", 1)[1]
        if kind in failing:
            raise TmdbError("unavailable")
        number = int(params["page"])
        first = (number - 1) * size
        name = "title" if kind == "movie" else "name"
        return SimpleNamespace(
            payload={
                "results": [
                    {"id": index + 1, name: f"{kind} {index + 1}"}
                    for index in range(first, min(first + size, totals[kind]))
                ],
                "total_results": totals[kind],
            },
            observed_at=NOW,
        )

    client = Mock(spec=TmdbClient)
    client.get_observed = AsyncMock(side_effect=get_observed)
    return client


def _offers(
    monkeypatch: pytest.MonkeyPatch, *, elsewhere: frozenset[WorkRef] = frozenset()
) -> AsyncMock:
    async def read(ref: WorkRef, *, country: str, client: TmdbClient) -> Availability:
        return Availability(
            ref=ref,
            country=country,
            observed_at=NOW,
            expires_at=NOW + timedelta(hours=1),
            offers=(ELSEWHERE if ref in elsewhere else NETFLIX,),
        )

    reader = AsyncMock(side_effect=read)
    monkeypatch.setattr(stream_catalogue, "read_availability", reader)
    return reader


async def test_a_window_is_the_source_s_listing_alternated_with_its_exact_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _offers(monkeypatch)
    client = _client({"movie": 130, "tv": 45})

    catalogue = await read_platform_window(window(offset=80, limit=40), client=client)

    # 45 series pair with the first 45 films (positions 0 to 89); then films alone.
    kinds = [work.ref.kind for work in catalogue.works]
    assert kinds[:10] == ["movie", "tv"] * 5 and set(kinds[10:]) == {"movie"}
    assert [work.ref.tmdb_id for work in catalogue.works if work.ref.kind == "tv"] == [
        41,
        42,
        43,
        44,
        45,
    ]
    films = [work.ref.tmdb_id for work in catalogue.works if work.ref.kind == "movie"]
    assert films == list(range(41, 76))
    assert len(catalogue.works) == 40 and catalogue.set_aside == 0
    # The total is the source's, for both types: what the pager counts to.
    assert catalogue.total == 175
    assert catalogue.source == window(offset=80, limit=40).digest
    assert catalogue.is_fresh(NOW + timedelta(minutes=5))
    # The page ages with its earliest dependency: here the offers, read with an hour left.
    assert catalogue.expires_at == NOW + timedelta(hours=1)
    # Every page is asked through the one spelling of « this platform, in this region ».
    asked = client.get_observed.call_args_list[0].args[1]
    assert asked["watch_region"] == "FR" and asked["sort_by"] == "popularity.desc"
    assert asked["with_watch_providers"] and asked["with_watch_monetization_types"]


async def test_a_work_its_offers_do_not_confirm_is_set_aside_and_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gone = frozenset({WorkRef(kind="movie", tmdb_id=2), WorkRef(kind="movie", tmdb_id=5)})
    _offers(monkeypatch, elsewhere=gone)

    catalogue = await read_platform_window(
        window(kind="movie", limit=10), client=_client({"movie": 30, "tv": 0})
    )

    assert [work.ref.tmdb_id for work in catalogue.works] == [1, 3, 4, 6, 7, 8, 9, 10]
    assert catalogue.set_aside == 2 and catalogue.total == 30
    assert all(work.availability is not None for work in catalogue.works)


async def test_one_type_that_cannot_be_read_is_named_and_none_at_all_is_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _offers(monkeypatch)
    partial = await read_platform_window(
        window(limit=10), client=_client({"movie": 30, "tv": 30}, failing=frozenset({"tv"}))
    )
    assert {work.ref.kind for work in partial.works} == {"movie"}
    assert partial.failed_sources == ("netflix:tv",)
    with pytest.raises(TmdbError):
        await read_platform_window(
            window(limit=10),
            client=_client({"movie": 30, "tv": 30}, failing=frozenset({"movie", "tv"})),
        )


@pytest.fixture
def authority(monkeypatch: pytest.MonkeyPatch) -> Mock:
    value = Mock()
    value.enqueue = AsyncMock(
        return_value=BuildState(status="queued", attempt="one", epoch="epoch", updated=0)
    )
    value.state = AsyncMock(return_value=None)
    value.redis = Mock()
    value.redis.set = AsyncMock()
    value.redis.get = AsyncMock(return_value=None)
    monkeypatch.setattr(stream_service, "stream_authority", AsyncMock(return_value=value))
    monkeypatch.setattr(stream_service, "ensure_stream_available", AsyncMock())
    monkeypatch.setattr(stream_service, "kick_drain", Mock())
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=None))
    return value


def _held(source: str, *, at: datetime) -> PlatformCatalogue:
    ref = WorkRef(kind="movie", tmdb_id=1)
    availability = Availability(
        ref=ref,
        country="FR",
        observed_at=at,
        expires_at=at + timedelta(hours=1),
        offers=(NETFLIX,),
    )
    return PlatformCatalogue(
        source=source,
        observed_at=at,
        expires_at=at + timedelta(hours=3),
        works=(StreamWork(ref=ref, title="Film", availability=availability),),
        total=1240,
        set_aside=2,
    )


async def test_a_chosen_platform_is_read_by_a_job_and_never_inside_the_request(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream_service, "read_observation", AsyncMock(return_value=None))
    query = StreamQuery(country="FR", language="fr", platform=PlatformKey.NETFLIX)

    result = await read_stream(query, generation=None, offset=0, limit=40)

    assert result.status == "preparing" and result.page is None
    # The job is named by the window; the window itself is kept for the job to read.
    job = authority.enqueue.call_args.args[0]
    assert job.kind == "platform" and len(job.source) == 64
    assert authority.redis.set.await_count == 1
    assert job.source in authority.redis.set.call_args.args[0]
    # The read names its window: what « check again » reads again.
    assert result.platform_window == job.source

    # A caller that cannot wait for a page's job keeps the published selection: no window,
    # and the generation's own work is what a cold read queues.
    authority.enqueue.reset_mock()
    authority.redis.set.reset_mock()
    bounded = await read_stream(query, generation=None, offset=0, limit=40, bounded=True)
    assert bounded.platform_window is None
    assert authority.enqueue.call_args.args[0].kind == "catalogue"
    authority.redis.set.assert_not_awaited()


async def test_a_window_already_read_is_the_page_with_the_source_s_total(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    query = StreamQuery(country="FR", language="fr", platform=PlatformKey.NETFLIX)
    asked = window_of(query, offset=0, limit=40)
    assert asked is not None

    async def read(key: str, model: type[PlatformCatalogue], **_: object) -> PlatformCatalogue:
        # Read a minute ago: an observation is fresh from its own instant on.
        return _held(asked.digest, at=datetime.now(UTC) - timedelta(minutes=1))

    monkeypatch.setattr(stream_service, "read_observation", AsyncMock(side_effect=read))

    result = await read_stream(query, generation=None, offset=0, limit=40)

    assert result.status == "ready" and result.page is not None
    page = result.page
    assert page.catalogue_exhaustive is True
    assert (page.total, page.set_aside, len(page.items)) == (1240, 2, 1)
    assert page.generation == CATALOGUE_GENERATION
    # Every following page of this fake is already read: nothing is queued for a page on hand.
    authority.enqueue.assert_not_awaited()

    # A later page keeps its place for as long as the reader stays: nothing expires it.
    later = await read_stream(query, generation=page.generation, offset=40, limit=40)
    assert later.status == "ready"
    # A place kept in a SELECTION is no place in a platform's listing: said, never guessed.
    foreign = await read_stream(query, generation="fixed:1", offset=40, limit=40)
    assert (foreign.status, foreign.reason) == ("unavailable", "generation_expired")

    # A new reading asked for by hand shows beside the page it will replace.
    authority.state.return_value = BuildState(status="running", attempt="new", epoch="e", updated=1)
    again = await read_stream(query, generation=None, offset=0, limit=40)
    assert again.status == "preparing" and again.page is not None
    assert again.platform_window == asked.digest


async def test_the_page_after_the_one_being_read_is_prepared_and_never_fails_it(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    query = StreamQuery(country="FR", language="fr", platform=PlatformKey.NETFLIX)

    async def read(
        key: str, model: type[PlatformCatalogue], *, allow_stale: bool = False, **_: object
    ) -> PlatformCatalogue | None:
        # The page asked for is on hand (its key ends with its digest); no other page is.
        if not allow_stale:
            return None
        return _held(key.rsplit(":", 1)[1], at=datetime.now(UTC) - timedelta(minutes=1))

    monkeypatch.setattr(stream_service, "read_observation", AsyncMock(side_effect=read))

    result = await read_stream(query, generation=None, offset=0, limit=40)

    assert result.status == "ready" and result.page is not None
    # The following page is queued under its own name, as a reading nobody asked for by hand.
    job = authority.enqueue.call_args.args[0]
    assert job.kind == "platform" and job.source != result.platform_window
    assert authority.enqueue.call_args.kwargs == {"refresh_completed": True}
    following = [
        PlatformWindow.model_validate_json(call.args[1])
        for call in authority.redis.set.await_args_list
        if job.source in call.args[0]
    ]
    assert [(kept.offset, kept.limit) for kept in following] == [(40, 40)]

    # An authority that refuses the read-ahead never fails the page on screen.
    authority.enqueue.side_effect = AdmissionLost()
    refused = await read_stream(query, generation=None, offset=0, limit=40)
    assert refused.status == "ready" and refused.page is not None

    # At the listing's end (1 240 works) there is no following page to prepare.
    authority.enqueue.reset_mock(side_effect=True)
    last = await read_stream(query, generation=result.page.generation, offset=1200, limit=40)
    assert last.status == "ready"
    authority.enqueue.assert_not_awaited()


async def test_a_listing_longer_than_the_source_serves_says_its_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _offers(monkeypatch)
    served = MEDIA_STREAM_CATALOGUE_PAGE_SIZE * MEDIA_STREAM_CATALOGUE_PAGES_MAX
    reach = min(served, MEDIA_CINEMA_OFFSET_MAX)

    longer = await read_platform_window(
        window(kind="movie", limit=10), client=_client({"movie": served + 345, "tv": 0})
    )
    # The total never promises a page nobody can reach, and the cut is said.
    assert (longer.total, longer.cut) == (reach, True)

    both = await read_platform_window(
        window(limit=10), client=_client({"movie": served - 5, "tv": served - 5})
    )
    assert (both.total, both.cut) == (MEDIA_CINEMA_OFFSET_MAX, True)

    whole = await read_platform_window(
        window(kind="movie", limit=10), client=_client({"movie": 30, "tv": 0})
    )
    assert (whole.total, whole.cut) == (30, False)


async def test_a_page_two_steps_need_is_read_from_the_source_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _offers(monkeypatch)
    client = _client({"movie": 130, "tv": 45})

    await read_platform_window(window(offset=0, limit=40), client=client)

    # The first page of each type says its total AND holds the window's first works.
    assert client.get_observed.await_count == 2


async def test_checking_again_reads_the_window_its_page_named_and_no_other(
    authority: Mock,
) -> None:
    kept = window(offset=40)
    authority.redis.get.return_value = kept.model_dump_json()

    await request_stream_refresh(country="FR", language="fr", window=kept.digest)

    job = authority.enqueue.call_args.args[0]
    assert (job.kind, job.source) == ("platform", kept.digest)
    assert authority.enqueue.call_args.kwargs == {"explicit": True}
    # A window nobody keeps, another reader's region, or a name that is not this window's.
    for held, country in ((None, "FR"), (kept.model_dump_json(), "DE")):
        authority.redis.get.return_value = held
        with pytest.raises(ValueError, match="kept window"):
            await request_stream_refresh(country=country, language="fr", window=kept.digest)
    authority.redis.get.return_value = window(offset=80).model_dump_json()
    with pytest.raises(ValueError, match="kept window"):
        await request_stream_refresh(country="FR", language="fr", window=kept.digest)
    with pytest.raises(ValidationError, match="never both"):
        StreamRefreshRequest(country="FR", generation="fixed:1", window=kept.digest)
