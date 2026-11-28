"""One door to a Word proposal's packages: checked at publication, shown, written on acceptance.

A proposal stores its normalized edits and the instant written on its revisions, never a package:
the immutable revision it was made on, rendered, then rebuilt with those edits, gives the same
revision and final packages every time. Everything here is CPU work, run outside SQL scopes.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID
from zipfile import ZipFile

import structlog
from lxml import etree

from src.core.constants import WRITING_REVISION_AUTHOR, WRITING_WORD_MAX_BLOCKS
from src.domains.writing.errors import refuse
from src.domains.writing.native_editor import editor_document
from src.domains.writing.native_writer import native_package_content
from src.domains.writing.review_schemas import EditAnchor, ProposalReview, ProposedEdit
from src.domains.writing.review_scope import PassageSlice, passage_slices, replace_scope
from src.domains.writing.schemas import Content, DocumentView, WordBlock
from src.domains.writing.word_files import import_word, render_word
from src.domains.writing.word_package import open_body
from src.domains.writing.word_paragraphs import paragraph_count
from src.domains.writing.word_passage import PassageParagraph, describe_passage
from src.domains.writing.word_proposal import (
    WordProposalPackages,
    WordRevisionPackage,
    build_word_proposal,
    build_word_revision,
)
from src.domains.writing.word_revisions import accepted_text, revision_marks
from src.domains.writing.word_source import NativeWordSource

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class WordPassage:
    """A Word passage as a request reads it: shown to the model, then checked at publication.

    Attributes:
        source: The native source of the revision the request was made on.
        rendered: That revision's package.
        paragraphs: The passage's paragraphs, as the model reads them.
        room: Paragraphs an edit may add in all before the document reaches its ceiling.
    """

    source: bytes | NativeWordSource
    rendered: bytes
    paragraphs: tuple[PassageParagraph, ...]
    room: int


def revision_instant(moment: datetime | None) -> str:
    """The ISO 8601 instant written on a proposal's Word revisions (``w:date``)."""
    instant = (moment or datetime.now(UTC)).astimezone(UTC)
    return instant.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def rendered_package(source: bytes | NativeWordSource, content: Content) -> bytes:
    """The package of a revision as the editor shows it."""
    return render_word(
        source, content.word_blocks, projection_version=content.word_projection_version
    )


def read_word_passage(
    source: bytes | NativeWordSource, content: Content, anchor: EditAnchor
) -> WordPassage:
    """Render a revision once and describe the passage a request authorizes in it."""
    rendered = rendered_package(source, content)
    paragraphs = describe_passage(rendered, content.word_blocks, passage_slices(content, anchor))
    used = sum(paragraph_count(block) for block in content.word_blocks)
    return WordPassage(source, rendered, paragraphs, max(0, WRITING_WORD_MAX_BLOCKS - used))


def authorized_blocks(content: Content, passage: tuple[PassageSlice, ...]) -> tuple[WordBlock, ...]:
    """The projection, each passage paragraph editable only as its slice allows."""
    held = {piece.block.id: piece.block for piece in passage}
    return tuple(held.get(block.id, block) for block in content.word_blocks)


def proposal_packages(
    source: bytes | NativeWordSource,
    content: Content,
    anchor: EditAnchor,
    change: ProposedEdit,
    *,
    rendered: bytes | None = None,
) -> WordProposalPackages:
    """Build a Word proposal on the revision it was made on.

    Args:
        source: That revision's native source.
        content: That revision.
        anchor: The scope captured for the request.
        change: The stored proposal.
        rendered: The revision's package when the caller already rendered it.

    Returns:
        The revision package, the final package and the issued revision ids.
    """
    passage = passage_slices(content, anchor)
    return build_word_proposal(
        rendered_package(source, content) if rendered is None else rendered,
        authorized_blocks(content, passage),
        passage,
        change.word_edits,
        author=WRITING_REVISION_AUTHOR,
        date=revision_instant(change.revised_at),
    )


def proposal_revision(
    source: bytes | NativeWordSource,
    content: Content,
    anchor: EditAnchor,
    change: ProposedEdit,
) -> WordRevisionPackage:
    """The proposal as the reader shows it: its revisions only, no accepted package written."""
    passage = passage_slices(content, anchor)
    return build_word_revision(
        rendered_package(source, content),
        authorized_blocks(content, passage),
        passage,
        change.word_edits,
        author=WRITING_REVISION_AUTHOR,
        date=revision_instant(change.revised_at),
    )


def check_word_proposal(
    passage: WordPassage,
    content: Content,
    anchor: EditAnchor,
    change: ProposedEdit,
    *,
    command_id: UUID,
) -> None:
    """Refuse at publication a proposal acceptance could not write (limits, a broken range)."""
    packages = proposal_packages(passage.source, content, anchor, change, rendered=passage.rendered)
    import_word(command_id, "proposal.docx", packages.final)
    # The revision is what the reader is given and the tracked download serves: it is held to
    # the same envelope (part sizes, paragraph ceiling) as the document it proposes.
    import_word(command_id, "revision.docx", packages.revision)


def proposal_review(
    source: bytes | NativeWordSource | None,
    snapshot: DocumentView,
    anchor: EditAnchor,
    change: ProposedEdit,
    *,
    identity: str,
    proposal: UUID,
    upload_max_bytes: int,
) -> ProposalReview:
    """What the reader needs to show a proposal before, revised and after.

    Args:
        source: The native source of the revision the proposal was made on (Word only).
        snapshot: That revision.
        anchor: The proposal's scope.
        change: The stored proposal.
        identity: Document identity, for stable paragraph ids in the editor copy.
        proposal: The proposal shown: a reader never pairs it with another one's material.
        upload_max_bytes: The largest acceptance request the server admits, published so the
            reader leaves out what would not fit instead of failing on it.

    Returns:
        The two texts of a text proposal, or the Word package holding the proposal as revisions.
    """
    content = snapshot.to_content()
    format_ = snapshot.document.format
    shown = {"proposal_id": proposal, "upload_max_bytes": upload_max_bytes, "format": format_}
    if format_ != "docx":
        final = content.text
        if change.replacement is not None:
            final = replace_scope(content, anchor, change.replacement).text
        return ProposalReview(**shown, initial=content.text, final=final)
    if source is None or not change.word_edits:
        return ProposalReview(**shown, pending_word_revisions=bool(snapshot.has_native_revisions))
    packages = proposal_revision(source, content, anchor, change)
    return ProposalReview(
        **shown,
        native=editor_document(
            packages.revision, (), revision=snapshot.document.revision, identity=identity
        ),
        revision_ids=tuple(sorted(packages.issued, key=int)),
        revision_author=WRITING_REVISION_AUTHOR,
        revision_date=revision_instant(change.revised_at),
        pending_word_revisions=bool(snapshot.has_native_revisions),
    )


def accepted_word_content(
    source: bytes | NativeWordSource | None,
    before: DocumentView,
    anchor: EditAnchor,
    change: ProposedEdit,
    *,
    command_id: UUID,
) -> Content:
    """The revision that accepting an unmodified Word proposal appends, with its rendition."""
    if source is None:
        refuse("writing_word_scope_conflict")
    packages = proposal_packages(source, before.to_content(), anchor, change)
    return native_package_content(
        before,
        source,
        packages.final,
        command_id=command_id,
        next_revision=before.document.revision + 1,
        tracked=packages.revision,
        refuse_unchanged=True,
    )


def _body(raw: bytes) -> etree._Element:
    """The body of a package ``import_word`` already admitted."""
    with ZipFile(BytesIO(raw)) as package:
        return open_body(package)


def modified_word_content(
    source: bytes | NativeWordSource | None,
    before: DocumentView,
    final: bytes,
    tracked: bytes | None,
    *,
    command_id: UUID,
) -> Content:
    """The revision that accepting a proposal the person modified appends (their packages).

    The clean package is the person's document: it is held to the admission of a native save,
    must change the document, and may keep no revision of this very proposal (a reader that
    exported before deciding them). The tracked rendition is kept only when it describes that
    document; one that does not is dropped, and the tracked download then says it has none.

    Args:
        source: The native source of the revision the proposal was made on.
        before: That revision, still the head.
        final: The document once the person decided every change.
        tracked: The same document with the changes as revisions, or None.
        command_id: Identity of the acceptance.

    Returns:
        The content to append.

    Raises:
        BaseAPIException: 409 ``writing_review_unresolved`` when the clean package holds a
            revision its head did not (the proposal's, or one the person left undecided),
            ``writing_review_unchanged`` when it changes nothing.
    """
    # Admission first: nothing is parsed here that the import has not bounded.
    content = native_package_content(
        before,
        source,
        final,
        command_id=command_id,
        next_revision=before.document.revision + 1,
        tracked=tracked,
        refuse_unchanged=True,
    )
    accepted = _body(final)
    # The reader resolves this review's revisions and keeps the others as they were: a revision
    # the head did not hold is one it left undecided, which the engine may skip in silence.
    head = _body(rendered_package(source, before.to_content())) if source is not None else None
    if head is None or revision_marks(accepted) - revision_marks(head):
        refuse("writing_review_unresolved")
    if tracked is not None and not _describes(tracked, accepted):
        logger.warning("writing_tracked_rendition_dropped", final_bytes=len(final))
        return content.model_copy(update={"word_review_delta": None})
    return content


def _describes(tracked: bytes, accepted: etree._Element) -> bool:
    """Whether a tracked rendition reads as the accepted document once its revisions are.

    A rendition whose revisions cannot all be accepted (a deleted mark with no paragraph after
    it in its container) describes nothing this review can vouch for.
    """
    try:
        return accepted_text(_body(tracked)) == accepted_text(accepted)
    except ValueError:
        return False
