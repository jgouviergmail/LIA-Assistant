"""Where the works a person keeps can be watched: regional offers read beside the list.

The list itself never depends on TMDB (`worklist_router`): this is a separate, bounded
reading. An observation already fresh costs no source call; one request reads at most
``MEDIA_WATCHLIST_OFFER_READS_MAX`` missing ones, the others are said ``pending`` and read
by the next request. A source that refuses says ``unknown``, never « no offer ».
"""

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import (
    MEDIA_WATCHLIST_OFFER_CONCURRENCY,
    MEDIA_WATCHLIST_OFFER_READS_MAX,
)
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.countries import require_country
from src.domains.media.stream_access import ensure_stream_available
from src.domains.media.stream_models import Availability
from src.domains.media.stream_offers import peek_availability, read_availability
from src.domains.media.stream_parallel import map_sources
from src.domains.media.works import WorkRef

type KeptOfferState = Literal["known", "pending", "unknown"]


class KeptOffer(BaseModel):
    """One kept work's regional offers, or why they are not said."""

    model_config = ConfigDict(frozen=True)

    ref: WorkRef = Field(description="The kept work.")
    state: KeptOfferState = Field(
        description="known: read; pending: not read by this request; unknown: the source refused."
    )
    availability: Availability | None = Field(
        default=None, description="The fresh regional observation, when known."
    )


async def read_kept_offers(
    refs: Sequence[WorkRef],
    *,
    country: str,
    reads_max: int = MEDIA_WATCHLIST_OFFER_READS_MAX,
    concurrency: int = MEDIA_WATCHLIST_OFFER_CONCURRENCY,
) -> list[KeptOffer]:
    """Read the regional offers of every kept work, within one request's bound.

    Args:
        refs: The person's kept works, in the list's order (bounded by the list's ceiling).
        country: The region whose offers are read.
        reads_max: How many missing observations this request may read at the source.
        concurrency: How many of them are read side by side.

    Returns:
        One entry per work, in the same order.

    Raises:
        CinemaUnavailable: The capability or the instance's connector does not serve.
    """
    code = require_country(country).code
    await ensure_stream_available()
    cached = await map_sources(
        refs, lambda ref: peek_availability(ref, country=code), concurrency=concurrency
    )
    missing = [ref for ref, hit in zip(refs, cached, strict=True) if hit is None]
    asked = missing[: max(0, reads_max)]
    read: dict[WorkRef, Availability | None] = {}
    if asked:
        async with TmdbClient() as client:

            async def one(ref: WorkRef) -> Availability | None:
                try:
                    return await read_availability(ref, country=code, client=client)
                except TmdbError:
                    return None

            for ref, value in zip(
                asked, await map_sources(asked, one, concurrency=concurrency), strict=True
            ):
                read[ref] = value
    offers: list[KeptOffer] = []
    for ref, hit in zip(refs, cached, strict=True):
        if hit is not None:
            offers.append(KeptOffer(ref=ref, state="known", availability=hit))
        elif ref in read:
            value = read[ref]
            offers.append(
                KeptOffer(ref=ref, state="known" if value else "unknown", availability=value)
            )
        else:
            offers.append(KeptOffer(ref=ref, state="pending"))
    return offers
