"""Writing usage is the account ledger over the full private document history."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import WRITING_ASSIST_SLOT, WRITING_PAGE_SIZE
from src.core.exceptions import BaseAPIException
from src.domains.chat.models import MessageTokenSummary, UserStatistics
from src.domains.writing.assist_usage import read_assist_usage
from src.domains.writing.models import WritingAssistJob
from src.domains.writing.schemas import CreateDocument
from src.domains.writing.service import WritingService
from src.infrastructure.proactive.tracking import out_of_turn_spend
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def _job(owner: UUID, document: UUID, at: datetime) -> WritingAssistJob:
    return WritingAssistJob(
        id=uuid4(),
        user_id=owner,
        document_id=document,
        command_id=uuid4(),
        fingerprint="test",
        state="cancelled",
        cost_micros=400_000,
        created_at=at,
        deadline_at=at + timedelta(seconds=20),
        finished_at=at + timedelta(seconds=1),
    )


async def test_measured_usage_survives_cancellation_and_is_totalled_beyond_the_page(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reservations, unmeasured requests and another account cannot inflate a displayed bill."""
    monkeypatch.setattr(settings, "writing_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        command = CreateDocument(command_id=uuid4(), title="Budget", format="txt")
        document = (await documents.create(owner, command)).document.id
        other = (
            await documents.create(owner, command.model_copy(update={"command_id": uuid4()}))
        ).document.id
        billed = _job(owner, document, now - timedelta(minutes=2))
        billed_id = billed.id
        newest = _job(owner, document, now)
        newest.finished_at = None
        db.add_all(
            [billed, newest, _job(owner, other, now)]
            + [
                _job(owner, document, now - timedelta(minutes=1))
                for _ in range(WRITING_PAGE_SIZE - 1)
            ]
        )
        db.add(
            MessageTokenSummary(
                user_id=stranger,
                run_id=f"writing_{newest.id.hex}",
                session_id="other-account",
                total_prompt_tokens=500,
                total_cost_eur=Decimal("1"),
            )
        )
        await db.commit()

    run_id = f"writing_{billed_id.hex}"
    async with out_of_turn_spend(run_id, owner, run_id) as tracker:
        await tracker.record_node_tokens(
            WRITING_ASSIST_SLOT,
            "controlled-model",
            101,
            31,
            21,
            cost_usd=0.025,
            cost_eur=0.0234,
            usd_to_eur_rate=Decimal("0.936"),
            llm_type=WRITING_ASSIST_SLOT,
        )
        await tracker.commit(strict=True)

    async with AsyncSession(async_engine) as db:
        first = await read_assist_usage(db, owner, document, offset=0)
        next_page = await read_assist_usage(db, owner, document, offset=WRITING_PAGE_SIZE)
        past_end = await read_assist_usage(db, owner, document, offset=WRITING_PAGE_SIZE * 2)
        balance = await db.scalar(select(UserStatistics).where(UserStatistics.user_id == owner))
        with pytest.raises(BaseAPIException) as hidden:
            await read_assist_usage(db, stranger, document, offset=0)

    assert hidden.value.status_code == 404
    assert (first.total, first.measured, first.pending) == (WRITING_PAGE_SIZE + 1, 1, 1)
    assert first.totals.tokens == 132 and first.totals.cost_eur == Decimal("0.023400")
    assert first.items[0].usage is None and first.items[0].accounting_pending
    assert next_page.items[0].id == billed_id and next_page.items[0].state == "cancelled"
    assert next_page.items[0].usage == first.totals
    assert not past_end.items and past_end.totals == first.totals
    assert balance is not None and balance.total_prompt_tokens == 101
    assert balance.total_completion_tokens == 31 and balance.total_cost_eur == Decimal("0.023400")
