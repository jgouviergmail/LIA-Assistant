"""Explicit manual assistance commands and passive result contracts."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    NEWS_AI_COMPARISON_MAX,
    NEWS_AI_POINT_ARTICLES_MAX,
    NEWS_AI_QUESTION_MAX_CHARS,
)
from src.domains.news.ai.schemas import (
    NewsAIAnswer,
    NewsAssistKind,
    NewsEvidenceArticle,
    NewsWebContext,
)
from src.domains.news.api_schemas import NewsJobView, NewsUncertainReplacement
from src.domains.news.factcheck.schemas import (
    NewsClaimsResult,
    NewsFactCheckResult,
    NewsFactInputs,
    NewsFactSourceView,
)
from src.domains.news.job_state import NewsJobState
from src.domains.news.translation.schemas import NewsContentRef

# What a person may ask explicitly. A digest asked on a selection (« a point on what I see »:
# a day, a subject, a source) reads the same prepared previews as the scheduled one.
MANUAL_ASSISTS = (
    NewsAssistKind.SUMMARIZE,
    NewsAssistKind.EXPLAIN,
    NewsAssistKind.QUESTION,
    NewsAssistKind.COMPARE,
    NewsAssistKind.DIGEST,
    NewsAssistKind.CLAIMS,
    NewsAssistKind.FACT_CHECK,
)
# How many articles each explicit act reads: one, except the two that read a selection. A
# point reads the articles its page shows, whatever the page's length.
_SELECTION_MAX = {
    NewsAssistKind.COMPARE: NEWS_AI_COMPARISON_MAX,
    NewsAssistKind.DIGEST: NEWS_AI_POINT_ARTICLES_MAX,
}


def _selection_refusal(action: NewsAssistKind, count: int, scope: str) -> str | None:
    """Say why an act's selection is refused: how many articles it reads, and through what.

    Args:
        action: The explicit act asked.
        count: How many articles the command names.
        scope: What the act would read of them, ``body`` or ``preview``.

    Returns:
        The refusal's code, or ``None`` when the selection suits the act.
    """
    ceiling = _SELECTION_MAX.get(action)
    if ceiling is None:
        # An article's own act: that one article, read in full.
        if count != 1:
            return "news_ai_selection_size"
        return "news_ai_preview_selection_only" if scope == "preview" else None
    if not 2 <= count <= ceiling:
        return "news_ai_selection_size"
    if action == NewsAssistKind.DIGEST and scope != "preview":
        # A digest never opens an article's body: it reads what the feed already prepared.
        return "news_ai_digest_reads_previews"
    return None


class NewsAssistCommand(BaseModel):
    """The click authorizes this exact immutable selection.

    One act reads beyond it: an explanation adds a single bounded public search of its
    article's title (``web_context``), said with the answer; every other act reads the
    selection alone.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    command_id: UUID = Field(description="Stable command identity across transport retries")
    action: NewsAssistKind = Field(
        description="Manual summary, explanation, question, comparison or digest of a selection"
    )
    refs: tuple[NewsContentRef, ...] = Field(
        min_length=1,
        max_length=NEWS_AI_POINT_ARTICLES_MAX,
        description="Explicit owned immutable selection; each act has its own ceiling",
    )
    scope: Literal["body", "preview"] = Field(
        default="body",
        description=(
            "A selection's digest reads prepared previews, a comparison may; "
            "article assistance reads the prepared body"
        ),
    )
    question: str | None = Field(
        default=None,
        max_length=NEWS_AI_QUESTION_MAX_CHARS,
        description="Question about the supplied article only",
    )
    claims_job_id: UUID | None = Field(
        default=None,
        description="The act that listed the claims a fact-check verifies; that act alone",
    )
    retry_job_id: UUID | None = Field(
        default=None, description="Explicit new attempt after a financially closed failure"
    )
    replacement: NewsUncertainReplacement | None = Field(
        default=None, description="Acknowledged new act with the previous uncertain hold retained"
    )

    @model_validator(mode="after")
    def coherent_request(self) -> Self:
        """Reject hidden automatic operations, ambiguous references and contradictory retries."""
        if self.action not in MANUAL_ASSISTS:
            raise ValueError("news_ai_manual_action")
        if (self.action == NewsAssistKind.FACT_CHECK) != (self.claims_job_id is not None):
            raise ValueError("news_ai_claims_required")
        refusal = _selection_refusal(self.action, len(self.refs), self.scope)
        if refusal is not None:
            raise ValueError(refusal)
        if len({ref.model_dump_json() for ref in self.refs}) != len(self.refs):
            raise ValueError("news_ai_duplicate_reference")
        if (self.action == NewsAssistKind.QUESTION) != bool(
            self.question and self.question.strip()
        ):
            raise ValueError("news_ai_question_required")
        if self.retry_job_id is not None and self.replacement is not None:
            raise ValueError("news_ai_retry_ambiguous")
        return self


class NewsAssistView(BaseModel):
    """Saved result plus its original invoice; reading never creates a new charge."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    job: NewsJobView = Field(description="Original job and native financial receipt")
    action: NewsAssistKind = Field(description="Requested assistance")
    language: str = Field(description="Canonical language of the saved result")
    answer: NewsAIAnswer | None = Field(description="Validated answer, or not available")
    stale: bool = Field(description="Inputs changed; the saved result is withheld")
    covered_articles: int = Field(
        ge=1, description="Exact number of fully supplied evidence documents"
    )
    total_articles: int = Field(
        ge=1, description="Exact local corpus count before the stated selection"
    )
    sources: tuple[NewsEvidenceArticle, ...] = Field(
        description="Evidence and attribution for verified citations"
    )
    web: NewsWebContext | None = Field(
        default=None,
        description=(
            "What an explanation's public search became, with the pages it read; absent for "
            "every other act and for a withheld answer"
        ),
    )
    claims: NewsClaimsResult | None = Field(
        default=None,
        description="The testable claims a fact-check's first act admitted, with exact counts",
    )
    fact: NewsFactInputs | None = Field(
        default=None,
        description="The claims a fact-check's second act verified and what the reference "
        "sources returned; absent for every other act and for a withheld answer",
    )
    fact_check: NewsFactCheckResult | None = Field(
        default=None, description="The settled verdicts of a fact-check's second act"
    )
    fact_sources: tuple[NewsFactSourceView, ...] = Field(
        default=(),
        description="The reference sources a fact-check chose, named and qualified by the "
        "registry",
    )
    created_at: datetime = Field(description="Original request instant, not the current read time")


class NewsAssistHistoryQuery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    refs: tuple[NewsContentRef, ...] = Field(
        min_length=1,
        max_length=NEWS_AI_POINT_ARTICLES_MAX,
        description="Owned reference set to consult, without triggering assistance",
    )


class NewsAssistHistoryEntry(BaseModel):
    job_id: UUID = Field(description="Owned immutable result identity")
    action: NewsAssistKind = Field(description="Requested assistance")
    question: str | None = Field(description="Original private question, absent for other actions")
    scope: Literal["body", "preview"] = Field(description="Scope originally requested")
    state: NewsJobState = Field(description="Durable work outcome")
    created_at: datetime = Field(description="Original act instant")


class NewsAssistHistory(BaseModel):
    items: tuple[NewsAssistHistoryEntry, ...] = Field(description="Newest bounded retained acts")
    total: int = Field(
        ge=0, description="Exact number of retained acts for this reference set and language"
    )


class NewsFeedAssist(BaseModel):
    action: NewsAssistKind = Field(description="Independently enabled automatic option")
    current: NewsAssistView = Field(description="Latest act and its current state")
    previous: NewsAssistView | None = Field(
        description="Latest successful result, if still readable while a newer act has no answer"
    )
