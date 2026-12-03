"""Personal News allowances are enforced at their real SQL command boundary."""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_TOPIC_TERMS_MAX, NEWS_TOPICS_MAX_BOUND
from src.core.exceptions import BaseAPIException
from src.domains.news.admission import NewsAdmission
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.schemas import NewsPreferencesPatch, NewsTopicRules
from src.domains.news.topics import NewsTopicsService
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_personal_controls_survive_partial_edits_and_never_change_another_account(
    db_session: AsyncSession,
) -> None:
    first, second = await person(db_session), await person(db_session)
    service = NewsPreferencesService(db_session)
    baseline = await service.read_preferences(second.id)
    choices = {
        "topics_max": settings.news_topics_max + 1,
        "retention_days": settings.news_retention_days + 1,
        "tombstone_days": settings.news_tombstone_days + 1,
        "sweep_seconds": settings.news_sweep_seconds + 5,
        "account_daily_eur": Decimal("2"),
    }
    saved = await service.save_preferences(
        first.id, NewsPreferencesPatch.model_validate(choices), expected_version=0
    )
    assert saved.version == 1
    assert {key: saved.model_dump()[key] for key in choices} == choices
    changed = await service.save_preferences(
        first.id, NewsPreferencesPatch(frequency_minutes=None), expected_version=1
    )
    assert changed.frequency_minutes is None
    assert {key: changed.model_dump()[key] for key in choices} == choices
    assert await service.read_preferences(second.id) == baseline
    with pytest.raises(BaseAPIException) as stale:
        await service.save_preferences(
            first.id, NewsPreferencesPatch(topics_max=1), expected_version=1
        )
    assert stale.value.status_code == 409
    assert await service.read_preferences(first.id) == changed


async def test_lowering_the_topic_allowance_preserves_existing_rules_and_edits(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    preferences = NewsPreferencesService(db_session)
    await preferences.save_preferences(
        owner.id, NewsPreferencesPatch(topics_max=2), expected_version=0
    )
    topics = NewsTopicsService(db_session)
    rows = [
        await topics.save_topic(
            owner.id,
            NewsTopicRules(label=f"Topic {index}", include=(f"term{index}",)),
            expected_version=0,
            creation_command=uuid4(),
        )
        for index in range(2)
    ]
    await preferences.save_preferences(
        owner.id, NewsPreferencesPatch(topics_max=1), expected_version=1
    )
    edited = await topics.save_topic(
        owner.id,
        NewsTopicRules(label="Changed", include=("term",)),
        expected_version=1,
        topic_id=rows[0].id,
    )
    assert edited.id == rows[0].id and edited.version == 2
    with pytest.raises(BaseAPIException) as full:
        await topics.save_topic(
            owner.id,
            NewsTopicRules(label="Additional", include=("extra",)),
            expected_version=0,
            creation_command=uuid4(),
        )
    assert full.value.status_code == 409


async def test_news_budget_is_personal_and_has_no_additional_instance_ceiling(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owners = [await person(db_session) for _ in range(2)]
    preferences = NewsPreferencesService(db_session)
    for owner in owners:
        await preferences.save_preferences(
            owner.id, NewsPreferencesPatch(account_daily_eur=Decimal("2")), expected_version=0
        )
        # Two separate accounts may each reserve more than the retired News-specific cap.
        receipt = await NewsAdmission(db_session).admit_plan(
            owner.id, request(), plan(tokens=1_000_000), now=NOW
        )
        assert receipt.reserved_eur > Decimal("1")
    await preferences.save_preferences(
        owners[0].id, NewsPreferencesPatch(account_daily_eur=Decimal(0)), expected_version=1
    )
    with pytest.raises(BaseAPIException) as blocked:
        await NewsAdmission(db_session).admit_plan(owners[0].id, request(), plan(tokens=1), now=NOW)
    assert blocked.value.status_code == 429


async def test_lowering_the_allowance_rechecks_unsent_work_without_erasing_its_hold(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    admission = NewsAdmission(db_session)
    receipt = await admission.admit_plan(owner.id, request(), plan(), now=NOW)
    claim = await NewsJobsRepository(db_session).claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    await NewsPreferencesService(db_session).save_preferences(
        owner.id,
        NewsPreferencesPatch(account_daily_eur=Decimal(0)),
        expected_version=0,
    )
    with pytest.raises(BaseAPIException) as blocked:
        await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    assert blocked.value.status_code == 429
    call = await db_session.get(NewsJobCall, receipt.call_ids[0], populate_existing=True)
    assert call is not None and call.state == NewsCallState.RESERVED
    assert call.dispatched_at is None and call.reserved_eur == receipt.reserved_eur


async def test_maximum_personal_topic_set_matches_its_last_term_without_truncation(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    await NewsPreferencesService(db_session).save_preferences(
        owner.id, NewsPreferencesPatch(topics_max=NEWS_TOPICS_MAX_BOUND), expected_version=0
    )
    title = f"subject{NEWS_TOPICS_MAX_BOUND - 1} /term:{NEWS_TOPIC_TERMS_MAX - 1}/"
    reference, subscription = await projected(db_session, owner.id, 0, title)
    await projected(db_session, owner.id, 1, "Unrelated observation")
    topics = NewsTopicsService(db_session)
    for index in range(NEWS_TOPICS_MAX_BOUND):
        await topics.save_topic(
            owner.id,
            NewsTopicRules(
                label=f"Subject {index}",
                include=tuple(
                    f"subject{index} /term:{term}/" for term in range(NEWS_TOPIC_TERMS_MAX)
                ),
                exclude=tuple(
                    f"excluded{index} word{term}" for term in range(NEWS_TOPIC_TERMS_MAX)
                ),
                subscription_ids=(subscription.id,),
            ),
            expected_version=0,
        )
    # This exercises the real asyncpg parameter limit and PostgreSQL expression planner.
    await db_session.execute(text("SET LOCAL statement_timeout = '10s'"))
    page = await read_news_page(
        db_session, owner.id, NewsQuery(topics_only=True), language="fr", now=NOW
    )
    assert page.total == page.unread == 1
    assert page.items[0].ref.article_id == reference.article_id
    assert page.by_source == {str(subscription.id): 1}
