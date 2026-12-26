"""Durable News runs file one native decision, including paid failures and uncertain endings."""

from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.llm_agent_config import LLMAgentConfig
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome
from src.domains.news.admission import NewsAdmission
from src.domains.news.job_state import NewsCallPermit, NewsUnit
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.retries import NewsCallNotSent
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from src.infrastructure.scheduler.news_decisions import file_news_decision, recover_news_decisions
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_native_receipts import usage

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


@pytest.mark.parametrize("ending", ["answer", "paid_refusal", "unknown", "not_sent"])
async def test_register_records_the_observed_outcome_once(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    ending: str,
) -> None:
    # The register measures the run up to the row's own `updated_at`, which reads the real
    # clock: a fixed start would outgrow the INTEGER milliseconds column after 24.8 days.
    now = datetime.now(UTC)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=now)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=now)
        assert claim is not None
        await db.commit()

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        if ending == "unknown":
            raise httpx.ReadTimeout("synthetic lost answer")
        if ending == "not_sent":
            raise NewsCallNotSent("synthetic preflight refusal")
        return NewsCallResult(
            await usage(owner, receipt.job_id), "validated" if ending == "answer" else None
        )

    if ending == "unknown":
        with pytest.raises(httpx.ReadTimeout):
            await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=now)
    else:
        await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=now)
    await recover_news_decisions()
    await file_news_decision(receipt.job_id)
    async with AsyncSession(async_engine) as db:
        rows = (
            await db.scalars(
                select(AgentDecision).where(AgentDecision.run_id == f"news:{receipt.job_id}")
            )
        ).all()
        if ending == "not_sent":
            assert not rows
        else:
            assert len(rows) == 1 and rows[0].user_id == owner
            assert rows[0].source == "user" and rows[0].segments == 1
            assert (
                rows[0].outcome
                == {
                    "answer": DecisionOutcome.ANSWERED,
                    "paid_refusal": DecisionOutcome.FAILED,
                    "unknown": DecisionOutcome.INTERRUPTED,
                }[ending]
            )
