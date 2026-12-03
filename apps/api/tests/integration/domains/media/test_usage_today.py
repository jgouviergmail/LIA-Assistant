"""What Media's AI cost its reader today is read from the ledger, by the function asked for."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEDIA_CURATOR_LLM_TYPE, MEDIA_TRANSLATION_LLM_TYPE
from src.domains.chat.models import TokenUsageLog
from src.domains.media.ai.request_models import MediaAIRequest
from src.domains.media.usage_today import read_media_usage_today
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 1, 10, tzinfo=UTC)


async def _person(db: AsyncSession) -> UUID:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user.id


async def _gesture(db: AsyncSession, owner: UUID, feature: str) -> str:
    """One paid gesture's receipt, and the run its calls are filed under."""
    run_id = f"proactive_media_ai_{feature}_{uuid4().hex[:8]}"
    db.add(
        MediaAIRequest(
            user_id=owner,
            request_id=uuid4(),
            owner_token=uuid4(),
            run_id=run_id,
            feature=feature,
            request_digest="request",
            config_digest="config",
            deadline=NOW + timedelta(minutes=5),
        )
    )
    await db.flush()
    return run_id


def _call(
    owner: UUID, run_id: str, slot: str, *, read: int, written: int, eur: str, at: datetime = NOW
) -> TokenUsageLog:
    return TokenUsageLog(
        user_id=owner,
        run_id=run_id,
        node_name="proactive_media_ai",
        model_name="fixture-model",
        prompt_tokens=read,
        completion_tokens=written,
        cost_eur=Decimal(eur),
        llm_type=slot,
        created_at=at,
    )


async def test_the_day_is_read_by_the_function_asked_for(db_session: AsyncSession) -> None:
    owner = await _person(db_session)
    other = await _person(db_session)
    tonight = await _gesture(db_session, owner, "tonight")
    why = await _gesture(db_session, owner, "why")
    again = await _gesture(db_session, owner, "why")
    translate = await _gesture(db_session, owner, "translate")
    foreign = await _gesture(db_session, other, "why")
    curator, translation = MEDIA_CURATOR_LLM_TYPE, MEDIA_TRANSLATION_LLM_TYPE
    db_session.add_all(
        [
            _call(owner, tonight, curator, read=4000, written=300, eur="0.006"),
            _call(owner, why, curator, read=900, written=120, eur="0.002"),
            _call(owner, again, curator, read=950, written=130, eur="0.003"),
            _call(owner, translate, translation, read=200, written=180, eur="0.0004"),
            # A billed call whose receipt is gone is still counted, under no function.
            _call(owner, "proactive_media_ai_why_gone", curator, read=10, written=5, eur="0.0001"),
            # Never another day's, never another account's, never another section's.
            _call(owner, why, curator, read=9, written=9, eur="9", at=NOW - timedelta(days=1)),
            _call(other, foreign, curator, read=9, written=9, eur="9"),
            _call(owner, "news:x", "news_curator", read=9, written=9, eur="9"),
        ]
    )
    await db_session.flush()

    day = await read_media_usage_today(db_session, owner, now=NOW + timedelta(hours=2))

    # Media calls a model only when asked: every line is a gesture's.
    assert [(line.feature, line.trigger, line.calls) for line in day.lines] == [
        ("other", "asked", 1),
        ("tonight", "asked", 1),
        ("translate", "asked", 1),
        ("why", "asked", 2),
    ]
    assert day.lines[3].cost_eur == Decimal("0.005")
    assert (day.calls, day.input_tokens, day.output_tokens) == (5, 6060, 735)
    assert day.cost_eur == Decimal("0.0115")
    # Media has no allowance of its own: the account's general limits apply.
    assert day.allowance_eur is None
    assert day.day_start == NOW.replace(hour=0)


async def test_a_day_without_a_gesture_holds_no_line(db_session: AsyncSession) -> None:
    owner = await _person(db_session)
    day = await read_media_usage_today(db_session, owner, now=NOW)
    assert day.lines == () and day.calls == 0 and day.cost_eur == Decimal(0)
