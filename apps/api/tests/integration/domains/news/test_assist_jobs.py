"""Article assistance uses real owned evidence, native holds and no implicit preparation."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news import events
from src.domains.news.admission import NewsAdmission
from src.domains.news.ai.door import request_news_assist
from src.domains.news.ai.evidence import manual_evidence
from src.domains.news.ai.reading import read_assist
from src.domains.news.ai.requests import NewsAssistCommand
from src.domains.news.ai.schemas import (
    NewsAIAnswer,
    NewsAIPoint,
    NewsAIQuote,
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsWebContext,
    NewsWebSource,
)
from src.domains.news.ai.web_context import NewsWebReading
from src.domains.news.consultations import news_run_id
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallPermit, NewsJobState, NewsUnit
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.domains.users.models import User
from src.infrastructure.async_utils import wait_all_background_tasks
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from src.infrastructure.web_content.html import NewsBlock
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_original_publication import commit_original
from tests.integration.domains.news.test_translation_jobs import translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]


async def test_preview_comparison_is_explicit_and_never_prepares_or_reads_a_body(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    first, _, _ = await commit_original(async_engine, owner)
    second, _, _ = await commit_original(async_engine, owner, url="https://example.org/other.json")
    context = NewsReadContext(owner, "fr")
    for ref in (first, second):
        await ensure_translation(context, ref, part=TranslationPart.METADATA, command_id=uuid4())
    command = NewsAssistCommand.model_validate(
        {"command_id": uuid4(), "action": "compare", "refs": (first, second), "scope": "preview"}
    )
    async with AsyncSession(async_engine) as db:
        snapshot = await manual_evidence(db, context, command)
        assert {item.scope for item in snapshot.evidence.documents} == {"preview"}
        assert all(
            {block.id for block in item.blocks} == {"news_title", "news_preview"}
            for item in snapshot.evidence.documents
        )
        with pytest.raises(BaseAPIException) as unavailable:
            await manual_evidence(db, context, command.model_copy(update={"scope": "body"}))
        assert unavailable.value.status_code == 409


async def test_assist_requires_prepared_body_then_concurrent_commands_share_one_hold(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    command = NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.SUMMARIZE, refs=(ref,))
    with pytest.raises(BaseAPIException) as missing:
        await request_news_assist(context, command)
    assert missing.value.status_code == 409
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsJob).where(NewsJob.user_id == owner)
            )
            == 0
        )
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    first, joined = await asyncio.gather(
        request_news_assist(context, command),
        request_news_assist(context, command.model_copy(update={"command_id": uuid4()})),
    )
    assert first.job_id == joined.job_id and first.reserved_eur > 0

    async def no_new_plan(*args: object, **kwargs: object) -> None:
        raise AssertionError("retained assistance must reuse its frozen plan")

    with monkeypatch.context() as reuse:
        reuse.setattr("src.domains.news.ai.door.build_assist_plan", no_new_plan)
        replay = await request_news_assist(
            context, command.model_copy(update={"command_id": uuid4()})
        )
        assert replay.job_id == first.job_id
    async with AsyncSession(async_engine) as db:
        plan = await NewsJobsRepository(db).read_plan(owner, first.job_id)
        assert len(plan.units) == 1 and plan.units[0].assist is not None
        assert plan.units[0].assist.evidence.documents[0].ref == ref
        assert (
            await db.scalar(
                select(func.count())
                .select_from(NewsJobCall)
                .where(NewsJobCall.job_id == first.job_id)
            )
            == 1
        )
        view = await read_assist(db, context, first.job_id)
        assert view.answer is None and view.covered_articles == view.total_articles == 1
    changed = command.model_copy(update={"action": NewsAssistKind.EXPLAIN})
    with pytest.raises(BaseAPIException) as reused_command:
        await request_news_assist(context, changed)
    assert reused_command.value.status_code == 409

    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        jobs = NewsJobsRepository(db)
        claim = await jobs.claim_job(first.job_id, now=now)
        assert claim is not None
        assert await jobs.settle_job(claim, NewsJobState.FAILED, now=now)
        await db.commit()
    retry = command.model_copy(update={"command_id": uuid4(), "retry_job_id": first.job_id})
    retried, joined_retry = await asyncio.gather(
        request_news_assist(context, retry),
        request_news_assist(context, retry.model_copy(update={"command_id": uuid4()})),
    )
    assert retried.job_id == joined_retry.job_id != first.job_id


async def test_assist_revalidates_language_before_dispatch_and_never_admits_foreign_evidence(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    command = NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.SUMMARIZE, refs=(ref,))
    with pytest.raises(BaseAPIException) as foreign:
        await request_news_assist(NewsReadContext(other, "fr"), command)
    assert foreign.value.status_code == 404
    receipt = await request_news_assist(context, command)
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=now)
        assert claim is not None
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as stale:
            await NewsAdmission(db).mark_call_dispatched(claim, receipt.call_ids[0], now=now)
        assert stale.value.status_code == 409


@pytest.mark.parametrize("withdrawn", [False, True])
async def test_paid_assist_publishes_only_current_evidence_and_passive_reads_never_respend(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    withdrawn: bool,
) -> None:
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    command = NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.SUMMARIZE, refs=(ref,))
    receipt = await request_news_assist(context, command)
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=now)
        await db.commit()
    assert claim is not None

    await wait_all_background_tasks()
    announced: list[UUID] = []

    async def publish(owner_id: UUID) -> None:
        announced.append(owner_id)

    monkeypatch.setattr(events, "_publish", publish)

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        assert unit.assist is not None
        article = unit.assist.evidence.documents[0]
        block = article.blocks[-1]
        if withdrawn:
            async with AsyncSession(async_engine) as db:
                await db.execute(update(User).where(User.id == owner).values(language="en"))
                await db.commit()
        answer = NewsAIAnswer(
            language="fr",
            points=[
                NewsAIPoint(
                    kind="reported",
                    text="L'article présente une découverte.",
                    quotes=[NewsAIQuote(article=1, block=block.id, quote=block.text[:100])],
                )
            ],
            groups=[],
            matches=[],
            absent=False,
        )
        return NewsCallResult(
            await usage(owner, receipt.job_id, amount=0.0001), answer.model_dump_json()
        )

    await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=now)
    await wait_all_background_tasks()
    assert announced == [owner]
    async with AsyncSession(async_engine) as db:
        row = await NewsJobsRepository(db).owned(owner, receipt.job_id)
        assert row.state == (NewsJobState.CANCELLED if withdrawn else NewsJobState.SUCCEEDED)
        view = await read_assist(db, context, receipt.job_id)
        assert view.stale == withdrawn
        assert (view.answer is None) == withdrawn
        assert view.job.usage.final and view.job.usage.billed_eur > 0
        again = await read_assist(db, context, receipt.job_id)
        assert again == view
        assert (
            await db.scalar(
                select(func.count())
                .select_from(NewsJobCall)
                .where(NewsJobCall.job_id == receipt.job_id)
            )
            == 1
        )


async def test_an_explanation_searches_the_web_once_and_files_it_under_its_own_run(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public search is made once, frozen with the plan, and filed under the act's run."""
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    searches: list[str] = []
    filed: list[tuple[str, str]] = []

    async def search(snapshot: NewsAssistSnapshot, *, owner: UUID, language: str) -> NewsWebReading:
        searches.append(language)
        page = NewsWebSource(
            id=len(snapshot.evidence.documents) + 1,
            url="https://autre.example/contexte",
            site="autre.example",
            title="Une découverte replacée dans son contexte",
            blocks=(NewsBlock("web_excerpt", "paragraph", "Une étude voisine couvre vingt ans."),),
        )
        return NewsWebReading(
            NewsWebContext(
                status="used",
                provider="searxng",
                query=snapshot.evidence.documents[0].title,
                searched_at=datetime.now(UTC),
                sources=(page,),
            ),
            duration_ms=12,
        )

    async def file(reading: NewsWebReading, *, owner: UUID, run_id: str) -> None:
        filed.append((reading.context.status, run_id))

    monkeypatch.setattr("src.domains.news.ai.door.read_web_context", search)
    monkeypatch.setattr("src.domains.news.ai.door.file_web_reading", file)

    # « In brief » reads the article alone: no search is made for it.
    brief = await request_news_assist(
        context, NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.SUMMARIZE, refs=(ref,))
    )
    assert searches == [] and filed == []

    command = NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.EXPLAIN, refs=(ref,))
    receipt = await request_news_assist(context, command)
    assert receipt.job_id != brief.job_id
    assert searches == ["fr"]
    assert filed == [("used", news_run_id(receipt.job_id))]

    async with AsyncSession(async_engine) as db:
        plan = await NewsJobsRepository(db).read_plan(owner, receipt.job_id)
        snapshot = plan.units[0].assist
        assert snapshot is not None and snapshot.web is not None
        assert snapshot.web.status == "used"
        assert [source.site for source in snapshot.web.sources] == ["autre.example"]
        # The page's words are evidence the model reads; its address is not.
        assert "Une étude voisine couvre vingt ans." in plan.units[0].user
        assert "https://autre.example/contexte" not in plan.units[0].user
        # A reading of the act shows what the search became, before any answer is written.
        view = await read_assist(db, context, receipt.job_id)
        assert view.answer is None and view.web is not None
        assert view.web.sources[0].url == "https://autre.example/contexte"

    # The same act asked again is read as it was planned: no second search, no second filing.
    again = await request_news_assist(context, command.model_copy(update={"command_id": uuid4()}))
    assert again.job_id == receipt.job_id
    assert searches == ["fr"] and len(filed) == 1
