"""One draw of the pass: which draw runs, what it is fed, what it sets aside (ADR-131, ADR-407)."""

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.domains.interests.proactive_task import InterestProactiveTask, _sends_per_day


def _interest(subject: str | None) -> MagicMock:
    obj = MagicMock()
    obj.id = uuid.uuid4()
    obj.topic = "some topic"
    obj.category = "technology"
    obj.subject = subject
    obj.last_searched_at = None
    return obj


def _db(bounds: tuple[int, int] | None = (2, 6)) -> MagicMock:
    """A session answering the person's two daily bounds (None: the account is gone)."""
    db = MagicMock(name="AsyncSession")
    row = MagicMock()
    row.first.return_value = bounds
    db.execute = AsyncMock(return_value=row)
    return db


def _patch_db(db: MagicMock):
    @asynccontextmanager
    async def _ctx():
        yield db

    return patch("src.domains.interests.proactive_task.get_db_context", new=_ctx)


def _settings_mock(mode: str) -> MagicMock:
    s = MagicMock()
    s.interest_selection_mode = mode
    s.interest_top_percent = 1.0
    s.interest_per_topic_cooldown_hours = 12
    s.interest_subject_rarity_gamma = 1.0
    s.interest_intra_subject_rarity_gamma = 1.0
    s.interest_rarity_lookback_days = 30
    s.interest_subject_size_exponent = 0.5
    s.interest_score_heat_exponent = 1.0
    s.interest_return_cooldown_fraction = 0.5
    return s


@pytest.mark.unit
class TestTheDraw:
    async def test_the_calibrated_draw_skips_an_interest_told_within_its_rest(self) -> None:
        told, other = _interest("a"), _interest("b")
        with (
            _patch_db(_db()),
            patch("src.domains.interests.proactive_task.InterestRepository") as repo_cls,
            patch(
                "src.domains.interests.proactive_task.InterestNotificationRepository"
            ) as notif_cls,
            patch(
                "src.domains.interests.proactive_task.settings",
                new=_settings_mock("subject_rarity"),
            ),
        ):
            repo_cls.return_value.get_scored_active_interests = AsyncMock(
                return_value=[(told, 0.9), (other, 0.9)]
            )
            notif_cls.return_value.get_recent_servings = AsyncMock(
                return_value=[(told.id, datetime.now(UTC) - timedelta(hours=2))]
            )
            task = InterestProactiveTask()
            for _ in range(10):
                assert await task._draw(uuid.uuid4(), ()) is other
            # What this pass already looked at is set aside: nothing is left.
            assert await task._draw(uuid.uuid4(), {other.id}) is None

    async def test_the_calibrated_draw_returns_nothing_while_every_interest_rests(self) -> None:
        only = _interest("a")
        with (
            _patch_db(_db()),
            patch("src.domains.interests.proactive_task.InterestRepository") as repo_cls,
            patch(
                "src.domains.interests.proactive_task.InterestNotificationRepository"
            ) as notif_cls,
            patch(
                "src.domains.interests.proactive_task.settings",
                new=_settings_mock("subject_rarity"),
            ),
        ):
            repo_cls.return_value.get_scored_active_interests = AsyncMock(
                return_value=[(only, 0.9)]
            )
            notif_cls.return_value.get_recent_servings = AsyncMock(
                return_value=[(only.id, datetime.now(UTC) - timedelta(hours=2))]
            )
            assert await InterestProactiveTask()._draw(uuid.uuid4(), ()) is None

    async def test_uniform_mode_skips_the_share_machinery(self) -> None:
        only = _interest(None)
        with (
            _patch_db(_db()),
            patch("src.domains.interests.proactive_task.InterestRepository") as repo_cls,
            patch(
                "src.domains.interests.proactive_task.InterestNotificationRepository"
            ) as notif_cls,
            patch(
                "src.domains.interests.proactive_task.settings",
                new=_settings_mock("uniform"),
            ),
        ):
            repo_cls.return_value.get_top_weighted_interests = AsyncMock(return_value=[(only, 0.9)])
            task = InterestProactiveTask()
            assert await task._draw(uuid.uuid4(), ()) is only
            notif_cls.return_value.get_recent_servings.assert_not_called()
            # The legacy draw sets aside what the pass tried, and what was searched
            # for nothing within the fixed rest.
            assert await task._draw(uuid.uuid4(), {only.id}) is None
            only.last_searched_at = datetime.now(UTC) - timedelta(hours=1)
            assert await task._draw(uuid.uuid4(), ()) is None
            only.last_searched_at = datetime.now(UTC) - timedelta(hours=13)
            assert await task._draw(uuid.uuid4(), ()) is only

    async def test_no_active_interest_selects_nothing(self) -> None:
        with (
            _patch_db(_db()),
            patch("src.domains.interests.proactive_task.InterestRepository") as repo_cls,
            patch(
                "src.domains.interests.proactive_task.InterestNotificationRepository"
            ) as notif_cls,
            patch(
                "src.domains.interests.proactive_task.settings",
                new=_settings_mock("subject_rarity"),
            ),
        ):
            repo_cls.return_value.get_scored_active_interests = AsyncMock(return_value=[])
            notif_cls.return_value.get_recent_servings = AsyncMock(return_value=[])
            assert await InterestProactiveTask()._draw(uuid.uuid4(), ()) is None


@pytest.mark.unit
class TestSendsPerDay:
    async def test_the_rate_is_the_middle_of_the_persons_bounds(self) -> None:
        assert await _sends_per_day(_db((2, 6)), uuid.uuid4()) == 4.0

    async def test_an_unreadable_account_falls_back_to_the_instance_defaults(self) -> None:
        from src.core.constants import (
            INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT,
            INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT,
        )

        expected = (INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT + INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT) / 2
        assert await _sends_per_day(_db(None), uuid.uuid4()) == expected
