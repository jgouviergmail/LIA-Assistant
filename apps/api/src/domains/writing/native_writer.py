"""Admit native edits on CPU workers, publish with the established account and receipt fence."""

import base64
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.writing.errors import refuse
from src.domains.writing.native_admission import validate_native_growth
from src.domains.writing.schemas import (
    Content,
    DocumentView,
    SaveNativeDocument,
)
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import import_word, render_word
from src.domains.writing.word_source import NativeWordSource, package_delta, same_package


def native_package_content(
    before: DocumentView,
    source: bytes | NativeWordSource | None,
    raw: bytes,
    *,
    command_id: UUID,
    next_revision: int,
    title: str | None = None,
    protected_phrases: tuple[str, ...] | None = None,
    tracked: bytes | None = None,
    refuse_unchanged: bool = False,
) -> Content:
    """Admit a full package before SQL; each text delta references one immutable baseline.

    One door for a manual native save and for an accepted Word proposal, whose tracked
    rendition (``tracked``) is stored beside it against the same baseline.

    Args:
        before: The head the package replaces.
        source: That head's native source.
        raw: The complete new package.
        command_id: Identity of the command that brings it.
        next_revision: Number the new revision will take.
        title: New title, or None to keep the head's.
        protected_phrases: New protected phrases, or None to keep the head's.
        tracked: The same change as Word revisions, for the tracked download.
        refuse_unchanged: Refuse a package that changes nothing (an acceptance must change
            the document); a manual save of the same package is kept as a no-op.

    Returns:
        The content to append.

    Raises:
        BaseAPIException: When the package is not an admissible Word document, or 409
            ``writing_review_unchanged`` when ``refuse_unchanged`` meets an identical package.
    """
    if source is None or before.document.format != "docx":
        refuse("writing_word_scope_conflict")
    imported = import_word(command_id, "document.docx", raw)
    if tracked is not None:
        import_word(command_id, "tracked.docx", tracked)
    rendered = render_word(
        source, before.word_blocks, projection_version=before.word_projection_version
    )
    validate_native_growth(rendered, raw)
    content = before.to_content().model_copy(
        update={
            "title": before.document.title if title is None else title,
            "protected_phrases": (
                before.protected_phrases if protected_phrases is None else protected_phrases
            ),
        }
    )
    if same_package(rendered, raw):
        if refuse_unchanged:
            refuse("writing_review_unchanged")
        return content
    stored = _stored_package(before, source, raw, next_revision=next_revision, tracked=tracked)
    return content.model_copy(
        update={
            "text": imported.text,
            "word_blocks": imported.word_blocks,
            "word_projection_version": imported.word_projection_version,
            "has_native_revisions": imported.has_native_revisions,
            **stored,
        }
    )


def _stored_package(
    before: DocumentView,
    source: bytes | NativeWordSource,
    raw: bytes,
    *,
    next_revision: int,
    tracked: bytes | None,
) -> dict[str, object]:
    """How a new package is stored: a delta on the head's baseline, or a fresh baseline."""
    baseline = source.raw if isinstance(source, NativeWordSource) else source
    delta = package_delta(baseline, raw)
    # A changed binary asset is stored once as a fresh baseline. Later text edits
    # reuse it, rather than duplicating all images with every autosave.
    rebase = delta is not None and any(
        not name.lower().endswith((".xml", ".rels"))
        for name in (*delta.changed_names, *delta.removed)
    )
    # The tracked rendition is a delta on the baseline the new revision itself reads.
    reference = raw if rebase else baseline
    return {
        "word_source_revision": next_revision if rebase else before.word_source_revision,
        "word_source_base64": base64.b64encode(raw).decode("ascii") if rebase else None,
        "word_source_delta": None if rebase else delta,
        "word_review_delta": None if tracked is None else package_delta(reference, tracked),
    }


def prepare_native_change(
    before: DocumentView,
    source: bytes | NativeWordSource | None,
    raw: bytes,
    command: SaveNativeDocument,
) -> Content:
    """Admit a manually edited package, with the title and phrases its command carries."""
    return native_package_content(
        before,
        source,
        raw,
        command_id=command.command_id,
        next_revision=command.expected_revision + 1,
        title=command.title,
        protected_phrases=command.protected_phrases,
    )


async def commit_native_document(
    db: AsyncSession,
    owner: UUID,
    document: UUID,
    command: SaveNativeDocument,
    raw: bytes,
    content: Content,
) -> DocumentView:
    """Commit one admitted package or replay its exact receipt after a lost acknowledgement."""
    service = WritingService(db)
    row, digest, replay = await service.prepare(owner, document, command, fingerprint_bytes=raw)
    if replay is not None:
        return replay
    service.require_head(row, command.expected_revision)
    if row.format != "docx" or not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    result = await service.append(row, content, "edit")
    service.record_receipt(owner, command.command_id, digest, result)
    return result
