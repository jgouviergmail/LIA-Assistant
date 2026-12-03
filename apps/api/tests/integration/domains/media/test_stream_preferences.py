"""Stream choices survive partial changes, independent concurrency and language changes."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import ValidationError
from src.core.i18n_types import Language
from src.domains.media.preferences import read_preferences, update_preferences
from src.domains.media.schemas import MediaPreferencesResponse, MediaPreferencesUpdate
from src.domains.media.works import WorkKind
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration
KNOWN: dict[WorkKind, frozenset[int]] = {"movie": frozenset({28, 12}), "tv": frozenset({10765, 16})}


async def change(
    engine: AsyncEngine, owner: UUID, data: dict[str, object], language: Language = "fr"
) -> MediaPreferencesResponse:
    async with AsyncSession(engine) as db:
        result = await update_preferences(
            db,
            owner,
            language,
            MediaPreferencesUpdate.model_validate(data),
            known_stream_genres=KNOWN,
        )
        await db.commit()
        return result


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
async def test_partial_changes_retain_typed_favorites_and_country(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    language: Language,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    first = await change(
        async_engine,
        owner,
        {
            "country": "GB",
            "stream_view": "gems",
            "stream_kind": "tv",
            "favorite_stream_movie_genres": [28, 12, 28],
            "favorite_stream_tv_genres": [10765],
            "favorite_stream_platforms": ["netflix", "arte"],
        },
        language,
    )
    assert first.stream_view == "gems" and first.stream_kind == "tv"
    second = await change(async_engine, owner, {"stream_kind": None, "tv_view": "live"}, language)
    assert second.stream_kind is None and second.stream_view == "gems" and second.country == "GB"
    assert second.favorite_stream_movie_genres == [28, 12]
    assert second.favorite_stream_tv_genres == [10765]
    assert second.favorite_stream_platforms == ["netflix", "arte"]


async def test_simultaneous_independent_patches_lose_neither_preference(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await asyncio.gather(
        change(async_engine, owner, {"stream_kind": "movie"}),
        change(async_engine, owner, {"favorite_stream_platforms": ["arte"]}),
    )
    async with AsyncSession(async_engine) as db:
        result = await read_preferences(db, owner, "fr")
    assert result.stream_kind == "movie" and result.favorite_stream_platforms == ["arte"]


async def test_a_valid_movie_number_cannot_be_stored_as_a_series_genre(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    with pytest.raises(ValidationError):
        await change(async_engine, owner, {"favorite_stream_tv_genres": [28]})
    async with AsyncSession(async_engine) as db:
        result = await read_preferences(db, owner, "fr")
    assert result.favorite_stream_tv_genres == []
