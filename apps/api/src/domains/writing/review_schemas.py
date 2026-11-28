"""Closed request and result vocabulary for document review."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import WRITING_MAX_SOURCES, WRITING_WORD_MAX_BLOCKS
from src.domains.writing.native_schemas import NativeEditorDocument
from src.domains.writing.schemas import (
    DocumentFormat,
    DocumentText,
    OptionalDocumentText,
    OptionalInputDocumentText,
    OptionalParagraphText,
    RevisionCommand,
)

OptionalOffset = Annotated[int | None, Field(strict=True, ge=0)]
ProposalState = Literal["pending", "accepted", "rejected"]


class WritingScope(BaseModel):
    """An editable paragraph, a text range, or a whole document."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    block_id: OptionalOffset = Field(default=None, description="Native Word paragraph ordinal")
    end_block_id: OptionalOffset = Field(
        default=None,
        description="Last paragraph of a Word selection",
        exclude_if=lambda value: value is None,
    )
    start: OptionalOffset = Field(default=None, description="First UTF-16 boundary included")
    end: OptionalOffset = Field(default=None, description="First UTF-16 boundary excluded")

    @model_validator(mode="after")
    def coherent_offsets(self) -> Self:
        if (self.start is None) != (self.end is None):
            raise ValueError("Both selection boundaries are required")
        if self.end_block_id is not None:
            if self.block_id is None or self.end_block_id <= self.block_id or self.start is None:
                raise ValueError(
                    "A multi-paragraph selection requires two ordered paragraphs and offsets"
                )
        elif self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError("Selection boundaries must be ordered")
        return self


class EditAnchor(BaseModel):
    """Server-resolved slice using Unicode scalar offsets."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    block_id: int | None = Field(description="Word paragraph, or the plain text document")
    start: int = Field(description="First scalar in the selected range")
    end: int = Field(description="First scalar after the selected range")
    before: DocumentText = Field(description="Exact words that may be replaced", repr=False)


class WritingSource(BaseModel):
    """An admitted evidence item; model responses may refer to the assigned key."""

    key: str = Field(max_length=24, description="Authority-assigned citation identifier")
    title: str = Field(max_length=300, description="Visible source label", repr=False)
    url: str | None = Field(
        default=None, max_length=2048, description="Validated public citation URL", repr=False
    )


SourceState = Literal["not_requested", "used", "empty", "disabled", "unavailable"]


class SourceStatus(BaseModel):
    """What actually happened to the optional evidence sources."""

    web: SourceState = Field(default="not_requested", description="Public search result")
    knowledge: SourceState = Field(default="not_requested", description="Selected knowledge result")


class WordParagraphPlan(BaseModel):
    """One paragraph of an edit's result: new words in a known form, or a paragraph kept whole."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    text: OptionalParagraphText = Field(
        description="Plain text of the paragraph, or null to keep `like` as it is", repr=False
    )
    like: int = Field(
        strict=True,
        ge=0,
        description="Paragraph whose form this one takes, or the paragraph kept when text is null",
    )


class WordRangeEdit(BaseModel):
    """Consecutive paragraphs of a Word passage, replaced by the paragraphs listed."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    first: int = Field(strict=True, ge=0, description="First paragraph replaced")
    last: int = Field(strict=True, ge=0, description="Last paragraph replaced")
    paragraphs: tuple[WordParagraphPlan, ...] = Field(
        max_length=WRITING_WORD_MAX_BLOCKS, description="Paragraphs that replace them, in order"
    )

    @model_validator(mode="after")
    def ordered(self) -> Self:
        """Hold the range to its reading order."""
        if self.first > self.last:
            raise ValueError("A range starts before it ends")
        return self


class ProposedEdit(BaseModel):
    """LIA offers a text replacement, Word range edits, or a review note."""

    model_config = ConfigDict(extra="forbid")
    replacement: OptionalDocumentText = Field(
        default=None,
        description="Proposed source of a text or Markdown passage, or null for a note",
        repr=False,
    )
    word_edits: tuple[WordRangeEdit, ...] = Field(
        default=(),
        max_length=WRITING_WORD_MAX_BLOCKS,
        description="Word paragraphs replaced, removed or added, as range edits",
    )
    revised_at: datetime | None = Field(
        default=None,
        description="Instant written on the Word revisions of this proposal",
        exclude_if=lambda value: value is None,
    )
    note: DocumentText = Field(
        default="", description="Explanation, review finding or complete synthesis", repr=False
    )
    partial: bool = Field(
        default=False, description="Whether the prompt held only an excerpt of the context"
    )
    source_status: SourceStatus = Field(
        default_factory=SourceStatus, description="Evidence handling results"
    )
    sources: tuple[WritingSource, ...] = Field(
        default=(), max_length=WRITING_MAX_SOURCES, description="Cited sources"
    )


class ReviewPayload(BaseModel):
    """Private content and an immutable anchor for a single proposal."""

    model_config = ConfigDict(extra="forbid")
    anchor: EditAnchor = Field(description="Range the server captured")
    change: ProposedEdit = Field(description="Draft that awaits a decision")


class ReviewCommand(RevisionCommand):
    """A person accepts or dismisses a proposal; a text one may be accepted as they modified it."""

    decision: Literal["accept", "reject"] = Field(description="Explicit review decision")
    text: OptionalInputDocumentText = Field(
        default=None,
        description="Whole text or Markdown document as the person modified the proposal",
        repr=False,
    )

    @model_validator(mode="after")
    def _text_only_accepted(self) -> Self:
        if self.text is not None and self.decision != "accept":
            raise ValueError("Only an acceptance carries the modified text")
        return self


class AcceptWordProposal(RevisionCommand):
    """Accept a Word proposal the person modified: the packages travel beside this command."""


class ProposalReview(BaseModel):
    """What the reader needs to show a proposal as the document before, revised and after."""

    proposal_id: UUID = Field(description="Proposal this material shows, and no other")
    upload_max_bytes: int = Field(
        ge=0,
        description="Largest acceptance request admitted, every uploaded package together",
    )
    format: DocumentFormat = Field(description="Format of the reviewed document")
    initial: OptionalDocumentText = Field(
        default=None, description="Text or Markdown document the proposal was made on", repr=False
    )
    final: OptionalDocumentText = Field(
        default=None,
        description="Text or Markdown document once the proposal is accepted",
        repr=False,
    )
    native: NativeEditorDocument | None = Field(
        default=None, description="Word package holding the proposal as tracked changes"
    )
    revision_ids: tuple[str, ...] = Field(
        default=(), description="Word revision ids of the proposal's own changes"
    )
    revision_author: str | None = Field(
        default=None, description="Author written on the proposal's own Word revisions"
    )
    revision_date: str | None = Field(
        default=None, description="Instant written on the proposal's own Word revisions"
    )
    pending_word_revisions: bool = Field(
        default=False, description="Whether the document already held unresolved Word revisions"
    )


class ProposalSummary(BaseModel):
    """What a list shows of a proposal; the reader reads the proposal itself (``/review``)."""

    note: DocumentText = Field(description="LIA's explanation, findings or synthesis", repr=False)
    partial: bool = Field(description="Supplementary context was shortened")
    source_status: SourceStatus = Field(description="Which supplementary sources were read")
    sources: tuple[WritingSource, ...] = Field(description="Sources the proposal cites")
    has_changes: bool = Field(description="Whether the proposal changes the document")

    @classmethod
    def of(cls, change: ProposedEdit) -> Self:
        """Summarize a stored proposal."""
        return cls(
            note=change.note,
            partial=change.partial,
            source_status=change.source_status,
            sources=change.sources,
            has_changes=change.replacement is not None or bool(change.word_edits),
        )


class ProposalView(BaseModel):
    """A pending or decided suggestion, as the list of proposals shows it."""

    id: UUID = Field(description="Opaque proposal identity")
    revision: int = Field(description="Revision observed by LIA")
    state: ProposalState = Field(description="User decision state")
    stale: bool = Field(description="Whether the document moved since capture")
    created_at: datetime = Field(description="Proposal creation instant")
    applied_revision: int | None = Field(description="Revision that accepted the proposal")
    summary: ProposalSummary = Field(description="What the proposal says and cites")
