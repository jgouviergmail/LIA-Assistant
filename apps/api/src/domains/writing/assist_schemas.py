"""Writing assistance requests, model replies, and private job receipts."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.core.config import settings
from src.core.constants import (
    WRITING_ASSIST_MAX_INSTRUCTIONS,
    WRITING_MAX_SOURCES,
    WRITING_WORD_MAX_BLOCKS,
    WRITING_WORD_MAX_PARAGRAPH_CHARS,
)
from src.domains.writing.review_schemas import WritingScope
from src.domains.writing.schemas import (
    DocumentText,
    InputDocumentText,
    OptionalInputDocumentText,
    RevisionCommand,
)
from src.infrastructure.llm.output_schema import OutputSchema

WritingOperation = Literal[
    "custom",
    "complete",
    "rewrite",
    "expand",
    "simplify",
    "translate",
    "shorten",
    "proofread",
    "verify",
    "summarize",
    "outline",
    "contents",
    "introduction",
    "conclusion",
]
JobState = Literal["running", "ready", "failed", "cancelled", "unknown"]
# Operations whose result is a review note: they read their scope and never replace it.
NOTE_OPERATIONS: frozenset[WritingOperation] = frozenset({"verify", "summarize", "outline"})


class AssistCommand(RevisionCommand):
    """An owner requests one bounded action on an acknowledged document revision."""

    operation: WritingOperation = Field(description="Editorial task")
    scope: WritingScope = Field(
        default_factory=WritingScope, description="Authorized passage or insertion point"
    )
    instructions: Annotated[
        str, StringConstraints(strict=True, max_length=WRITING_ASSIST_MAX_INSTRUCTIONS)
    ] = Field(
        default="",
        description="Optional brief, tone or language request",
        repr=False,
    )
    use_web: bool = Field(
        default=False,
        strict=True,
        description="Explicitly authorize this request's public research",
    )
    research_query: str = Field(
        default="",
        max_length=256,
        description="Exact human-authored public search query",
        repr=False,
    )
    reference_spaces: tuple[UUID, ...] | None = Field(
        default=None,
        max_length=WRITING_MAX_SOURCES,
        description="Legacy explicit scope. Omit to use the account's active knowledge spaces.",
        json_schema_extra={"deprecated": True},
    )


class ModelReview(OutputSchema):
    """Words and references shared by the two proposal formats."""

    model_config = ConfigDict(extra="forbid")
    note: DocumentText = Field(
        max_length=settings.writing_max_review_note_chars or None,
        description="Brief explanation or findings",
        repr=False,
    )
    citation_keys: list[str] = Field(
        max_length=WRITING_MAX_SOURCES, description="Keys from the given evidence only"
    )


class ModelProposal(ModelReview):
    """Proposal for one scope with a single textual representation."""

    replacement: OptionalInputDocumentText = Field(
        description="Replacement or null for a note", repr=False
    )


class ModelSummary(ModelReview):
    """The full synthesis is the result, with no document edit in its response schema."""

    note: InputDocumentText = Field(
        min_length=1, description="Complete synthesis of the requested passage", repr=False
    )


class ModelWordParagraph(BaseModel):
    """One paragraph of a Word edit: new words in a passage paragraph's form, or one kept."""

    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(
        max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS,
        description="Complete plain text of the paragraph, or null to keep `like` unchanged here",
    )
    like: int = Field(
        description="Id of a passage paragraph: the form this one takes, or the one kept"
    )


class ModelWordEdit(BaseModel):
    """Consecutive passage paragraphs replaced by the paragraphs listed."""

    model_config = ConfigDict(extra="forbid")
    first: int = Field(description="Id of the first passage paragraph replaced")
    last: int = Field(description="Id of the last passage paragraph replaced")
    paragraphs: list[ModelWordParagraph] = Field(
        max_length=WRITING_WORD_MAX_BLOCKS,
        description="The paragraphs that replace them, in order; empty removes them",
    )


class WordPassageProposal(ModelReview):
    """Propose a Word passage as range edits: paragraphs may be rewritten, added or removed."""

    edits: list[ModelWordEdit] = Field(
        max_length=WRITING_WORD_MAX_BLOCKS,
        description="Edits in reading order; paragraphs outside every edit stay as they are",
    )


class AssistReceipt(BaseModel):
    """Durable status for one generation; successful proposals are separate records."""

    id: UUID = Field(description="Opaque generation identity")
    state: JobState = Field(description="Outcome of the admitted generation")
    proposal_id: UUID | None = Field(description="Proposal identity once published")
    error_code: str | None = Field(description="Bounded reason if the request could not publish")


class AssistAmounts(BaseModel):
    """Usage posted to the existing account ledger."""

    tokens: int = Field(ge=0, description="Input and output tokens, including cached input once")
    cost_eur: Decimal = Field(ge=0, description="Recorded EUR cost at the applicable platform rate")


class AssistUsageItem(AssistReceipt):
    """One generation and the meter the user's ledger has for it."""

    kind: Literal["assist", "image", "chart"] = Field(
        description="What the request produced: a proposal, or a figure of the document"
    )
    created_at: datetime = Field(description="Request admission instant")
    usage: AssistAmounts | None = Field(description="Recorded amounts if reported and accounted")
    accounting_pending: bool = Field(description="Whether the provider attempt can still settle")


class AssistUsagePage(BaseModel):
    """A page of attempts and exact recorded totals over the whole document."""

    items: list[AssistUsageItem] = Field(description="Requests on this page, newest first")
    total: int = Field(ge=0, description="Number of requests over the whole document")
    page_size: int = Field(gt=0, description="Number of requests by page")
    measured: int = Field(ge=0, description="Number of requests with amounts in the ledger")
    pending: int = Field(ge=0, description="Number of requests that can still settle")
    totals: AssistAmounts = Field(description="Recorded totals across all pages")
