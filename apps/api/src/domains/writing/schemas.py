"""Versioned private document API contracts."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StringConstraints,
    model_validator,
)

from src.core.config import settings
from src.core.constants import (
    WRITING_MAX_PROTECTED_PHRASE_CHARS,
    WRITING_MAX_PROTECTED_PHRASES,
    WRITING_MAX_TITLE_CHARS,
    WRITING_WORD_MAX_BLOCKS,
    WRITING_WORD_MAX_PARAGRAPH_CHARS,
    WRITING_WORD_PROJECTION_VERSION,
)
from src.domains.workbench.ids import ProviderId
from src.domains.writing.errors import refuse
from src.domains.writing.native_schemas import NativeEditorDocument
from src.domains.writing.style_schemas import (
    WordFormatting,
    WordParagraphFormatting,
    WordParagraphSpan,
    WordStyleSpan,
    validate_style_spans,
)
from src.domains.writing.word_layout import NativeParagraph
from src.domains.writing.word_source import WordSourceDelta
from src.domains.writing.word_structure_schemas import NativeWordNode

DocumentFormat = Literal["txt", "md", "docx"]
RevisionKind = Literal["create", "import", "edit", "restore", "review", "archive"]
RevisionNumber = Annotated[int, Field(strict=True, ge=1)]


def _utf8_text(value: str) -> str:
    """Validate without normalization so saved offsets and file bytes stay predictable."""
    if "\0" in value:
        raise ValueError("NUL is outside the document text contract")
    value.encode("utf-8", errors="strict")
    return value


def _optional_utf8_text(value: str | None) -> str | None:
    return None if value is None else _utf8_text(value)


def require_text_capacity(character_count: int) -> None:
    """Apply the deployment ceiling when writing, while retained snapshots stay readable."""
    limit = settings.writing_max_text_chars
    if limit and character_count > limit:
        refuse("writing_file_too_large", 413)


DocumentTitle = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=WRITING_MAX_TITLE_CHARS
    ),
    AfterValidator(_utf8_text),
]
DocumentText = Annotated[
    str,
    StringConstraints(strict=True),
    AfterValidator(_utf8_text),
]
OptionalDocumentText = Annotated[
    str | None,
    StringConstraints(strict=True),
    AfterValidator(_optional_utf8_text),
]
InputDocumentText = Annotated[
    DocumentText, StringConstraints(max_length=settings.writing_max_text_chars or None)
]
OptionalInputDocumentText = Annotated[
    str | None,
    StringConstraints(strict=True, max_length=settings.writing_max_text_chars or None),
    AfterValidator(_optional_utf8_text),
]
# One Word paragraph's text, or none: a length bound on a value that may be null belongs to
# ``Field`` (applied to the string branch), never to ``StringConstraints`` (applied to the null).
OptionalParagraphText = Annotated[
    str | None,
    Field(max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS),
    AfterValidator(_optional_utf8_text),
]
OptionalDocumentTitle = Annotated[
    str | None,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=WRITING_MAX_TITLE_CHARS
    ),
    AfterValidator(_optional_utf8_text),
]
ProtectedPhrase = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=WRITING_MAX_PROTECTED_PHRASE_CHARS),
    AfterValidator(_utf8_text),
]
ProtectedPhrases = Annotated[
    tuple[ProtectedPhrase, ...], Field(max_length=WRITING_MAX_PROTECTED_PHRASES)
]


class Command(BaseModel):
    """One user action, retried with the same UUID during the receipt window."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Client-created retry identity")


class CreateDocument(Command):
    """Create a private text or Markdown document."""

    title: DocumentTitle = Field(description="Human-readable title", repr=False)
    format: DocumentFormat = Field(description="Authoring format")
    text: InputDocumentText = Field(default="", description="Initial document source", repr=False)


class ImportGeneratedDocument(Command):
    """Copy a generated file of the current account into its private library."""

    attachment_id: UUID = Field(description="Identity of the generated file to copy")


class ImportKnowledgeDocument(Command):
    """Copy a document of one of the account's knowledge spaces into its private library."""

    space_id: UUID = Field(description="The space the document belongs to (active or not)")
    document_id: UUID = Field(description="The document whose stored original is copied")


class ImportDriveFile(Command):
    """Copy a file of the account's drive (the Tools' Files) into its private library."""

    file_id: ProviderId = Field(description="The drive's id of the file to copy")


class WordBlock(BaseModel):
    """A paragraph anchored in the immutable Office package."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    id: int = Field(ge=0, description="Paragraph ordinal in the original package")
    text: DocumentText = Field(description="Visible paragraph text", repr=False)
    editable: bool = Field(description="Whether run editing is supported for this paragraph")
    heading: int | None = Field(default=None, ge=1, le=9, description="Office heading level")
    formatting: WordFormatting | None = Field(
        default=None,
        description="Direct formatting recorded for this revision",
        exclude_if=lambda value: value is None,
    )
    styles: tuple[WordStyleSpan, ...] = Field(
        default=(),
        max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS,
        description="Selected run formatting in UTF-16 offsets",
        exclude_if=lambda value: not value,
    )
    paragraph_formatting: WordParagraphFormatting | None = Field(
        default=None,
        description="Explicit paragraph properties",
        exclude_if=lambda value: value is None,
    )
    paragraph_styles: tuple[WordParagraphSpan, ...] = Field(
        default=(),
        max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS,
        description="Local paragraph overrides within the original paragraph",
        exclude_if=lambda value: not value,
    )


class WordReplacement(BaseModel):
    """Edit text and optional direct formatting inside an authorized Word paragraph."""

    model_config = ConfigDict(extra="forbid")
    id: Annotated[int, Field(strict=True, ge=0)] = Field(description="Paragraph ordinal")
    text: Annotated[
        DocumentText, StringConstraints(max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS)
    ] = Field(
        description="Updated paragraph text",
        repr=False,
    )
    formatting: WordFormatting | None = Field(
        default=None,
        description="Formatting override. Omit to keep the current formatting.",
        exclude_if=lambda value: value is None,
    )
    styles: tuple[WordStyleSpan, ...] | None = Field(
        default=None,
        max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS,
        description="Replacement selection styles; omit to preserve and rebase",
        exclude_if=lambda value: value is None,
    )
    paragraph_formatting: WordParagraphFormatting | None = Field(
        default=None,
        description="Replacement paragraph properties",
        exclude_if=lambda value: value is None,
    )
    paragraph_styles: tuple[WordParagraphSpan, ...] | None = Field(
        default=None,
        max_length=WRITING_WORD_MAX_PARAGRAPH_CHARS,
        description="Replace local paragraph overrides; omit to rebase the current spans",
        exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def valid_styles(self) -> Self:
        """Hold selected formatting to the supplied paragraph's text."""
        if self.styles is not None:
            validate_style_spans(self.text, self.styles)
        if self.paragraph_styles is not None:
            validate_style_spans(self.text, self.paragraph_styles)
        return self


class ImportedWord(CreateDocument):
    """Server-produced Word source. Clients cannot provide the paragraph layout."""

    word_blocks: tuple[WordBlock, ...] = Field(description="Server-admitted paragraph projection")
    word_projection_version: Literal[1, 2] = Field(
        default=WRITING_WORD_PROJECTION_VERSION,
        description="Server-owned text projection format",
        exclude=True,
    )
    _legacy_serialized: str | None = PrivateAttr(default=None)
    _native_base64: str | None = PrivateAttr(default=None)
    _native_delta: WordSourceDelta | None = PrivateAttr(default=None)
    has_native_revisions: bool | None = Field(
        description="Pending Office revision markup found in the original package"
    )


class RevisionCommand(Command):
    """Changes are conditional on an acknowledged document head."""

    expected_revision: RevisionNumber = Field(description="Head acknowledged by the caller")


class SaveDocument(RevisionCommand):
    """Save an edit or a rename as one revision."""

    title: OptionalDocumentTitle = Field(default=None, description="Replacement title", repr=False)
    text: OptionalInputDocumentText = Field(
        default=None, description="Replacement document source", repr=False
    )
    word_edits: list[WordReplacement] = Field(
        default_factory=list,
        max_length=WRITING_WORD_MAX_BLOCKS,
        description="Edits to editable Word paragraphs",
    )
    protected_phrases: Annotated[
        tuple[ProtectedPhrase, ...] | None, Field(max_length=WRITING_MAX_PROTECTED_PHRASES)
    ] = Field(default=None, description="Exact wording reserved for human editing", repr=False)


class RestoreDocument(RevisionCommand):
    """Copy an earlier revision to the head of this document."""

    source_revision: RevisionNumber = Field(description="Earlier revision to restore")


class SaveNativeDocument(RevisionCommand):
    """Save an admitted native package and its accompanying document metadata."""

    title: DocumentTitle = Field(description="Current document title", repr=False)
    protected_phrases: Annotated[
        tuple[ProtectedPhrase, ...] | None, Field(max_length=WRITING_MAX_PROTECTED_PHRASES)
    ] = Field(default=None, description="Human-reserved wording; omit to keep", repr=False)


class ArchiveDocument(RevisionCommand):
    """Archive or put a document back into the active library."""

    archived: bool = Field(strict=True, description="Requested library state")


class DuplicateDocument(RevisionCommand):
    """Make a private copy of an existing saved version."""

    title: DocumentTitle = Field(description="Name of the copy", repr=False)


class Content(BaseModel):
    """Encrypted, durable revision payload. Old rows retain their source text."""

    model_config = ConfigDict(extra="forbid")
    title: DocumentTitle = Field(description="Title at this revision", repr=False)
    word_source_revision: int | None = Field(
        default=None,
        ge=1,
        description="Immutable native package revision; absent means original upload",
        exclude_if=lambda value: value is None,
    )
    word_source_base64: str | None = Field(
        default=None,
        description="Native package stored only at its structural revision",
        repr=False,
        exclude_if=lambda value: value is None,
    )
    word_source_delta: WordSourceDelta | None = Field(
        default=None,
        description="Independent changed parts against this revision's immutable native baseline",
        repr=False,
        exclude_if=lambda value: value is None,
    )
    word_review_delta: WordSourceDelta | None = Field(
        default=None,
        description=(
            "An accepted proposal's tracked rendition, against the same baseline; it belongs to "
            "this revision alone and is never carried to the next one"
        ),
        repr=False,
        exclude_if=lambda value: value is None,
    )
    text: DocumentText = Field(description="Source at this revision", repr=False)
    word_blocks: tuple[WordBlock, ...] = Field(
        default=(), max_length=WRITING_WORD_MAX_BLOCKS, description="Word paragraph projection"
    )
    word_projection_version: Literal[1, 2] = Field(
        default=1,
        description="Text projection format; absent on retained legacy revisions",
        exclude_if=lambda value: value == 1,
    )
    protected_phrases: ProtectedPhrases = Field(
        default=(), description="Exact wording reserved for human editing", repr=False
    )
    has_native_revisions: bool | None = Field(
        default=None, description="Word import's original review state, if inventoried"
    )


class DocumentSummary(BaseModel):
    """Private library metadata without the document body."""

    id: UUID = Field(description="Document identity")
    format: DocumentFormat = Field(description="Authoring format")
    title: DocumentTitle = Field(description="Document title", repr=False)
    revision: int = Field(description="Document revision in this response")
    created_at: datetime = Field(description="Creation instant")
    updated_at: datetime = Field(description="Revision instant")
    archived: bool = Field(description="Whether the document is archived")
    has_original: bool = Field(description="Whether the original upload is retained")


class DocumentView(BaseModel):
    """A bounded editable snapshot at the specified revision."""

    document: DocumentSummary = Field(description="Document metadata")
    native_editor: NativeEditorDocument | None = Field(
        default=None,
        description="Opted-in native editor source or acknowledgement",
        repr=False,
        exclude_if=lambda value: value is None,
    )
    word_source_delta: WordSourceDelta | None = Field(
        default=None,
        description="Private source recipe, never exposed to clients or models",
        exclude=True,
        repr=False,
    )
    word_insertion_focus: int | None = Field(
        default=None,
        ge=0,
        description="Focus target after native structure materialization",
        exclude_if=lambda value: value is None,
    )
    word_source_revision: int | None = Field(
        default=None,
        ge=1,
        description="Native structure generation for this snapshot",
        exclude_if=lambda value: value is None,
    )
    word_table_cell_limit: int = Field(
        default_factory=lambda: settings.writing_max_table_cells,
        description="New table cell ceiling; zero disables this usage limit",
    )
    word_image_byte_limit: int = Field(
        default_factory=lambda: settings.writing_max_image_bytes,
        description="Inserted image byte ceiling; zero disables this usage limit",
    )
    word_layout: tuple[NativeParagraph, ...] = Field(
        default=(),
        description="Original presentation indexed by immutable Word paragraph ID",
        exclude_if=lambda value: not value,
    )
    word_structure: tuple[NativeWordNode, ...] = Field(
        default=(),
        description="Ordered native tables, cells and immutable paragraph references",
        exclude_if=lambda value: not value,
    )
    text: DocumentText = Field(description="Document source", repr=False)
    word_blocks: tuple[WordBlock, ...] = Field(
        default=(), description="Word paragraphs with editing capabilities"
    )
    word_projection_version: Literal[1, 2] = Field(
        default=1,
        description="Server-owned text projection format of this revision",
        exclude_if=lambda value: value == 1,
    )
    protected_phrases: ProtectedPhrases = Field(
        default=(), description="Exact wording reserved for human editing", repr=False
    )
    protected_phrase_limit: int = Field(
        default=WRITING_MAX_PROTECTED_PHRASES, description="Maximum number of protected phrases"
    )
    protected_phrase_max_chars: int = Field(
        default=WRITING_MAX_PROTECTED_PHRASE_CHARS, description="Maximum length of each phrase"
    )
    has_native_revisions: bool | None = Field(
        default=None, description="Word import's original review state, if inventoried"
    )

    def to_content(self) -> Content:
        """Read this revision's editorial content and constraints."""
        return Content(
            title=self.document.title,
            text=self.text,
            word_blocks=self.word_blocks,
            word_projection_version=self.word_projection_version,
            word_source_revision=self.word_source_revision,
            word_source_delta=self.word_source_delta,
            protected_phrases=self.protected_phrases,
            has_native_revisions=self.has_native_revisions,
        )


class DocumentPage(BaseModel):
    """A page with an exact total from the same selection."""

    documents: list[DocumentSummary] = Field(
        description="Visible documents in descending activity order"
    )
    total: int = Field(description="Exact number of matching documents")
    page_size: int = Field(description="Maximum page length")


class RevisionSummary(BaseModel):
    """A private history record without its body."""

    model_config = ConfigDict(from_attributes=True)
    number: int = Field(description="Revision number")
    kind: RevisionKind = Field(description="Origin of the revision")
    created_at: datetime = Field(description="Revision instant")
    restored_from: int | None = Field(description="Source revision for a restore")


class RevisionPage(BaseModel):
    """An immutable history page listed newest first."""

    revisions: list[RevisionSummary] = Field(description="Requested history page")
    total: int = Field(description="Exact number of saved revisions")
    page_size: int = Field(description="Maximum page length")
