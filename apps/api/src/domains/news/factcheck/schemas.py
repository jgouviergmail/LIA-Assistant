"""What a fact-check's two model calls write, and what the code keeps of it.

Two vocabularies never mix. The DRAFTS (`OutputSchema`) are what a model is asked to return:
its listed claims, its verdicts. The RESULTS are what the code admitted after checking each
quotation against its text and each verdict against the evidence left: they alone are
stored, shown and read back. A reader never sees a draft.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    NEWS_AI_QUOTE_MAX_CHARS,
    NEWS_FACT_CLAIMS_CHECKED_MAX,
    NEWS_FACT_CLAIMS_LISTED_MAX,
    NEWS_FACT_DOMAINS_PER_CLAIM_MAX,
    NEWS_FACT_EVIDENCE_PER_CLAIM_MAX,
    NEWS_FACT_FIELD_MAX_CHARS,
    NEWS_FACT_QUERIES_PER_CLAIM_MAX,
    NEWS_FACT_QUERY_MAX_CHARS,
    NEWS_FACT_SOURCES_PER_CLAIM_MAX,
    NEWS_FACT_STATEMENT_MAX_CHARS,
    NEWS_FACT_TEXT_MAX_CHARS,
    NEWS_FACT_VALUE_MAX_CHARS,
)
from src.domains.news.contracts import NewsSearchProvider
from src.domains.news.factcheck.registry import FACT_SOURCES, FactDomain, SourceNature
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.web_content.html import NewsBlock

FactClaimKind = Literal["figure", "date", "place", "person", "quote", "event"]
#: The owner's six verdicts, one per claim.
FactVerdict = Literal[
    "confirmed", "mostly_confirmed", "disputed", "mostly_false", "false", "unverifiable"
]
FactConfidence = Literal["high", "medium", "low"]
#: Why the code said less than the model: nothing was left to rest on, one secondary source
#: cannot settle a fact, or the model gave this claim no verdict.
FactLowering = Literal["no_evidence", "single_source", "no_answer"]
#: How a document's words were obtained: its page was read, or only what the search showed.
FactReading = Literal["page", "excerpt"]
#: Why a chosen source gave a claim nothing (the blind spots, computed, never model-written).
FactGapReason = Literal["search_failed", "no_result", "not_searched", "timed_out"]
FactResearchStatus = Literal["used", "empty", "unavailable", "disabled"]
#: What the article says that is no checked fact (owner's method, 2026-12-05).
FactSignalKind = Literal["opinion", "unsupported", "loaded_wording", "influence", "imprecision"]
FACT_SIGNAL_KINDS: tuple[FactSignalKind, ...] = (
    "opinion",
    "unsupported",
    "loaded_wording",
    "influence",
    "imprecision",
)

_Query = Annotated[str, Field(min_length=1, max_length=NEWS_FACT_QUERY_MAX_CHARS)]


class NewsFactClaimDraft(OutputSchema):
    """One testable claim a model lists from the article."""

    model_config = ConfigDict(extra="forbid")
    statement: str = Field(
        min_length=1,
        max_length=NEWS_FACT_STATEMENT_MAX_CHARS,
        description="Neutral, testable reformulation of ONE fact, in the reader's language",
    )
    kind: FactClaimKind = Field(description="What the fact bears on")
    block: str = Field(description="Supplied identifier of the article block that states it")
    quote: str = Field(
        min_length=1,
        max_length=NEWS_AI_QUOTE_MAX_CHARS,
        description="The article's exact words stating the fact",
    )
    domains: list[FactDomain] = Field(
        min_length=1,
        max_length=NEWS_FACT_DOMAINS_PER_CLAIM_MAX,
        description="The domain that routes the check; two when the fact belongs to both",
    )
    sources: list[str] = Field(
        min_length=1,
        max_length=NEWS_FACT_SOURCES_PER_CLAIM_MAX,
        description="Keys of the reference sources chosen for this claim, the most specialised",
    )
    queries: list[_Query] = Field(
        min_length=1,
        max_length=NEWS_FACT_QUERIES_PER_CLAIM_MAX,
        description="Targeted search words: exact keywords, period, proper noun",
    )


class NewsFactSignalDraft(OutputSchema):
    """A statement of the article that is no fact to check, flagged with why.

    Read leniently: a kind off the list is set aside by the code, a long reason cut — never
    the whole paid answer refused for one signal.
    """

    model_config = ConfigDict(extra="forbid")
    kind: str = Field(
        description="opinion, unsupported, loaded_wording, influence or imprecision, as listed"
    )
    block: str = Field(description="Supplied identifier of the article block that says it")
    quote: str = Field(description="The article's exact words")
    why: str = Field(description="Why it is flagged, in the reader's language")


class NewsClaimsAnswer(OutputSchema):
    """The claims of an article, the most important first, and what else it flags."""

    model_config = ConfigDict(extra="forbid")
    language: str = Field(description="Exact requested canonical target language")
    claims: list[NewsFactClaimDraft] = Field(
        max_length=NEWS_FACT_CLAIMS_LISTED_MAX,
        description="Every testable claim found, most important first; empty when there is none",
    )
    signals: list[NewsFactSignalDraft] = Field(
        default_factory=list,
        description="What the article says that is no fact to check, the most telling first",
    )


class NewsFactEvidenceDraft(OutputSchema):
    """One passage a model rests a verdict on."""

    model_config = ConfigDict(extra="forbid")
    document: int = Field(strict=True, ge=1, description="Supplied local document number")
    block: str = Field(description="Supplied block identifier in that document")
    quote: str = Field(
        min_length=1, max_length=NEWS_AI_QUOTE_MAX_CHARS, description="Exact words of the passage"
    )
    fact: str = Field(
        min_length=1,
        max_length=NEWS_FACT_FIELD_MAX_CHARS,
        description="What this passage establishes, in the reader's language",
    )
    value: str = Field(
        max_length=NEWS_FACT_VALUE_MAX_CHARS,
        description="The exact value the passage gives; empty when the fact has none",
    )
    date: str = Field(
        max_length=NEWS_FACT_VALUE_MAX_CHARS,
        description="Publication date or period covered, as the passage states it; empty "
        "when it states none",
    )


class NewsFactVerdictDraft(OutputSchema):
    """A model's verdict on one claim."""

    model_config = ConfigDict(extra="forbid")
    claim: int = Field(strict=True, ge=1, description="Supplied local claim number")
    verdict: FactVerdict = Field(description="One explicit verdict")
    evidence: list[NewsFactEvidenceDraft] = Field(
        max_length=NEWS_FACT_EVIDENCE_PER_CLAIM_MAX,
        description="The passages the verdict rests on; empty for an unverifiable claim",
    )
    context: str = Field(
        max_length=NEWS_FACT_TEXT_MAX_CHARS,
        description="What changes the reading of the fact: scope, definition, method, "
        "evolution since publication; empty when nothing does",
    )
    confidence: FactConfidence = Field(description="How far the evidence carries the verdict")
    confidence_reason: str = Field(
        min_length=1,
        max_length=NEWS_FACT_FIELD_MAX_CHARS,
        description="One sentence: number of concordant sources, their quality, freshness",
    )
    unverified: str = Field(
        max_length=NEWS_FACT_TEXT_MAX_CHARS,
        description="What stays uncertain and why; empty when everything was settled",
    )
    correction: str = Field(
        default="",
        description="When the claim is wrong, disputed or imprecise: the exact information as "
        "the passages state it, with its value and its period; empty otherwise",
    )


class NewsFactCheckAnswer(OutputSchema):
    """One verdict per supplied claim."""

    model_config = ConfigDict(extra="forbid")
    language: str = Field(description="Exact requested canonical target language")
    verdicts: list[NewsFactVerdictDraft] = Field(
        max_length=NEWS_FACT_CLAIMS_CHECKED_MAX, description="One verdict per supplied claim"
    )


class NewsFactClaim(BaseModel):
    """A claim the code admitted: its quotation is in the article, its sources are declared."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: int = Field(strict=True, ge=1, description="Local claim number")
    statement: str = Field(description="Neutral, testable reformulation")
    kind: FactClaimKind = Field(description="What the fact bears on")
    block: str = Field(description="The article block that states it")
    quote: str = Field(description="The article's own words, as the article spells them")
    domains: tuple[FactDomain, ...] = Field(min_length=1, description="Routing domains")
    sources: tuple[str, ...] = Field(min_length=1, description="Declared reference source keys")
    queries: tuple[str, ...] = Field(min_length=1, description="Targeted search words")


class NewsFactSignal(BaseModel):
    """A flagged statement the code kept: its words are in the article, its kind is listed."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: FactSignalKind = Field(description="What it is")
    block: str = Field(description="The article block that says it")
    quote: str = Field(description="The article's own words, as the article spells them")
    why: str = Field(description="Why it is flagged, cut on a word")


class NewsClaimsResult(BaseModel):
    """What the first act found, with exact counts of what a check will and will not verify."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    language: str = Field(description="Canonical language of the statements")
    claims: tuple[NewsFactClaim, ...] = Field(
        max_length=NEWS_FACT_CLAIMS_CHECKED_MAX, description="The claims one check verifies"
    )
    checked_max: int = Field(ge=1, description="How many claims one check verifies at most")
    listed: int = Field(ge=0, description="How many claims the extraction listed")
    unchecked: int = Field(ge=0, description="Admitted claims left out by the check's bound")
    withdrawn: int = Field(
        ge=0, description="Listed claims whose quotation the article does not hold"
    )
    capped: bool = Field(description="The list reached its own bound: the article may hold more")
    signals: tuple[NewsFactSignal, ...] = Field(
        default=(), description="What the article says that is no fact to check, kept"
    )
    signals_withdrawn: int = Field(
        default=0, ge=0, description="Signals the code set aside: words not found, kind unlisted"
    )
    signals_cut: int = Field(
        default=0,
        ge=0,
        description="Signals kept beyond the bound and left out: the most telling are shown",
    )


class NewsFactDocument(BaseModel):
    """One page of a reference source found for a claim: untrusted words, with their origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: int = Field(strict=True, ge=2, description="Local number, after the article's")
    claim: int = Field(strict=True, ge=1, description="The claim it was searched for")
    source: str = Field(description="Declared reference source key")
    url: str = Field(description="The page's address, as the search returned it")
    title: str = Field(min_length=1, description="The page's own title")
    read: FactReading = Field(description="Whether the page itself was read")
    blocks: tuple[NewsBlock, ...] = Field(min_length=1, description="The passages kept")


class NewsFactGap(BaseModel):
    """A source chosen for a claim that gave it nothing, and why."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    claim: int = Field(strict=True, ge=1, description="Local claim number")
    source: str = Field(description="Declared reference source key")
    reason: FactGapReason = Field(description="Why nothing came of it")


class NewsFactResearch(BaseModel):
    """What the research of a check found, frozen with the act that reads it."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    status: FactResearchStatus = Field(description="What became of the research")
    provider: NewsSearchProvider | None = Field(
        default=None, description="The search service consulted; none when none is offered"
    )
    searched_at: datetime | None = Field(default=None, description="When the research ended")
    searches: int = Field(default=0, ge=0, description="Exact number of searches made")
    documents: tuple[NewsFactDocument, ...] = Field(default=(), description="Pages found")
    gaps: tuple[NewsFactGap, ...] = Field(default=(), description="Sources that gave nothing")

    @model_validator(mode="after")
    def coherent(self) -> Self:
        """Documents exist exactly when the research was used; local numbers never collide."""
        if (self.status == "used") != bool(self.documents):
            raise ValueError("news_fact_research_status")
        if len({document.id for document in self.documents}) != len(self.documents):
            raise ValueError("news_fact_duplicate_document")
        return self


class NewsFactInputs(BaseModel):
    """What the second act reads beyond the article: the admitted claims and their research."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    claims_job: UUID = Field(description="The first act these claims come from")
    claims: tuple[NewsFactClaim, ...] = Field(
        min_length=1, max_length=NEWS_FACT_CLAIMS_CHECKED_MAX, description="Claims to verify"
    )
    research: NewsFactResearch = Field(description="What the reference sources returned")
    signals: tuple[NewsFactSignal, ...] = Field(
        default=(),
        description="What the first act flagged beside its claims: shown with the verdicts",
    )
    signals_cut: int = Field(
        default=0, ge=0, description="What the first act left out beyond the bound, said again"
    )


class NewsFactSourceView(BaseModel):
    """A reference source as a screen names it: the registry's facts, never a model's words."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    key: str = Field(description="Declared reference source key")
    name: str = Field(description="The source's name, as a reader knows it")
    nature: SourceNature = Field(description="What a passage of it may establish")
    site: str = Field(description="The site its searches are restricted to")


def fact_sources_of(inputs: NewsFactInputs) -> tuple[NewsFactSourceView, ...]:
    """Every source a check chose, found or missed, as its screen names them.

    Args:
        inputs: The claims a check verified and what its research returned.

    Returns:
        The sources, each once, in the referential's order.
    """
    named = {key for claim in inputs.claims for key in claim.sources}
    named.update(document.source for document in inputs.research.documents)
    named.update(gap.source for gap in inputs.research.gaps)
    return tuple(
        NewsFactSourceView(key=key, name=source.name, nature=source.nature, site=source.site)
        for key, source in FACT_SOURCES.items()
        if key in named
    )


class NewsFactEvidence(BaseModel):
    """One passage kept: found in its page, from a source that may establish a fact."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    document: int = Field(description="Local document number")
    block: str = Field(description="Block identifier in that document")
    quote: str = Field(description="The passage, as its page spells it")
    fact: str = Field(description="What it establishes")
    value: str | None = Field(default=None, description="The exact value, when it gives one")
    date: str | None = Field(
        default=None, description="Date or period the passage states; none when undated"
    )


class NewsFactVerdict(BaseModel):
    """A claim's verdict after the code's rules, with what the model had written."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    claim: int = Field(description="Local claim number")
    verdict: FactVerdict = Field(description="The verdict the evidence left allows")
    stated: FactVerdict | None = Field(description="What the model wrote; none when it wrote none")
    lowered: FactLowering | None = Field(
        default=None, description="Why the verdict says less than the model's"
    )
    evidence: tuple[NewsFactEvidence, ...] = Field(default=(), description="Passages kept")
    withdrawn: int = Field(default=0, ge=0, description="Passages the code set aside")
    context: str | None = Field(default=None, description="What changes the reading of the fact")
    confidence: FactConfidence = Field(description="The confidence the evidence left allows")
    confidence_stated: FactConfidence | None = Field(description="What the model wrote")
    confidence_reason: str | None = Field(default=None, description="The model's one sentence")
    unverified: str | None = Field(default=None, description="What stays uncertain, and why")
    correction: str | None = Field(
        default=None,
        description="The exact information as the kept passages state it, when there is one to give",
    )


class NewsFactCheckResult(BaseModel):
    """One settled verdict per claim, in the claims' order."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    language: str = Field(description="Canonical language of the prose")
    verdicts: tuple[NewsFactVerdict, ...] = Field(description="One verdict per claim")
