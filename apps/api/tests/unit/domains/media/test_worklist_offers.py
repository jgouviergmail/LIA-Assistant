"""Where the kept works can be watched: bounded, resumable, and honest about what it did not read."""

from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Self

import pytest
from fastapi.testclient import TestClient

from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media import worklist_offers, worklist_router
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.stream_api import kept_offer_response
from src.domains.media.stream_models import Availability, WatchOffer
from src.domains.media.worklist_offers import KeptOffer, read_kept_offers
from src.domains.media.works import WorkRef
from tests.unit.domains.media.test_router import app_for
from tests.unit.domains.media.test_worklist_router import ListDoor, door  # noqa: F401

pytestmark = pytest.mark.unit


def _availability(ref: WorkRef, *offers: WatchOffer, country: str = "FR") -> Availability:
    observed = datetime.now(UTC) - timedelta(minutes=1)
    return Availability(
        ref=ref,
        country=country,
        observed_at=observed,
        expires_at=observed + timedelta(hours=1),
        offers=offers,
    )


class _Source:
    """A fake of the two doors `read_kept_offers` reads: the cache, then the source."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.cached: dict[WorkRef, Availability] = {}
        self.refused: set[WorkRef] = set()
        self.read: list[WorkRef] = []
        self.clients = 0
        self.in_flight = 0
        self.peak = 0
        self.available = True
        source = self

        class Client:
            async def __aenter__(self) -> Self:
                source.clients += 1
                return self

            async def __aexit__(
                self,
                kind: type[BaseException] | None,
                error: BaseException | None,
                trace: TracebackType | None,
            ) -> None:
                source.clients -= 1

        async def available() -> None:
            if not source.available:
                raise CinemaUnavailable("disabled_by_admin")

        async def peek(ref: WorkRef, *, country: str) -> Availability | None:
            return source.cached.get(ref)

        async def read(ref: WorkRef, *, country: str, client: TmdbClient | None) -> Availability:
            assert client is not None and source.clients == 1, "one owned client for the batch"
            source.in_flight += 1
            source.peak = max(source.peak, source.in_flight)
            try:
                source.read.append(ref)
                if ref in source.refused:
                    raise TmdbError("unreadable")
                value = _availability(ref, country=country)
                source.cached[ref] = value
                return value
            finally:
                source.in_flight -= 1

        monkeypatch.setattr(worklist_offers, "ensure_stream_available", available)
        monkeypatch.setattr(worklist_offers, "peek_availability", peek)
        monkeypatch.setattr(worklist_offers, "read_availability", read)
        monkeypatch.setattr(worklist_offers, "TmdbClient", Client)


@pytest.fixture
def source(monkeypatch: pytest.MonkeyPatch) -> _Source:
    return _Source(monkeypatch)


def _refs(count: int) -> list[WorkRef]:
    return [WorkRef(kind="movie" if n % 2 else "tv", tmdb_id=n + 1) for n in range(count)]


async def test_a_fresh_observation_costs_no_source_read(source: _Source) -> None:
    refs = _refs(3)
    for ref in refs:
        source.cached[ref] = _availability(ref)
    offers = await read_kept_offers(refs, country="FR")
    assert [offer.state for offer in offers] == ["known"] * 3
    assert source.read == [] and source.clients == 0


async def test_one_request_reads_a_bounded_share_and_the_next_resumes(source: _Source) -> None:
    refs = _refs(7)
    first = await read_kept_offers(refs, country="FR", reads_max=3, concurrency=2)
    assert [offer.state for offer in first] == ["known"] * 3 + ["pending"] * 4
    assert source.read == refs[:3] and source.peak <= 2 and source.clients == 0
    second = await read_kept_offers(refs, country="FR", reads_max=3, concurrency=2)
    assert [offer.state for offer in second] == ["known"] * 6 + ["pending"]
    assert source.read == refs[:6], "what the first request read is not read again"
    third = await read_kept_offers(refs, country="FR", reads_max=3, concurrency=2)
    assert all(offer.state == "known" for offer in third) and [o.ref for o in third] == refs


async def test_a_refusing_source_says_unknown_never_no_offer(source: _Source) -> None:
    refs = _refs(2)
    source.refused.add(refs[1])
    offers = await read_kept_offers(refs, country="FR")
    assert [offer.state for offer in offers] == ["known", "unknown"]
    assert offers[1].availability is None


async def test_a_switched_off_section_reads_nothing(source: _Source) -> None:
    source.available = False
    with pytest.raises(CinemaUnavailable):
        await read_kept_offers(_refs(1), country="FR")
    assert source.read == []


def test_brands_and_logos_follow_the_one_admission_rule() -> None:
    ref = WorkRef(kind="movie", tmdb_id=42)
    known = kept_offer_response(
        KeptOffer(
            ref=ref,
            state="known",
            availability=_availability(
                ref,
                WatchOffer(provider_id=8, monetization="flatrate", logo_path="/netflix.jpg"),
                # A rental at a declared brand's provider is no subscription: not admitted.
                WatchOffer(provider_id=381, monetization="rent", logo_path="/canal.jpg"),
                WatchOffer(provider_id=999, monetization="flatrate", logo_path="/other.jpg"),
            ),
        )
    )
    assert [offer.platform.value for offer in known.platforms] == ["netflix"]
    assert [logo.provider_id for logo in known.provider_logos] == [8]
    assert known.provider_logos[0].logo_url is not None and known.observed_at is not None
    pending = kept_offer_response(KeptOffer(ref=ref, state="pending"))
    assert pending.platforms == () and pending.provider_logos == () and pending.observed_at is None


def test_the_route_reads_the_owner_list_and_counts_what_is_pending(
    door: ListDoor,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kept = [WorkRef(kind="tv", tmdb_id=42), WorkRef(kind="movie", tmdb_id=7)]
    for ref in kept:
        door.saved[ref] = door.row(ref)
    asked: list[tuple[list[WorkRef], str]] = []

    async def offers(refs: list[WorkRef], *, country: str) -> list[KeptOffer]:
        assert door.sessions == 0, "no session is held across the source reads"
        asked.append((list(refs), country))
        return [
            KeptOffer(ref=refs[0], state="known", availability=_availability(refs[0])),
            KeptOffer(ref=refs[1], state="pending"),
        ]

    monkeypatch.setattr(worklist_router, "read_kept_offers", offers)
    client = TestClient(app_for(guarded=False))
    answer = client.get("/media/watchlist/works/offers?country=FR")
    assert answer.status_code == 200
    body = answer.json()
    assert body["country"] == "FR" and body["pending"] == 1
    assert [item["state"] for item in body["items"]] == ["known", "pending"]
    assert asked == [(kept, "FR")] and door.scopes == ["stream"]
    assert client.get("/media/watchlist/works/offers?country=ZZ").status_code == 422
    assert client.get("/media/watchlist/works/offers?user_id=another").status_code == 422


def test_the_route_says_a_closed_source(
    door: ListDoor,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def closed(refs: list[WorkRef], *, country: str) -> list[KeptOffer]:
        raise CinemaUnavailable("not_configured")

    monkeypatch.setattr(worklist_router, "read_kept_offers", closed)
    client = TestClient(app_for(guarded=False))
    assert client.get("/media/watchlist/works/offers").status_code == 503
