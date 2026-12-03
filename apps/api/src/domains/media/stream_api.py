"""One projection of Stream facts into safe, native API image paths."""

from datetime import datetime

from src.core.constants import (
    MEDIA_STREAM_POLL_RETRY_SECONDS,
    MEDIA_TMDB_BACKDROP_SIZE,
    MEDIA_TMDB_POSTER_SIZE,
    MEDIA_TMDB_PROFILE_SIZE,
)
from src.domains.media.cinema import Person
from src.domains.media.models import MediaWatchlistItem
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import StreamWork
from src.domains.media.stream_platforms import admitted_platforms
from src.domains.media.stream_reads import StreamRead
from src.domains.media.stream_schemas import (
    ProviderLogo,
    StreamDetailResponse,
    StreamPersonResponse,
    StreamReadResponse,
    StreamSearchResponse,
    StreamWorkResponse,
    WorklistItemResponse,
    WorklistOfferResponse,
)
from src.domains.media.stream_title_jobs import TitleSearchRead
from src.domains.media.urls import tmdb_image_url
from src.domains.media.worklist_offers import KeptOffer
from src.domains.media.works import WorkRef


def work_response(work: StreamWork) -> StreamWorkResponse:
    """Keep every original fact/deadline; project images through the established proxy."""
    availability = work.availability
    logos = (
        {offer.provider_id: offer.logo_path for offer in availability.offers}
        if availability
        else {}
    )
    return StreamWorkResponse.model_validate(
        {
            **work.model_dump(),
            "poster_url": tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, work.poster_path),
            "backdrop_url": tmdb_image_url(MEDIA_TMDB_BACKDROP_SIZE, work.backdrop_path),
            "provider_logos": tuple(
                ProviderLogo(
                    provider_id=identifier, logo_url=tmdb_image_url(MEDIA_TMDB_PROFILE_SIZE, path)
                )
                for identifier, path in logos.items()
            ),
            "platforms": admitted_platforms(work.ref, availability) if availability else (),
        }
    )


def read_response(read: StreamRead) -> StreamReadResponse:
    """Projection does not reset a source timestamp or change a preparation verdict."""
    page = read.page
    return StreamReadResponse.model_validate(
        {
            **read.model_dump(exclude={"page"}),
            "page": (
                {
                    **page.model_dump(exclude={"items"}),
                    "items": [
                        {"work": work_response(item.work), "platforms": item.platforms}
                        for item in page.items
                    ],
                }
                if page
                else None
            ),
        }
    )


def _person(person: Person) -> StreamPersonResponse:
    return StreamPersonResponse.model_validate(
        {
            **person.model_dump(),
            "photo_url": tmdb_image_url(MEDIA_TMDB_PROFILE_SIZE, person.profile_path),
        }
    )


def detail_response(detail: WorkDetail, *, now: datetime) -> StreamDetailResponse:
    """Metadata pictures and offers share the public projection, not their cache lifetime."""
    return StreamDetailResponse.model_validate(
        {
            **detail.model_dump(exclude={"work", "cast", "directors", "producers", "creators"}),
            "work": work_response(detail.work),
            "server_now": now,
            "cast": tuple(map(_person, detail.cast)),
            "directors": tuple(map(_person, detail.directors)),
            "producers": tuple(map(_person, detail.producers)),
            "creators": tuple(map(_person, detail.creators)),
        }
    )


def search_response(read: TitleSearchRead, *, now: datetime) -> StreamSearchResponse:
    """A failed offer lookup stays unknown, and a terminal job has no polling request."""
    result = read.result
    return StreamSearchResponse.model_validate(
        {
            **read.model_dump(exclude={"result"}),
            "server_now": now,
            "retry_after_seconds": (
                MEDIA_STREAM_POLL_RETRY_SECONDS
                if read.state.status in ("queued", "running")
                else None
            ),
            "result": (
                {
                    **result.model_dump(exclude={"works"}),
                    "works": tuple(map(work_response, result.works)),
                }
                if result
                else None
            ),
        }
    )


def kept_offer_response(offer: KeptOffer) -> WorklistOfferResponse:
    """A kept work's brands come from the same admission rule as a catalogue card's."""
    availability = offer.availability
    platforms = admitted_platforms(offer.ref, availability) if availability else ()
    admitted = {identifier for platform in platforms for identifier in platform.provider_ids}
    logos = (
        {
            entry.provider_id: entry.logo_path
            for entry in availability.offers
            if entry.provider_id in admitted
        }
        if availability
        else {}
    )
    return WorklistOfferResponse(
        ref=offer.ref,
        state=offer.state,
        platforms=platforms,
        provider_logos=tuple(
            ProviderLogo(
                provider_id=identifier, logo_url=tmdb_image_url(MEDIA_TMDB_PROFILE_SIZE, path)
            )
            for identifier, path in logos.items()
        ),
        observed_at=availability.observed_at if availability else None,
    )


def kept_response(row: MediaWatchlistItem) -> WorklistItemResponse:
    """Read the durable server snapshot, never re-fetch facts for a list record."""
    return WorklistItemResponse(
        ref=WorkRef(kind=row.kind, tmdb_id=row.tmdb_id),
        title=row.title,
        original_title=row.original_title,
        release_date=row.release_date,
        poster_path=row.poster_path,
        poster_url=tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, row.poster_path),
        added_at=row.created_at,
    )
