"""A person's Media choices on real PostgreSQL: defaults, partial changes, concurrent ones."""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import MEDIA_FAVORITE_CHANNELS_MAX, MEDIA_REMINDER_LEAD_MINUTES
from src.core.exceptions import ValidationError
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import read_preferences, update_preferences
from src.domains.media.schemas import MediaPreferencesResponse, MediaPreferencesUpdate
from src.domains.media.tv_genres import TvGenre
from src.domains.media.views import CinemaView, TvView
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _change(
    engine: AsyncEngine, user: UUID, change: MediaPreferencesUpdate, language: str = "fr"
) -> MediaPreferencesResponse:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        answer = await update_preferences(db, user, language, change)
        await db.commit()
    return answer


async def _read(engine: AsyncEngine, user: UUID, language: str = "fr") -> MediaPreferencesResponse:
    async with AsyncSession(engine) as db:
        return await read_preferences(db, user, language)


@pytest.mark.parametrize(("language", "country"), [("fr", "FR"), ("en", "GB"), ("zh-CN", "CN")])
async def test_a_person_who_never_chose_reads_the_defaults(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], language: str, country: str
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    answer = await _read(async_engine, owner, language)
    assert (answer.country, answer.country_chosen) == (country, None)
    assert (answer.tv_view, answer.cinema_view, answer.favorite_channels) == (
        TvView.PRIME,
        CinemaView.ALL,
        [],
    )
    assert {served.code for served in answer.countries} >= {"FR", "GB", "DE", "ES", "IT", "CN"}
    # The bound a change is held to is published to whoever makes one (ADR-184).
    assert answer.favorite_channels_max == MEDIA_FAVORITE_CHANNELS_MAX
    # And how early the page's « Remind me » rings: the page computes it from this alone.
    assert answer.reminder_lead_minutes == MEDIA_REMINDER_LEAD_MINUTES
    async with AsyncSession(async_engine) as db:
        rows = await db.scalar(select(func.count()).select_from(MediaPreferences))
    assert rows == 0, "reading writes nothing"


async def test_a_change_writes_what_it_carries_and_keeps_the_rest(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _change(
        async_engine,
        owner,
        MediaPreferencesUpdate(country="gb", favorite_channels=["BBC.One.EastHD.uk", "ITV1.HD.uk"]),
    )
    answer = await _change(async_engine, owner, MediaPreferencesUpdate(tv_view=TvView.LIVE))

    assert (answer.country, answer.country_chosen) == ("GB", "GB")
    assert answer.tv_view is TvView.LIVE
    assert answer.favorite_channels == ["BBC.One.EastHD.uk", "ITV1.HD.uk"]
    assert (await _read(async_engine, owner)).tv_view is TvView.LIVE


async def test_a_null_country_follows_the_language_again(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _change(async_engine, owner, MediaPreferencesUpdate(country="DE"))
    answer = await _change(async_engine, owner, MediaPreferencesUpdate(country=None))
    assert (answer.country, answer.country_chosen) == ("FR", None)
    # An absent field is not a null one: the next change keeps the country unchosen.
    answer = await _change(async_engine, owner, MediaPreferencesUpdate(cinema_view=CinemaView.GEMS))
    assert (answer.country_chosen, answer.cinema_view) == (None, CinemaView.GEMS)


async def test_a_person_s_own_alert_reminder_and_genres_are_kept_and_read_back(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    before = await _read(async_engine, owner, "fr")
    # Nothing set: the instance's lead and hours, and the bounds a change is held to.
    assert before.airing_alert_lead_hours == settings.media_airing_alert_lead_hours
    assert (before.airing_alert_start_hour, before.airing_alert_end_hour) == (
        settings.media_airing_alert_start_hour,
        settings.media_airing_alert_end_hour,
    )
    assert before.airing_alert_lead_hours_min >= 1
    assert (before.favorite_tv_genres, before.favorite_cinema_genres) == ([], [])

    answer = await _change(
        async_engine,
        owner,
        MediaPreferencesUpdate(
            airing_alert_lead_hours=before.airing_alert_lead_hours_min,
            airing_alert_start_hour=22,
            airing_alert_end_hour=6,
            reminder_lead_minutes=0,
            favorite_tv_genres=[TvGenre.MOVIE, TvGenre.DOCUMENTARY],
            favorite_cinema_genres=[18, 35],
        ),
    )
    assert answer.airing_alert_lead_hours == before.airing_alert_lead_hours_min
    assert (answer.airing_alert_start_hour, answer.airing_alert_end_hour) == (22, 6)
    # « As it starts » is a lead of its own, kept as zero.
    assert answer.reminder_lead_minutes == 0
    assert answer.favorite_tv_genres == [TvGenre.MOVIE, TvGenre.DOCUMENTARY]
    assert answer.favorite_cinema_genres == [18, 35]

    # Another change keeps them; read again, they are still the person's.
    await _change(async_engine, owner, MediaPreferencesUpdate(tv_view=TvView.LIVE))
    again = await _read(async_engine, owner, "fr")
    assert (again.airing_alert_start_hour, again.airing_alert_end_hour) == (22, 6)
    assert again.reminder_lead_minutes == 0
    assert again.favorite_cinema_genres == [18, 35]


async def test_null_follows_the_instance_again_and_an_empty_list_empties(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _change(
        async_engine,
        owner,
        MediaPreferencesUpdate(
            airing_alert_lead_hours=24,
            airing_alert_start_hour=10,
            airing_alert_end_hour=20,
            reminder_lead_minutes=30,
            favorite_tv_genres=[TvGenre.SPORT],
        ),
    )
    answer = await _change(
        async_engine,
        owner,
        MediaPreferencesUpdate(
            airing_alert_lead_hours=None,
            airing_alert_start_hour=None,
            airing_alert_end_hour=None,
            reminder_lead_minutes=None,
            favorite_tv_genres=[],
        ),
    )
    assert answer.airing_alert_lead_hours == settings.media_airing_alert_lead_hours
    assert (answer.airing_alert_start_hour, answer.airing_alert_end_hour) == (
        settings.media_airing_alert_start_hour,
        settings.media_airing_alert_end_hour,
    )
    assert answer.reminder_lead_minutes == MEDIA_REMINDER_LEAD_MINUTES
    assert answer.favorite_tv_genres == []
    async with AsyncSession(async_engine) as db:
        row = await db.scalar(select(MediaPreferences).where(MediaPreferences.user_id == owner))
    assert row is not None
    assert row.airing_alert_lead_hours is None and row.reminder_lead_minutes is None


async def test_a_lead_the_sweep_cannot_honour_is_refused_and_writes_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The published bound, enforced: a lead shorter than the sweep's step."""
    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "media_airing_alerts_sweep_interval_minutes", 180)
    assert (await _read(async_engine, owner, "fr")).airing_alert_lead_hours_min == 3
    with pytest.raises(ValidationError):
        await _change(async_engine, owner, MediaPreferencesUpdate(airing_alert_lead_hours=2))
    async with AsyncSession(async_engine) as db:
        rows = await db.scalar(select(func.count()).select_from(MediaPreferences))
    assert rows == 0


async def test_two_changes_made_at_once_lose_neither(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await asyncio.gather(
        _change(async_engine, owner, MediaPreferencesUpdate(tv_view=TvView.GRID)),
        _change(async_engine, owner, MediaPreferencesUpdate(favorite_channels=["TF1.fr"])),
    )
    answer = await _read(async_engine, owner)
    assert (answer.tv_view, answer.favorite_channels) == (TvView.GRID, ["TF1.fr"])
    async with AsyncSession(async_engine) as db:
        rows = await db.scalar(select(func.count()).select_from(MediaPreferences))
    assert rows == 1


async def test_the_choices_go_with_the_account(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _change(async_engine, owner, MediaPreferencesUpdate(country="IT"))
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(User).where(User.id == owner))
        await db.commit()
    committed_user_ids.remove(owner)
    async with AsyncSession(async_engine) as db:
        rows = await db.scalar(
            select(func.count())
            .select_from(MediaPreferences)
            .where(MediaPreferences.user_id == owner)
        )
    assert rows == 0
