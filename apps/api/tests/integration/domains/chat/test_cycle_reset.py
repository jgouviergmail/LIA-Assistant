"""Native SQL cycle rollover preserves every modality and all lifetime totals."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import (
    FIELD_COST_EUR,
    FIELD_MESSAGE_COUNT,
    FIELD_TOKENS_CACHE,
    FIELD_TOKENS_IN,
    FIELD_TOKENS_OUT,
)
from src.domains.chat.models import UserStatistics
from src.domains.chat.repository import UserStatisticsRepository

pytestmark = pytest.mark.integration

OLD_CYCLE_START = datetime(2026, 5, 15, tzinfo=UTC)
NEW_CYCLE_START = datetime(2026, 6, 15, tzinfo=UTC)

# Every cycle_* column of the model, with a non-default "dirty" value that a
# leaked counter would carry over from the previous cycle.
DIRTY_CYCLE_VALUES: dict[str, object] = {
    "cycle_prompt_tokens": 111,
    "cycle_completion_tokens": 222,
    "cycle_cached_tokens": 333,
    "cycle_cost_eur": Decimal("9.99"),
    "cycle_messages": 44,
    "cycle_google_api_requests": 55,
    "cycle_google_api_cost_eur": Decimal("1.11"),
    "cycle_image_generation_requests": 66,
    "cycle_image_generation_cost_eur": Decimal("2.22"),
    "cycle_stt_audio_seconds": Decimal("77.70"),
    "cycle_stt_cost_eur": Decimal("3.33"),
    "cycle_tts_characters": Decimal("8888"),
    "cycle_tts_cost_eur": Decimal("4.44"),
}


def _dirty_stats() -> UserStatistics:
    """Build a stats row full of previous-cycle counters."""
    assert set(DIRTY_CYCLE_VALUES) == {
        column.name
        for column in UserStatistics.__table__.columns
        if column.name.startswith("cycle_")
    }
    stats = UserStatistics(
        user_id=uuid.uuid4(),
        current_cycle_start=OLD_CYCLE_START,
        total_prompt_tokens=1000,
        total_completion_tokens=1000,
        total_cached_tokens=1000,
        total_cost_eur=Decimal("100"),
        total_messages=100,
        total_google_api_requests=10,
        total_google_api_cost_eur=Decimal("1"),
        total_image_generation_requests=10,
        total_image_generation_cost_eur=Decimal("1"),
        total_stt_audio_seconds=Decimal("10"),
        total_stt_cost_eur=Decimal("1"),
        total_tts_characters=Decimal("10"),
        total_tts_cost_eur=Decimal("1"),
        last_updated_at=OLD_CYCLE_START,
        created_at=OLD_CYCLE_START,
        updated_at=OLD_CYCLE_START,
        id=uuid.uuid4(),
        **DIRTY_CYCLE_VALUES,
    )
    return stats


class TestCycleBoundaryViaMessage:
    """Path 1: a chat message crosses the cycle boundary."""

    @pytest.mark.asyncio
    async def test_message_new_cycle_resets_all_silos(self, db_session: AsyncSession) -> None:
        stats = _dirty_stats()
        db_session.add(stats)
        await db_session.flush()
        repo = UserStatisticsRepository(db_session)

        await repo.create_or_update(
            user_id=stats.user_id,
            current_cycle_start=NEW_CYCLE_START,
            summary_data={
                FIELD_TOKENS_IN: 10,
                FIELD_TOKENS_OUT: 20,
                FIELD_TOKENS_CACHE: 5,
                FIELD_COST_EUR: Decimal("0.5"),
                FIELD_MESSAGE_COUNT: 1,
            },
            is_new_cycle=True,
        )

        # The new cycle carries ONLY this message's contribution
        assert stats.current_cycle_start == NEW_CYCLE_START
        assert stats.cycle_prompt_tokens == 10
        assert stats.cycle_completion_tokens == 20
        assert stats.cycle_cached_tokens == 5
        assert stats.cycle_cost_eur == Decimal("0.5")
        assert stats.cycle_messages == 1
        assert stats.cycle_google_api_requests == 0
        assert stats.cycle_google_api_cost_eur == 0
        assert stats.cycle_image_generation_requests == 0
        assert stats.cycle_image_generation_cost_eur == 0
        # STT silo must NOT leak (previous bug: untouched by this path)
        assert stats.cycle_stt_audio_seconds == 0
        assert stats.cycle_stt_cost_eur == 0
        assert stats.cycle_tts_characters == 0
        assert stats.cycle_tts_cost_eur == 0
        # Lifetime totals still accumulate
        assert stats.total_prompt_tokens == 1010
        assert stats.total_cost_eur == Decimal("100.5")


class TestCycleBoundaryViaSTT:
    """Path 2: an STT call crosses the cycle boundary."""

    @pytest.mark.asyncio
    async def test_stt_new_cycle_resets_all_silos(self, db_session: AsyncSession) -> None:
        stats = _dirty_stats()
        db_session.add(stats)
        await db_session.flush()
        repo = UserStatisticsRepository(db_session)

        await repo.add_stt_usage(
            user_id=stats.user_id,
            audio_duration_seconds=12.5,
            cost_eur=Decimal("0.05"),
            current_cycle_start=NEW_CYCLE_START,
            is_new_cycle=True,
        )

        assert stats.current_cycle_start == NEW_CYCLE_START
        # The new cycle carries ONLY this STT call's contribution
        assert stats.cycle_stt_audio_seconds == Decimal("12.5")
        assert stats.cycle_stt_cost_eur == Decimal("0.05")
        assert stats.cycle_cost_eur == Decimal("0.05")
        # Every other silo must be zero (previous bug: tokens/messages/
        # google/image/TTS leaked through the STT path)
        assert stats.cycle_prompt_tokens == 0
        assert stats.cycle_completion_tokens == 0
        assert stats.cycle_cached_tokens == 0
        assert stats.cycle_messages == 0
        assert stats.cycle_google_api_requests == 0
        assert stats.cycle_google_api_cost_eur == 0
        assert stats.cycle_image_generation_requests == 0
        assert stats.cycle_image_generation_cost_eur == 0
        assert stats.cycle_tts_characters == 0
        assert stats.cycle_tts_cost_eur == 0
        # Lifetime totals still accumulate
        assert stats.total_stt_audio_seconds == Decimal("22.5")
        assert stats.total_cost_eur == Decimal("100.05")


async def test_zero_delta_dashboard_rollover_and_delayed_batch_never_move_cycle_backwards(
    db_session: AsyncSession,
) -> None:
    stats = _dirty_stats()
    db_session.add(stats)
    await db_session.flush()
    repo = UserStatisticsRepository(db_session)
    empty = {
        FIELD_TOKENS_IN: 0,
        FIELD_TOKENS_OUT: 0,
        FIELD_TOKENS_CACHE: 0,
        FIELD_COST_EUR: 0,
        FIELD_MESSAGE_COUNT: 0,
    }
    await repo.create_or_update(stats.user_id, NEW_CYCLE_START, empty)
    assert all(getattr(stats, column) == 0 for column in DIRTY_CYCLE_VALUES)
    await repo.create_or_update(
        stats.user_id, OLD_CYCLE_START, {**empty, FIELD_TOKENS_IN: 12, FIELD_COST_EUR: 0.5}
    )
    assert stats.total_prompt_tokens == 1012 and stats.total_cost_eur == Decimal("100.5")
    assert stats.current_cycle_start == NEW_CYCLE_START
    assert all(getattr(stats, column) == 0 for column in DIRTY_CYCLE_VALUES)
