"""A figure in doubt reaches every reader of the lists (ADR-402 (t)), on PostgreSQL.

A title whose figure its translation could not vouch for is published, so each surface that
shows it must be told. One doubtful article beside an ordinary one is read here through the
real statements: the feed, the kept copies and the home; the chat's search and its opened
article; the evidence of the reading help, asked or scheduled; the heartbeat. The feed's card,
the watching routine and the discussions have theirs beside their own proofs.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_POLICY
from src.core.security.utils import encrypt_data
from src.domains.agents.constants import AgentResultStatus
from src.domains.agents.formatters.agent_results import format_agent_results_for_prompt
from src.domains.agents.news import reading
from src.domains.agents.news.reading import read_article, search_articles
from src.domains.agents.telephony.live_tools import _project, result_lines
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.heartbeat import news_context
from src.domains.heartbeat.news_context import fetch_news_context
from src.domains.news.ai import feed
from src.domains.news.ai.evidence import manual_evidence
from src.domains.news.ai.feed import prepare_feed_evidence
from src.domains.news.ai.requests import NewsAssistCommand
from src.domains.news.ai.schemas import NewsAssistKind
from src.domains.news.article_service import read_news_article
from src.domains.news.contracts import NewsArticleRef, NewsContentKind
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsPreferences
from src.domains.news.overview import read_news_overview
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.translation.evidence import TITLE_BLOCK
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsFigureMark,
    NewsLocaleView,
    NewsReadContext,
    TranslationPart,
    TranslationState,
)
from src.domains.users.models import User
from src.infrastructure.web_content.html import NewsBlock
from tests.integration.domains.news.test_budget import plan
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration

DOUBTFUL = "Climat : 12 000 mesures relevées"
CERTAIN = "Un marché calme"
SURVEY = "Au total, 12 000 mesures ont été relevées."
DOUBT = NewsFigureMark(block_id=TITLE_BLOCK, original="気候：千二百の測定")
SURVEY_DOUBT = NewsFigureMark(block_id="survey", original="合計で千二百の測定が行われた。")


@pytest.fixture
def one_snapshot(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every reader on this test's transaction, News offered by the instance."""

    @asynccontextmanager
    async def snapshot() -> AsyncIterator[AsyncSession]:
        yield db_session

    for module in (reading, feed, news_context):
        monkeypatch.setattr(module, "news_snapshot", snapshot)
    monkeypatch.setattr(news_context, "now_utc", lambda: NOW)
    monkeypatch.setattr(settings, "news_enabled", True)


async def _reader(db: AsyncSession) -> User:
    owner = await person(db)
    owner.language = "fr"
    await db.flush()
    return owner


async def _two_articles(db: AsyncSession, owner: UUID) -> tuple[NewsArticleRef, NewsArticleRef]:
    """An article whose title holds a figure in doubt, the newest, and an ordinary one."""
    doubtful, _ = await projected(db, owner, 0, DOUBTFUL, marks=(DOUBT,))
    certain, _ = await projected(db, owner, 1, CERTAIN)
    return doubtful, certain


async def _whole_article(
    db: AsyncSession,
    owner: UUID,
    ref: NewsArticleRef,
    marks: tuple[NewsFigureMark, ...] = (DOUBT, SURVEY_DOUBT),
) -> None:
    """The same article opened: its body prepared, one of its paragraphs in doubt too."""
    job = NewsJob(
        user_id=owner,
        command_id=uuid4(),
        operation=NewsOperation.TRANSLATE_BODY,
        operation_key=uuid4().hex * 2,
        work_class=NewsWorkClass.INTERACTIVE,
        state=NewsJobState.SUCCEEDED,
        plan_encrypted=encrypt_data(plan().model_dump_json()),
        due_at=NOW,
    )
    db.add(job)
    await db.flush()
    view = NewsLocaleView(
        language="fr",
        title=DOUBTFUL,
        preview="Un compte rendu disponible.",
        preview_truncated=False,
        blocks=(
            NewsBlock("method", "paragraph", "Une méthode nouvelle."),
            NewsBlock("survey", "paragraph", SURVEY),
        ),
        content_kind=NewsContentKind.FULL,
        translated_at=NOW,
        marks=marks,
    )
    db.add(
        NewsTranslation(
            user_id=owner,
            revision_id=ref.revision_id,
            job_id=job.id,
            language="fr",
            part=TranslationPart.BODY,
            policy=NEWS_TRANSLATION_POLICY,
            state=TranslationState.READY,
            view_encrypted=encrypt_data(view.model_dump_json()),
        )
    )
    await db.flush()


async def test_the_feed_the_home_and_a_kept_copy_name_the_part_in_doubt(
    db_session: AsyncSession,
) -> None:
    owner = await _reader(db_session)
    ref, _ = await _two_articles(db_session, owner.id)
    await projected(db_session, owner.id, 2, None)
    await NewsLibrary(db_session).save_article(owner.id, ref)

    page = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    home = await read_news_overview(db_session, owner.id, language="fr", limit=5, now=NOW)
    kept = await read_news_page(db_session, owner.id, NewsQuery(surface="saved"), language="fr")

    assert {item.title: item.figures_to_check for item in page.items} == {
        DOUBTFUL: ("title",),
        CERTAIN: (),
        None: (),
    }
    assert {item.title: item.figures_to_check for item in home.page.items} == {
        DOUBTFUL: ("title",),
        CERTAIN: (),
    }
    assert [(item.title, item.figures_to_check) for item in kept.items] == [(DOUBTFUL, ("title",))]


def _heard(output: UnifiedToolOutput) -> dict[str, str]:
    """What each road's model reads of a result: none of them but ReAct reads its description."""
    step = {"success": True, "message": output.message, "data": output.structured_data}
    entry = {"status": AgentResultStatus.SUCCESS.value, "data": {"step_results": [step]}}
    return {
        "pipeline": format_agent_results_for_prompt({"1:plan_executor": entry}, 1),
        "react": compose_tool_message(output, tool_name="search_news_tool", budget_tokens=4_000),
        "voice": _project(output, "search_news_tool", result_lines()),
    }


async def test_the_chat_is_told_the_doubt_and_reads_the_publisher_s_own_words(
    db_session: AsyncSession, one_snapshot: None
) -> None:
    owner = await _reader(db_session)
    ref, _ = await _two_articles(db_session, owner.id)
    await _whole_article(db_session, owner.id, ref)
    context = NewsReadContext(owner.id, "fr")

    found = await search_articles(context, NewsQuery())
    listed = {item["title"]: item for item in found.structured_data["news_articles"]}

    assert listed[DOUBTFUL]["figures_to_check"] == ["title"]
    assert "figures_to_check" not in listed[CERTAIN]

    opened = await read_article(context, listed[DOUBTFUL]["id"], 0)
    usual = await read_article(context, listed[CERTAIN]["id"], 0)

    assert opened.structured_data["publisher_words"] == {"title": DOUBT.original}
    assert opened.structured_data["news_articles"][0]["figures_to_check"] == ["title"]
    content = opened.structured_data["content"]
    assert content.index(SURVEY_DOUBT.original) < content.index(SURVEY)
    assert "publisher_words" not in usual.structured_data


async def test_the_rule_on_a_doubtful_figure_reaches_every_road_and_only_when_there_is_one(
    db_session: AsyncSession, one_snapshot: None
) -> None:
    """The pipeline's answer and the voice read no tool description: the result says the rule."""
    owner = await _reader(db_session)
    context = NewsReadContext(owner.id, "fr")
    certain, _ = await projected(db_session, owner.id, 1, CERTAIN)
    plain = await search_articles(context, NewsQuery())
    await projected(db_session, owner.id, 0, DOUBTFUL, marks=(DOUBT,))

    found = await search_articles(context, NewsQuery())
    listed = {item["title"]: item["id"] for item in found.structured_data["news_articles"]}
    opened = await read_article(context, listed[DOUBTFUL], 0)
    usual = await read_article(context, listed[CERTAIN], 0)

    for output, rule in ((found, reading.LISTED_DOUBT), (opened, reading.OPENED_DOUBT)):
        assert {road: rule in words for road, words in _heard(output).items()} == {
            "pipeline": True,
            "react": True,
            "voice": True,
        }
    for output in (plain, usual):
        assert not any(
            rule in words
            for rule in (reading.LISTED_DOUBT, reading.OPENED_DOUBT)
            for words in _heard(output).values()
        )

    # A doubt held by the text alone is told too, the title and the lead holding none.
    await _whole_article(db_session, owner.id, certain, marks=(SURVEY_DOUBT,))
    whole = await read_article(context, listed[CERTAIN], 0)

    assert reading.OPENED_DOUBT in whole.message


@pytest.mark.parametrize(
    ("action", "scope", "told"),
    [
        ("summarize", "body", {DOUBTFUL: (DOUBT, SURVEY_DOUBT)}),
        ("compare", "preview", {DOUBTFUL: (DOUBT,), CERTAIN: ()}),
    ],
)
async def test_an_asked_reading_help_is_given_the_publisher_s_words_of_what_it_reads(
    db_session: AsyncSession,
    action: str,
    scope: str,
    told: dict[str, tuple[NewsFigureMark, ...]],
) -> None:
    owner = await _reader(db_session)
    refs = await _two_articles(db_session, owner.id)
    await _whole_article(db_session, owner.id, refs[0])
    command = NewsAssistCommand.model_validate(
        {
            "command_id": uuid4(),
            "action": action,
            "refs": tuple(
                NewsContentRef(article_id=ref.article_id, revision_id=ref.revision_id)
                for ref in refs[: len(told)]
            ),
            "scope": scope,
        }
    )

    snapshot = await manual_evidence(db_session, NewsReadContext(owner.id, "fr"), command)

    assert {document.title: document.marks for document in snapshot.evidence.documents} == told
    for document in snapshot.evidence.documents:
        assert {mark.block_id for mark in document.marks} <= {block.id for block in document.blocks}


async def test_a_scheduled_reading_help_is_given_them_for_the_doubtful_article_alone(
    db_session: AsyncSession, one_snapshot: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session)
    await _two_articles(db_session, owner.id)
    db_session.add(NewsPreferences(user_id=owner.id, enabled=True, digest_enabled=True, version=1))
    await db_session.flush()
    opened: list[NewsContentRef] = []

    async def counted(db: AsyncSession, context: NewsReadContext, ref: NewsContentRef) -> object:
        opened.append(ref)
        return await read_news_article(db, context, ref)

    monkeypatch.setattr(feed, "read_news_article", counted)

    snapshot = await prepare_feed_evidence(
        NewsReadContext(owner.id, "fr"), NewsAssistKind.DIGEST, now=NOW
    )

    assert snapshot is not None
    assert {article.title: article.marks for article in snapshot.evidence.documents} == {
        DOUBTFUL: (DOUBT,),
        CERTAIN: (),
    }
    # The usual article costs no read of its own.
    assert len(opened) == 1


async def test_the_heartbeat_is_told_which_title_not_to_quote_a_figure_from(
    db_session: AsyncSession, one_snapshot: None
) -> None:
    owner = await _reader(db_session)
    await _two_articles(db_session, owner.id)

    told = await fetch_news_context(owner.id, owner, settings)

    assert told is not None
    assert {line["title"]: line.get("figure_to_check") for line in told["headlines"]} == {
        DOUBTFUL: True,
        CERTAIN: None,
    }
