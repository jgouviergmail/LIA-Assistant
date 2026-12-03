"""An acknowledged new act retains the old uncertain liability and cannot double-admit."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.budget import read_exposure
from src.domains.news.job_state import NewsCallPermit, NewsJobState, NewsUnit
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import article, translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]


async def test_new_request_is_linked_and_old_hold_still_bounds_it(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    old = await ensure_translation(context, ref, part=TranslationPart.METADATA, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        claim = await NewsJobsRepository(db).claim_job(old.job_id, now=NOW)
        await db.commit()
    assert claim is not None

    async def lost(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        raise TimeoutError("synthetic loss after send")

    with pytest.raises(TimeoutError):
        await run_news_unit(claim, invoke=lost, reconcile=reconcile_news_call, now=NOW)
    command = uuid4()
    cap = settings.news_account_daily_eur
    monkeypatch.setattr(settings, "news_account_daily_eur", old.reserved_eur)
    with pytest.raises(BaseAPIException):
        await ensure_translation(
            context,
            ref,
            part=TranslationPart.METADATA,
            command_id=command,
            replaces_uncertain_job=old.job_id,
        )
    monkeypatch.setattr(settings, "news_account_daily_eur", cap)
    first, replay = await asyncio.gather(
        *(
            ensure_translation(
                context,
                ref,
                part=TranslationPart.METADATA,
                command_id=command,
                replaces_uncertain_job=old.job_id,
            )
            for _ in range(2)
        )
    )
    assert first.job_id == replay.job_id != old.job_id
    async with AsyncSession(async_engine) as db:
        jobs = NewsJobsRepository(db)
        original = await jobs.receipt(await jobs.owned(owner, old.job_id))
        replacement = await jobs.owned(owner, first.job_id)
        assert original.state == NewsJobState.UNCERTAIN
        assert original.reserved_eur == old.reserved_eur
        assert replacement.replaces_job_id == old.job_id
        exposure = await read_exposure(db, owner, now=datetime.now(UTC))
        assert sum(part.account for part in exposure) == old.reserved_eur + first.reserved_eur
    with pytest.raises(BaseAPIException):
        await ensure_translation(
            context,
            ref,
            part=TranslationPart.METADATA,
            command_id=uuid4(),
            replaces_uncertain_job=old.job_id,
        )
