"""What News cost its reader today is read from the ledger, by function and by trigger.

The day's lines are exact, or they are not shown: every billed News call of the UTC day is
counted once, under the function its job names, automatic work apart from what the reader
asked for; another day's calls and another account's never are.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_ARTICLE_SLOT, NEWS_CURATOR_SLOT, NEWS_TRANSLATION_SLOT
from src.domains.chat.models import TokenUsageLog
from src.domains.llm_config.jev_registry import JEV_USAGES
from src.domains.news.consultations import news_run_id
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.labels.verdict import USAGE
from src.domains.news.models import NewsPreferences
from src.domains.news.usage_today import read_news_usage_today
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration

#: What the decision door writes in ``token_usage_logs.llm_type`` for a category judgement.
JUDGED_AS = JEV_USAGES[USAGE].llm_type


async def _job(
    db: AsyncSession, owner: UUID, operation: NewsOperation, work_class: NewsWorkClass
) -> UUID:
    job = NewsJob(
        user_id=owner,
        command_id=uuid4(),
        operation=operation,
        operation_key=uuid4().hex * 2,
        work_class=work_class,
        state=NewsJobState.SUCCEEDED,
        due_at=NOW,
    )
    db.add(job)
    await db.flush()
    return job.id


def _call(
    owner: UUID, run_id: str, slot: str, *, read: int, written: int, eur: str, at: datetime = NOW
) -> TokenUsageLog:
    return TokenUsageLog(
        user_id=owner,
        run_id=run_id,
        node_name=slot,
        model_name="fixture-model",
        prompt_tokens=read,
        completion_tokens=written,
        cost_eur=Decimal(eur),
        llm_type=slot,
        created_at=at,
    )


async def test_the_day_is_read_by_function_and_trigger_and_its_sums_are_its_lines(
    db_session: AsyncSession,
) -> None:
    owner = (await person(db_session)).id
    other = (await person(db_session)).id
    db_session.add(NewsPreferences(user_id=owner, enabled=True, account_daily_eur=Decimal("2")))
    digest = await _job(db_session, owner, NewsOperation.DIGEST, NewsWorkClass.OPTIONAL)
    titles = await _job(
        db_session, owner, NewsOperation.TRANSLATE_METADATA, NewsWorkClass.AUTOMATIC
    )
    asked = await _job(db_session, owner, NewsOperation.EXPLAIN, NewsWorkClass.INTERACTIVE)
    asked_digest = await _job(db_session, owner, NewsOperation.DIGEST, NewsWorkClass.INTERACTIVE)
    foreign = await _job(db_session, other, NewsOperation.EXPLAIN, NewsWorkClass.INTERACTIVE)
    yesterday = NOW - timedelta(days=1)
    db_session.add_all(
        [
            _call(
                owner, news_run_id(digest), NEWS_CURATOR_SLOT, read=900, written=100, eur="0.004"
            ),
            _call(
                owner, news_run_id(titles), NEWS_TRANSLATION_SLOT, read=50, written=10, eur="0.0002"
            ),
            _call(
                owner, news_run_id(titles), NEWS_TRANSLATION_SLOT, read=60, written=12, eur="0.0003"
            ),
            _call(owner, news_run_id(asked), NEWS_ARTICLE_SLOT, read=700, written=300, eur="0.003"),
            _call(
                owner,
                news_run_id(asked_digest),
                NEWS_CURATOR_SLOT,
                read=800,
                written=90,
                eur="0.002",
            ),
            # A billed call whose job is gone is still counted, under no function.
            _call(owner, news_run_id(uuid4()), NEWS_ARTICLE_SLOT, read=10, written=5, eur="0.0001"),
            # Two category judgements: decision requests, no job, filed under the usage's slot
            # as the decision door files them (``jev_runtime``), never under the usage's name.
            _call(owner, "news_labels:a", JUDGED_AS, read=300, written=20, eur="0.0001"),
            _call(owner, "news_labels:a", JUDGED_AS, read=310, written=22, eur="0.0001"),
            # Never this day's, never this account's, never News's.
            _call(
                owner,
                news_run_id(digest),
                NEWS_CURATOR_SLOT,
                read=9,
                written=9,
                eur="9",
                at=yesterday,
            ),
            _call(other, news_run_id(foreign), NEWS_ARTICLE_SLOT, read=9, written=9, eur="9"),
            _call(owner, "chat:x", "response", read=9, written=9, eur="9"),
        ]
    )
    await db_session.flush()

    day = await read_news_usage_today(db_session, owner, now=NOW + timedelta(hours=3))

    assert [(line.feature, line.trigger, line.calls) for line in day.lines] == [
        ("digest", "automatic", 1),
        ("digest", "asked", 1),
        ("explain", "asked", 1),
        ("other", "automatic", 1),
        ("translate_metadata", "automatic", 2),
        ("categories", "automatic", 2),
    ]
    titles_line = day.lines[4]
    assert (titles_line.input_tokens, titles_line.output_tokens) == (110, 22)
    assert titles_line.cost_eur == Decimal("0.0005")
    # The totals are the lines' own sums: nothing is counted a second way.
    assert day.calls == 8
    assert day.input_tokens == 900 + 110 + 700 + 800 + 10 + 610
    assert day.output_tokens == 100 + 22 + 300 + 90 + 5 + 42
    assert day.cost_eur == Decimal("0.0098")
    assert day.allowance_eur == Decimal("2")
    # The UTC day the allowance is counted on, and when it starts again.
    assert day.day_start == NOW.replace(hour=0)
    assert day.resets_at == NOW.replace(hour=0) + timedelta(days=1)


async def test_a_day_with_no_model_call_says_nothing_was_spent(db_session: AsyncSession) -> None:
    owner = (await person(db_session)).id
    day = await read_news_usage_today(db_session, owner, now=NOW)
    assert day.lines == ()
    assert (day.calls, day.input_tokens, day.output_tokens, day.cost_eur) == (0, 0, 0, Decimal(0))
    # The account's allowance is the instance's default until the reader sets their own.
    assert day.allowance_eur is not None and day.allowance_eur >= 0
