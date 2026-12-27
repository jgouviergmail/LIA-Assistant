"""What a translation's checks could not vouch for is said, and the paid words are shown.

Production, 2026-12-24: the first whole articles of a Japanese source were paid for three times
and never shown, each refused by one rule on one block. A whole article is now published with
what its checks could not vouch for said beside the blocks concerned, and so is a title whose
figure is in doubt, which the lists are told of. A title left in another language is still
refused and offered again (`retry_policy`).
"""

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_RULES_VERSION
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.article_service import read_news_article
from src.domains.news.contracts import NewsContentKind
from src.domains.news.job_state import NewsCallPermit, NewsJobState, NewsUnit, NewsWorkClass
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.models import NewsPreferences
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.translation.evidence import PREVIEW_BLOCK, TITLE_BLOCK
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsFigureMark,
    NewsLanguageMark,
    NewsReadContext,
    TranslatedBlock,
    TranslatedUnit,
    TranslationPart,
    TranslationSpan,
    TranslationState,
)
from src.domains.news.translation.service import ensure_translation, read_translation
from src.domains.users.models import User
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from src.infrastructure.web_content.html import NewsBlock
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_storage import NOW, candidate
from tests.integration.domains.news.test_translation_jobs import translation_tariff
from tests.integration.domains.news.test_translation_refusals import refusal_clock

pytestmark = pytest.mark.integration
__all__ = ["refusal_clock", "translation_tariff"]

# Each sentence is long enough for the offline identifier to settle its language.
EN_TITLE = (
    "Prices rose by 1,500 points in 2026 after the committee published its final " "recommendations"
)
FR_TITLE = (
    "Les prix ont augmenté de 1 500 points en 2026 après la publication des recommandations "
    "finales du comité"
)
FR_TITLE_WRONG = FR_TITLE.replace("1 500", "15 000")
EN_METHOD = (
    "The research team presented a new measurement method and showed by experiment that it is "
    "more accurate than the previous one."
)
FR_METHOD = (
    "L'équipe de recherche a présenté une nouvelle méthode de mesure et montré par l'expérience "
    "qu'elle est plus précise que la précédente."
)
EN_SURVEY = (
    "The survey counted 1,200 people across the country, and 30 % of them said that they "
    "supported the new method."
)
FR_SURVEY = (
    "L'enquête a réuni 1 200 personnes dans tout le pays, et 30 % d'entre elles ont déclaré "
    "soutenir la nouvelle méthode."
)
FR_SURVEY_WRONG = FR_SURVEY.replace("1 200", "12 000")
DE_TITLE = (
    "Die Preise stiegen 2026 um 1.500 Punkte, nachdem der Ausschuss seine endgültigen "
    "Empfehlungen veröffentlicht hatte"
)
DE_QUOTE = (
    "Die Kommission wird ihre endgültigen Empfehlungen noch vor dem Ende des Jahres "
    "veröffentlichen."
)

Words = Callable[[TranslationSpan], str]


async def _article(engine: AsyncEngine, owner: UUID) -> NewsContentRef:
    """A French reader's article, in English, whose title states two figures."""
    feed = candidate(title=EN_TITLE)
    async with AsyncSession(engine) as db:
        sub = await NewsSourcesService(db).subscribe_source(owner, feed, command_id=uuid4())
        repo = NewsRepository(db)
        claim = await repo.claim_source(sub.source_id, now=NOW)
        assert claim is not None
        receipt = await repo.apply_article_batch(claim, feed.feed, fetched_at=NOW)
        ref = receipt.revisions[0]
        await db.execute(update(User).where(User.id == owner).values(language="fr"))
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
        return NewsContentRef(article_id=ref.article_id, revision_id=ref.revision_id)


async def _serve(engine: AsyncEngine, owner: UUID, job: UUID, words: Words) -> None:
    """Run every unit of a job, each span answered by the words given for it."""

    async def translate(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        assert unit.translation is not None
        answer = TranslatedUnit(
            language=unit.translation.language,
            blocks=[
                TranslatedBlock(id=span.id, text=words(span)) for span in unit.translation.spans
            ],
        )
        return NewsCallResult(await usage(owner, job, amount=0.0001), answer.model_dump_json())

    for _ in range(settings.news_calls_max):
        async with AsyncSession(engine) as db:
            claim = await NewsJobsRepository(db).claim_job(job, now=NOW)
            await db.commit()
        if claim is None:
            return
        await run_news_unit(claim, invoke=translate, reconcile=reconcile_news_call, now=NOW)
    pytest.fail("translation did not reach a terminal state within its admitted bound")


def _whole_article(monkeypatch: pytest.MonkeyPatch, *blocks: NewsBlock) -> None:
    """The publisher's page, as the person's opening would have read it."""

    async def page_read(source: NewsStoredContent) -> NewsStoredContent:
        return source.model_copy(update={"blocks": blocks, "content_kind": NewsContentKind.FULL})

    monkeypatch.setattr("src.domains.news.translation.service.acquire_body", page_read)


async def test_an_article_is_published_with_its_doubts_said_beside_their_blocks(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await _article(async_engine, owner)
    _whole_article(
        monkeypatch,
        NewsBlock("method", "paragraph", EN_METHOD),
        NewsBlock("survey", "paragraph", EN_SURVEY),
        NewsBlock("quote", "quote", DE_QUOTE),
    )
    context = NewsReadContext(owner, "fr")
    receipt = await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    answers = {
        TITLE_BLOCK: FR_TITLE_WRONG,
        PREVIEW_BLOCK: "Preuves.",
        "method": FR_METHOD,
        "survey": FR_SURVEY_WRONG,
        "quote": DE_QUOTE,
    }
    await _serve(async_engine, owner, receipt.job_id, lambda span: answers[span.block_id])

    with capture_logs() as logs:
        assert await publish_translation(owner, receipt.job_id)

    view = await read_translation(context, ref, part=TranslationPart.BODY)
    assert view is not None
    # The translation is shown, with what could not be vouched for beside each block.
    assert [block.text for block in view.blocks] == [FR_METHOD, FR_SURVEY_WRONG, DE_QUOTE]
    assert view.marks == (
        NewsFigureMark(block_id=TITLE_BLOCK, original=EN_TITLE),
        NewsFigureMark(block_id="survey", original=EN_SURVEY),
        NewsLanguageMark(block_id="quote", language="de"),
    )
    async with AsyncSession(async_engine) as db:
        shown = await read_news_article(db, context, ref)
    assert shown.body is not None and shown.body.marks == view.marks
    # The log says the facts, never a word of the article.
    (judged,) = [entry for entry in logs if entry["event"] == "news_translation_judged"]
    assert judged == {
        "event": "news_translation_judged",
        "log_level": "info",
        "job_id": str(receipt.job_id),
        "part": "body",
        "spans": 5,
        "figure_doubts": 2,
        "foreign": 1,
        "quoted": 1,
        "untranslated_share": 0.0,
        "refusal": None,
    }


@pytest.mark.parametrize(
    ("title", "listed", "to_check"),
    [
        (FR_TITLE, FR_TITLE, ()),
        (FR_TITLE_WRONG, FR_TITLE_WRONG, ("title",)),
        (DE_TITLE, None, ()),
    ],
    ids=["faithful", "figure-in-doubt", "left-in-another-language"],
)
async def test_a_list_is_given_a_headline_with_its_doubt_and_never_a_foreign_one(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    title: str,
    listed: str | None,
    to_check: tuple[str, ...],
) -> None:
    """A whole article supplies its title to the lists when no title of its own was prepared.

    A figure in doubt goes with it, for the list to say. A title left in another language is
    not given: the article is ready there all the same, its words still find it, and its
    reader shows the title with that language named.
    """
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await _article(async_engine, owner)
    # Long enough for one title left in another language not to refuse the whole article.
    paragraphs = tuple(NewsBlock(f"method-{index}", "paragraph", EN_METHOD) for index in range(12))
    _whole_article(monkeypatch, *paragraphs)
    context = NewsReadContext(owner, "fr")
    receipt = await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    answers = {TITLE_BLOCK: title, PREVIEW_BLOCK: "Preuves."}
    await _serve(
        async_engine, owner, receipt.job_id, lambda span: answers.get(span.block_id, FR_METHOD)
    )
    assert await publish_translation(owner, receipt.job_id)

    async with AsyncSession(async_engine) as db:
        page = await read_news_page(db, owner, NewsQuery(), language="fr", now=NOW)
        found = await read_news_page(
            db, owner, NewsQuery(search=title.split()[-1]), language="fr", now=NOW
        )
        shown = await read_news_article(db, context, ref)

    (item,) = page.items
    assert (item.translation, item.title, item.preview) == ("ready", listed, "Preuves.")
    assert item.figures_to_check == to_check
    assert found.total == 1
    assert shown.metadata is not None and shown.metadata.title == title


async def test_a_title_with_a_figure_in_doubt_is_published_at_the_first_answer(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """One paid call, words to read: refused, the article stayed without any after three."""
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await _article(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    receipt = await ensure_translation(
        context,
        ref,
        part=TranslationPart.METADATA,
        command_id=uuid4(),
        work_class=NewsWorkClass.AUTOMATIC,
    )
    answers = {TITLE_BLOCK: FR_TITLE_WRONG, PREVIEW_BLOCK: "Preuves."}
    await _serve(async_engine, owner, receipt.job_id, lambda span: answers[span.block_id])

    assert await publish_translation(owner, receipt.job_id)

    view = await read_translation(context, ref, part=TranslationPart.METADATA)
    assert view is not None and view.title == FR_TITLE_WRONG
    assert view.marks == (NewsFigureMark(block_id=TITLE_BLOCK, original=EN_TITLE),)
    async with AsyncSession(async_engine) as db:
        row = await db.scalar(
            select(NewsTranslation).where(
                NewsTranslation.user_id == owner, NewsTranslation.job_id == receipt.job_id
            )
        )
    assert row is not None and row.state == TranslationState.READY
    assert (row.title_text, row.figures_to_check) == (FR_TITLE_WRONG, ["title"])


async def test_a_title_left_in_another_language_is_refused_and_offered_again_after_its_wait(
    translation_tariff: None,
    refusal_clock: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await _article(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    receipt = await ensure_translation(
        context,
        ref,
        part=TranslationPart.METADATA,
        command_id=uuid4(),
        work_class=NewsWorkClass.AUTOMATIC,
    )
    answers = {TITLE_BLOCK: DE_TITLE, PREVIEW_BLOCK: "Preuves."}
    await _serve(async_engine, owner, receipt.job_id, lambda span: answers[span.block_id])

    with capture_logs() as logs:
        assert not await publish_translation(owner, receipt.job_id)

    assert await read_translation(context, ref, part=TranslationPart.METADATA) is None
    async with AsyncSession(async_engine) as db:
        row = await db.scalar(
            select(NewsTranslation).where(
                NewsTranslation.user_id == owner, NewsTranslation.job_id == receipt.job_id
            )
        )
        job = await NewsJobsRepository(db).owned(owner, receipt.job_id)
    assert row is not None
    # The call was paid and its answer judged: the job succeeded, its words are refused.
    assert (job.state, row.state) == (NewsJobState.SUCCEEDED, TranslationState.REFUSED)
    assert (row.attempts, row.rules_version) == (1, NEWS_TRANSLATION_RULES_VERSION)
    assert row.retry_at == NOW + timedelta(seconds=settings.news_translation_retry_waits_seconds[0])
    (judged,) = [entry for entry in logs if entry["event"] == "news_translation_judged"]
    assert (judged["part"], judged["figure_doubts"], judged["refusal"]) == (
        "metadata",
        0,
        "news_translation_language",
    )


async def test_a_faithful_title_is_published_without_a_mark(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await _article(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    receipt = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    answers = {TITLE_BLOCK: FR_TITLE, PREVIEW_BLOCK: "Preuves."}
    await _serve(async_engine, owner, receipt.job_id, lambda span: answers[span.block_id])

    assert await publish_translation(owner, receipt.job_id)

    view = await read_translation(context, ref, part=TranslationPart.METADATA)
    assert view is not None and (view.title, view.marks) == (FR_TITLE, ())
