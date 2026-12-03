"""Explicit topics constrain AI citations before dispatch and invalidate retained interpretations."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.ai.eligibility import assist_evidence_is_current
from src.domains.news.ai.feed import prepare_feed_evidence
from src.domains.news.ai.schemas import NewsAssistKind
from src.domains.news.ai.subjects import read_subjects
from src.domains.news.models import NewsPreferences
from src.domains.news.schemas import NewsTopicRules
from src.domains.news.topics import NewsTopicsService
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_original_publication import commit_original
from tests.integration.domains.news.test_storage import NOW

pytestmark = pytest.mark.integration


async def test_classification_uses_only_owned_enabled_rules_and_obeys_exclusions_and_sources(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    first, source, _ = await commit_original(async_engine, owner)
    second, _, _ = await commit_original(async_engine, owner, url="https://example.org/other.json")
    context = NewsReadContext(owner, "fr")
    for ref in (first, second):
        await ensure_translation(context, ref, part=TranslationPart.METADATA, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True, topics_enabled=True, version=1))
        topics = NewsTopicsService(db)
        restricted = await topics.save_topic(
            owner,
            NewsTopicRules(label="Coast", include=("coast",), subscription_ids=(source,)),
            expected_version=0,
        )
        excluded = await topics.save_topic(
            owner,
            NewsTopicRules(
                label="Exclude discovery", include=("science",), exclude=("DÉCOUVERTE",)
            ),
            expected_version=0,
        )
        disabled = await topics.save_topic(
            owner,
            NewsTopicRules(label="Disabled", enabled=False, include=("science",)),
            expected_version=0,
        )
        foreign = await topics.save_topic(
            stranger,
            NewsTopicRules(label="Private foreign topic", include=("science",)),
            expected_version=0,
        )
        identifiers = restricted.id, excluded.id, disabled.id, foreign.id
        await db.commit()
    snapshot = await prepare_feed_evidence(context, NewsAssistKind.CLASSIFY, now=NOW)
    assert snapshot is not None
    restricted_id, excluded_id, disabled_id, foreign_id = identifiers
    by_id = {subject.id: subject for subject in snapshot.subjects}
    assert set(by_id) == {restricted_id, excluded_id}
    assert disabled_id not in by_id and foreign_id not in by_id
    assert by_id[excluded_id].eligible_articles == ()
    expected_article = next(
        article.id for article in snapshot.evidence.documents if article.ref == first
    )
    assert by_id[restricted_id].eligible_articles == (expected_article,)
    async with AsyncSession(async_engine) as db:
        assert await assist_evidence_is_current(db, owner, snapshot, automatic=True)
        topics = NewsTopicsService(db)
        await topics.save_topic(
            owner,
            NewsTopicRules(label="Disabled changed", enabled=False, include=("science",)),
            topic_id=disabled_id,
            expected_version=1,
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        _, fingerprint = await read_subjects(db, owner, snapshot.evidence)
        assert fingerprint != snapshot.topics_version
        assert not await assist_evidence_is_current(db, owner, snapshot, automatic=True)
