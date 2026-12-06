"""Reject wrong provenance, coverage and language; semantic fidelity remains a measured quality."""

from collections.abc import Sequence

from src.core.constants import NEWS_AI_ANSWER_MAX_BYTES
from src.core.i18n_types import canonical_language
from src.core.quote_location import locate_quote
from src.domains.news.ai.schemas import (
    NEWS_CONTEXT_DIMENSIONS,
    AdmittedNewsAnswer,
    NewsAIAnswer,
    NewsAIQuote,
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsWebContext,
)
from src.infrastructure.web_content.language import identify_language


class NewsAnswerRefused(ValueError):
    """An answer its evidence does not support.

    Attributes:
        code: Why, from a bounded vocabulary of this module: a fact a log may carry, never a
            word of the answer or of the article (ADR-317).
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _quotes(
    quotes: Sequence[NewsAIQuote], evidence: NewsEvidence, web: NewsWebContext | None = None
) -> set[int]:
    """Resolve every cited passage and give it back as its source spells it.

    A quotation that differs from its passage by typography alone (an apostrophe, a
    non-breaking space, a line break) is that passage: it is replaced by the source's own
    span, so what is stored and shown is literal.

    Args:
        quotes: What the answer cites; each is rewritten to its source's spelling.
        evidence: The selection's articles.
        web: The public pages an explanation was also given, numbered after the articles.

    Returns:
        The local numbers of the documents cited, articles and web pages alike.

    Raises:
        NewsAnswerRefused: A quotation names no supplied block, or words that block does
            not hold.
    """
    blocks = {
        (article.id, block.id): block.text
        for article in evidence.documents
        for block in article.blocks
    }
    if web is not None:
        blocks.update(
            {(source.id, block.id): block.text for source in web.sources for block in source.blocks}
        )
    for quote in quotes:
        text = blocks.get((quote.article, quote.block))
        literal = locate_quote(text, quote.quote) if text is not None else None
        if literal is None:
            raise NewsAnswerRefused("news_ai_quote_not_in_evidence")
        quote.quote = literal
    return {quote.article for quote in quotes}


def _shape(answer: NewsAIAnswer, snapshot: NewsAssistSnapshot) -> None:
    """An answer can only produce the kind of help the person requested."""
    kind = snapshot.action
    if answer.language != snapshot.evidence.language:
        raise NewsAnswerRefused("news_ai_target_language")
    if len(answer.model_dump_json().encode()) > NEWS_AI_ANSWER_MAX_BYTES:
        raise NewsAnswerRefused("news_ai_answer_too_large")
    if answer.absent:
        if kind not in (NewsAssistKind.QUESTION, NewsAssistKind.EXPLAIN) or any(
            (answer.points, answer.groups, answer.matches, answer.insights)
        ):
            raise NewsAnswerRefused("news_ai_inconsistent_absence")
        return
    _requested_collections(answer, kind)


def _requested_collections(answer: NewsAIAnswer, kind: NewsAssistKind) -> None:
    """Classification and grouping may legitimately find nothing; a narrative must answer."""
    if answer.groups and kind != NewsAssistKind.GROUP:
        raise NewsAnswerRefused("news_ai_group_not_requested")
    if answer.matches and kind != NewsAssistKind.CLASSIFY:
        raise NewsAnswerRefused("news_ai_subjects_not_requested")
    # What a model adds from itself belongs to an explanation alone, beside sourced points:
    # every other act says what its texts say, and nothing else.
    if answer.insights and kind != NewsAssistKind.EXPLAIN:
        raise NewsAnswerRefused("news_ai_insights_not_requested")
    if kind in (NewsAssistKind.GROUP, NewsAssistKind.CLASSIFY):
        if answer.points:
            raise NewsAnswerRefused("news_ai_narrative_not_requested")
    elif not answer.points:
        raise NewsAnswerRefused("news_ai_empty_answer")


def _allowed_kinds(snapshot: NewsAssistSnapshot) -> set[str]:
    """The kinds of point an act may write: a summary reports, the others say how they read."""
    allowed = {"reported"}
    if snapshot.action in (NewsAssistKind.EXPLAIN, NewsAssistKind.QUESTION):
        allowed.add("explanation")
    if snapshot.action == NewsAssistKind.EXPLAIN:
        # What may follow is read from the words supplied; the public context needs pages.
        # The article decoded for the expert (2026-12-05) rests on its own words.
        allowed.update(("outlook", "decoding"))
        if snapshot.web is not None and snapshot.web.sources:
            allowed.add("context")
    if snapshot.action == NewsAssistKind.COMPARE:
        allowed.update(("agreement", "difference", "omission"))
    return allowed


def _points(answer: NewsAIAnswer, snapshot: NewsAssistSnapshot) -> None:
    """A summary reports; explanation and comparison identify their interpretation explicitly.

    What an article says is quoted from the article; its public context is quoted from a
    page the search returned, never from the article passed off as background.
    """
    allowed = _allowed_kinds(snapshot)
    articles = {document.id for document in snapshot.evidence.documents}
    for point in answer.points:
        if point.kind not in allowed or not point.text.strip():
            raise NewsAnswerRefused("news_ai_point_not_requested")
        cited = _quotes(point.quotes, snapshot.evidence, snapshot.web)
        if point.kind in ("agreement", "difference") and len(cited) < 2:
            raise NewsAnswerRefused("news_ai_comparison_needs_sources")
        if point.kind == "context" and cited <= articles:
            raise NewsAnswerRefused("news_ai_context_needs_web_source")
        if point.kind in ("reported", "explanation", "decoding") and not cited & articles:
            raise NewsAnswerRefused("news_ai_point_needs_article")


def _groups(answer: NewsAIAnswer, evidence: NewsEvidence) -> None:
    """A proposed partition retains every original and never repeats a member."""
    seen: set[int] = set()
    known = {article.id for article in evidence.documents}
    for group in answer.groups:
        members = set(group.articles)
        if len(members) != len(group.articles) or members & seen or not members <= known:
            raise NewsAnswerRefused("news_ai_invalid_group_members")
        if _quotes(group.quotes, evidence) != members:
            raise NewsAnswerRefused("news_ai_group_member_without_evidence")
        seen.update(members)


def _matches(answer: NewsAIAnswer, snapshot: NewsAssistSnapshot) -> None:
    """A score cannot create a subject or smuggle another article's evidence into it."""
    subjects = {subject.id: subject for subject in snapshot.subjects}
    seen: set[tuple[int, str]] = set()
    for match in answer.matches:
        identity = (match.article, str(match.subject))
        if match.subject not in subjects or identity in seen:
            raise NewsAnswerRefused("news_ai_invalid_subject_match")
        eligible = subjects[match.subject].eligible_articles
        if eligible is not None and match.article not in eligible:
            raise NewsAnswerRefused("news_ai_excluded_article")
        if _quotes(match.quotes, snapshot.evidence) != {match.article}:
            raise NewsAnswerRefused("news_ai_match_evidence_mismatch")
        seen.add(identity)


def _dimension(word: str | None) -> str | None:
    """A dimension as listed; another word is ``other``, never a refusal of the answer."""
    if word is None or not word.strip():
        return None
    folded = word.strip().lower()
    return folded if folded in NEWS_CONTEXT_DIMENSIONS else "other"


def with_named_dimensions(answer: NewsAIAnswer) -> NewsAIAnswer:
    """The answer with every dimension spelled as listed (mechanically repaired, ADR-184).

    Args:
        answer: The validated answer.

    Returns:
        The same answer, each point's and insight's dimension one of
        ``NEWS_CONTEXT_DIMENSIONS`` or none.
    """
    return answer.model_copy(
        update={
            "points": [
                point.model_copy(update={"dimension": _dimension(point.dimension)})
                for point in answer.points
            ],
            "insights": [
                insight.model_copy(update={"dimension": _dimension(insight.dimension)})
                for insight in answer.insights
            ],
        }
    )


async def validate_news_answer(
    answer: NewsAIAnswer, snapshot: NewsAssistSnapshot
) -> AdmittedNewsAnswer:
    """Validate complete provenance without any model, retrieval or application side effect.

    Literal support is necessary, not proof that a paraphrase or grouping is
    semantically correct. UI and prompts describe model inferences accordingly.
    """
    _shape(answer, snapshot)
    _points(answer, snapshot)
    _groups(answer, snapshot.evidence)
    _matches(answer, snapshot)
    prose = (
        [point.text for point in answer.points]
        + [group.title for group in answer.groups]
        + [match.reason for match in answer.matches]
        + [insight.text for insight in answer.insights]
    )
    for text in prose:
        if not text.strip():
            raise NewsAnswerRefused("news_ai_empty_prose")
        detected = await identify_language(text)
        if (
            detected.language is not None
            and canonical_language(detected.language) != answer.language
        ):
            raise NewsAnswerRefused("news_ai_prose_language")
    return AdmittedNewsAnswer(
        with_named_dimensions(answer),
        len(snapshot.evidence.documents),
        snapshot.evidence.total,
        tuple(document.scope for document in snapshot.evidence.documents),
    )
