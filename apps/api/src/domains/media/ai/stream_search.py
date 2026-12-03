"""Stream search resolves typed genres and brands against the same source-backed controls."""

from dataclasses import dataclass
from typing import get_args

from src.core.constants import MEDIA_FILM_SEARCH_MAX_CHARS
from src.core.i18n_types import Language
from src.domains.media.ai.answers import SearchFilters
from src.domains.media.ai.schemas import StreamSearchFilters
from src.domains.media.ai.search_values import Resolution, value_table
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import read_work_genres
from src.domains.media.stream_models import GenreRef, StreamView
from src.domains.media.stream_platforms import STREAM_PLATFORMS
from src.domains.media.works import WorkKind


@dataclass(frozen=True, slots=True)
class StreamVocabulary:
    """A same-named genre can describe each namespace without merging their numeric IDs."""

    genres: tuple[tuple[GenreRef, str], ...]


async def stream_vocabulary(language: Language) -> StreamVocabulary:
    """Read the two bounded source genre lists sequentially, with no SQL session held."""
    items: list[tuple[GenreRef, str]] = []
    kinds: tuple[WorkKind, ...] = ("movie", "tv")
    for kind in kinds:
        items.extend(
            (GenreRef(kind=kind, tmdb_id=genre.id), genre.name)
            for genre in await read_work_genres(kind, language)
        )
    return StreamVocabulary(tuple(items))


def stream_vocabulary_block(vocabulary: StreamVocabulary) -> str:
    """Data labels, not instructions; prompts name the two namespaces explicitly."""
    return "\n".join(f"{ref.kind} genre: {name}" for ref, name in vocabulary.genres)


def resolve_stream(
    filters: SearchFilters, vocabulary: StreamVocabulary
) -> tuple[StreamSearchFilters, int]:
    """Set aside unknown values instead of widening to all without saying so."""
    resolution = Resolution()
    kind = resolution.one(
        filters.kind, value_table([(value, value) for value in get_args(WorkKind.__value__)])
    )
    available = [(ref, name) for ref, name in vocabulary.genres if kind is None or ref.kind == kind]
    # Resolve each name once, then retain every matching kind's identity.
    names = resolution.many(
        filters.genres, value_table([(name, name) for _, name in available]), bare=False
    )
    genres = list(dict.fromkeys(ref for ref, name in available if name in names))
    result = StreamSearchFilters(
        view=resolution.one(
            filters.view, value_table([(value, value) for value in get_args(StreamView.__value__)])
        ),
        kind=kind,
        platform=resolution.one(
            filters.platform, value_table([(key.value, key) for key in STREAM_PLATFORMS])
        ),
        genres=genres,
        origin=resolution.one(
            filters.origin, value_table([(value.value, value) for value in CinemaOrigin])
        ),
        title_words=(
            " ".join((filters.title_words or "").split())[:MEDIA_FILM_SEARCH_MAX_CHARS] or None
        ),
    )
    return result, resolution.unmatched
