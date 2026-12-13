"""A refused translation is offered again by itself, unless its outcome is unknown.

Production, 2026-12-13: 103 titles counted « awaiting translation » that nothing would ever
prepare. 93 had been refused by a figure rule corrected eight days before; a refusal retired
its article for good, whatever refused it. A projection now records its verdict
(`translation/retry_policy.py`) and the automatic pass offers it again when it is due.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Self
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import (
    NEWS_TRANSLATION_RULES_VERSION,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.job_state import NewsCallPermit, NewsUnit, NewsWorkClass
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.models import NewsArticle, NewsPreferences
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.retries import NewsCallNotSent
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.translation import publication, retry_policy
from src.domains.news.translation.automatic import take_metadata_candidates
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsReadContext,
    TranslationPart,
    TranslationState,
)
from src.domains.news.translation.service import ensure_translation
from src.domains.users.models import User
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_storage import NOW, candidate
from tests.integration.domains.news.test_translation_jobs import (
    article,
    finish_job,
    translation_tariff,
)

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]

Invoke = Callable[[NewsCallPermit, NewsUnit, LLMAgentConfig], Awaitable[NewsCallResult]]


@pytest.fixture
def refusal_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verdicts are dated by the same simulated instant as admission and claims."""

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Self:
            instant = cls.fromtimestamp(NOW.timestamp(), tz or UTC)
            return instant if tz is not None else instant.replace(tzinfo=None)

    monkeypatch.setattr(publication, "datetime", Clock)


async def _admitted(engine: AsyncEngine, owner: UUID) -> tuple[NewsReadContext, NewsContentRef]:
    """An English reader with collection on, and its article's title admitted as automatic work."""
    ref = await article(engine, owner)
    async with AsyncSession(engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
    return NewsReadContext(owner, "en"), ref


async def _run(engine: AsyncEngine, job_id: UUID, invoke: Invoke) -> None:
    async with AsyncSession(engine) as db:
        claim = await NewsJobsRepository(db).claim_job(job_id, now=NOW)
        await db.commit()
    assert claim is not None
    await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)


async def _admit(context: NewsReadContext, ref: NewsContentRef) -> UUID:
    receipt = await ensure_translation(
        context,
        ref,
        part=TranslationPart.METADATA,
        command_id=uuid4(),
        work_class=NewsWorkClass.AUTOMATIC,
    )
    return receipt.job_id


def _refused_answer(owner: UUID) -> Invoke:
    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        # Billed, and nothing usable: what a figure rule refusing the answer leaves.
        return NewsCallResult(await usage(owner, permit.job_id, amount=0.0001), None)

    return invoke


async def _never_sent(
    permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
) -> NewsCallResult:
    raise NewsCallNotSent("synthetic preflight refusal")


async def _projection(engine: AsyncEngine, owner: UUID, ref: NewsContentRef) -> NewsTranslation:
    async with AsyncSession(engine) as db:
        row = await db.scalar(
            select(NewsTranslation).where(
                NewsTranslation.user_id == owner,
                NewsTranslation.revision_id == ref.revision_id,
                NewsTranslation.part == TranslationPart.METADATA,
            )
        )
        assert row is not None
        return row


async def _candidates(engine: AsyncEngine, owner: UUID, at: datetime) -> set[UUID]:
    async with AsyncSession(engine) as db:
        taken = await take_metadata_candidates(db, now=at, limit=10, owners=(owner,))
        await db.rollback()
    return {ref.revision_id for _, ref in taken if ref.revision_id is not None}


async def test_a_refused_paid_answer_is_offered_again_after_its_wait(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    first = await _admit(context, ref)
    await _run(async_engine, first, _refused_answer(owner))
    assert not await publish_translation(owner, first)

    refused = await _projection(async_engine, owner, ref)
    assert refused.state == TranslationState.REFUSED
    assert (refused.attempts, refused.rules_version) == (1, NEWS_TRANSLATION_RULES_VERSION)
    due = NOW + timedelta(seconds=settings.news_translation_retry_waits_seconds[0])
    assert refused.retry_at == due
    # Waiting its turn: not offered before its wait ends, offered from then on.
    assert ref.revision_id not in await _candidates(async_engine, owner, due - timedelta(minutes=1))
    assert ref.revision_id in await _candidates(async_engine, owner, due)

    # Its wait over (admission runs on the frozen clock), the automatic pass re-admits it as
    # a fresh act on the same projection.
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsTranslation).where(NewsTranslation.job_id == first).values(retry_at=NOW)
        )
        await db.commit()
    second = await _admit(context, ref)
    assert second != first
    again = await _projection(async_engine, owner, ref)
    assert (again.state, again.job_id, again.retry_at) == (TranslationState.WAITING, second, None)
    await finish_job(async_engine, owner, second)
    assert await publish_translation(owner, second)
    assert (await _projection(async_engine, owner, ref)).state == TranslationState.READY


async def test_a_refusal_before_any_call_left_is_offered_again_at_once(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """Production, 2026-12-11: a change of language turned 13 queued titles into refusals."""
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    job = await _admit(context, ref)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="fr"))
        await db.commit()

    async def forbidden(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        pytest.fail("a call left after its evidence was withdrawn")

    await _run(async_engine, job, forbidden)
    await publish_translation(owner, job)

    refused = await _projection(async_engine, owner, ref)
    assert (refused.state, refused.attempts, refused.retry_at) == (
        TranslationState.REFUSED,
        0,
        NOW,
    )
    # Back in that language, the title is a candidate at once: nothing was spent on it.
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        await db.commit()
    assert ref.revision_id in await _candidates(async_engine, owner, NOW)


async def test_a_call_that_left_and_got_no_words_waits_whether_billed_or_not(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """A provider refusing the words, or a slot that cannot run, would refuse them again now."""
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    job = await _admit(context, ref)
    await _run(async_engine, job, _never_sent)
    await publish_translation(owner, job)

    refused = await _projection(async_engine, owner, ref)
    assert (refused.attempts, refused.retry_at) == (
        1,
        NOW + timedelta(seconds=settings.news_translation_retry_waits_seconds[0]),
    )
    assert ref.revision_id not in await _candidates(async_engine, owner, NOW)


async def test_an_unknown_outcome_is_never_offered_again_even_under_new_rules(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    job = await _admit(context, ref)

    async def lost(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        raise TimeoutError("synthetic lost answer")

    with pytest.raises(TimeoutError):
        await _run(async_engine, job, lost)
    await publish_translation(owner, job)

    refused = await _projection(async_engine, owner, ref)
    assert (refused.state, refused.retry_at, refused.rules_version) == (
        TranslationState.REFUSED,
        None,
        None,
    )
    # Past the longest wait, well within the 30-day retention (an expired article is no
    # candidate at all, which would make the assertion below hold for the wrong reason).
    later = NOW + timedelta(days=2)
    assert ref.revision_id not in await _candidates(async_engine, owner, later)
    monkeypatch.setattr(
        retry_policy, "NEWS_TRANSLATION_RULES_VERSION", NEWS_TRANSLATION_RULES_VERSION + 1
    )
    assert ref.revision_id not in await _candidates(async_engine, owner, later)


async def test_attempts_spent_wait_for_the_person_until_the_rules_change(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    for _ in range(retry_policy.attempts_max()):
        job = await _admit(context, ref)
        await _run(async_engine, job, _refused_answer(owner))
        await publish_translation(owner, job)
        # The next attempt is due once its wait ends; jump there as the pass would.
        async with AsyncSession(async_engine) as db:
            await db.execute(
                update(NewsTranslation)
                .where(NewsTranslation.user_id == owner, NewsTranslation.retry_at.is_not(None))
                .values(retry_at=NOW)
            )
            await db.commit()

    spent = await _projection(async_engine, owner, ref)
    assert (spent.attempts, spent.retry_at) == (retry_policy.attempts_max(), None)
    # Past the longest wait, well within the 30-day retention (an expired article is no
    # candidate at all, which would make the assertion below hold for the wrong reason).
    later = NOW + timedelta(days=2)
    assert ref.revision_id not in await _candidates(async_engine, owner, later)
    # A rule that would decide differently: every refusal judged under the old one is due.
    monkeypatch.setattr(
        retry_policy, "NEWS_TRANSLATION_RULES_VERSION", NEWS_TRANSLATION_RULES_VERSION + 1
    )
    assert ref.revision_id in await _candidates(async_engine, owner, later)


async def test_a_correction_leaves_its_old_revision_alone_and_offers_the_new_one(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """A stale projection belongs to its revision: the corrected one is a candidate of its own."""
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    job = await _admit(context, ref)
    await finish_job(async_engine, owner, job)
    async with AsyncSession(async_engine) as db:
        original = await db.get(NewsArticle, ref.article_id)
        assert original is not None
        repo = NewsRepository(db)
        claim = await repo.claim_source(original.source_id, now=NOW)
        assert claim is not None
        receipt = await repo.apply_article_batch(
            claim, candidate(title="A corrected report").feed, fetched_at=NOW
        )
        corrected = receipt.revisions[0].revision_id
        await db.commit()
    assert not await publish_translation(owner, job)

    stale = await _projection(async_engine, owner, ref)
    assert (stale.state, stale.attempts, stale.retry_at) == (TranslationState.STALE, 1, NOW)
    assert await _candidates(async_engine, owner, NOW) == {corrected}


async def test_the_page_says_what_waits_and_what_only_the_person_can_retry(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """A scheduled retry waits; an unknown outcome waits for the person: both stay unsearchable."""
    owner = await commit_owner(async_engine, committed_user_ids)
    context, ref = await _admitted(async_engine, owner)
    job = await _admit(context, ref)
    await _run(async_engine, job, _refused_answer(owner))
    await publish_translation(owner, job)
    async with AsyncSession(async_engine) as db:
        page = await read_news_page(db, owner, NewsQuery(), language="en", now=NOW)
    assert (page.unsearchable, page.untranslatable) == (1, 0)
    assert page.by_translation == {"pending": 1}

    async with AsyncSession(async_engine) as db:
        # Its attempts spent: nothing offers it again by itself.
        await db.execute(
            update(NewsTranslation)
            .where(NewsTranslation.job_id == job)
            .values(attempts=retry_policy.attempts_max(), retry_at=None)
        )
        await db.commit()
        page = await read_news_page(db, owner, NewsQuery(), language="en", now=NOW)
    assert (page.unsearchable, page.untranslatable) == (1, 1)
    assert page.by_translation == {"unavailable": 1}
