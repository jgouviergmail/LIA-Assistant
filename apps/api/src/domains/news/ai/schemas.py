"""Typed evidence and bounded model answers; ownership and counts never come from the model."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    NEWS_AI_INSIGHTS_MAX,
    NEWS_AI_MATCHES_MAX,
    NEWS_AI_POINT_ARTICLES_MAX,
    NEWS_AI_POINT_MAX_CHARS,
    NEWS_AI_POINTS_MAX,
    NEWS_AI_QUESTION_MAX_CHARS,
    NEWS_AI_QUOTE_MAX_CHARS,
    NEWS_AI_QUOTES_PER_POINT_MAX,
    NEWS_AI_SELECTION_MAX,
    NEWS_AI_TITLE_MAX_CHARS,
    NEWS_AI_WEB_SOURCES_MAX,
    NEWS_AI_WEB_TITLE_MAX_CHARS,
    NEWS_LABEL_MAX_CHARS,
    NEWS_TOPIC_TERMS_MAX,
    SUPPORTED_LANGUAGES,
)
from src.core.i18n_news_research import NEWS_RESEARCH_ANGLES, NewsResearchAngle
from src.domains.news.contracts import NewsSearchProvider
from src.domains.news.factcheck.schemas import NewsFactInputs
from src.domains.news.translation.schemas import NewsContentRef, NewsFigureMark
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.web_content.html import NewsBlock


class NewsAssistKind(StrEnum):
    """Independent product actions, each mapped to a native News work operation."""

    SUMMARIZE = "summarize"
    EXPLAIN = "explain"
    QUESTION = "question"
    COMPARE = "compare"
    DIGEST = "digest"
    CLASSIFY = "classify"
    GROUP = "group"
    # Fact-checking an article, in two acts: its testable claims, then their verdicts.
    CLAIMS = "claims"
    FACT_CHECK = "fact_check"


#: The two acts of a fact-check: their answers and their prompts are their own.
FACT_ASSISTS = (NewsAssistKind.CLAIMS, NewsAssistKind.FACT_CHECK)

NewsEvidenceScope = Literal["preview", "full", "excerpt"]


class NewsEvidenceArticle(BaseModel):
    """One article's available words, with separate immutable identity and attribution."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: int = Field(strict=True, ge=1, description="Local reference number in this selection")
    ref: NewsContentRef = Field(description="Authorized immutable source or independent copy")
    title: str = Field(description="Admitted localized title")
    source_label: str = Field(description="Attribution for this reader")
    subscription_id: UUID | None = Field(
        default=None, description="Owned source selector, absent for independent copies"
    )
    published_at: datetime | None = Field(description="Actual publisher instant, if known")
    scope: NewsEvidenceScope = Field(description="What the supplied words actually cover")
    blocks: tuple[NewsBlock, ...] = Field(min_length=1, description="Exact admitted source blocks")
    # Absent when empty: an act on an article without a doubt is sealed as it always was.
    marks: tuple[NewsFigureMark, ...] = Field(
        default=(),
        exclude_if=lambda marks: not marks,
        description="The blocks above holding a figure their translation could not vouch for, "
        "each with the publisher's own words",
    )
    has_image: bool = Field(
        default=False,
        description="Whether the source declared an illustration when it was read: a screen "
        "draws it beside the point; never part of the words a model reads",
    )
    site: str | None = Field(
        default=None,
        description="The publisher's host, when the article names its public address: an "
        "explanation's search sets that publisher's own pages aside; never part of the words "
        "a model reads",
    )

    @model_validator(mode="after")
    def unique_blocks(self) -> Self:
        """A quote identity cannot designate two different source passages."""
        if len({block.id for block in self.blocks}) != len(self.blocks):
            raise ValueError("news_ai_duplicate_block")
        return self


NewsWebProvider = NewsSearchProvider
#: What became of the public search an explanation asked for (ADR-292): « found nothing »,
#: « could not look », « is not offered here » and « found pages that did not fit beside the
#: article » (``omitted``, a cut that is stated) are four different facts.
NewsWebStatus = Literal["used", "empty", "unavailable", "disabled", "omitted"]


class NewsWebSource(BaseModel):
    """One public page a search returned for an explanation: untrusted words, never the article's."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: int = Field(
        strict=True, ge=1, description="Local reference number, after the selection's articles"
    )
    url: str = Field(description="The page's address as the search service returned it")
    site: str = Field(description="The page's host, for attribution")
    title: str = Field(
        min_length=1, max_length=NEWS_AI_WEB_TITLE_MAX_CHARS, description="The page's own title"
    )
    blocks: tuple[NewsBlock, ...] = Field(
        min_length=1, description="The title and the excerpt the search service showed"
    )
    angle: NewsResearchAngle = Field(
        default="coverage",
        description="What the search that found this page was made for: what others report, "
        "the subject's background, or where it may lead",
    )


class NewsWebContext(BaseModel):
    """What a bounded public search found for one explanation, frozen with the act."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    status: NewsWebStatus = Field(description="What became of the search")
    provider: NewsWebProvider | None = Field(
        default=None, description="The service consulted; none when no search was offered"
    )
    query: str | None = Field(default=None, description="The words of the first search made")
    queries: tuple[str, ...] = Field(
        default=(),
        max_length=len(NEWS_RESEARCH_ANGLES),
        description="Every search made, one per angle, in the order they ran",
    )
    searched_at: datetime | None = Field(default=None, description="When the search answered")
    sources: tuple[NewsWebSource, ...] = Field(
        default=(), max_length=NEWS_AI_WEB_SOURCES_MAX, description="Pages found, best first"
    )

    @model_validator(mode="after")
    def coherent_reading(self) -> Self:
        """Sources exist exactly when the search was used; identities never collide."""
        if (self.status == "used") != bool(self.sources):
            raise ValueError("news_ai_web_status")
        if len({source.id for source in self.sources}) != len(self.sources):
            raise ValueError("news_ai_duplicate_web_source")
        return self


class NewsEvidence(BaseModel):
    """Server-selected evidence; a model cannot manufacture coverage or source counts."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    language: str = Field(description="Explicit canonical account language")
    documents: tuple[NewsEvidenceArticle, ...] = Field(
        min_length=1,
        max_length=NEWS_AI_POINT_ARTICLES_MAX,
        description=(
            "Whole admitted selection: at most a page's articles, for a point asked of them; "
            "a scheduled reading selects fewer, by its own bound"
        ),
    )
    total: int = Field(strict=True, ge=1, description="Exact whole-set count before selection")

    @model_validator(mode="after")
    def one_selection(self) -> Self:
        """References, source identities and exact totals agree before any model sees them."""
        if self.language not in SUPPORTED_LANGUAGES or self.total < len(self.documents):
            raise ValueError("news_ai_evidence_scope")
        if len({document.id for document in self.documents}) != len(self.documents):
            raise ValueError("news_ai_duplicate_article")
        if len({document.ref.model_dump_json() for document in self.documents}) != len(
            self.documents
        ):
            raise ValueError("news_ai_duplicate_reference")
        return self


class NewsSubject(BaseModel):
    """A person's explicit enabled subject; never a learned or inferred profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: UUID = Field(description="Owned subject identity")
    label: str = Field(max_length=NEWS_LABEL_MAX_CHARS, description="Person's subject label")
    terms: tuple[str, ...] = Field(max_length=NEWS_TOPIC_TERMS_MAX, description="Explicit terms")
    excluded_terms: tuple[str, ...] = Field(
        default=(),
        max_length=NEWS_TOPIC_TERMS_MAX,
        description="Explicit exclusions, enforced before matching",
    )
    eligible_articles: tuple[int, ...] | None = Field(
        default=None,
        description="Server-admitted local article numbers after source/exclusion rules",
    )


class NewsAssistSnapshot(BaseModel):
    """The winning act's immutable inputs, sealed in its durable job plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    action: NewsAssistKind = Field(description="One independently requested assistance")
    evidence: NewsEvidence = Field(description="Owned evidence, already in the account language")
    question: str | None = Field(
        default=None, max_length=NEWS_AI_QUESTION_MAX_CHARS, description="Explicit article question"
    )
    subjects: tuple[NewsSubject, ...] = Field(
        default=(),
        description="Enabled explicit subjects, bounded by the account setting at admission",
    )
    preferences_version: int = Field(ge=0, description="Preference snapshot for automatic work")
    topics_version: str | None = Field(
        default=None, description="Fingerprint of the explicit topic records"
    )
    personality: str | None = Field(default=None, description="Style for explanation/question only")
    web: NewsWebContext | None = Field(
        default=None,
        description="Public context searched for an explanation; absent for every other act",
    )
    fact: NewsFactInputs | None = Field(
        default=None,
        description="The claims a fact-check verifies and what the reference sources "
        "returned for them; absent for every other act",
    )

    @model_validator(mode="after")
    def action_inputs(self) -> Self:
        """Only the declared action can read each optional personal input."""
        if (self.action == NewsAssistKind.QUESTION) != bool(
            self.question and self.question.strip()
        ):
            raise ValueError("news_ai_question_required")
        # The claims and their research join the act once the research ran (as an
        # explanation's pages do): they are never another act's.
        if self.fact is not None and self.action != NewsAssistKind.FACT_CHECK:
            raise ValueError("news_ai_fact_not_requested")
        if self.web is not None:
            if self.action != NewsAssistKind.EXPLAIN:
                raise ValueError("news_ai_web_not_requested")
            taken = {document.id for document in self.evidence.documents}
            if any(source.id in taken for source in self.web.sources):
                raise ValueError("news_ai_web_source_identity")
        if self.subjects and self.action != NewsAssistKind.CLASSIFY:
            raise ValueError("news_ai_subjects_not_requested")
        if self.personality and self.action not in (
            NewsAssistKind.EXPLAIN,
            NewsAssistKind.QUESTION,
        ):
            raise ValueError("news_ai_style_not_requested")
        return self


class NewsAIQuote(OutputSchema):
    """A literal source quotation, checked against the exact admitted block."""

    model_config = ConfigDict(extra="forbid")
    article: int = Field(strict=True, ge=1, description="Supplied local article number")
    block: str = Field(description="Supplied block identifier")
    quote: str = Field(
        min_length=1, max_length=NEWS_AI_QUOTE_MAX_CHARS, description="Exact source words"
    )


#: The dimensions an explanation's context is told by (the owner's method, 2026-12-05). A
#: point or an insight names one; any other word is read as ``other``, never refused.
NEWS_CONTEXT_DIMENSIONS: tuple[str, ...] = (
    "historical",
    "political",
    "geopolitical",
    "economic",
    "social",
    "technological",
    "scientific",
    "legal",
    "environmental",
    "cultural",
    "other",
)


class NewsAIPoint(OutputSchema):
    """A sourced observation or clearly marked explanation; never an assertion of truth."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "reported",
        "explanation",
        "decoding",
        "context",
        "outlook",
        "agreement",
        "difference",
        "omission",
    ] = Field(description="How this point relates to the source texts")
    text: str = Field(
        min_length=1,
        max_length=NEWS_AI_POINT_MAX_CHARS,
        description="Attributed local-language point",
    )
    quotes: list[NewsAIQuote] = Field(
        min_length=1,
        max_length=NEWS_AI_QUOTES_PER_POINT_MAX,
        description="Supporting source quotations",
    )
    dimension: str | None = Field(
        default=None,
        description="For a point of context: the dimension it tells, as listed; none otherwise",
    )


class NewsAIInsight(OutputSchema):
    """What the model adds from itself to an explanation: never a sourced claim.

    A point quotes what it rests on; an insight has nothing to quote. The two never share a
    list, so a reader — and a screen — cannot take the model's own words for a source's.
    """

    model_config = ConfigDict(extra="forbid")
    kind: Literal["knowledge", "between_lines", "impact", "scenario", "to_watch", "expert_view"] = (
        Field(
            description="knowledge: background the model knows of the subject; between_lines: what "
            "the article implies without saying it; impact: a possible consequence; scenario: an "
            "evolution it foresees; to_watch: an event or a decision to follow; expert_view: its "
            "own expert opinion on the question"
        )
    )
    text: str = Field(
        min_length=1,
        max_length=NEWS_AI_POINT_MAX_CHARS,
        description="Local-language statement, worded as the model's own",
    )
    dimension: str | None = Field(
        default=None,
        description="For knowledge of the background: the dimension it tells, as listed",
    )


class NewsAIGroup(OutputSchema):
    """Proposed related coverage, never a deletion or a canonical merger."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(
        min_length=1, max_length=NEWS_AI_TITLE_MAX_CHARS, description="Proposed common event"
    )
    articles: list[int] = Field(
        min_length=2,
        max_length=NEWS_AI_SELECTION_MAX,
        description="Distinct supplied article numbers",
    )
    quotes: list[NewsAIQuote] = Field(
        min_length=2,
        max_length=NEWS_AI_SELECTION_MAX,
        description="At least one quotation from each member",
    )


class NewsAITopicMatch(OutputSchema):
    """A proposed match against an explicit subject, with its source evidence."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    article: int = Field(strict=True, ge=1, description="Supplied article number")
    subject: UUID = Field(description="Supplied owned subject identity")
    score: float = Field(
        strict=True, ge=0, le=1, description="Internal relevance order, not a probability of truth"
    )
    reason: str = Field(
        min_length=1,
        max_length=NEWS_AI_POINT_MAX_CHARS,
        description="Short source-linked rationale",
    )
    quotes: list[NewsAIQuote] = Field(
        min_length=1,
        max_length=NEWS_AI_QUOTES_PER_POINT_MAX,
        description="Evidence from this article only",
    )


class NewsAIAnswer(OutputSchema):
    """One bounded native structured answer; empty collections mean no such finding."""

    model_config = ConfigDict(extra="forbid")
    language: str = Field(description="Exact requested canonical target language")
    points: list[NewsAIPoint] = Field(
        max_length=NEWS_AI_POINTS_MAX, description="Sourced findings for a narrative action"
    )
    groups: list[NewsAIGroup] = Field(
        max_length=NEWS_AI_SELECTION_MAX, description="Proposed groups, only for grouping"
    )
    matches: list[NewsAITopicMatch] = Field(
        max_length=NEWS_AI_MATCHES_MAX, description="Proposed matches, only for classification"
    )
    absent: bool = Field(
        strict=True, description="Question or explanation cannot be supported by this evidence"
    )
    insights: list[NewsAIInsight] = Field(
        default_factory=list,
        max_length=NEWS_AI_INSIGHTS_MAX,
        description="What you add yourself to an explanation, never sourced; empty otherwise",
    )


@dataclass(frozen=True, slots=True)
class AdmittedNewsAnswer:
    """Validated prose and server-computed coverage, kept as separate facts."""

    answer: NewsAIAnswer
    covered_articles: int
    total_articles: int
    scopes: tuple[NewsEvidenceScope, ...]
