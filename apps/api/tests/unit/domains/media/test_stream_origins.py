"""Origin reads reuse movie facts while keeping series countries and identities distinct."""

from collections.abc import Sequence

import pytest

from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media import stream_origins
from src.domains.media.cinema_origins import FilmOrigin
from src.domains.media.stream_models import StreamWork
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit


async def test_origins_ask_only_missing_movies_and_count_unknown_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[int] = []

    async def origins(
        ids: Sequence[int], *, client: TmdbClient | None = None
    ) -> dict[int, FilmOrigin]:
        asked.extend(ids)
        return {1: FilmOrigin(countries=("DE",))}

    monkeypatch.setattr(stream_origins, "read_film_origins", origins)
    movie = StreamWork(ref=WorkRef(kind="movie", tmdb_id=1), title="Film", original_language="fr")
    series = StreamWork(ref=WorkRef(kind="tv", tmdb_id=1), title="Series", origin_countries=("GB",))
    failed = StreamWork(
        ref=WorkRef(kind="movie", tmdb_id=2), title="Unknown", original_language="de"
    )
    no_fact = StreamWork(ref=WorkRef(kind="tv", tmdb_id=3), title="No fact", origin_countries=())
    async with TmdbClient("fixture") as client:
        result = await stream_origins.read_stream_origins(
            [movie, series, failed, movie, no_fact], client=client
        )
    assert asked == [1, 2]
    assert result.origins == {movie.ref: ("DE",), series.ref: ("GB",)}
    assert result.unread == 2
