"""An explanation keeps what the article says, what the web says and what may follow apart."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.constants import NEWS_AI_INSIGHTS_MAX
from src.domains.news.ai.schemas import (
    NewsAIAnswer,
    NewsAIInsight,
    NewsAIPoint,
    NewsAIQuote,
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsEvidenceArticle,
    NewsWebContext,
    NewsWebSource,
)
from src.domains.news.ai.validation import validate_news_answer
from src.domains.news.translation.schemas import NewsContentRef
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

ARTICLE = "Le comité a maintenu son taux directeur et abaissé sa prévision de croissance."
PAGE = "La précédente baisse de la prévision de croissance remonte au printemps dernier."


def article() -> NewsEvidenceArticle:
    return NewsEvidenceArticle(
        id=1,
        ref=NewsContentRef(saved_id=uuid4()),
        title="La banque centrale maintient son taux",
        source_label="Revue économique",
        published_at=None,
        scope="full",
        blocks=(NewsBlock("body", "paragraph", ARTICLE),),
    )


def page(number: int = 2) -> NewsWebSource:
    return NewsWebSource(
        id=number,
        url="https://autre.example/analyse",
        site="autre.example",
        title="Analyse des prévisions",
        blocks=(NewsBlock("web_excerpt", "paragraph", PAGE),),
    )


def searched(*sources: NewsWebSource) -> NewsWebContext:
    return NewsWebContext(
        status="used" if sources else "empty",
        provider="searxng",
        query="La banque centrale maintient son taux",
        searched_at=datetime(2026, 12, 1, 10, tzinfo=UTC),
        sources=sources,
    )


def snapshot(
    web: NewsWebContext | None, kind: NewsAssistKind = NewsAssistKind.EXPLAIN
) -> NewsAssistSnapshot:
    return NewsAssistSnapshot(
        action=kind,
        evidence=NewsEvidence(language="fr", documents=(article(),), total=1),
        preferences_version=0,
        web=web,
    )


def from_article(kind: str = "reported") -> NewsAIPoint:
    return NewsAIPoint(
        kind=kind,
        text="Le comité laisse son taux inchangé et prévoit une croissance plus faible.",
        quotes=[NewsAIQuote(article=1, block="body", quote="abaissé sa prévision de croissance")],
    )


def from_page(kind: str = "context", number: int = 2) -> NewsAIPoint:
    return NewsAIPoint(
        kind=kind,
        text="Selon autre.example, la prévision avait déjà été réduite au printemps dernier.",
        quotes=[
            NewsAIQuote(article=number, block="web_excerpt", quote="remonte au printemps dernier")
        ],
    )


def answer(*points: NewsAIPoint, insights: tuple[NewsAIInsight, ...] = ()) -> NewsAIAnswer:
    return NewsAIAnswer(
        language="fr",
        points=list(points),
        groups=[],
        matches=[],
        absent=False,
        insights=list(insights),
    )


KNOWN = NewsAIInsight(
    kind="knowledge",
    text="Un taux directeur est le prix auquel une banque centrale prête aux banques.",
)
FORESEEN = NewsAIInsight(
    kind="scenario",
    text="Si la croissance ralentit encore, le comité pourrait baisser son taux l'an prochain.",
)


async def test_an_explanation_reports_then_gives_context_from_a_page_then_an_outlook() -> None:
    outlook = NewsAIPoint(
        kind="outlook",
        text="Une croissance plus faible pourrait peser sur les prochaines décisions du comité.",
        quotes=[NewsAIQuote(article=1, block="body", quote="abaissé sa prévision de croissance")],
    )
    admitted = await validate_news_answer(
        answer(from_article(), from_page(), outlook), snapshot(searched(page()))
    )
    assert [point.kind for point in admitted.answer.points] == ["reported", "context", "outlook"]


async def test_context_passed_off_from_the_article_itself_is_refused() -> None:
    # « Context » is what a page of the search says: the article cannot be its own background.
    with pytest.raises(ValueError, match="news_ai_context_needs_web_source"):
        await validate_news_answer(answer(from_article("context")), snapshot(searched(page())))


@pytest.mark.parametrize("web", [None, searched(), NewsWebContext(status="disabled")])
async def test_no_context_point_where_no_page_was_read(web: NewsWebContext | None) -> None:
    with pytest.raises(ValueError, match="news_ai_point_not_requested"):
        await validate_news_answer(answer(from_article(), from_article("context")), snapshot(web))


async def test_what_the_article_says_is_never_quoted_from_a_web_page() -> None:
    with pytest.raises(ValueError, match="news_ai_point_needs_article"):
        await validate_news_answer(answer(from_page("reported")), snapshot(searched(page())))


async def test_a_quotation_a_page_does_not_hold_is_refused() -> None:
    invented = NewsAIPoint(
        kind="context",
        text="Selon autre.example, la prévision serait revue chaque trimestre.",
        quotes=[
            NewsAIQuote(
                article=2, block="web_excerpt", quote="revue chaque trimestre par le comité"
            )
        ],
    )
    with pytest.raises(ValueError, match="news_ai_quote_not_in_evidence"):
        await validate_news_answer(answer(from_article(), invented), snapshot(searched(page())))


async def test_an_outlook_needs_no_page_but_stays_an_explanation_s() -> None:
    outlook = from_article("outlook")
    admitted = await validate_news_answer(answer(from_article(), outlook), snapshot(None))
    assert admitted.answer.points[1].kind == "outlook"
    # « In brief » keeps facts alone: no outlook, no context.
    with pytest.raises(ValueError, match="news_ai_point_not_requested"):
        await validate_news_answer(answer(outlook), snapshot(None, NewsAssistKind.SUMMARIZE))


def test_only_an_explanation_carries_a_public_search() -> None:
    with pytest.raises(ValidationError, match="news_ai_web_not_requested"):
        snapshot(searched(page()), NewsAssistKind.SUMMARIZE)


def test_a_page_never_takes_an_article_s_number() -> None:
    with pytest.raises(ValidationError, match="news_ai_web_source_identity"):
        snapshot(searched(page(number=1)))


def test_a_reading_holds_pages_exactly_when_it_was_used() -> None:
    with pytest.raises(ValidationError, match="news_ai_web_status"):
        NewsWebContext(status="used", provider="brave", query="q")
    with pytest.raises(ValidationError, match="news_ai_web_status"):
        NewsWebContext(status="empty", provider="brave", query="q", sources=(page(),))
    # Pages set aside are not carried: the cut is a status, never a hidden list.
    with pytest.raises(ValidationError, match="news_ai_web_status"):
        NewsWebContext(status="omitted", provider="brave", query="q", sources=(page(),))
    assert NewsWebContext(status="omitted", provider="brave", query="q").sources == ()


async def test_an_explanation_may_add_what_the_model_knows_and_foresees_apart_from_its_points() -> (
    None
):
    admitted = await validate_news_answer(
        answer(from_page(), from_article(), insights=(KNOWN, FORESEEN)),
        snapshot(searched(page())),
    )
    # What it quotes and what it adds itself never share a list.
    assert [point.kind for point in admitted.answer.points] == ["context", "reported"]
    assert [insight.kind for insight in admitted.answer.insights] == ["knowledge", "scenario"]


async def test_what_the_model_adds_never_stands_alone() -> None:
    # An explanation explains its article: with no sourced point there is nothing to add to.
    with pytest.raises(ValueError, match="news_ai_empty_answer"):
        await validate_news_answer(answer(insights=(KNOWN,)), snapshot(searched(page())))


@pytest.mark.parametrize(
    "kind", [NewsAssistKind.SUMMARIZE, NewsAssistKind.DIGEST, NewsAssistKind.COMPARE]
)
async def test_no_other_act_adds_anything_of_the_model_s_own(kind: NewsAssistKind) -> None:
    with pytest.raises(ValueError, match="news_ai_insights_not_requested"):
        await validate_news_answer(answer(from_article(), insights=(KNOWN,)), snapshot(None, kind))


async def test_an_explanation_that_cannot_be_written_adds_nothing_either() -> None:
    absent = NewsAIAnswer(
        language="fr", points=[], groups=[], matches=[], absent=True, insights=[KNOWN]
    )
    with pytest.raises(ValueError, match="news_ai_inconsistent_absence"):
        await validate_news_answer(absent, snapshot(searched(page())))


async def test_what_the_model_adds_is_written_in_the_reader_s_language() -> None:
    foreign = NewsAIInsight(
        kind="knowledge",
        text="A policy rate is the price at which a central bank lends money to commercial banks.",
    )
    with pytest.raises(ValueError, match="news_ai_prose_language"):
        await validate_news_answer(
            answer(from_article(), insights=(foreign,)), snapshot(searched(page()))
        )


def test_the_model_s_own_words_are_bounded_by_the_schema_it_is_sent() -> None:
    with pytest.raises(ValidationError):
        answer(from_article(), insights=(KNOWN,) * (NEWS_AI_INSIGHTS_MAX + 1))
    with pytest.raises(ValidationError):
        NewsAIInsight.model_validate({"kind": "fact", "text": "x"})
    schema = NewsAIAnswer.model_json_schema()
    assert schema["properties"]["insights"]["maxItems"] == NEWS_AI_INSIGHTS_MAX


def test_an_answer_written_before_the_model_could_add_anything_still_reads() -> None:
    stored = {
        "language": "fr",
        "points": [from_article().model_dump()],
        "groups": [],
        "matches": [],
        "absent": False,
    }
    assert NewsAIAnswer.model_validate(stored).insights == []


def test_a_page_read_before_the_angles_existed_reads_as_plain_coverage() -> None:
    stored = page().model_dump(exclude={"angle"})
    assert NewsWebSource.model_validate(stored).angle == "coverage"
    old = searched(page()).model_dump(exclude={"queries"})
    assert NewsWebContext.model_validate(old).queries == ()


# The owner's method (2026-12-05): the context by dimension, the article said plainly then
# decoded for the expert, a reading between the lines, and a broadened outlook.


async def test_an_explanation_decodes_the_article_for_the_expert_from_its_own_words() -> None:
    admitted = await validate_news_answer(
        answer(from_article("explanation"), from_article(), from_article("decoding")),
        snapshot(None),
    )
    assert [point.kind for point in admitted.answer.points] == [
        "explanation",
        "reported",
        "decoding",
    ]
    # A decoding rests on the article, never on a page passed off as its words.
    with pytest.raises(ValueError, match="news_ai_point_needs_article"):
        await validate_news_answer(answer(from_page("decoding")), snapshot(searched(page())))
    # No other act decodes.
    with pytest.raises(ValueError, match="news_ai_point_not_requested"):
        await validate_news_answer(
            answer(from_article("decoding")), snapshot(None, NewsAssistKind.SUMMARIZE)
        )


async def test_a_dimension_is_spelled_as_listed_and_another_word_is_other() -> None:
    told = from_page().model_copy(update={"dimension": " Economic "})
    unknown = from_page().model_copy(update={"dimension": "astrological"})
    background = KNOWN.model_copy(update={"dimension": "historical"})
    admitted = await validate_news_answer(
        answer(told, unknown, from_article(), insights=(background,)),
        snapshot(searched(page())),
    )
    assert [point.dimension for point in admitted.answer.points] == ["economic", "other", None]
    assert admitted.answer.insights[0].dimension == "historical"


async def test_the_model_s_own_reading_and_outlook_stand_apart_from_its_points() -> None:
    own = tuple(
        NewsAIInsight(kind=kind, text="Une lecture de LIA, formulée comme la sienne.")
        for kind in ("between_lines", "impact", "scenario", "to_watch", "expert_view")
    )
    admitted = await validate_news_answer(
        answer(from_article("explanation"), from_article("decoding"), insights=own),
        snapshot(None),
    )
    assert [insight.kind for insight in admitted.answer.insights] == [
        "between_lines",
        "impact",
        "scenario",
        "to_watch",
        "expert_view",
    ]
