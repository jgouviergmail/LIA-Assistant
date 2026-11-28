"""What an out-of-turn OCR reading leaves behind, on a real PostgreSQL (owner request 2026-11-26).

A unit test can say the accountant called the funnel; only the database can say that the tokens
and the euros reach ``token_usage_logs`` under the ``document_ocr`` slot, that the decision
register holds one row for the run (its route, its source, its outcome), and that a reading which
read no picture leaves nothing at all. The rows are written by the funnel's own sessions, so the
person is committed, then removed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine

from src.domains.agents.effects.models import AgentDecision
from src.domains.chat.models import TokenUsageLog
from src.domains.rag_spaces import ocr_accounting
from src.domains.rag_spaces.document_reading import DocumentReading, OcrBilling, ReadingRefusal
from src.domains.rag_spaces.ocr_accounting import OutOfTurnOcr, billed_reading
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

pytestmark = pytest.mark.integration


def _page_read(billing: OcrBilling) -> None:
    """The slot answered one page: what the provider reports reaches the reading's callback."""
    usage = {"input_tokens": 1500, "output_tokens": 400, "total_tokens": 1900}
    result = LLMResult(
        generations=[[ChatGeneration(message=AIMessage(content="page", usage_metadata=usage))]]
    )
    assert billing.config is not None
    callbacks = billing.config.get("callbacks")
    assert isinstance(callbacks, list)
    for handler in callbacks:
        handler.on_llm_end(result, run_id=uuid4())


@pytest.fixture
async def person(async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[UUID]:
    """An account the funnel's own sessions can see."""
    monkeypatch.setattr(ocr_accounting, "slot_model", lambda: "an-ocr-model")
    user_id = uuid4()
    async with get_db_context() as db:
        db.add(
            User(
                id=user_id,
                email=f"ocr-{user_id.hex[:8]}@test.local",
                hashed_password="x",
                is_active=True,
                is_superuser=False,
                full_name="Scan Reader",
                language="fr",
            )
        )
    yield user_id
    async with get_db_context() as db:
        for model in (AgentDecision, TokenUsageLog):
            await db.execute(delete(model).where(model.user_id == user_id))
        await db.execute(delete(User).where(User.id == user_id))


async def _rows(user_id: UUID) -> tuple[list[tuple[str, str, int]], list[tuple[str, str, str]]]:
    await asyncio.sleep(0.1)
    async with get_db_context() as db:
        spend = await db.execute(
            select(TokenUsageLog.run_id, TokenUsageLog.llm_type, TokenUsageLog.prompt_tokens).where(
                TokenUsageLog.user_id == user_id
            )
        )
        decided = await db.execute(
            select(AgentDecision.run_id, AgentDecision.source, AgentDecision.outcome).where(
                AgentDecision.user_id == user_id
            )
        )
        return (
            [(str(a), str(b), int(c)) for a, b, c in spend.all()],
            [
                (str(a), str(getattr(b, "value", b)), str(getattr(c, "value", c)))
                for a, b, c in decided.all()
            ],
        )


def _request(owner: UUID, source: str = "user") -> OutOfTurnOcr:
    return OutOfTurnOcr(
        owner=owner,
        task_type="space_ocr",
        target_id=str(uuid4()),
        source=source,  # type: ignore[arg-type]  # the two values the route knows
        page_limit=10,
    )


async def test_a_page_read_leaves_its_spend_and_its_decision_on_one_run(person: UUID) -> None:
    async def read(billing: OcrBilling) -> DocumentReading:
        assert await billing.reader_language() == "fr"
        _page_read(billing)
        return DocumentReading("page", ocr_read=(1,))

    reading, spend = await billed_reading(_request(person), read)

    assert reading.text == "page"
    assert spend.tokens == 1900
    spent, decided = await _rows(person)
    assert [(llm_type, tokens) for _run, llm_type, tokens in spent] == [("document_ocr", 1500)]
    assert len(decided) == 1
    run_id, source, outcome = decided[0]
    assert run_id == spent[0][0]
    assert source == "user"
    assert outcome == "answered"


async def test_a_source_the_person_set_up_files_a_scheduled_read(person: UUID) -> None:
    async def read(billing: OcrBilling) -> DocumentReading:
        _page_read(billing)
        return DocumentReading("page", ocr_read=(1,))

    await billed_reading(_request(person, "scheduled"), read)
    _spent, decided = await _rows(person)
    assert [source for _run, source, _outcome in decided] == ["scheduled"]


async def test_a_paid_reading_that_read_nothing_is_filed_failed(person: UUID) -> None:
    async def read(billing: OcrBilling) -> DocumentReading:
        _page_read(billing)
        return DocumentReading(refusal=ReadingRefusal.OCR_REFUSED)

    await billed_reading(_request(person), read)
    spent, decided = await _rows(person)
    assert len(spent) == 1
    assert [outcome for _run, _source, outcome in decided] == ["failed"]


async def test_a_reading_without_a_picture_leaves_nothing(person: UUID) -> None:
    async def read(billing: OcrBilling) -> DocumentReading:
        return DocumentReading("a text layer, no picture")

    _reading, spend = await billed_reading(_request(person), read)
    assert spend.tokens == 0
    assert await _rows(person) == ([], [])
