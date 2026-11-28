"""Requests and views of the notebook; every bound is the one its door enforces."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import (
    LANGUAGE_EXAMPLE_MAX_CHARS,
    LANGUAGE_GLOSS_MAX_CHARS,
    LANGUAGE_NOTE_MAX_CHARS,
    LANGUAGE_NOTEBOOK_MAX_ENTRIES,
    LANGUAGE_NOTEBOOK_PAGE_SIZE,
    LANGUAGE_TERM_MAX_CHARS,
)
from src.core.training import PracticeLanguage

NotebookKind = Literal["word", "expression", "grammar", "culture"]
NotebookStatus = Literal["new", "learning", "review", "mature", "known"]
NotebookOrigin = Literal["debrief", "card", "drill", "manual"]
ReviewMode = Literal["flashcard", "typing", "cloze", "choice", "context", "drill"]


class EntryWords(BaseModel):
    """The words of an entry: the term in the practised language, its meaning, an example."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    term: str = Field(
        min_length=1, max_length=LANGUAGE_TERM_MAX_CHARS, description="Word or expression"
    )
    gloss: str = Field(
        min_length=1,
        max_length=LANGUAGE_GLOSS_MAX_CHARS,
        description="Meaning in the explanation language",
    )
    example: str = Field(
        default="",
        max_length=LANGUAGE_EXAMPLE_MAX_CHARS,
        description="A sentence using the term, in the practised language",
    )
    note: str = Field(
        default="",
        max_length=LANGUAGE_NOTE_MAX_CHARS,
        description="Register, grammar or culture note, in the explanation language",
    )


class EntryCreate(EntryWords):
    """Add an entry by hand."""

    language: PracticeLanguage = Field(description="Practised language")
    kind: NotebookKind = Field(description="What the entry is")


class HarvestItem(EntryWords):
    """An entry a debrief, a card or an exercise proposes for the notebook."""

    kind: NotebookKind = Field(description="What the entry is")


class EntryEdit(EntryWords):
    """Replace an entry's words at the revision the person saw; its schedule stays."""

    kind: NotebookKind = Field(description="What the entry is")
    revision: int = Field(gt=0, description="Observed revision")


class EntryKnown(BaseModel):
    """Take an entry out of the reviews (known) or put it back."""

    model_config = ConfigDict(extra="forbid")
    revision: int = Field(gt=0, description="Observed revision")
    known: bool = Field(description="True when the person already knows the entry")


class EntryRevision(BaseModel):
    """Delete an entry at the revision the person saw."""

    model_config = ConfigDict(extra="forbid")
    revision: int = Field(gt=0, description="Observed revision")


class EntryErasure(BaseModel):
    """One entry selected for deletion."""

    model_config = ConfigDict(extra="forbid")
    id: UUID = Field(description="Entry")
    revision: int = Field(gt=0, description="Observed revision")


class NotebookBulkErase(BaseModel):
    """Delete the entries selected on one notebook page."""

    model_config = ConfigDict(extra="forbid")
    items: list[EntryErasure] = Field(
        min_length=1,
        max_length=LANGUAGE_NOTEBOOK_PAGE_SIZE,
        description="Selected entries, one page at most",
    )


class ReviewRequest(BaseModel):
    """One graded review: Again (1), Hard (2), Good (3) or Easy (4)."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable identity; a resent review is replayed")
    rating: int = Field(ge=1, le=4, description="Again, Hard, Good or Easy")
    mode: ReviewMode = Field(description="How the entry was reviewed")


class EntryView(BaseModel):
    """An entry with its words and where its memory stands."""

    id: UUID = Field(description="Entry identity")
    language: PracticeLanguage = Field(description="Practised language")
    kind: NotebookKind = Field(description="What the entry is")
    term: str = Field(description="Word or expression")
    gloss: str = Field(description="Meaning")
    example: str = Field(description="Example sentence")
    note: str = Field(description="Note")
    origin: NotebookOrigin = Field(description="Where the entry came from")
    source_attempt_id: UUID | None = Field(description="Session it came from, while it exists")
    status: NotebookStatus = Field(description="Where its memory stands")
    due_at: datetime = Field(description="When it is due for review")
    last_review_at: datetime | None = Field(description="Last review, if any")
    reps: int = Field(description="Reviews so far")
    lapses: int = Field(description="Times it was forgotten after being learned")
    revision: int = Field(description="Revision required to change it")
    created_at: datetime = Field(description="When it was added")


class NotebookBounds(BaseModel):
    """What the notebook's doors accept, published to the forms that fill them (ADR-184)."""

    term_chars: int = Field(
        default=LANGUAGE_TERM_MAX_CHARS, description="Longest word or expression"
    )
    gloss_chars: int = Field(default=LANGUAGE_GLOSS_MAX_CHARS, description="Longest meaning")
    example_chars: int = Field(default=LANGUAGE_EXAMPLE_MAX_CHARS, description="Longest example")
    note_chars: int = Field(default=LANGUAGE_NOTE_MAX_CHARS, description="Longest note")
    entries_max: int = Field(
        default=LANGUAGE_NOTEBOOK_MAX_ENTRIES, description="Entries one language's notebook holds"
    )
    page_size: int = Field(default=LANGUAGE_NOTEBOOK_PAGE_SIZE, description="Entries per page")


class NotebookPage(BaseModel):
    """One page of the notebook, the exact total its filters match, and the notebook's bounds."""

    items: list[EntryView] = Field(description="Entries of this page")
    total: int = Field(description="Exact number of matching entries")
    offset: int = Field(description="Requested offset")
    limit: int = Field(default=LANGUAGE_NOTEBOOK_PAGE_SIZE, description="Page size")
    bounds: NotebookBounds = Field(
        default_factory=NotebookBounds, description="What the notebook's doors accept"
    )


class ReviewOutcome(BaseModel):
    """The entry after a review; a resent review reads the first one back."""

    entry: EntryView = Field(description="The entry, rescheduled")
    replayed: bool = Field(description="The review had already been recorded")


class ReviewQueue(BaseModel):
    """What to review now: due entries first, then a bounded number of new ones."""

    language: PracticeLanguage = Field(description="Practised language")
    due_total: int = Field(description="Exact number of entries due now")
    new_total: int = Field(description="Exact number of entries never reviewed")
    new_allowance: int = Field(description="New entries still open to today's reviews")
    items: list[EntryView] = Field(description="Entries to review, in order")


class HarvestResult(BaseModel):
    """What a proposal did to the notebook."""

    added: list[UUID] = Field(default_factory=list, description="Entries created")
    existing: list[UUID] = Field(default_factory=list, description="Entries already there")
    skipped: int = Field(default=0, description="Entries left out because the notebook is full")
