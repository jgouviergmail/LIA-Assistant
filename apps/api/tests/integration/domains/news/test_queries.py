"""One authorized SQL snapshot supplies News pages, counts and literal search coverage."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import String, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_TRANSLATION_POLICY
from src.core.exceptions import BaseAPIException
from src.core.security.utils import encrypt_data
from src.domains.news.article_states import NewsReading
from src.domains.news.contracts import NewsArticleRef, NewsContentKind
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSubscription
from src.domains.news.queries import read_news_page, read_news_preview
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsReadPatch, NewsTopicRules
from src.domains.news.search import news_search_text, translated_search_text
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.topic_terms import term_matches, term_pattern
from src.domains.news.topics import NewsTopicsService
from src.domains.news.translation.evidence import listed_words
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import (
    NewsBlockMark,
    NewsLocaleView,
    TranslationPart,
    TranslationState,
)
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_original_language_filter_is_case_insensitive_and_includes_subtags(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    for index, language in enumerate(("EN-us", "en-GB", "de", None)):
        ref, _ = await projected(db_session, owner.id, index, f"Titre {index}")
        row = await db_session.get(NewsArticleRevision, ref.revision_id)
        assert row is not None
        row.source_language = language
    await db_session.flush()
    page = await read_news_page(
        db_session, owner.id, NewsQuery(source_language="eN"), language="fr", now=NOW
    )
    assert page.total == 2 and {item.source_language for item in page.items} == {"EN-us", "en-GB"}
    regional = await read_news_page(
        db_session, owner.id, NewsQuery(source_language="en_US"), language="fr", now=NOW
    )
    assert regional.total == 1 and regional.items[0].source_language == "EN-us"


async def projected(
    db: AsyncSession,
    owner: UUID,
    index: int,
    title: str | None,
    *,
    language: str = "fr",
    observed_at: datetime = NOW,
    marks: tuple[NewsBlockMark, ...] = (),
) -> tuple[NewsArticleRef, NewsSubscription]:
    """Independent publisher evidence and a paid-result projection; no model is exercised here."""
    discovered = candidate(title="Original must never leak", path=f"/query-{index}")
    sub = await NewsSourcesService(db).subscribe_source(owner, discovered, command_id=uuid4())
    repo = NewsRepository(db)
    claim = await repo.claim_source(sub.source_id, now=NOW)
    assert claim is not None
    ingested = await repo.apply_article_batch(claim, discovered.feed, fetched_at=NOW)
    ref = ingested.revisions[0]
    row = await db.get(NewsArticle, ref.article_id)
    assert row is not None
    row.first_seen_at = observed_at - timedelta(minutes=index)
    if title is not None:
        job = NewsJob(
            user_id=owner,
            command_id=uuid4(),
            operation=NewsOperation.TRANSLATE_METADATA,
            operation_key=uuid4().hex * 2,
            work_class=NewsWorkClass.INTERACTIVE,
            state=NewsJobState.SUCCEEDED,
            plan_encrypted=encrypt_data("{}"),
            due_at=NOW,
        )
        db.add(job)
        await db.flush()
        view = NewsLocaleView(
            language=language,
            title=title,
            preview="Un compte rendu disponible.",
            preview_truncated=False,
            blocks=(),
            content_kind=NewsContentKind.EXCERPT,
            translated_at=NOW,
            marks=marks,
        )
        # What the lists are given is the publication's own rule, never retold here.
        listed = listed_words(view)
        translation = NewsTranslation(
            user_id=owner,
            revision_id=ref.revision_id,
            job_id=job.id,
            language=language,
            part=TranslationPart.METADATA,
            policy=NEWS_TRANSLATION_POLICY,
            state=TranslationState.READY,
            title_text=listed.title,
            preview_text=listed.preview,
            figures_to_check=list(listed.figures_to_check),
            view_encrypted=encrypt_data(view.model_dump_json()),
        )
        # Exercise the same search-index writer as publication and retained-copy creation.
        translation.search_text = translated_search_text(view.title, view.preview)
        db.add(translation)
    await db.flush()
    return ref, sub


async def test_page_counts_facets_and_pending_are_not_counts_of_the_limited_page(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    refs = [await projected(db_session, owner.id, n, f"Titre {n}") for n in range(4)]
    await projected(db_session, owner.id, 4, None)
    await projected(db_session, stranger.id, 0, "Secret étranger")
    await NewsReading(db_session).set_state(
        owner.id, refs[0][0], NewsReadPatch(read=True), expected_version=0
    )
    refs[1][1].paused = True
    await db_session.flush()
    page = await read_news_page(db_session, owner.id, NewsQuery(limit=2), language="fr", now=NOW)
    assert len(page.items) == 2 and page.total == 5 and page.unread == 4
    assert page.unsearchable == 1 and sum(page.by_source.values()) == 5
    assert page.next_cursor is not None
    assert "Original must never leak" not in page.model_dump_json()
    assert "Secret étranger" not in page.model_dump_json()
    next_page = await read_news_page(
        db_session, owner.id, NewsQuery(limit=2, cursor=page.next_cursor), language="fr", now=NOW
    )
    assert next_page.total == 5
    assert not {x.id for x in page.items} & {x.id for x in next_page.items}


@pytest.mark.parametrize(
    ("title", "query", "language", "count"),
    [
        ("ÉNERGIE   solaire", " energie solaire ", "fr", 1),
        ("Baisse 15%_confirmée", "%_", "fr", 1),
        ("Baisse 15 confirmée", "%_", "fr", 0),
        ("城市气候研究", "气候", "zh-CN", 1),
    ],
)
async def test_search_is_literal_localized_and_accounts_for_unprepared_words(
    db_session: AsyncSession, title: str, query: str, language: str, count: int
) -> None:
    owner = await person(db_session)
    await projected(db_session, owner.id, 0, title, language=language)
    await projected(db_session, owner.id, 1, None)
    page = await read_news_page(
        db_session, owner.id, NewsQuery(search=query), language=language, now=NOW
    )
    assert page.total == count and page.unsearchable == 1
    other_locale = await read_news_page(db_session, owner.id, NewsQuery(), language="de", now=NOW)
    assert all(item.title is None and item.preview is None for item in other_locale.items)


async def test_topic_exclusions_win_and_deleted_selectors_never_broaden(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    first, source = await projected(db_session, owner.id, 0, "Énergie solaire")
    await projected(db_session, owner.id, 1, "Énergie publicité")
    topic = await NewsTopicsService(db_session).save_topic(
        owner.id,
        NewsTopicRules(label="Science", include=("énergie",), exclude=("publicité",)),
        expected_version=0,
    )
    query = NewsQuery(topic_ids=(topic.id,))
    page = await read_news_page(db_session, owner.id, query, language="fr", now=NOW)
    assert [item.id for item in page.items] == [first.article_id]
    await NewsTopicsService(db_session).delete_topic(owner.id, topic.id, expected_version=1)
    with pytest.raises(BaseAPIException) as error:
        await read_news_page(db_session, owner.id, query, language="fr", now=NOW)
    assert error.value.status_code == 404


async def test_a_topic_term_matches_where_a_word_starts_never_inside_one(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    titles = (
        "L'IA générative, nouvel enjeu",
        "Les médias sociaux face à une initiative européenne",
        "Les élections européennes approchent",
        "La réélection du maire",
    )
    refs = [
        (await projected(db_session, owner.id, index, title))[0]
        for index, title in enumerate(titles)
    ]
    service = NewsTopicsService(db_session)

    async def found(*terms: str) -> set[UUID]:
        topic = await service.save_topic(
            owner.id, NewsTopicRules(label=terms[0], include=terms), expected_version=0
        )
        page = await read_news_page(
            db_session, owner.id, NewsQuery(topic_ids=(topic.id,)), language="fr", now=NOW
        )
        return {item.id for item in page.items}

    # « IA » is a word of the first title and a mere run of letters in the second.
    assert await found("IA") == {refs[0].article_id}
    # A longer term keeps its plural, and never the end of another word.
    assert await found("élection") == {refs[2].article_id}


async def test_the_database_and_python_decide_a_topic_term_alike(
    db_session: AsyncSession,
) -> None:
    """One pattern, two engines: every pair is decided the same by PostgreSQL and by Python."""
    sentences = (
        "L'IA générative, nouvel enjeu",
        "Les médias sociaux face à une initiative européenne",
        "Le prix de l'eau et le nouveau bureau",
        "Les élections européennes ; la réélection du maire",
        "La Banque centrale européenne (BCE) maintient ses taux à 2,5 %",
        "Un compilateur C++ plus rapide, la plateforme .NET et la 5G",
        "le fichier a.b et le fichier axb",
        "欧盟公布新的能源政策",
        "生成式AI的新进展，中国GDP增长5%，AIGC应用",
        "Президент России выступил с речью",
        "Η Ελλάδα ψηφίζει τον προϋπολογισμό",
        "œuvre, straße, naïve, l’été — « guillemets »",
    )
    terms = (
        "IA",
        "eau",
        "or",
        "UE",
        "élection",
        "banque centrale",
        "BCE",
        "taux",
        "2,5",
        "C++",
        ".NET",
        "5G",
        "a.b",
        "能源",
        "été",
        "straße",
        "guillemets",
        "(BCE",
        # A word written inside an unspaced text, and the letters of a longer one.
        "AI",
        "GDP",
        "新进展",
        # Letters no accent folding turns into ASCII: the database must know them as letters.
        "Росси",
        "оссии",
        "Ελλάδα",
        "λάδα",
        "œuvre",
        "uvre",
    )
    disagreements: list[tuple[str, str, bool, bool]] = []
    verdicts: set[bool] = set()
    for sentence in sentences:
        text = news_search_text(sentence)
        for term in terms:
            in_database = bool(
                await db_session.scalar(
                    select(literal(text, String()).regexp_match(term_pattern(term)))
                )
            )
            in_python = term_matches(term, text)
            verdicts.add(in_python)
            if in_database != in_python:
                disagreements.append((term, sentence, in_database, in_python))
    assert disagreements == []
    # The corpus exercises both verdicts, or it would agree by proving nothing; and the
    # cases the rule exists for are decided as it says.
    assert verdicts == {True, False}
    for term, sentence, found in (
        ("IA", sentences[0], True),
        ("IA", sentences[1], False),
        ("AI", sentences[8], True),
        ("Росси", sentences[9], True),
        ("оссии", sentences[9], False),
        ("λάδα", sentences[10], False),
        ("uvre", sentences[11], False),
    ):
        assert term_matches(term, news_search_text(sentence)) is found, (term, sentence)


async def test_a_named_topic_narrows_my_topics_to_itself(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    energy, _ = await projected(db_session, owner.id, 0, "Énergie solaire : un record")
    sport, _ = await projected(db_session, owner.id, 1, "Sport : la finale ce soir")
    await projected(db_session, owner.id, 2, "Un tout autre événement")
    service = NewsTopicsService(db_session)
    first = await service.save_topic(
        owner.id, NewsTopicRules(label="Énergie", include=("énergie",)), expected_version=0
    )
    await service.save_topic(
        owner.id, NewsTopicRules(label="Sport", include=("sport",)), expected_version=0
    )
    every = await read_news_page(
        db_session, owner.id, NewsQuery(topics_only=True), language="fr", now=NOW
    )
    assert {item.id for item in every.items} == {energy.article_id, sport.article_id}
    # The page shows the named topic as an applied filter: it is one, in « my topics » too.
    named = await read_news_page(
        db_session,
        owner.id,
        NewsQuery(topics_only=True, topic_ids=(first.id,)),
        language="fr",
        now=NOW,
    )
    assert [item.id for item in named.items] == [energy.article_id] and named.total == 1


async def test_cursor_excludes_new_arrivals_but_refuses_corrections_and_changed_owner(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    first, _ = await projected(db_session, owner.id, 0, "Premier")
    await projected(db_session, owner.id, 1, "Deuxième")
    page = await read_news_page(db_session, owner.id, NewsQuery(limit=1), language="fr", now=NOW)
    query = NewsQuery(limit=1, cursor=page.next_cursor)
    later, _ = await projected(db_session, owner.id, 2, "Nouveau")
    new_row = await db_session.get(NewsArticle, later.article_id)
    assert new_row is not None
    new_row.first_seen_at = NOW + timedelta(seconds=1)
    await db_session.flush()
    continuation = await read_news_page(db_session, owner.id, query, language="fr", now=NOW)
    assert continuation.total == 2 and continuation.items[0].id != later.article_id
    for reader, asked in (
        (stranger.id, query),
        (owner.id, query.model_copy(update={"search": "x"})),
    ):
        with pytest.raises(BaseAPIException) as error:
            await read_news_page(db_session, reader, asked, language="fr", now=NOW)
        assert error.value.status_code == 409
    await NewsReading(db_session).set_state(
        owner.id, first, NewsReadPatch(hidden=True), expected_version=0
    )
    with pytest.raises(BaseAPIException) as error:
        await read_news_page(db_session, owner.id, query, language="fr", now=NOW)
    assert error.value.status_code == 409


async def test_saved_localized_copy_is_searchable_after_source_removal(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    ref, source = await projected(db_session, owner.id, 0, "Mémoire scientifique")
    saved = await NewsLibrary(db_session).save_article(owner.id, ref)
    await NewsSourcesService(db_session).unsubscribe(owner.id, source.id, expected_version=1)
    # A kept copy is stamped by the real clock: the page is read a day after THAT instant, never
    # after a fixed date the calendar eventually passes (this test went red on 2026-12-02).
    page = await read_news_page(
        db_session,
        owner.id,
        NewsQuery(surface="saved", search="memoire"),
        language="fr",
        now=datetime.now(UTC) + timedelta(days=1),
    )
    assert page.total == 1 and page.items[0].id == saved.id
    assert page.items[0].title == "Mémoire scientifique"


async def test_ready_preview_retains_exact_unread_and_pending_counts_outside_its_three_rows(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    await projected(db_session, owner.id, 0, None)
    for index in range(1, 7):
        await projected(db_session, owner.id, index, f"Titre {index}")
    preview = await read_news_preview(db_session, owner.id, language="fr", limit=3, now=NOW)
    assert len(preview.items) == 3
    assert all(item.translation == "ready" for item in preview.items)
    assert preview.total == preview.unread == 7 and preview.unsearchable == 1
    assert preview.next_cursor is None
