"""Explicit topics stay private, versioned and bounded without feeding learned memory."""

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.news.schemas import NewsTopicRules
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.topics import NewsTopicsService
from tests.integration.domains.news.test_storage import candidate, person

pytestmark = pytest.mark.integration


async def test_a_topic_can_be_disabled_without_losing_its_explicit_terms(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    service = NewsTopicsService(db_session)
    topic = await service.save_topic(
        owner.id,
        NewsTopicRules(label="Science", include=("space",), enabled=False),
        expected_version=0,
    )
    rules = await service.read_topic(owner.id, topic.id)
    assert not rules.enabled and rules.include == ("space",)


async def test_topic_limit_edit_and_delete_use_the_same_owner_and_version(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_topics_max", 1)
    owner, other = await person(db_session), await person(db_session)
    service = NewsTopicsService(db_session)
    topic = await service.save_topic(owner.id, NewsTopicRules(label="Science"), expected_version=0)
    with pytest.raises(BaseAPIException) as full:
        await service.save_topic(owner.id, NewsTopicRules(label="Space"), expected_version=0)
    assert full.value.status_code == 409
    updated = await service.save_topic(
        owner.id,
        NewsTopicRules(label="Space", exclude=("promotion",)),
        topic_id=topic.id,
        expected_version=1,
    )
    assert updated.version == 2
    with pytest.raises(BaseAPIException) as foreign:
        await service.delete_topic(other.id, topic.id, expected_version=2)
    assert foreign.value.status_code == 404
    with pytest.raises(BaseAPIException) as stale:
        await service.delete_topic(owner.id, topic.id, expected_version=1)
    assert stale.value.status_code == 409
    await service.delete_topic(owner.id, topic.id, expected_version=2)
    with pytest.raises(BaseAPIException) as absent:
        await service.read_topic(owner.id, topic.id)
    assert absent.value.status_code == 404


async def test_topic_cas_preserves_private_terms(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    service = NewsTopicsService(db_session)
    row = await service.save_topic(
        owner.id, NewsTopicRules(label="Science", include=("astronomie",)), expected_version=0
    )
    assert "astronomie" not in row.content_encrypted
    with pytest.raises(BaseAPIException) as refusal:
        await service.save_topic(
            owner.id, NewsTopicRules(label="Wrong"), topic_id=row.id, expected_version=0
        )
    assert refusal.value.status_code == 409
    assert (await service.read_topic(owner.id, row.id)).include == ("astronomie",)


async def test_topic_cannot_select_another_accounts_source(db_session: AsyncSession) -> None:
    owner, other = await person(db_session), await person(db_session)
    foreign = await NewsSourcesService(db_session).subscribe_source(
        other.id, candidate(), command_id=uuid4()
    )
    with pytest.raises(BaseAPIException) as refusal:
        await NewsTopicsService(db_session).save_topic(
            owner.id,
            NewsTopicRules(label="Science", subscription_ids=(foreign.id,)),
            expected_version=0,
        )
    assert refusal.value.status_code == 404
