"""An article's label is filed per account and read by the feed's one statement, on PostgreSQL."""

from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

import src.domains.agents.effects.treatment_recorder  # noqa: F401  installs the collector
import src.domains.agents.effects.treatments  # noqa: F401  installs the sink
from src.core.config import settings
from src.core.constants import NEWS_LABEL_POLICY, NEWS_LABELLING_ATTEMPTS_MAX
from src.core.exceptions import BaseAPIException, UsageLimitExceededError
from src.domains.agents.effects.models import (
    AgentDecision,
    AgentTreatment,
    DecisionOutcome,
    TreatmentOutcome,
)
from src.domains.chat.models import MessageTokenSummary, TokenUsageLog
from src.domains.llm.pricing_service import ModelPrice
from src.domains.llm_config.jev_registry import JEV_USAGES
from src.domains.llm_config.jev_settings import DecisionConfiguration, JevSnapshot
from src.domains.news.article_service import read_news_article
from src.domains.news.article_states import NewsReading
from src.domains.news.categories import NewsCategory
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.labels import automatic
from src.domains.news.labels.automatic import (
    file_label,
    label_news_articles,
    labelling_offered,
    take_label_candidates,
)
from src.domains.news.labels.conditions import COMMERCIAL_CONDITION, NEWS_CONDITIONS
from src.domains.news.labels.models import NewsLabel
from src.domains.news.labels.verdict import JUDGED_AS, USAGE, LabelVerdict
from src.domains.news.models import NewsPreferences
from src.domains.news.queries import read_news_page, read_news_preview
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.schemas import NewsReadPatch
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.users.models import User
from src.infrastructure.llm import jev_runtime
from src.infrastructure.llm.decision_types import DecisionAttempt, DecisionCharge
from src.infrastructure.llm.typesafe_client import (
    ChoiceBatchResult,
    DecisionUsage,
    NoulAnswer,
    TypeSafeError,
)
from src.infrastructure.scheduler.news_decisions import file_label_run
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration

_MODEL = "jev-1.14.0"
_CONFIG = DecisionConfiguration(
    _MODEL,
    2,
    SecretStr("synthetic-key"),
    ModelPrice(_MODEL, Decimal(".042"), None, Decimal(0), "per_1m_tokens", datetime.now(UTC)),
)
_READY = JevSnapshot(True, "ready", _CONFIG)
_BILLED = DecisionCharge(
    model=_MODEL, input_tokens=2800, output_tokens=0, cost_usd=0.0001, cost_eur=0.0001
)


class _Filed:
    """What the pass asked the decision register to file, in place of the register."""

    def __init__(self) -> None:
        self.runs: list[tuple[UUID, str, bool]] = []

    async def append_run(
        self, owner: UUID, run_id: str, started_at: datetime, labelled: bool
    ) -> None:
        assert started_at.tzinfo is not None
        self.runs.append((owner, run_id, labelled))


_filed = _Filed()


@pytest.fixture(autouse=True)
def _fresh_filings() -> None:
    _filed.runs.clear()


def _nouls(scores: dict[str, float]) -> dict[str, NoulAnswer]:
    """An answer to every condition: ``scores`` where given, a clear no elsewhere."""
    return {key: NoulAnswer(type="noul", noul=scores.get(key, 0.0)) for key in NEWS_CONDITIONS}


async def _labelled(
    db: AsyncSession,
    owner: UUID,
    index: int,
    title: str,
    *categories: NewsCategory,
    commercial: bool = False,
) -> NewsArticleRef:
    ref, _ = await projected(db, owner, index, title)
    await file_label(db, owner, ref.revision_id, LabelVerdict(categories, commercial))
    return ref


async def _titles(db: AsyncSession, owner: UUID, query: NewsQuery) -> set[str | None]:
    page = await read_news_page(db, owner, query, language="fr", now=NOW)
    return {item.title for item in page.items}


async def test_a_category_filter_matches_any_named_one_and_says_what_is_not_judged(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    await _labelled(db_session, owner.id, 0, "Budget", NewsCategory.POLITICS, NewsCategory.ECONOMY)
    await _labelled(db_session, owner.id, 1, "Match", NewsCategory.SPORT)
    await projected(db_session, owner.id, 2, "Pas encore jugé")
    await _labelled(db_session, owner.id, 3, "Reste", NewsCategory.MISC)

    page = await read_news_page(
        db_session,
        owner.id,
        NewsQuery(categories=(NewsCategory.SPORT, NewsCategory.ECONOMY)),
        language="fr",
        now=NOW,
    )

    assert page.total == 2 and {item.title for item in page.items} == {"Budget", "Match"}
    # The one readable article nobody judged cannot match any category: the page says so.
    assert page.unlabelled == 1 and page.set_aside == 0
    budget = next(item for item in page.items if item.title == "Budget")
    assert budget.categories == (NewsCategory.POLITICS, NewsCategory.ECONOMY)
    assert budget.commercial is False

    everything = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    pending = next(item for item in everything.items if item.title == "Pas encore jugé")
    assert everything.total == 4 and everything.unlabelled == 1
    assert pending.categories == () and pending.commercial is None
    assert await _titles(db_session, owner.id, NewsQuery(categories=(NewsCategory.MISC,))) == {
        "Reste"
    }


async def test_my_categories_reads_the_favourites_and_named_ones_narrow_it(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    await _labelled(db_session, owner.id, 0, "Budget", NewsCategory.POLITICS)
    await _labelled(db_session, owner.id, 1, "Match", NewsCategory.SPORT)
    await _labelled(db_session, owner.id, 2, "Vaccin", NewsCategory.HEALTH)
    mine = NewsQuery(my_categories=True)

    # No favourite chosen: « my categories » selects nothing, never everything.
    assert await _titles(db_session, owner.id, mine) == set()

    db_session.add(
        NewsPreferences(user_id=owner.id, favourite_categories=["sport", "health"], version=1)
    )
    await db_session.flush()
    assert await _titles(db_session, owner.id, mine) == {"Match", "Vaccin"}
    # A named category is the selection, as a named topic is.
    named = NewsQuery(my_categories=True, categories=(NewsCategory.POLITICS,))
    assert await _titles(db_session, owner.id, named) == {"Budget"}


async def test_curation_sets_advertising_aside_from_every_reading_and_counts_it(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    await _labelled(db_session, owner.id, 0, "Match", NewsCategory.SPORT)
    await _labelled(db_session, owner.id, 1, "Promo", NewsCategory.TECHNOLOGY, commercial=True)
    await projected(db_session, owner.id, 2, "Pas encore jugé")
    preferences = NewsPreferences(user_id=owner.id, version=1)
    db_session.add(preferences)
    await db_session.flush()

    # Curation off: the advertisement is shown, and says what it is.
    shown = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    assert shown.total == 3 and shown.set_aside == 0
    assert next(item for item in shown.items if item.title == "Promo").commercial is True

    preferences.curation_enabled = True
    await db_session.flush()
    curated = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    # What is not judged yet is no advertisement: it stays. What was set aside is counted.
    assert {item.title for item in curated.items} == {"Match", "Pas encore jugé"}
    assert curated.total == 2 and curated.unread == 2 and curated.set_aside == 1
    # The dashboard's preview and a category selection inherit the same choice.
    preview = await read_news_preview(db_session, owner.id, language="fr", limit=5, now=NOW)
    assert preview.total == 2 and preview.set_aside == 1
    technology = NewsQuery(categories=(NewsCategory.TECHNOLOGY,))
    assert await _titles(db_session, owner.id, technology) == set()

    aside = await read_news_page(
        db_session, owner.id, NewsQuery(set_aside=True), language="fr", now=NOW
    )
    assert {item.title for item in aside.items} == {"Promo"}
    assert aside.total == 1 and aside.set_aside == 0


async def test_the_count_set_aside_follows_the_other_filters(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    read = await _labelled(db_session, owner.id, 0, "Promo lue", NewsCategory.MISC, commercial=True)
    await _labelled(db_session, owner.id, 1, "Promo", NewsCategory.MISC, commercial=True)
    await _labelled(db_session, owner.id, 2, "Match", NewsCategory.SPORT)
    db_session.add(NewsPreferences(user_id=owner.id, curation_enabled=True, version=1))
    await NewsReading(db_session).set_state(
        owner.id, read, NewsReadPatch(read=True), expected_version=0
    )
    await db_session.flush()

    unread = await read_news_page(
        db_session, owner.id, NewsQuery(read="unread"), language="fr", now=NOW
    )

    assert {item.title for item in unread.items} == {"Match"}
    assert unread.set_aside == 1


async def test_a_label_is_one_accounts_and_one_policys(db_session: AsyncSession) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    ref, _ = await projected(db_session, owner.id, 0, "Match")
    # Another account's judgement of the same revision, and one under former conditions.
    await file_label(
        db_session, stranger.id, ref.revision_id, LabelVerdict((NewsCategory.SPORT,), True)
    )
    db_session.add(
        NewsLabel(
            user_id=owner.id,
            revision_id=ref.revision_id,
            policy="conditions_of_another_day",
            categories=["sport"],
            commercial=True,
        )
    )
    await db_session.flush()

    page = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)

    assert page.items[0].categories == () and page.items[0].commercial is None
    assert page.unlabelled == 1
    # The article is a candidate again, and its new judgement replaces the former one.
    candidates = await take_label_candidates(db_session, owner.id, "fr", now=NOW, limit=5)
    assert [candidate.revision_id for candidate in candidates] == [ref.revision_id]
    await file_label(
        db_session, owner.id, ref.revision_id, LabelVerdict((NewsCategory.SPORT,), False)
    )
    row = (
        await db_session.scalars(
            select(NewsLabel)
            .where(NewsLabel.user_id == owner.id)
            .execution_options(populate_existing=True)
        )
    ).one()
    assert (row.policy, row.categories, row.commercial, row.attempts) == (
        NEWS_LABEL_POLICY,
        ["sport"],
        False,
        1,
    )


async def test_a_billed_attempt_that_judged_nothing_is_counted_then_left(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    ref, _ = await projected(db_session, owner.id, 0, "Match")

    for attempt in range(1, NEWS_LABELLING_ATTEMPTS_MAX + 1):
        candidates = await take_label_candidates(db_session, owner.id, "fr", now=NOW, limit=5)
        assert [candidate.revision_id for candidate in candidates] == [ref.revision_id]
        await file_label(db_session, owner.id, ref.revision_id, None)
        stored = await db_session.scalar(
            select(NewsLabel.attempts).where(NewsLabel.revision_id == ref.revision_id)
        )
        assert stored == attempt

    assert await take_label_candidates(db_session, owner.id, "fr", now=NOW, limit=5) == []
    page = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    assert page.items[0].categories == () and page.unlabelled == 1


async def test_candidates_are_the_newest_readable_articles_nobody_judged(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    newest, _ = await projected(db_session, owner.id, 0, "Le plus récent")
    older, _ = await projected(db_session, owner.id, 1, "Plus ancien")
    await projected(db_session, owner.id, 2, None)
    hidden, _ = await projected(db_session, owner.id, 3, "Masqué")
    await _labelled(db_session, owner.id, 4, "Déjà jugé", NewsCategory.SPORT)
    await NewsReading(db_session).set_state(
        owner.id, hidden, NewsReadPatch(hidden=True), expected_version=0
    )
    await db_session.flush()

    candidates = await take_label_candidates(db_session, owner.id, "fr", now=NOW, limit=5)

    assert [(candidate.revision_id, candidate.title) for candidate in candidates] == [
        (newest.revision_id, "Le plus récent"),
        (older.revision_id, "Plus ancien"),
    ]
    assert candidates[0].lead == "Un compte rendu disponible."
    bounded = await take_label_candidates(db_session, owner.id, "fr", now=NOW, limit=1)
    assert [candidate.revision_id for candidate in bounded] == [newest.revision_id]
    assert await take_label_candidates(db_session, owner.id, "fr", now=NOW, limit=0) == []


async def test_a_label_that_arrives_refuses_a_continuation_only_where_labels_are_read(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    for index in range(3):
        await _labelled(db_session, owner.id, index, f"Match {index}", NewsCategory.SPORT)
    late, _ = await projected(db_session, owner.id, 3, "Jugé plus tard")
    plain = NewsQuery(limit=2)
    sport = NewsQuery(limit=2, categories=(NewsCategory.SPORT,))
    first = await read_news_page(db_session, owner.id, plain, language="fr", now=NOW)
    filtered = await read_news_page(db_session, owner.id, sport, language="fr", now=NOW)
    assert first.next_cursor is not None and filtered.next_cursor is not None

    await file_label(
        db_session, owner.id, late.revision_id, LabelVerdict((NewsCategory.SPORT,), False)
    )

    # The plain feed holds the same articles: its continuation stands.
    following = await read_news_page(
        db_session,
        owner.id,
        plain.model_copy(update={"cursor": first.next_cursor}),
        language="fr",
        now=NOW,
    )
    assert len(following.items) == 2
    # The sport selection gained an article: its continuation is refused, never mixed.
    with pytest.raises(BaseAPIException) as refused:
        await read_news_page(
            db_session,
            owner.id,
            sport.model_copy(update={"cursor": filtered.next_cursor}),
            language="fr",
            now=NOW,
        )
    assert refused.value.status_code == 409


async def test_the_database_refuses_half_a_judgement(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    ref, _ = await projected(db_session, owner.id, 0, "Match")
    for categories, commercial in ((["sport"], None), (None, True), ([], False)):
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                db_session.add(
                    NewsLabel(
                        user_id=owner.id,
                        revision_id=ref.revision_id,
                        policy=NEWS_LABEL_POLICY,
                        categories=categories,
                        commercial=commercial,
                    )
                )
                await db_session.flush()


async def test_the_screens_are_offered_labels_only_where_an_article_can_be_judged(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(settings, "news_ai_enabled", True)

    # Nothing switched on: not offered.
    assert await labelling_offered(db_session) is False

    db_session.add_all(
        [
            SystemSetting(key=SystemSettingKey.JEV_ENABLED, value="true"),
            SystemSetting(key=JEV_USAGES[USAGE].setting_key, value="true"),
        ]
    )
    await db_session.flush()
    # Switched on with no provider key on the instance: still not offered, never a promise.
    assert await labelling_offered(db_session) is False

    monkeypatch.setattr(automatic, "read_configuration", AsyncMock(return_value=("ready", _CONFIG)))
    assert await labelling_offered(db_session) is True

    # The operator's News enrichment ceiling closes it whatever the usage says.
    monkeypatch.setattr(settings, "news_ai_enabled", False)
    assert await labelling_offered(db_session) is False


async def _reader(engine: AsyncEngine, identities: list[UUID], *titles: str) -> UUID:
    """A committed French-reading account with News on and one readable article per title."""
    owner = await commit_owner(engine, identities)
    async with AsyncSession(engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="fr"))
        db.add(NewsPreferences(user_id=owner, enabled=True, version=1))
        for index, title in enumerate(titles):
            await projected(db, owner, index, title)
        await db.commit()
    return owner


async def _labels(engine: AsyncEngine, owner: UUID) -> list[NewsLabel]:
    async with AsyncSession(engine) as db:
        return list(
            (
                await db.scalars(
                    select(NewsLabel)
                    .where(NewsLabel.user_id == owner)
                    .order_by(NewsLabel.created_at)
                )
            ).all()
        )


@pytest.fixture
def _news_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    monkeypatch.setattr(automatic, "load_jev_snapshot", AsyncMock(return_value=_READY))


async def test_a_pass_files_each_answer_and_tells_the_account_once(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Le match de dimanche", "Offre du jour")
    asked: list[tuple[UUID, str, object]] = []

    async def provider(**call: object) -> DecisionAttempt:
        state = call["state"]
        assert isinstance(state, dict)
        asked.append((call["user_id"], str(call["run_id"]), state))  # type: ignore[arg-type]
        title = state["article"]["title"]
        scores = {"sport": 0.97} if "match" in title else {COMMERCIAL_CONDITION: 0.95}
        return DecisionAttempt(outcome="success", nouls=_nouls(scores), charge=_BILLED)

    told: list[UUID] = []
    monkeypatch.setattr(automatic, "choose_many_with_jev", provider)
    monkeypatch.setattr(automatic, "arm_news_changed", lambda _db, account: told.append(account))

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)

    # One request per article, newest first, all under one run of this account.
    assert [state for _, _, state in asked] == [
        {"article": {"title": title, "lead": "Un compte rendu disponible.", "language": "fr"}}
        for title in ("Le match de dimanche", "Offre du jour")
    ]
    assert {account for account, _, _ in asked} == {owner}
    assert len({run for _, run, _ in asked}) == 1
    filed = await _labels(async_engine, owner)
    assert sorted((row.categories, row.commercial) for row in filed) == [
        (["misc"], True),
        (["sport"], False),
    ]
    assert told == [owner]
    # One billed run, filed once as having labelled.
    assert _filed.runs == [(owner, asked[0][1], True)]

    # Nothing is left to judge: a second pass asks nothing, tells nobody, files nothing.
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert len(asked) == 2 and told == [owner] and len(_filed.runs) == 1


async def test_a_refusal_ends_the_accounts_pass_and_files_nothing(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Un", "Deux", "Trois")
    calls = AsyncMock(side_effect=UsageLimitExceededError("limit reached"))
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)

    assert calls.await_count == 1
    assert await _labels(async_engine, owner) == []
    # Nothing was billed: no run to answer for.
    assert _filed.runs == []


async def test_a_billed_unusable_answer_is_filed_and_ends_the_pass(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Un", "Deux")
    calls = AsyncMock(return_value=DecisionAttempt(outcome="invalid_response", charge=_BILLED))
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)

    assert calls.await_count == 1
    (row,) = await _labels(async_engine, owner)
    assert (row.categories, row.commercial, row.attempts) == (None, None, 1)
    # Billed and unusable: the run is filed, as one that labelled nothing.
    assert [(account, labelled) for account, _, labelled in _filed.runs] == [(owner, False)]


async def test_the_two_bounds_hold_what_a_pass_and_a_day_judge(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Un", "Deux", "Trois", "Quatre")
    answer = DecisionAttempt(outcome="success", nouls=_nouls({"sport": 0.9}), charge=_BILLED)
    calls = AsyncMock(return_value=answer)
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)
    monkeypatch.setattr(settings, "news_labelling_batch", 2)
    monkeypatch.setattr(settings, "news_labelling_daily_max", 3)

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == settings.news_labelling_batch

    # The day has room for one more only, whatever a pass could take.
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == settings.news_labelling_daily_max
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == settings.news_labelling_daily_max


async def test_the_account_is_told_by_every_pass_that_filed_a_judgement(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Un", "Deux", "Trois")
    answer = DecisionAttempt(outcome="success", nouls=_nouls({"sport": 0.9}), charge=_BILLED)
    told: list[UUID] = []
    monkeypatch.setattr(automatic, "choose_many_with_jev", AsyncMock(return_value=answer))
    monkeypatch.setattr(automatic, "arm_news_changed", lambda _db, account: told.append(account))
    monkeypatch.setattr(settings, "news_labelling_batch", 2)

    # Two of three judged: the page reads them now, it does not wait for the whole feed.
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert len(await _labels(async_engine, owner)) == 2 and told == [owner]

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert len(await _labels(async_engine, owner)) == 3 and told == [owner, owner]

    # A pass that judged nothing has nothing to say.
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert told == [owner, owner]


async def test_an_article_opened_says_what_it_is_filed_under(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    ref = await _labelled(
        db_session,
        owner.id,
        0,
        "Promo",
        NewsCategory.TECHNOLOGY,
        NewsCategory.MISC,
        commercial=True,
    )
    plain, _ = await projected(db_session, owner.id, 1, "Pas encore jugé")
    context = NewsReadContext(owner.id, "fr")

    judged = await read_news_article(
        db_session, context, NewsContentRef(article_id=ref.article_id, revision_id=ref.revision_id)
    )
    pending = await read_news_article(
        db_session,
        context,
        NewsContentRef(article_id=plain.article_id, revision_id=plain.revision_id),
    )

    assert judged.categories == (NewsCategory.TECHNOLOGY, NewsCategory.MISC)
    assert judged.commercial is True
    assert pending.categories == () and pending.commercial is None


async def test_an_account_that_switched_its_categories_off_reads_none(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    ref = await _labelled(db_session, owner.id, 0, "Promo", NewsCategory.SPORT, commercial=True)
    db_session.add(NewsPreferences(user_id=owner.id, categories_enabled=False, version=1))
    await db_session.flush()

    page = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    opened = await read_news_article(
        db_session,
        NewsReadContext(owner.id, "fr"),
        NewsContentRef(article_id=ref.article_id, revision_id=ref.revision_id),
    )

    # The feed and the article agree, and what curation reads is still said.
    assert page.items[0].categories == () and page.items[0].commercial is True
    assert opened.categories == () and opened.commercial is True


async def test_an_account_that_asks_for_neither_is_never_judged(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Un")
    calls = AsyncMock()
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(categories_enabled=False)
        )
        await db.commit()

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == 0

    # Curation alone asks for the judgement too.
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(curation_enabled=True)
        )
        await db.commit()
    calls.return_value = DecisionAttempt(outcome="success", nouls=_nouls({}), charge=_BILLED)
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == 1


async def test_an_account_that_allows_news_no_spend_is_never_judged(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    """« No spend » in the settings is a promise about everything News asks of a provider."""
    owner = await _reader(async_engine, committed_user_ids, "Un")
    calls = AsyncMock(
        return_value=DecisionAttempt(outcome="success", nouls=_nouls({}), charge=_BILLED)
    )
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(account_daily_eur=Decimal(0))
        )
        await db.commit()

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == 0 and await _labels(async_engine, owner) == []

    # An allowance left to the deployment's default is no refusal.
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(account_daily_eur=None)
        )
        await db.commit()
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == 1


def _judged(owner: UUID, price: Decimal) -> TokenUsageLog:
    """A judgement as the decision door bills it in the ledger, today."""
    return TokenUsageLog(
        user_id=owner,
        run_id="news_labels:fixture",
        node_name=f"jev_{USAGE.value}",
        model_name=_MODEL,
        prompt_tokens=2800,
        completion_tokens=0,
        cost_eur=price,
        llm_type=JUDGED_AS,
        created_at=NOW,
    )


async def test_judgements_draw_on_the_account_s_allowance_and_stop_with_it(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    """The account's budget is its one lever on what News asks of a model (amendment (n)).

    Measured in production (2026-12-03/04): judgements were bounded by a count alone, and the
    instance's 1000 a day stopped a reader whose budget had room, while the budget promised to
    cover everything News asks of a model.
    """
    titles = ("Un", "Deux", "Trois", "Quatre", "Cinq")
    owner = await _reader(async_engine, committed_user_ids, *titles)
    price = Decimal(str(_BILLED.cost_eur))
    # The automatic share of this allowance has room for two judgements and a half.
    allowance = Decimal("2.5") * price / settings.news_background_share
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(account_daily_eur=allowance)
        )
        await db.commit()
    answer = DecisionAttempt(outcome="success", nouls=_nouls({"sport": 0.9}), charge=_BILLED)
    calls = AsyncMock(return_value=answer)
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)

    # Admitted while the share has room: the last one may pass it by its own price.
    assert calls.await_count == 3
    assert len(await _labels(async_engine, owner)) == 3

    # Their invoices in the ledger, the next pass finds the share spent and asks nothing.
    async with AsyncSession(async_engine) as db:
        db.add_all(_judged(owner, price) for _ in range(calls.await_count))
        await db.commit()
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == 3

    # The person raises the budget: the rest is judged, the same day.
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(account_daily_eur=allowance * 4)
        )
        await db.commit()
    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)
    assert calls.await_count == len(titles)


async def test_a_switched_off_usage_asks_nothing(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    owner = await _reader(async_engine, committed_user_ids, "Un")
    calls = AsyncMock()
    monkeypatch.setattr(automatic, "choose_many_with_jev", calls)
    monkeypatch.setattr(
        automatic, "load_jev_snapshot", AsyncMock(return_value=JevSnapshot(False, "ready"))
    )

    await label_news_articles(now=NOW, owners=(owner,), file_run=_filed.append_run)

    assert calls.await_count == 0 and await _labels(async_engine, owner) == []


async def test_what_a_judgement_costs_is_filed_under_the_account_that_reads(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    """The provider's real door: one billed success, one billed failure, one account's ledger."""
    owner = await _reader(async_engine, committed_user_ids, "Le match de dimanche", "Illisible")
    spent = DecisionUsage(input_tokens=2800, output_tokens=0)
    answers = [
        ChoiceBatchResult(_MODEL, {}, spent, nouls=_nouls({"sport": 0.97})),
        TypeSafeError("invalid_response", usage=spent, model=_MODEL),
    ]
    with (
        patch.object(jev_runtime, "enforce_usage_limit", AsyncMock()) as allowed,
        patch.object(jev_runtime, "get_cached_usd_eur_rate", return_value=1.0),
        patch(
            "src.infrastructure.llm.typesafe_client.TypeSafeClient.choose_many",
            AsyncMock(side_effect=answers),
        ),
    ):
        await label_news_articles(now=NOW, owners=(owner,), file_run=file_label_run)

    # The account's ceiling was asked before each request.
    assert [call.args[0] for call in allowed.await_args_list] == [owner, owner]
    filed = await _labels(async_engine, owner)
    assert sorted((row.categories or []) for row in filed) == [[], ["sport"]]
    async with AsyncSession(async_engine) as db:
        logs = (await db.scalars(select(TokenUsageLog).where(TokenUsageLog.user_id == owner))).all()
        runs = {log.run_id for log in logs}
        total = await db.scalar(
            select(func.sum(MessageTokenSummary.total_cost_eur)).where(
                MessageTokenSummary.run_id.in_(runs)
            )
        )
        decisions = (
            await db.scalars(select(AgentDecision).where(AgentDecision.user_id == owner))
        ).all()
    slot = JEV_USAGES[USAGE].llm_type
    assert len(logs) == 2 and len(runs) == 1
    assert {log.node_name for log in logs} == {f"jev_{USAGE.value}"}
    assert {log.llm_type for log in logs} == {slot}
    assert sorted(log.status for log in logs) == ["error", "success"]
    assert {log.prompt_tokens for log in logs} == {spent.input_tokens}
    # 2,800 tokens at 0.042 per million, twice: the failure is paid for too.
    assert {log.cost_usd for log in logs} == {Decimal("0.000118")}
    assert total == Decimal("0.000236")
    # The run answers for itself in the decision register, once, as scheduled work.
    assert [(row.run_id, row.route, row.source, row.outcome) for row in decisions] == [
        (next(iter(runs)), "news_labels", "scheduled", DecisionOutcome.ANSWERED)
    ]


async def test_the_articles_a_pass_judged_are_filed_as_read_beside_its_decision(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    _news_on: None,
) -> None:
    """A pass gives a model each article's words to judge: the consultation register says
    the articles were read, under the run its decision is filed under, as the person's
    standing News work, like the automatic translation's read of an article."""
    owner = await _reader(async_engine, committed_user_ids, "Le match de dimanche")
    spent = DecisionUsage(input_tokens=2800, output_tokens=0)
    with (
        patch.object(jev_runtime, "enforce_usage_limit", AsyncMock()),
        patch.object(jev_runtime, "get_cached_usd_eur_rate", return_value=1.0),
        patch(
            "src.infrastructure.llm.typesafe_client.TypeSafeClient.choose_many",
            AsyncMock(return_value=ChoiceBatchResult(_MODEL, {}, spent, nouls=_nouls({}))),
        ),
    ):
        await label_news_articles(now=NOW, owners=(owner,), file_run=file_label_run)

    async with AsyncSession(async_engine) as db:
        decision = (
            await db.scalars(select(AgentDecision).where(AgentDecision.user_id == owner))
        ).one()
        read = (
            await db.execute(
                select(
                    AgentTreatment.run_id,
                    AgentTreatment.tool_name,
                    AgentTreatment.source,
                    AgentTreatment.outcome,
                ).where(AgentTreatment.user_id == owner)
            )
        ).all()
    assert [tuple(row) for row in read] == [
        (decision.run_id, "news_scheduled:article", "scheduled", TreatmentOutcome.OK)
    ]
