"""A fact-check is two owned paid acts: the second verifies the first one's claims alone."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.ai import door
from src.domains.news.ai.door import request_news_assist
from src.domains.news.ai.history import read_assist_history
from src.domains.news.ai.reading import read_assist
from src.domains.news.ai.requests import NewsAssistCommand, NewsAssistHistoryQuery
from src.domains.news.ai.schemas import NewsAssistKind
from src.domains.news.factcheck.registry import FactDomain
from src.domains.news.factcheck.research import NewsFactReading
from src.domains.news.factcheck.schemas import (
    NewsClaimsAnswer,
    NewsFactCheckAnswer,
    NewsFactClaim,
    NewsFactClaimDraft,
    NewsFactDocument,
    NewsFactEvidenceDraft,
    NewsFactGap,
    NewsFactResearch,
    NewsFactSignalDraft,
    NewsFactVerdictDraft,
)
from src.domains.news.factcheck.settlement import admit_claims, settle_fact_check
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsCallPermit, NewsJobState, NewsOperation, NewsUnit
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from src.infrastructure.web_content.html import NewsBlock
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_original_publication import commit_original
from tests.integration.domains.news.test_translation_jobs import translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]


async def _serve(engine: AsyncEngine, owner: UUID, job: UUID, result: object) -> None:
    """Serve one act as its executor would, with the answer the code admitted."""
    now = datetime.now(UTC)
    async with AsyncSession(engine) as db:
        claim = await NewsJobsRepository(db).claim_job(job, now=now)
        await db.commit()
    assert claim is not None

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        assert unit.assist is not None
        answer = result(unit) if callable(result) else result
        return NewsCallResult(await usage(owner, job, amount=0.0001), answer)

    assert await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=now)


def _claims(unit: NewsUnit) -> str:
    """The first act's answer: one claim quoting the article's last block."""
    assert unit.assist is not None and unit.assist.action == NewsAssistKind.CLAIMS
    article = unit.assist.evidence.documents[0]
    block = article.blocks[-1]
    listed = NewsClaimsAnswer(
        language="fr",
        claims=[
            NewsFactClaimDraft(
                statement="Une découverte a été présentée par des scientifiques.",
                kind="event",
                block=block.id,
                quote=block.text[:60],
                domains=[FactDomain.SCIENCE],
                sources=["cochrane", "pubmed"],
                queries=["découverte scientifique"],
            )
        ],
        # What the article says that is no fact to check (owner's method, 2026-12-05).
        signals=[
            NewsFactSignalDraft(
                kind="opinion",
                block=block.id,
                quote=block.text[:30],
                why="Une appréciation, rapportée comme telle.",
            )
        ],
    )
    return admit_claims(listed, article.blocks, language="fr").model_dump_json()


def _reading(claims: tuple[NewsFactClaim, ...], first_number: int) -> NewsFactReading:
    passage = "Une revue systématique de 2026 confirme cette découverte."
    return NewsFactReading(
        NewsFactResearch(
            status="used",
            provider="searxng",
            searched_at=datetime.now(UTC),
            searches=2,
            documents=(
                NewsFactDocument(
                    id=first_number,
                    claim=claims[0].id,
                    source="cochrane",
                    url="https://www.cochranelibrary.com/review/1",
                    title="Revue systématique",
                    read="page",
                    blocks=(NewsBlock("p1", "paragraph", passage),),
                ),
            ),
            gaps=(NewsFactGap(claim=claims[0].id, source="pubmed", reason="no_result"),),
        ),
        duration_ms=12,
    )


def _verdicts(unit: NewsUnit) -> str:
    """The second act's answer: one verdict resting on the supplied passage."""
    assert unit.assist is not None and unit.assist.fact is not None
    assert unit.assist.action == NewsAssistKind.FACT_CHECK
    document = unit.assist.fact.research.documents[0]
    written = NewsFactCheckAnswer(
        language="fr",
        verdicts=[
            NewsFactVerdictDraft(
                claim=1,
                verdict="confirmed",
                evidence=[
                    NewsFactEvidenceDraft(
                        document=document.id,
                        block="p1",
                        quote="Une revue systématique de 2026 confirme cette découverte",
                        fact="La découverte est confirmée par une revue systématique.",
                        value="",
                        date="2026",
                    )
                ],
                context="",
                confidence="high",
                confidence_reason="Une revue systématique, lue sur sa page.",
                unverified="",
            )
        ],
    )
    return settle_fact_check(written, unit.assist.fact, language="fr").model_dump_json()


async def test_the_second_act_verifies_the_claims_of_the_first_and_researches_once(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    researched: list[int] = []
    filed: list[str] = []

    async def research(
        claims: tuple[NewsFactClaim, ...], *, owner: UUID, language: str, first_number: int
    ) -> NewsFactReading:
        researched.append(first_number)
        return _reading(claims, first_number)

    async def file(reading: NewsFactReading, *, owner: UUID, run_id: str) -> None:
        filed.append(run_id)

    monkeypatch.setattr(door, "research_claims", research)
    monkeypatch.setattr(door, "file_fact_research", file)

    def check(first_act: UUID, refs: tuple[NewsContentRef, ...] = (ref,)) -> NewsAssistCommand:
        return NewsAssistCommand(
            command_id=uuid4(),
            action=NewsAssistKind.FACT_CHECK,
            refs=refs,
            claims_job_id=first_act,
        )

    first = await request_news_assist(
        context, NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.CLAIMS, refs=(ref,))
    )
    # Claims that are not listed yet cannot be verified, and nothing is researched for them.
    with pytest.raises(BaseAPIException) as early:
        await request_news_assist(context, check(first.job_id))
    assert early.value.status_code == 409 and researched == []

    await _serve(async_engine, owner, first.job_id, _claims)
    async with AsyncSession(async_engine) as db:
        listed = await read_assist(db, context, first.job_id)
    assert listed.action == NewsAssistKind.CLAIMS and listed.answer is None
    assert listed.claims is not None and listed.claims.listed == 1
    assert listed.claims.claims[0].sources == ("cochrane", "pubmed")
    assert [signal.kind for signal in listed.claims.signals] == ["opinion"]

    # Another account's first act is not found; another act is not a list of claims.
    with pytest.raises(BaseAPIException) as foreign:
        await request_news_assist(NewsReadContext(stranger, "fr"), check(first.job_id))
    assert foreign.value.status_code == 404 and researched == []

    second = await request_news_assist(context, check(first.job_id))
    assert second.job_id != first.job_id and researched == [2] and len(filed) == 1
    with pytest.raises(BaseAPIException) as wrong_act:
        await request_news_assist(context, check(second.job_id))
    assert wrong_act.value.status_code == 409

    # The same check asked again joins the act already planned: nothing is researched twice.
    again = await request_news_assist(context, check(first.job_id))
    assert again.job_id == second.job_id and researched == [2]

    async with AsyncSession(async_engine) as db:
        plan = await NewsJobsRepository(db).read_plan(owner, second.job_id)
        frozen = plan.units[0].assist
        assert frozen is not None and frozen.fact is not None
        assert frozen.fact.claims_job == first.job_id
        assert frozen.fact.research.documents[0].source == "cochrane"
        # What the first act flagged travels with its claims, frozen with the plan.
        assert frozen.fact.signals == listed.claims.signals and frozen.fact.signals_cut == 0
        operations = set(
            await db.scalars(select(NewsJob.operation).where(NewsJob.user_id == owner))
        )
        assert {NewsOperation.CLAIMS, NewsOperation.FACT_CHECK} <= operations

    await _serve(async_engine, owner, second.job_id, _verdicts)
    async with AsyncSession(async_engine) as db:
        view = await read_assist(db, context, second.job_id)
        assert view.action == NewsAssistKind.FACT_CHECK and view.answer is None
        assert view.fact_check is not None and view.fact is not None and view.claims is None
        (settled,) = view.fact_check.verdicts
        # One primary source read on its page settles the fact; its date is the page's own.
        assert settled.verdict == "confirmed" and settled.confidence == "high"
        assert settled.evidence[0].date == "2026"
        assert [gap.reason for gap in view.fact.research.gaps] == ["no_result"]
        assert view.fact.signals == listed.claims.signals
        assert view.job.usage.final and view.job.usage.billed_eur > 0
        history = await read_assist_history(db, context, NewsAssistHistoryQuery(refs=(ref,)))
        assert {entry.action for entry in history.items} == {
            NewsAssistKind.CLAIMS,
            NewsAssistKind.FACT_CHECK,
        }
        assert (
            await db.scalar(
                select(func.count())
                .select_from(NewsJob)
                .where(NewsJob.user_id == owner, NewsJob.state == NewsJobState.SUCCEEDED)
            )
            >= 2
        )
