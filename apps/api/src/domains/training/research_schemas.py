"""Private research intent and attributed public snippets; never fictional dialogue."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    BRAVE_SEARCH_MAX_QUERY_CHARS,
    BRAVE_SEARCH_MAX_QUERY_WORDS,
    TRAINING_MESSAGE_MAX_CHARS,
    TRAINING_RESEARCH_EXCERPT_MAX_CHARS,
    TRAINING_RESEARCH_SOURCES_MAX,
    TRAINING_RESEARCH_TITLE_MAX_CHARS,
)

ResearchPurpose = Literal["research_before", "research_during"]
ResearchProvider = Literal["brave", "searxng"]


class SearchIntent(BaseModel):
    """One concise topical query, or an explicit decision that public facts are not needed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str | None = Field(
        min_length=1,
        max_length=BRAVE_SEARCH_MAX_QUERY_CHARS,
        description="Public topical keywords, without private identities or document excerpts; null when no lookup is useful",
    )

    @model_validator(mode="after")
    def bound_words(self) -> Self:
        """The query that is shown is exactly what the provider receives."""
        if self.query is not None and len(self.query.split()) > BRAVE_SEARCH_MAX_QUERY_WORDS:
            raise ValueError("training_query_too_long")
        return self


class ResearchInput(BaseModel):
    """The draft prompting a lookup is not yet an acknowledged fictional utterance."""

    purpose: ResearchPurpose = Field(
        description="Which independently enabled research step was requested"
    )
    draft: str | None = Field(
        default=None,
        max_length=TRAINING_MESSAGE_MAX_CHARS,
        description="Explicit next reply supplied by the person; never invented evidence",
    )


class ResearchSource(BaseModel):
    """A provider's title, link and text, never a model-invented citation."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(
        min_length=1, max_length=TRAINING_RESEARCH_TITLE_MAX_CHARS, description="Provider title"
    )
    url: AnyHttpUrl = Field(description="Provider HTTP(S) URL")
    excerpt: str = Field(
        max_length=TRAINING_RESEARCH_EXCERPT_MAX_CHARS, description="Bounded provider excerpt"
    )

    @model_validator(mode="after")
    def refuse_credentials(self) -> Self:
        """A citation never embeds credentials in browser navigation."""
        if self.url.username or self.url.password:
            raise ValueError("training_source_credentials")
        return self


class ResearchResult(BaseModel):
    """A read that failed is never represented as an empty successful search."""

    status: Literal["used", "empty", "unavailable", "not_needed"] = Field(
        description="Explicit search outcome"
    )
    query: str | None = Field(description="Exact query, absent when none was needed")
    provider: ResearchProvider | None = Field(
        description="Actual attempted service, absent when none was available"
    )
    sources: list[ResearchSource] = Field(
        default_factory=list,
        max_length=TRAINING_RESEARCH_SOURCES_MAX,
        description="Attributed links in provider order",
    )


class ResearchRecord(ResearchResult):
    """An acknowledged result expires with its private attempt."""

    execution_id: UUID = Field(description="Owning once-only request")
    input_digest: str = Field(description="Server-owned binding to the dialogue and next draft")
    draft: str | None = Field(
        default=None,
        max_length=TRAINING_MESSAGE_MAX_CHARS,
        description="Exact researched next reply, not acknowledged fictional speech",
    )
    evidence_count: int = Field(
        ge=0, description="Dialogue watermark when the research was requested"
    )
    purpose: ResearchPurpose = Field(description="Before rehearsal or during the exchange")
    created_at: datetime = Field(description="UTC result acknowledgment")
