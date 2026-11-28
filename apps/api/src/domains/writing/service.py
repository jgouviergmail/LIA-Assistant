"""Private revisions, exact-head writes and replay after a lost acknowledgement."""

import asyncio
import base64
import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    WRITING_LOCK_SCOPE,
    WRITING_PAGE_SIZE,
    WRITING_RECEIPT_DAYS,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSettingKey
from src.domains.users.models import User
from src.domains.writing.errors import refuse
from src.domains.writing.models import WritingDocument, WritingReceipt, WritingRevision
from src.domains.writing.repository import WritingRepository
from src.domains.writing.schemas import (
    ArchiveDocument,
    Command,
    Content,
    CreateDocument,
    DocumentFormat,
    DocumentPage,
    DocumentSummary,
    DocumentView,
    DuplicateDocument,
    ImportedWord,
    ProtectedPhrases,
    RestoreDocument,
    RevisionKind,
    RevisionPage,
    RevisionSummary,
    SaveDocument,
    require_text_capacity,
)
from src.domains.writing.word_files import apply_word_edits, word_text
from src.domains.writing.word_source import NativeWordSource
from src.infrastructure.database.owner_lock import hold_owner_lock


def _format(value: str) -> DocumentFormat:
    """Decode the closed database format contract."""
    if value == "txt":
        return "txt"
    if value == "md":
        return "md"
    if value == "docx":
        return "docx"
    raise ValueError("Unknown persisted writing format")


def _summary(row: WritingDocument, revision: WritingRevision | None = None) -> DocumentSummary:
    """Project one head or immutable revision without fetching an original file."""
    return DocumentSummary(
        id=row.id,
        format=_format(row.format),
        title=decrypt_data(row.title_encrypted),
        revision=row.revision if revision is None else revision.number,
        created_at=row.created_at,
        updated_at=row.updated_at if revision is None else revision.created_at,
        archived=(row.archived_at is not None) if revision is None else revision.archived,
        has_original=row.has_original,
    )


def command_fingerprint(
    command: Command,
    resource: UUID | None,
    raw: bytes | None = None,
    *,
    serialized: str | None = None,
) -> str:
    """Bind an account's retry identity without storing guesses at private text."""
    digest = hmac.new(settings.secret_key.encode(), b"lia:writing:command:v1\0", hashlib.sha256)
    digest.update(f"{type(command).__name__}:{resource}:".encode())
    digest.update((command.model_dump_json() if serialized is None else serialized).encode())
    if raw is not None:
        digest.update(hashlib.sha256(raw).digest())
    return digest.hexdigest()


def _legacy_import_fingerprint(payload: CreateDocument, original: bytes | None) -> str | None:
    """Recognize an exact pre-upgrade upload without accepting arbitrary retry payloads."""
    if not isinstance(payload, ImportedWord) or payload.word_projection_version != 2:
        return None
    if payload._legacy_serialized is None:
        return None
    return command_fingerprint(payload, None, original, serialized=payload._legacy_serialized)


class WritingService:
    """Keep all state changes in the caller's short, committed transaction."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = WritingRepository(db)

    async def lock_writer(self, owner: UUID, *, require_enabled: bool = True) -> None:
        """Serialize with account revocation, other writers and switch transitions."""
        if require_enabled:
            await lock_setting(self.db, SystemSettingKey.CAPABILITY_WRITING_ENABLED, shared=True)
            await require_capability_fresh(self.db, PlatformCapability.WRITING)
        await hold_owner_lock(self.db, WRITING_LOCK_SCOPE, owner)
        allowed = await self.db.scalar(
            select(User.is_active)
            .where(User.id == owner, User.deleted_at.is_(None))
            .with_for_update()
        )
        if not allowed:
            refuse("writing_owner_unavailable", 404)

    async def page(self, owner: UUID, archived: bool, offset: int) -> DocumentPage:
        """Read only the owner's metadata page, including retained copies when disabled."""
        documents, total = await self.repository.page(owner, archived, offset, WRITING_PAGE_SIZE)
        return DocumentPage(
            documents=[_summary(row) for row in documents], total=total, page_size=WRITING_PAGE_SIZE
        )

    async def read(self, owner: UUID, document: UUID, revision: int | None = None) -> DocumentView:
        """Read the head captured by the request or a specific historical snapshot."""
        row = await self.repository.owned(owner, document)
        return await self._snapshot(row, row.revision if revision is None else revision)

    async def original(self, owner: UUID, document: UUID) -> bytes | None:
        """Open the original bytes only for a previous, authorized import."""
        row = await self.repository.owned(owner, document)
        if not row.has_original:
            return None
        encrypted = await self.db.scalar(
            select(WritingDocument.original_encrypted).where(
                WritingDocument.id == document, WritingDocument.user_id == owner
            )
        )
        if encrypted is None:
            refuse("writing_original_not_found", 404)
        return await asyncio.to_thread(_decrypt_package, encrypted)

    async def history(self, owner: UUID, document: UUID, offset: int) -> RevisionPage:
        """List retained revisions anchored to the head selected in this request."""
        row = await self.repository.owned(owner, document)
        rows, total = await self.repository.history(row.id, row.revision, offset, WRITING_PAGE_SIZE)
        return RevisionPage(
            revisions=[RevisionSummary.model_validate(item) for item in rows],
            total=total,
            page_size=WRITING_PAGE_SIZE,
        )

    async def native_source(
        self, owner: UUID, snapshot: DocumentView
    ) -> bytes | NativeWordSource | None:
        """Read the exact retained native package of this owned snapshot, never the live head."""
        await self.repository.owned(owner, snapshot.document.id)
        source = snapshot.word_source_revision
        if source is None:
            original = await self.original(owner, snapshot.document.id)
            return (
                NativeWordSource(original, snapshot.word_source_delta)
                if original is not None and snapshot.word_source_delta is not None
                else original
            )
        if source > snapshot.document.revision:
            refuse("writing_revision_not_found", 404)
        revision = await self.repository.revision(snapshot.document.id, source)
        if revision is None:
            refuse("writing_revision_not_found", 404)
        content = await asyncio.to_thread(_decrypt_content, revision.content_encrypted)
        if content.word_source_base64 is None or content.word_source_revision != source:
            refuse("writing_word_invalid", 415)
        raw = base64.b64decode(content.word_source_base64, validate=True)
        return (
            NativeWordSource(raw, snapshot.word_source_delta) if snapshot.word_source_delta else raw
        )

    async def review_rendition(
        self, snapshot: DocumentView, source: bytes | NativeWordSource | None
    ) -> NativeWordSource | None:
        """The tracked rendition an accepted Word proposal stored with its review revision.

        Args:
            snapshot: The review revision, read for its owner.
            source: That revision's native source (``native_source``), already read.

        Returns:
            That rendition against the revision's own baseline, or None when the revision is
            not an accepted proposal or carries none.
        """
        if source is None or snapshot.document.format != "docx":
            return None
        revision = await self.repository.revision(snapshot.document.id, snapshot.document.revision)
        if revision is None or revision.kind != "review":
            return None
        content = await asyncio.to_thread(_decrypt_content, revision.content_encrypted)
        if content.word_review_delta is None:
            return None
        baseline = source.raw if isinstance(source, NativeWordSource) else source
        return NativeWordSource(baseline, content.word_review_delta)

    async def create(
        self,
        owner: UUID,
        payload: CreateDocument,
        *,
        original: bytes | None = None,
        origin: Literal["create", "import"] | None = None,
        copy_source: tuple[UUID, DuplicateDocument] | None = None,
        protected_phrases: ProtectedPhrases = (),
    ) -> DocumentView:
        """Atomically allocate a document, its original upload and first revision."""
        await self.lock_writer(owner)
        kind = origin or ("create" if original is None else "import")
        digest = (
            command_fingerprint(copy_source[1], copy_source[0])
            if copy_source is not None
            else command_fingerprint(payload, None, original if kind == "import" else None)
        )
        legacy_digest = (
            _legacy_import_fingerprint(payload, original)
            if kind == "import" and copy_source is None
            else None
        )
        replay = await self._replay(owner, payload.command_id, digest, legacy_digest=legacy_digest)
        if replay is not None:
            return replay
        if payload.format == "docx" and (
            not settings.writing_docx_enabled
            or not isinstance(payload, ImportedWord)
            or original is None
        ):
            refuse("writing_word_unavailable", 403)
        used_bytes = await self._creation_storage_used(owner)
        encrypted = (
            None if original is None else await asyncio.to_thread(_encrypt_package, original)
        )
        original_size = len(encrypted or "")
        row = WritingDocument(
            id=uuid4(),
            user_id=owner,
            format=payload.format,
            revision=0,
            stored_bytes=original_size,
            original_encrypted=encrypted,
            has_original=original is not None,
        )
        self.db.add(row)
        content = _initial_content(payload, protected_phrases)
        result = await self._append(row, content, kind, used_bytes=used_bytes + original_size)
        self.record_receipt(owner, payload.command_id, digest, result)
        return result

    async def _creation_storage_used(self, owner: UUID) -> int:
        """Enforce the library count and return its storage under the writer lock."""
        count, used_bytes = await self.repository.capacity(owner)
        limit = settings.writing_max_documents
        if limit and count >= limit:
            refuse("writing_document_quota", 429)
        return used_bytes

    async def save(self, owner: UUID, document: UUID, payload: SaveDocument) -> DocumentView:
        """Apply the human edit exactly to the confirmed head."""
        row, digest, replay = await self.prepare(owner, document, payload)
        if replay is not None:
            return replay
        self.require_head(row, payload.expected_revision)
        before = await self._snapshot(row, row.revision)
        content = _apply_save(before, payload)
        unchanged = content == before.to_content()
        result = before if unchanged else await self.append(row, content, "edit")
        self.record_receipt(owner, payload.command_id, digest, result)
        return result

    async def duplicate(
        self, owner: UUID, document: UUID, payload: DuplicateDocument
    ) -> DocumentView:
        """Copy one immutable version, preserving the original package where it exists."""
        snapshot = await self.read(owner, document, payload.expected_revision)
        original = await self.original(owner, document)
        source: CreateDocument
        if snapshot.document.format == "docx":
            source = ImportedWord(
                command_id=payload.command_id,
                title=payload.title,
                format="docx",
                text=snapshot.text,
                word_blocks=snapshot.word_blocks,
                word_projection_version=snapshot.word_projection_version,
                has_native_revisions=snapshot.has_native_revisions,
            )
            if snapshot.word_source_revision is not None:
                native = await self.native_source(owner, snapshot)
                if native is None:
                    refuse("writing_original_not_found", 404)
                raw = native.raw if isinstance(native, NativeWordSource) else native
                source._native_base64 = base64.b64encode(raw).decode("ascii")
            source._native_delta = snapshot.word_source_delta
        else:
            source = CreateDocument(
                command_id=payload.command_id,
                title=payload.title,
                format=snapshot.document.format,
                text=snapshot.text,
            )
        return await self.create(
            owner,
            source,
            original=original,
            origin="create",
            copy_source=(document, payload),
            protected_phrases=snapshot.protected_phrases,
        )

    async def restore(self, owner: UUID, document: UUID, payload: RestoreDocument) -> DocumentView:
        """Append a new head with a prior revision's content and provenance."""
        row, digest, replay = await self.prepare(owner, document, payload)
        if replay is not None:
            return replay
        self.require_head(row, payload.expected_revision)
        if row.format == "docx" and not settings.writing_docx_enabled:
            refuse("writing_word_unavailable", 403)
        chosen = await self._snapshot(row, payload.source_revision)
        result = await self.append(
            row,
            chosen.to_content(),
            "restore",
            restored_from=payload.source_revision,
        )
        self.record_receipt(owner, payload.command_id, digest, result)
        return result

    async def archive(self, owner: UUID, document: UUID, payload: ArchiveDocument) -> DocumentView:
        """Change the library state in the same transaction as its revision."""
        row, digest, replay = await self.prepare(owner, document, payload, require_enabled=False)
        if replay is not None:
            return replay
        self.require_head(row, payload.expected_revision, allow_archived=True)
        before = await self._snapshot(row, row.revision)
        if before.document.archived == payload.archived:
            result = before
        else:
            row.archived_at = datetime.now(UTC) if payload.archived else None
            result = await self.append(row, before.to_content(), "archive")
        self.record_receipt(owner, payload.command_id, digest, result)
        return result

    async def delete(self, owner: UUID, document: UUID, expected_revision: int) -> None:
        """Erase a document and every revision, even when authoring is disabled."""
        await self.lock_writer(owner, require_enabled=False)
        row = await self.repository.owned(owner, document)
        self.require_head(row, expected_revision, allow_archived=True)
        await self.db.delete(row)

    async def prepare(
        self,
        owner: UUID,
        document: UUID,
        payload: Command,
        *,
        require_enabled: bool = True,
        reference: UUID | None = None,
        fingerprint_bytes: bytes | None = None,
    ) -> tuple[WritingDocument, str, DocumentView | None]:
        """Lock, authorize and check the receipt before testing current revision."""
        await self.lock_writer(owner, require_enabled=require_enabled)
        row = await self.repository.owned(owner, document)
        digest = command_fingerprint(
            payload, document, reference.bytes if reference else fingerprint_bytes
        )
        return row, digest, await self._replay(owner, payload.command_id, digest)

    @staticmethod
    def require_head(row: WritingDocument, expected: int, *, allow_archived: bool = False) -> None:
        """Reject stale writes and edits to archived documents."""
        if row.revision != expected:
            refuse("writing_revision_conflict")
        if not allow_archived and row.archived_at is not None:
            refuse("writing_document_archived")

    async def append(
        self,
        row: WritingDocument,
        content: Content,
        kind: RevisionKind,
        *,
        restored_from: int | None = None,
    ) -> DocumentView:
        """Append under the caller's owner lock and storage budget."""
        if kind != "archive":
            current = await self._snapshot(row, row.revision)
            if current.to_content() == content:
                return current
        _, size = await self.repository.capacity(row.user_id)
        return await self._append(row, content, kind, used_bytes=size, restored_from=restored_from)

    async def _append(
        self,
        row: WritingDocument,
        content: Content,
        kind: RevisionKind,
        *,
        used_bytes: int,
        restored_from: int | None = None,
    ) -> DocumentView:
        if kind != "archive":
            require_text_capacity(len(content.text))
        # A revision may hold a whole package: it is sealed off the event loop.
        encrypted = await asyncio.to_thread(_encrypt_content, content)
        require_writing_storage(used_bytes + len(encrypted))
        row.revision += 1
        row.title_encrypted = encrypt_data(content.title)
        row.stored_bytes += len(encrypted)
        # The head and its revision become visible together at commit.
        await self.db.flush()
        revision = WritingRevision(
            document_id=row.id,
            number=row.revision,
            kind=kind,
            content_encrypted=encrypted,
            restored_from=restored_from,
            archived=row.archived_at is not None,
        )
        self.db.add(revision)
        await self.db.flush()
        return _document_view(row, revision, content)

    async def _snapshot(self, row: WritingDocument, number: int) -> DocumentView:
        revision = await self.repository.revision(row.id, number)
        if revision is None:
            refuse("writing_revision_not_found", 404)
        content = await asyncio.to_thread(_decrypt_content, revision.content_encrypted)
        return _document_view(row, revision, content)

    async def _replay(
        self, owner: UUID, command: UUID, digest: str, *, legacy_digest: str | None = None
    ) -> DocumentView | None:
        count = await self.repository.prune_receipts(owner, datetime.now(UTC))
        previous = await self.repository.receipt(owner, command)
        if previous is not None:
            if not hmac.compare_digest(previous.fingerprint, digest) and (
                legacy_digest is None
                or not hmac.compare_digest(previous.fingerprint, legacy_digest)
            ):
                refuse("writing_command_reused")
            return await self.read(owner, previous.document_id, previous.revision)
        if settings.writing_max_receipts and count >= settings.writing_max_receipts:
            refuse("writing_command_quota", 429)
        return None

    def record_receipt(self, owner: UUID, command: UUID, digest: str, result: DocumentView) -> None:
        """Keep a replay under the same transaction as its successful result."""
        self.db.add(
            WritingReceipt(
                user_id=owner,
                command_id=command,
                fingerprint=digest,
                document_id=result.document.id,
                revision=result.document.revision,
                expires_at=datetime.now(UTC) + timedelta(days=WRITING_RECEIPT_DAYS),
            )
        )


def _encrypt_content(content: Content) -> str:
    return encrypt_data(content.model_dump_json())


def _decrypt_content(token: str) -> Content:
    return Content.model_validate_json(decrypt_data(token))


def _encrypt_package(raw: bytes) -> str:
    return encrypt_data(base64.b64encode(raw).decode("ascii"))


def _decrypt_package(token: str) -> bytes:
    return base64.b64decode(decrypt_data(token), validate=True)


def require_writing_storage(total_bytes: int) -> None:
    """Keep saved revisions and proposals under the same account storage ceiling."""
    limit = settings.writing_max_storage_bytes
    if limit and total_bytes > limit:
        refuse("writing_storage_quota", 429)


def _document_view(
    row: WritingDocument, revision: WritingRevision, content: Content
) -> DocumentView:
    summary = _summary(row, revision).model_copy(update={"title": content.title})
    return DocumentView(
        document=summary,
        text=content.text,
        word_blocks=content.word_blocks,
        word_projection_version=content.word_projection_version,
        word_source_revision=content.word_source_revision,
        word_source_delta=content.word_source_delta,
        protected_phrases=content.protected_phrases,
        has_native_revisions=content.has_native_revisions,
    )


def _initial_content(payload: CreateDocument, phrases: ProtectedPhrases) -> Content:
    """Create the first editable projection from the admitted file or inline text."""
    if isinstance(payload, ImportedWord):
        return Content(
            title=payload.title,
            text=payload.text,
            word_blocks=payload.word_blocks,
            word_projection_version=payload.word_projection_version,
            word_source_revision=1 if payload._native_base64 is not None else None,
            word_source_base64=payload._native_base64,
            word_source_delta=payload._native_delta,
            protected_phrases=phrases,
            has_native_revisions=payload.has_native_revisions,
        )
    return Content(title=payload.title, text=payload.text, protected_phrases=phrases)


def _apply_save(snapshot: DocumentView, payload: SaveDocument) -> Content:
    title = snapshot.document.title if payload.title is None else payload.title
    phrases = (
        snapshot.protected_phrases
        if payload.protected_phrases is None
        else payload.protected_phrases
    )
    if snapshot.document.format != "docx":
        if payload.word_edits:
            refuse("writing_word_scope_conflict")
        return Content(
            title=title,
            text=snapshot.text if payload.text is None else payload.text,
            protected_phrases=phrases,
        )
    if not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    if payload.text is not None:
        refuse("writing_word_scope_conflict")
    blocks = apply_word_edits(snapshot.word_blocks, payload.word_edits)
    return Content(
        title=title,
        text=word_text(blocks),
        word_blocks=blocks,
        word_projection_version=snapshot.word_projection_version,
        word_source_revision=snapshot.word_source_revision,
        word_source_delta=snapshot.word_source_delta,
        protected_phrases=phrases,
        has_native_revisions=snapshot.has_native_revisions,
    )
