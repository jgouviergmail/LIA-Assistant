"""Translations publish atomically under immutable evidence, locale and account ownership."""

from datetime import datetime, tzinfo
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_ARTICLE_SLOT, NEWS_CURATOR_SLOT, NEWS_TRANSLATION_SLOT
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.news.content import open_content
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPermit,
    NewsCallState,
    NewsJobState,
    NewsUnit,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticle, NewsArticleState, NewsPreferences, NewsSubscription
from src.domains.news.repository import NewsRepository
from src.domains.news.retries import NewsCallNotSent
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.translation import service as translation_service
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsReadContext,
    TranslatedBlock,
    TranslatedUnit,
    TranslationPart,
)
from src.domains.news.translation.service import ensure_translation, read_translation
from src.domains.users.models import User
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_storage import NOW, candidate

pytestmark = pytest.mark.integration


@pytest.fixture
def translation_tariff(monkeypatch: pytest.MonkeyPatch) -> None:
    # Admission and the scheduler must share the same simulated instant. A real
    # admission clock eventually puts due_at after the fixture's claim instant.
    class AdmissionClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)

    monkeypatch.setattr(translation_service, "datetime", AdmissionClock)
    # Every News slot is priced: their defaults are separate rows of LLM_DEFAULTS and need
    # not name one model (pricing the translation's alone broke the assists the day the
    # curator's default moved to another model).
    tariff = CachedModelPrice(1.0, 1.0, 1.0)
    models = {
        LLM_DEFAULTS[slot].model: tariff
        for slot in (NEWS_TRANSLATION_SLOT, NEWS_CURATOR_SLOT, NEWS_ARTICLE_SLOT)
    }
    monkeypatch.setattr(
        pricing_cache, "_local_cache", PricingCacheData(models, 1.0, NOW.timestamp())
    )
    monkeypatch.setattr(settings, "news_enabled", True)


async def article(engine: AsyncEngine, owner: UUID) -> NewsContentRef:
    async with AsyncSession(engine) as db:
        sub = await NewsSourcesService(db).subscribe_source(owner, candidate(), command_id=uuid4())
        repo = NewsRepository(db)
        claim = await repo.claim_source(sub.source_id, now=NOW)
        assert claim is not None
        receipt = await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
        ref = receipt.revisions[0]
        await db.commit()
        return NewsContentRef(article_id=ref.article_id, revision_id=ref.revision_id)


async def test_cold_read_is_passive_and_commands_join_one_locale_job(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner=owner, language="fr")
    assert await read_translation(context, ref, part=TranslationPart.METADATA) is None
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsJob).where(NewsJob.user_id == owner)
            )
            == 0
        )
    first = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    joined = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    assert joined.job_id == first.job_id and joined.state == NewsJobState.QUEUED
    other_language = await ensure_translation(
        NewsReadContext(owner=owner, language="zh-CN"),
        ref,
        part=TranslationPart.METADATA,
        command_id=uuid4(),
    )
    assert other_language.job_id != first.job_id
    async with AsyncSession(async_engine) as db:
        plan = await NewsJobsRepository(db).read_plan(owner, first.job_id)
        assert plan.publication is not None and plan.publication.ref == ref
        assert plan.publication.language == "fr"


async def finish_job(engine: AsyncEngine, owner: UUID, identity: UUID) -> None:
    async with AsyncSession(engine) as db:
        plan = await NewsJobsRepository(db).read_plan(owner, identity)
        assert plan.publication is not None
        await db.execute(
            update(User).where(User.id == owner).values(language=plan.publication.language)
        )
        await db.commit()

    async def translate(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        assert unit.translation is not None
        answer = TranslatedUnit(
            language=unit.translation.language,
            blocks=[TranslatedBlock(id=span.id, text=span.text) for span in unit.translation.spans],
        )
        return NewsCallResult(await usage(owner, identity, amount=0.0001), answer.model_dump_json())

    for _ in range(settings.news_calls_max):
        async with AsyncSession(engine) as db:
            jobs = NewsJobsRepository(db)
            claim = await jobs.claim_job(identity, now=NOW)
            await db.commit()
        if claim is None:
            return
        await run_news_unit(claim, invoke=translate, reconcile=reconcile_news_call, now=NOW)
    pytest.fail("translation did not reach a terminal state within its admitted bound")


@pytest.mark.parametrize("withdrawal", ["source", "revision", "language"])
async def test_withdrawn_evidence_is_rejected_before_any_model_dispatch(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    withdrawal: str,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        await db.commit()
    receipt = await ensure_translation(
        NewsReadContext(owner, "en"),
        ref,
        part=TranslationPart.METADATA,
        command_id=uuid4(),
    )
    async with AsyncSession(async_engine) as db:
        if withdrawal == "source":
            sub = await db.scalar(select(NewsSubscription).where(NewsSubscription.user_id == owner))
            assert sub is not None
            await NewsSourcesService(db).unsubscribe(owner, sub.id, expected_version=sub.version)
        elif withdrawal == "language":
            await db.execute(update(User).where(User.id == owner).values(language="fr"))
        else:
            original = await db.get(NewsArticle, ref.article_id)
            assert original is not None
            repo = NewsRepository(db)
            source_claim = await repo.claim_source(original.source_id, now=NOW)
            assert source_claim is not None
            await repo.apply_article_batch(
                source_claim, candidate(title="A corrected report").feed, fetched_at=NOW
            )
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        await db.commit()
    assert claim is not None

    async def forbidden(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        pytest.fail("withdrawn evidence reached the provider")

    assert not await run_news_unit(claim, invoke=forbidden, reconcile=reconcile_news_call, now=NOW)
    async with AsyncSession(async_engine) as db:
        calls = (
            await db.scalars(select(NewsJobCall).where(NewsJobCall.job_id == receipt.job_id))
        ).all()
        assert calls and all(call.state == NewsCallState.RELEASED for call in calls)


@pytest.mark.parametrize("withdrawal", ["pause", "hide"])
async def test_automatic_work_revalidates_source_pause_and_article_visibility(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    withdrawal: str,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
    receipt = await ensure_translation(
        NewsReadContext(owner, "en"),
        ref,
        part=TranslationPart.METADATA,
        command_id=uuid4(),
        work_class=NewsWorkClass.AUTOMATIC,
    )
    async with AsyncSession(async_engine) as db:
        if withdrawal == "pause":
            await db.execute(
                update(NewsSubscription)
                .where(NewsSubscription.user_id == owner)
                .values(paused=True)
            )
        else:
            db.add(NewsArticleState(user_id=owner, article_id=ref.article_id, hidden=True))
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        await db.commit()
    assert claim is not None

    async def forbidden(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        pytest.fail("withdrawn automatic work reached a model")

    assert not await run_news_unit(claim, invoke=forbidden, reconcile=reconcile_news_call, now=NOW)


async def test_saved_copy_keeps_its_paid_locale_after_unsubscribe_without_a_second_job(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner=owner, language="en")
    receipt = await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    assert await read_translation(context, ref, part=TranslationPart.BODY) is None
    await finish_job(async_engine, owner, receipt.job_id)
    assert await publish_translation(owner, receipt.job_id)
    expected = await read_translation(context, ref, part=TranslationPart.BODY)
    assert expected is not None and expected.blocks
    assert ref.article_id is not None and ref.revision_id is not None
    async with AsyncSession(async_engine) as db:
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        assert saved.stored_bytes == len(
            open_content(saved.content_encrypted).model_dump_json().encode()
        ) + len(expected.model_dump_json().encode())
        saved_ref = NewsContentRef(saved_id=saved.id)
        subscription = await db.scalar(
            select(NewsSubscription).where(NewsSubscription.user_id == owner)
        )
        assert subscription is not None
        await NewsSourcesService(db).unsubscribe(
            owner, subscription.id, expected_version=subscription.version
        )
        await db.commit()
    assert await read_translation(context, saved_ref, part=TranslationPart.BODY) == expected
    joined = await ensure_translation(
        context, saved_ref, part=TranslationPart.BODY, command_id=uuid4()
    )
    assert joined.job_id == receipt.job_id
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(NewsJob)
                .where(NewsJob.user_id == owner, NewsJob.canonical_id.is_(None))
            )
            == 1
        )


async def test_correction_before_publication_never_labels_old_words_as_the_new_revision(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner=owner, language="en")
    receipt = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    await finish_job(async_engine, owner, receipt.job_id)
    async with AsyncSession(async_engine) as db:
        original = await db.get(NewsArticle, ref.article_id)
        assert original is not None
        repo = NewsRepository(db)
        claim = await repo.claim_source(original.source_id, now=NOW)
        assert claim is not None
        await repo.apply_article_batch(
            claim, candidate(title="A corrected report").feed, fetched_at=NOW
        )
        await db.commit()
    assert not await publish_translation(owner, receipt.job_id)
    assert await read_translation(context, ref, part=TranslationPart.METADATA) is None


@pytest.mark.parametrize("uncertain", [False, True])
async def test_explicit_retry_has_a_new_command_but_never_relaunches_unknown_work(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    uncertain: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner, "en")
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        await db.commit()
    original = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    async with AsyncSession(async_engine) as db:
        claim = await NewsJobsRepository(db).claim_job(original.job_id, now=NOW)
        await db.commit()
    assert claim is not None

    async def refusal(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        if uncertain:
            raise TimeoutError("synthetic lost answer")
        raise NewsCallNotSent("synthetic schema refusal")

    if uncertain:
        with pytest.raises(TimeoutError):
            await run_news_unit(claim, invoke=refusal, reconcile=reconcile_news_call, now=NOW)
    else:
        await run_news_unit(claim, invoke=refusal, reconcile=reconcile_news_call, now=NOW)
    await publish_translation(owner, original.job_id)
    command = uuid4()
    if uncertain:
        with pytest.raises(BaseAPIException):
            await ensure_translation(
                context, ref, part=TranslationPart.METADATA, command_id=command, retry_refused=True
            )
        return
    fresh = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=command, retry_refused=True
    )
    replay = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=command, retry_refused=True
    )
    assert fresh.job_id == replay.job_id != original.job_id
    await finish_job(async_engine, owner, fresh.job_id)
    assert await publish_translation(owner, fresh.job_id)
    assert await read_translation(context, ref, part=TranslationPart.METADATA) is not None
