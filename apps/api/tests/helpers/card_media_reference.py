"""The Media cards of the browser corpus, built by the real producers (lot F, 2026-11-27).

Two broadcasts (a rich one: a still, the guide's marks, a matched film, its whole
description and credits; a bare one: nothing the guide does not say) and four films
(a listing's, a detail's with its people, its trailer and two of its four broadcasts on
TV, one nobody rated and without a poster, one a person keeps with its next broadcast):
the cards with and without their picture, at every width the specs measure.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from src.domains.agents.media.payloads import (
    airing_payload,
    broadcast_payload,
    film_detail_payload,
    film_payload,
    watchlist_film_payload,
)
from src.domains.media.schemas import (
    CinemaFilmDetailResponse,
    CinemaFilmResponse,
    CinemaPersonResponse,
    CinemaTrailerResponse,
    SourceAttribution,
    TvAiringResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvFilmMatchResponse,
    WatchlistItemResponse,
)
from src.domains.media.tv_genres import TvGenre

_GUIDE_ZONE = ZoneInfo("Europe/Paris")
#: The corpus's own clock (``card_reference_cases.REFERENCE_NOW``).
_READ_AT = datetime(2026, 11, 8, 12, tzinfo=UTC)
_PUBLISHER = SourceAttribution(name="Guide public", url="https://guide.example.test/")


def _broadcasts() -> list[dict[str, object]]:
    rich = TvBroadcastResponse(
        channel_id="france2.fr",
        start_at=datetime(2026, 11, 8, 20, 10, tzinfo=UTC),
        stop_at=datetime(2026, 11, 8, 21, 45, tzinfo=UTC),
        title="Le Bureau des légendes",
        subtitle="Le Chemin",
        synopsis="Malotru revient à Paris après six ans de clandestinité en Syrie.",
        genre=TvGenre.SERIES,
        image_url="/api/v1/media/images/reference-still",
        season=2,
        episode=5,
        year=2016,
        is_new=True,
        has_subtitles=True,
        age_rating=12,
        film=TvFilmMatchResponse(tmdb_id=1399, vote_average=8.24, vote_count=26543),
    )
    bare = TvBroadcastResponse(
        channel_id="arte.fr",
        start_at=datetime(2026, 11, 8, 22, 30, tzinfo=UTC),
        stop_at=datetime(2026, 11, 8, 23, 25, tzinfo=UTC),
        title="Journal de la nuit",
        genre=TvGenre.NEWS,
    )
    whole = {
        **broadcast_payload(
            rich, channel="France 2", zone=_GUIDE_ZONE, now=_READ_AT, source=_PUBLISHER
        ),
        "description": (
            "Malotru revient à Paris après six ans de clandestinité en Syrie. Au Bureau des "
            "légendes, la DGSE forme et dirige ses agents sous couverture ; son retour "
            "inquiète sa hiérarchie, qui le soupçonne d'avoir gardé une légende pour lui."
        ),
        "credits": {
            "director": ["Éric Rochant"],
            "actor": ["Mathieu Kassovitz", "Léa Drucker", "Jean-Pierre Darroussin"],
            "producer": ["Alex Berger"],
        },
    }
    return [
        whole,
        broadcast_payload(bare, channel="Arte", zone=_GUIDE_ZONE, now=_READ_AT, source=_PUBLISHER),
    ]


def _airing(channel: str, name: str, start: datetime, title: str) -> TvAiringResponse:
    """A broadcast of a film in the guide (two hours, a film by its genre)."""
    return TvAiringResponse(
        channel=TvChannelResponse(source_id=channel, name=name),
        broadcast=TvBroadcastResponse(
            channel_id=channel,
            start_at=start,
            stop_at=start.replace(hour=start.hour + 2),
            title=title,
            genre=TvGenre.MOVIE,
        ),
    )


def _films() -> list[dict[str, object]]:
    listed = CinemaFilmResponse(
        tmdb_id=693134,
        title="Dune : Deuxième partie",
        original_title="Dune: Part Two",
        release_date=date(2024, 2, 28),
        overview="Paul Atréides s'unit à Chani et aux Fremen pour venger sa famille.",
        vote_average=8.1,
        vote_count=6211,
        poster_url="/api/v1/media/images/reference-poster-dune",
    )
    matrix = CinemaFilmResponse(
        tmdb_id=603,
        title="Matrix",
        original_title="The Matrix",
        release_date=date(1999, 6, 23),
        overview="Un pirate informatique découvre que le monde qu'il connaît est une simulation.",
        vote_average=8.24,
        vote_count=26543,
        poster_url="/api/v1/media/images/reference-poster",
    )
    detail = CinemaFilmDetailResponse(
        film=matrix,
        runtime_minutes=136,
        genres=["Action", "Science-Fiction"],
        tagline="Bienvenue dans le monde réel.",
        # TMDB had no synopsis in the reader's language: the French one, named as such.
        overview_language="fr",
        regional_release=date(1999, 6, 23),
        regional_release_kind="theatrical",
        certification="12",
        directors=[
            CinemaPersonResponse(name="Lana Wachowski"),
            CinemaPersonResponse(name="Lilly Wachowski"),
        ],
        producers=[CinemaPersonResponse(name="Joel Silver")],
        origin_countries=["US"],
        cast=[
            CinemaPersonResponse(name="Keanu Reeves", role="Neo"),
            CinemaPersonResponse(name="Carrie-Anne Moss", role="Trinity"),
        ],
        trailer=CinemaTrailerResponse(
            url="https://www.youtube.com/watch?v=vKQi3bBA1y8", kind="Trailer"
        ),
    )
    unrated = CinemaFilmResponse(
        tmdb_id=1_100_001,
        title="Le Premier Film",
        release_date=date(2026, 12, 2),
        overview="Une première œuvre attendue en salles.",
        vote_average=None,
        vote_count=0,
    )
    on_tv = {
        **film_detail_payload(detail),
        # 19:55 and 20:10 UTC are 20:55 and 21:10 on the French guide's clock.
        "airings": [
            airing_payload(airing, zone=_GUIDE_ZONE, country="FR")
            for airing in (
                _airing("arte.fr", "Arte", datetime(2026, 11, 14, 19, 55, tzinfo=UTC), "Matrix"),
                _airing(
                    "france4.fr", "France 4", datetime(2026, 11, 16, 20, 10, tzinfo=UTC), "Matrix"
                ),
            )
        ],
        "airings_total": 4,
    }
    kept = WatchlistItemResponse(
        tmdb_id=2290,
        title="Les Enfants du paradis",
        release_date=date(1945, 3, 9),
        poster_url="/api/v1/media/images/reference-poster-paradis",
        added_at=datetime(2026, 11, 1, 18, tzinfo=UTC),
        next_airing=_airing(
            "arte.fr",
            "Arte",
            datetime(2026, 11, 9, 19, 55, tzinfo=UTC),
            "Les Enfants du paradis",
        ),
        airings_total=1,
    )
    return [
        film_payload(listed),
        on_tv,
        film_payload(unrated),
        watchlist_film_payload(kept, zone=_GUIDE_ZONE, country="FR"),
    ]


def media_reference_domains() -> dict[str, dict[str, object]]:
    """The two Media domains of the corpus, each rendered as one answer."""
    return {"broadcasts": {"broadcasts": _broadcasts()}, "films": {"films": _films()}}
