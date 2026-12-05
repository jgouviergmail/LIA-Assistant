"""Words already in the reader's language are shown at once, whatever paid work waits.

An article whose title and lead are in the account's language needs no model. It must not
wait behind an article that does: neither one whose translation is queued, nor one nobody
can pay for. The pass examines several articles per account and walks its backlog with a
durable cursor, so what it could not prepare never hides what it can.
"""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_METADATA_SCAN_ARTICLES, NEWS_SWEEP_SECONDS_MAX
from src.domains.news import admission, events
from src.domains.news.cadence import take_due_accounts
from src.domains.news.events import news_hints_per_pass
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsJobState
from src.domains.news.models import NewsPreferences
from src.domains.news.repository import NewsRepository
from src.domains.news.sources.discovery import DiscoveryCandidate
from src.domains.news.sources.parsing import parse_public_feed
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.translation import automatic
from src.domains.news.translation.automatic import (
    prepare_arrived_originals,
    prepare_news_metadata,
)
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import TranslationPart, TranslationState
from src.domains.users.models import User
from src.infrastructure.async_utils import wait_all_background_tasks
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]

_FRENCH_LEAD = (
    "Les députés examineront le texte à l'Assemblée nationale dès la semaine prochaine, "
    "après plusieurs mois de discussions entre les différents groupes politiques."
)
_ENGLISH_LEAD = (
    "Members of parliament will examine the bill next week, after several months of "
    "discussions between the different political groups and the government."
)


def _french(index: int) -> tuple[str, str, str]:
    title = f"Le gouvernement présente son nouveau projet de budget pour l'année prochaine {index}"
    return f"fr-{index}", title, _FRENCH_LEAD


def _english(index: int) -> tuple[str, str, str]:
    title = f"The government presents its new budget proposal for the coming year {index}"
    return f"en-{index}", title, _ENGLISH_LEAD


def _feed(items: list[tuple[str, str, str]], at: datetime) -> DiscoveryCandidate:
    entries = "".join(
        f"<item><guid>{guid}</guid><title>{title}</title><description>{lead}</description></item>"
        for guid, title, lead in items
    )
    body = (
        '<rss version="2.0"><channel><title>Science</title><link>https://example.org</link>'
        f"{entries}</channel></rss>"
    ).encode()
    url = "https://example.org/feed"
    return DiscoveryCandidate(url, parse_public_feed(body, source_url=url, fetched_at=at))


async def _reader(engine: AsyncEngine, identities: list[UUID]) -> UUID:
    """A French-reading account with collection on."""
    owner = await commit_owner(engine, identities)
    async with AsyncSession(engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="fr"))
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
    return owner


async def _collect(
    engine: AsyncEngine, owner: UUID, items: list[tuple[str, str, str]], at: datetime
) -> UUID:
    """One collection of the account's source: every new item is first seen at ``at``.

    Returns:
        The source read.
    """
    async with AsyncSession(engine) as db:
        subscription = await NewsSourcesService(db).subscribe_source(
            owner, _feed(items, at), command_id=uuid4()
        )
        repository = NewsRepository(db)
        source = subscription.source_id
        claim = await repository.claim_source(source, now=at)
        assert claim is not None
        await repository.apply_article_batch(claim, _feed(items, at).feed, fetched_at=at)
        await db.commit()
        return source


async def _ready_titles(engine: AsyncEngine, owner: UUID) -> set[str]:
    async with AsyncSession(engine) as db:
        return set(
            await db.scalars(
                select(NewsTranslation.title_text).where(
                    NewsTranslation.user_id == owner,
                    NewsTranslation.part == TranslationPart.METADATA,
                    NewsTranslation.state == TranslationState.READY,
                )
            )
        )


async def _paid_jobs(engine: AsyncEngine, owner: UUID) -> list[NewsJobState]:
    """The states of the account's jobs that reserved a model call."""
    async with AsyncSession(engine) as db:
        return list(
            await db.scalars(
                select(NewsJob.state).where(
                    NewsJob.user_id == owner,
                    select(func.count())
                    .select_from(NewsJobCall)
                    .where(NewsJobCall.job_id == NewsJob.id)
                    .scalar_subquery()
                    > 0,
                )
            )
        )


async def test_an_article_in_the_reader_s_language_is_shown_as_it_arrives_whatever_the_sweep(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await _reader(async_engine, committed_user_ids)
    # More than one sweep's window, on an account whose sweep is not due for a long while.
    french = [_french(index) for index in range(NEWS_METADATA_SCAN_ARTICLES + 5)]
    source = await _collect(async_engine, owner, [*french, _english(1)], NOW)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(last_sweep_at=NOW, sweep_seconds=NEWS_SWEEP_SECONDS_MAX)
        )
        await db.commit()
        assert await take_due_accounts(db, now=NOW, limit=10) == ()

    # A later pass that reads the source again shows nothing of what an earlier one brought:
    # a backlog is its account's sweep to examine, never re-examined at every reading.
    later = NOW + timedelta(minutes=1)
    assert await prepare_arrived_originals(now=later, sources=(source,)) == ()
    assert await _ready_titles(async_engine, owner) == set()

    assert await prepare_arrived_originals(now=NOW, sources=(source,)) == (owner,)

    assert await _ready_titles(async_engine, owner) == {title for _, title, _ in french}
    # The foreign article needs a model: nothing was reserved for it, its sweep will decide.
    assert await _paid_jobs(async_engine, owner) == []
    # Nothing is left to show: a second look serves nobody, and another source's is not read.
    assert await prepare_arrived_originals(now=NOW, sources=(source,)) == ()
    assert await prepare_arrived_originals(now=NOW, sources=(uuid4(),)) == ()
    assert await prepare_arrived_originals(now=NOW, sources=()) == ()


async def test_an_arrival_tells_the_account_once_however_many_articles_it_shows(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: list[UUID] = []

    async def publish(owner: UUID) -> None:
        told.append(owner)

    monkeypatch.setattr(events, "_publish", publish)
    owner = await _reader(async_engine, committed_user_ids)
    articles = [_french(index) for index in range(8)]
    source = await _collect(async_engine, owner, articles, NOW)
    await wait_all_background_tasks()
    told.clear()

    # Measured in production (2026-12-02): each article shown made two commits, each a
    # hint, and every hint had the account's open pages read their records again.
    async with news_hints_per_pass():
        assert await prepare_arrived_originals(now=NOW, sources=(source,)) == (owner,)
        await wait_all_background_tasks()
        assert told == []
    await wait_all_background_tasks()
    assert told == [owner]
    assert len(await _ready_titles(async_engine, owner)) == len(articles)


async def test_a_source_just_chosen_is_read_at_the_next_pass(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await _reader(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(last_sweep_at=NOW, sweep_seconds=NEWS_SWEEP_SECONDS_MAX)
        )
        await db.commit()
        # Not due now; due once its period has passed (the predicate is live in this test).
        assert await take_due_accounts(db, now=NOW, limit=10) == ()
        period = timedelta(seconds=NEWS_SWEEP_SECONDS_MAX)
        assert await take_due_accounts(db, now=NOW + period, limit=10) == (owner,)
        await db.rollback()

        await NewsSourcesService(db).subscribe_source(
            owner, _feed([_french(1)], NOW), command_id=uuid4()
        )
        await db.commit()
        # The person asked for this source: their account's sweep period does not hold it.
        assert await take_due_accounts(db, now=NOW, limit=10) == (owner,)


async def test_one_pass_shows_every_article_already_in_the_reader_s_language(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await _reader(async_engine, committed_user_ids)
    first = [_french(1), _english(1), _french(2), _french(3), _french(4)]
    await _collect(async_engine, owner, first, NOW)

    await prepare_news_metadata(now=NOW)

    assert await _ready_titles(async_engine, owner) == {
        title for guid, title, _ in first if guid.startswith("fr-")
    }
    # The foreign article reserved its translation: one paid job, waiting to be served.
    assert await _paid_jobs(async_engine, owner) == [NewsJobState.QUEUED]

    # A French article that arrives while that translation still waits is shown too.
    later = NOW + timedelta(minutes=1)
    await _collect(async_engine, owner, [*first, _french(5), _english(2)], later)
    await prepare_news_metadata(now=later)

    assert _french(5)[1] in await _ready_titles(async_engine, owner)
    # The second foreign article is admitted beside the first: titles wait together, and
    # their calls leave one at a time per account (`claim_due_jobs`).
    assert await _paid_jobs(async_engine, owner) == [NewsJobState.QUEUED, NewsJobState.QUEUED]


async def test_a_pass_admits_its_foreign_titles_up_to_the_account_s_queue(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bound = 2
    monkeypatch.setattr(admission, "NEWS_TRANSLATION_QUEUE_MAX", bound)
    owner = await _reader(async_engine, committed_user_ids)
    await _collect(async_engine, owner, [*(_english(i) for i in range(1, 5)), _french(1)], NOW)

    await prepare_news_metadata(now=NOW)

    # Measured in production (2026-12-03): one title admitted per pass, a pass a minute,
    # left a new source's foreign backlog unread for more than a day. A pass now admits
    # every foreign title of its window, up to the account's queue...
    assert await _paid_jobs(async_engine, owner) == [NewsJobState.QUEUED] * bound
    # ...and a full queue never holds back an article that needs no model.
    assert _french(1)[1] in await _ready_titles(async_engine, owner)


async def test_words_nobody_can_pay_for_never_hide_the_reader_s_own_language(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = 2
    monkeypatch.setattr(automatic, "NEWS_METADATA_SCAN_ARTICLES", window)
    monkeypatch.setattr(settings, "news_account_daily_eur", 0)
    owner = await _reader(async_engine, committed_user_ids)
    french = [_french(1), _french(2)]
    await _collect(async_engine, owner, french, NOW)
    # Five foreign articles arrive afterwards: they are the newest, and no budget pays them.
    foreign = [_english(index) for index in range(1, 6)]
    newer = NOW + timedelta(minutes=1)
    await _collect(async_engine, owner, [*french, *foreign], newer)

    backlog = len(french) + len(foreign)
    for step in range(-(-backlog // window)):
        await prepare_news_metadata(now=newer + timedelta(seconds=step))

    assert await _ready_titles(async_engine, owner) == {title for _, title, _ in french}
    assert await _paid_jobs(async_engine, owner) == []

    # The cursor wraps: an article that arrives on top of the stuck ones is reached too.
    newest = newer + timedelta(minutes=1)
    await _collect(async_engine, owner, [*french, *foreign, _french(3)], newest)
    for step in range(-(-(len(foreign) + 1) // window) + 1):
        await prepare_news_metadata(now=newest + timedelta(seconds=step))

    assert _french(3)[1] in await _ready_titles(async_engine, owner)
