"""Real budgets bound RAG provider batches, and account-less embeddings reach a ledger."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.context import current_tracker
from src.core.exceptions import UsageLimitExceededError
from src.domains.chat.models import UserStatistics
from src.domains.rag_spaces import embedding, processing
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus
from src.domains.system_settings import service as operator_settings
from src.domains.usage_limits import instance_spend
from src.domains.usage_limits.models import InstanceDailyBudget, UserUsageLimit
from src.domains.usage_limits.service import UsageLimitService
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    persist_embedding_tokens,
    restore_embedding_context,
    set_embedding_context,
)
from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings
from tests.helpers.committed_users import commit_owner
from tests.helpers.embedding_transport import EmbeddingTransport, embedding_client
from tests.integration.domains.rag_spaces.test_generation_rebuild_journey import (
    _OLD_WORDS,
    _prepare,
    _process,
    _seed,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the native account/instance policy; only isolate operator configuration."""

    async def operator_ceiling() -> Decimal | None:
        return None

    monkeypatch.setattr(operator_settings, "get_instance_daily_budget_eur", operator_ceiling)
    monkeypatch.setattr(settings, "usage_limits_enabled", True)
    monkeypatch.setattr(settings, "instance_daily_budget_eur", None)


async def _block(engine: AsyncEngine, owner: UUID, ceiling: str) -> None:
    if ceiling == "account":
        async with AsyncSession(engine) as db:
            db.add(UserUsageLimit(user_id=owner, is_usage_blocked=True))
            await db.commit()
        await UsageLimitService.invalidate_cache_static(owner)
    else:
        settings.instance_daily_budget_eur = Decimal(0)
    assert not (await UsageLimitService.check_user_allowed(owner)).allowed


@pytest.mark.parametrize("ceiling", ["account", "instance", "between_batches"])
async def test_rebuild_budget_refusal_keeps_serving_data_and_retry_allowance(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    budgets: None,
    ceiling: str,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    original = tmp_path / str(owner) / str(document.space_id) / document.filename
    original.write_text("A complete synthetic passage. " * 200, encoding="utf-8")
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    monkeypatch.setattr(processing, "EMBEDDING_BATCH_SIZE", 1)
    await _prepare(async_engine, document, settings.rag_spaces_embedding_dimensions)

    async def provider(texts: list[str]) -> None:
        if ceiling == "between_batches":
            settings.instance_daily_budget_eur = Decimal(0)

    transport = EmbeddingTransport(before_response=provider)

    def client(generation: EmbeddingGeneration) -> GeminiRetrievalEmbeddings:
        return embedding_client(transport, generation.model, generation.dimensions)

    monkeypatch.setattr(processing, "get_rag_embeddings", client)
    if ceiling != "between_batches":
        await _block(async_engine, owner, ceiling)
    completed = await _process(document)
    assert [len(batch) for batch in transport.requests] == (
        [1] if ceiling == "between_batches" else []
    )
    assert not completed
    async with AsyncSession(async_engine) as db:
        stored = await db.get(RAGDocument, document.id)
        assert stored is not None
        assert stored.status == RAGDocumentStatus.PENDING
        assert stored.attempts == 0, "a quota pause must not exhaust the provider retry allowance"
        assert stored.worker_id is None and stored.error_code is None
        assert list(
            await db.scalars(select(RAGChunk.content).where(RAGChunk.document_id == document.id))
        ) == [_OLD_WORDS]


@pytest.mark.parametrize("ceiling", ["account", "instance"])
async def test_cold_query_cannot_spend_through_either_exhausted_ceiling(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    budgets: None,
    ceiling: str,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _block(async_engine, owner, ceiling)
    transport = EmbeddingTransport()

    def client(model: str, dimensions: int | None = None) -> GeminiRetrievalEmbeddings:
        assert dimensions is not None
        return embedding_client(transport, model, dimensions)

    monkeypatch.setattr(embedding, "get_rag_embeddings_for_model", client)
    previous = get_embedding_context()
    set_embedding_context(str(owner), "synthetic-budget-query")
    try:
        with pytest.raises(UsageLimitExceededError):
            await embedding.embed_rag_query_cached(f"Synthetic {uuid4()}", "synthetic-model", 8)
        assert not transport.requests
    finally:
        restore_embedding_context(previous)
        embedding.reset_rag_embeddings()


@pytest.mark.parametrize("owner", [None, "system"])
async def test_accountless_embedding_cost_is_recorded_without_charging_a_person(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, owner: str | None
) -> None:
    now = datetime.now(UTC)

    async def state() -> tuple[Decimal, int, int]:
        async with AsyncSession(async_engine) as db:
            row = await db.scalar(
                select(InstanceDailyBudget).where(InstanceDailyBudget.utc_day == now.date())
            )
            people = int(await db.scalar(select(func.count()).select_from(UserStatistics)) or 0)
            return (row.spent_cost_eur if row else Decimal(0), row.run_count if row else 0, people)

    before = await state()
    cost = Decimal("0.25")

    def price(**values: object) -> tuple[float, float]:
        assert values["model"] == "synthetic-embedding-model"
        assert values["prompt_tokens"] == 125
        return 0.3, float(cost)

    monkeypatch.setattr(instance_spend, "get_cached_cost_usd_eur", price)
    previous = get_embedding_context()
    tracker_token = current_tracker.set(None)
    restore_embedding_context(None)
    if owner is not None:
        set_embedding_context(owner, "system_rag_index")
    try:
        await persist_embedding_tokens("synthetic-embedding-model", 125, 0.3, "embed_documents")
        after = await state()
        assert after == (before[0] + cost, before[1] + 1, before[2])
    finally:
        restore_embedding_context(previous)
        current_tracker.reset(tracker_token)
        after = await state()
        if after[:2] != before[:2]:
            async with AsyncSession(async_engine) as db:
                await db.execute(
                    update(InstanceDailyBudget)
                    .where(InstanceDailyBudget.utc_day == now.date())
                    .values(
                        spent_cost_eur=InstanceDailyBudget.spent_cost_eur - (after[0] - before[0]),
                        run_count=InstanceDailyBudget.run_count - (after[1] - before[1]),
                    )
                )
                await db.commit()
