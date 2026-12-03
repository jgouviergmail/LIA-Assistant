"""Independent feed options make fair progress even when a previous account cannot spend."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_AI_DAY_WINDOW_HOURS, NEWS_QUERY_IDS_MAX
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.admission import NewsAdmission
from src.domains.news.ai.automatic import prepare_news_assists, take_assist_candidates
from src.domains.news.ai.door import build_assist_plan
from src.domains.news.ai.feed import prepare_feed_evidence
from src.domains.news.ai.history import read_feed_assists, read_feed_brief
from src.domains.news.ai.schemas import NewsAIAnswer, NewsAIPoint, NewsAIQuote, NewsAssistKind
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import (
    NewsCallPermit,
    NewsJobRequest,
    NewsJobState,
    NewsOperation,
    NewsUnit,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.models import NewsPreferences, NewsSubscription
from src.domains.news.overview import read_news_overview
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.domains.users.models import User
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_original_publication import commit_original
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]


async def test_automatic_selection_has_no_interactive_filter_ceiling_and_excludes_paused(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(settings, "news_sources_max", NEWS_QUERY_IDS_MAX + 2)
    owner = await commit_owner(async_engine, committed_user_ids)
    context = NewsReadContext(owner, "fr")
    paused, subscription, _ = await commit_original(async_engine, owner)
    await ensure_translation(context, paused, part=TranslationPart.METADATA, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True, digest_enabled=True, version=1))
        await db.execute(
            update(NewsSubscription).where(NewsSubscription.id == subscription).values(paused=True)
        )
        await db.commit()
    for index in range(NEWS_QUERY_IDS_MAX + 1):
        ready, _, _ = await commit_original(
            async_engine, owner, url=f"https://example.org/selection-{index}.json"
        )
    await ensure_translation(context, ready, part=TranslationPart.METADATA, command_id=uuid4())
    snapshot = await prepare_feed_evidence(context, NewsAssistKind.DIGEST, now=NOW)
    assert snapshot is not None
    assert snapshot.evidence.total == NEWS_QUERY_IDS_MAX + 1
    assert tuple(article.ref for article in snapshot.evidence.documents) == (ready,)


async def test_two_failed_refreshes_keep_the_last_successful_feed_answer(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    monkeypatch.setattr(settings, "news_account_daily_eur", 100)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.METADATA, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True, digest_enabled=True, version=1))
        await db.commit()
    snapshot = await prepare_feed_evidence(context, NewsAssistKind.DIGEST, now=NOW)
    assert snapshot is not None
    plan = await build_assist_plan(snapshot)
    identities: list[UUID] = []
    now = datetime.now(UTC)
    for offset in range(3):
        instant = now + timedelta(seconds=offset)
        async with AsyncSession(async_engine) as db:
            receipt = await NewsAdmission(db).admit_plan(
                owner,
                NewsJobRequest(
                    command_id=uuid4(),
                    operation=NewsOperation.DIGEST,
                    identity=hashlib.sha256(uuid4().bytes).hexdigest(),
                    work_class=NewsWorkClass.OPTIONAL,
                ),
                plan,
                now=instant,
            )
            jobs = NewsJobsRepository(db)
            claim = await jobs.claim_job(receipt.job_id, now=instant)
            assert claim is not None
            identities.append(receipt.job_id)
            if offset:
                assert await jobs.settle_job(claim, NewsJobState.FAILED, now=instant)
            await db.commit()
        if offset == 0:

            async def invoke(
                permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
            ) -> NewsCallResult:
                assert unit.assist is not None
                block = unit.assist.evidence.documents[0].blocks[-1]
                answer = NewsAIAnswer(
                    language="fr",
                    absent=False,
                    points=[
                        NewsAIPoint(
                            kind="reported",
                            text="L'article présente une découverte.",
                            quotes=[NewsAIQuote(article=1, block=block.id, quote=block.text[:100])],
                        )
                    ],
                    groups=[],
                    matches=[],
                )
                return NewsCallResult(
                    await usage(permit.user_id, permit.job_id, amount=0.0001),
                    answer.model_dump_json(),
                )

            await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=instant)
    async with AsyncSession(async_engine) as db:
        panels = await read_feed_assists(db, context)
        assert len(panels) == 1
        assert panels[0].current.job.job_id == identities[-1]
        assert panels[0].previous is not None
        assert panels[0].previous.job.job_id == identities[0]
        assert panels[0].previous.answer is not None
        # The home shows the newest WRITTEN digest, whatever failed after it, reduced to its
        # points: a preview never carries the evidence it was written from.
        written = await read_feed_brief(db, context)
        assert written is not None and written.job.job_id == identities[0]
        job_count = await db.scalar(select(func.count()).select_from(NewsJob))
        overview = await read_news_overview(db, owner, language="fr", limit=3, now=now)
        assert overview.brief is not None and overview.brief.language == "fr"
        # Each point names the ONE article that illustrates it, never the passages quoted.
        (point,) = overview.brief.points
        assert point.text == "L'article présente une découverte."
        assert point.ref == ref and point.has_image is False
        assert set(type(overview.brief).model_fields) == {"language", "created_at", "points"}
        assert set(type(point).model_fields) == {"text", "ref", "has_image"}
        # A brief is never shown in a language it was not written in.
        assert await read_feed_brief(db, NewsReadContext(owner, "en")) is None
        assert (await read_news_overview(db, owner, language="en", limit=3, now=now)).brief is None
        # Switched off, the record stays and the home stops showing it.
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(digest_enabled=False)
        )
        assert await read_feed_brief(db, context) is None
        assert (await read_news_overview(db, owner, language="fr", limit=3, now=now)).brief is None
        # Reading admitted, retried and billed nothing.
        assert await db.scalar(select(func.count()).select_from(NewsJob)) == job_count


async def test_three_independent_cursors_prevent_account_and_option_starvation(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owners = [await commit_owner(async_engine, committed_user_ids) for _ in range(2)]
    async with AsyncSession(async_engine) as db:
        db.add_all(
            [
                NewsPreferences(
                    user_id=owner,
                    enabled=True,
                    digest_enabled=True,
                    topics_enabled=True,
                    grouping_enabled=True,
                    frequency_minutes=60,
                )
                for owner in owners
            ]
        )
        await db.commit()
    seen: list[tuple[UUID, NewsAssistKind]] = []
    for offset in range(6):
        async with AsyncSession(async_engine) as db:
            candidates = await take_assist_candidates(
                db, now=NOW + timedelta(seconds=offset), limit=1
            )
            await db.commit()
        assert len(candidates) == 1
        seen.append((candidates[0][0].owner, candidates[0][1]))
    assert set(seen) == {
        (owner, kind)
        for owner in owners
        for kind in (NewsAssistKind.DIGEST, NewsAssistKind.CLASSIFY, NewsAssistKind.GROUP)
    }
    async with AsyncSession(async_engine) as db:
        assert await take_assist_candidates(db, now=NOW + timedelta(minutes=10), limit=2) == ()


async def test_feed_uses_prepared_previews_and_exact_scope_without_preparing_article_bodies(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True, digest_enabled=True, version=1))
        await db.commit()
    assert await prepare_feed_evidence(context, NewsAssistKind.DIGEST, now=NOW) is None
    await ensure_translation(context, ref, part=TranslationPart.METADATA, command_id=uuid4())
    snapshot = await prepare_feed_evidence(context, NewsAssistKind.DIGEST, now=NOW)
    assert snapshot is not None and snapshot.evidence.total == 1
    assert snapshot.evidence.documents[0].scope == "preview"
    assert snapshot.evidence.documents[0].ref == ref
    assert snapshot.preferences_version == 1
    # « The essentials » are the DAY's: an article the window no longer holds is not read,
    # and a window holding nothing writes nothing — never yesterday's words as today's.
    inside = NOW + timedelta(hours=NEWS_AI_DAY_WINDOW_HOURS) - timedelta(minutes=1)
    outside = NOW + timedelta(hours=NEWS_AI_DAY_WINDOW_HOURS, minutes=1)
    kept = await prepare_feed_evidence(context, NewsAssistKind.DIGEST, now=inside)
    assert kept is not None and kept.evidence.total == 1
    assert await prepare_feed_evidence(context, NewsAssistKind.DIGEST, now=outside) is None


async def test_old_language_optional_result_does_not_break_the_new_language_feed(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    await ensure_translation(
        NewsReadContext(owner, "fr"), ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True, digest_enabled=True, version=1))
        await db.commit()
    await prepare_news_assists(now=NOW)
    async with AsyncSession(async_engine) as db:
        assert len(await read_feed_assists(db, NewsReadContext(owner, "fr"))) == 1
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert await read_feed_assists(db, NewsReadContext(owner, "en")) == ()
