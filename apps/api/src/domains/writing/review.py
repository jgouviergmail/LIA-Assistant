"""LIA proposals remain inert until their owner makes a review decision."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.writing.errors import refuse
from src.domains.writing.models import WritingDocument, WritingProposal
from src.domains.writing.review_schemas import (
    ProposalSummary,
    ProposalView,
    ProposedEdit,
    ReviewCommand,
    ReviewPayload,
    WritingScope,
)
from src.domains.writing.review_scope import capture_scope, replace_scope
from src.domains.writing.schemas import (
    Command,
    Content,
    DocumentView,
    RevisionCommand,
    require_text_capacity,
)
from src.domains.writing.service import WritingService, require_writing_storage
from src.domains.writing.word_source import NativeWordSource


class _StoredProposal(Protocol):
    """What a proposal's view reads of its stored row."""

    @property
    def id(self) -> UUID: ...
    @property
    def revision(self) -> int: ...
    @property
    def state(self) -> str: ...
    @property
    def created_at(self) -> datetime: ...
    @property
    def applied_revision(self) -> int | None: ...
    @property
    def payload_encrypted(self) -> str: ...


def _payload(row: _StoredProposal) -> ReviewPayload:
    return ReviewPayload.model_validate_json(decrypt_data(row.payload_encrypted))


def _view(row: _StoredProposal, head: int) -> ProposalView:
    return ProposalView.model_validate(
        {
            "id": row.id,
            "revision": row.revision,
            "state": row.state,
            "stale": row.state == "pending" and row.revision != head,
            "created_at": row.created_at,
            "applied_revision": row.applied_revision,
            "summary": ProposalSummary.of(_payload(row).change),
        }
    )


@dataclass(frozen=True)
class ListedProposal:
    """A proposal as one query read it, its payload still sealed."""

    id: UUID
    revision: int
    state: str
    created_at: datetime
    applied_revision: int | None
    payload_encrypted: str


@dataclass(frozen=True)
class ProposalListing:
    """A document's proposals as one query read them, newest first.

    Opening each payload (decryption and parsing) is CPU work whose cost grows with the
    document's history: the caller runs :meth:`views` on a worker, its session closed.
    """

    head: int
    proposals: tuple[ListedProposal, ...]

    def views(self) -> list[ProposalView]:
        """Every proposal's view, its summary opened from its payload."""
        return [_view(proposal, self.head) for proposal in self.proposals]


@dataclass(frozen=True)
class ProposalMaterial:
    """A proposal with the revision it was made on and that revision's native source."""

    payload: ReviewPayload
    snapshot: DocumentView
    source: bytes | NativeWordSource | None


class WritingReview:
    """Read an anchored draft and commit an explicit acceptance or dismissal."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.documents = WritingService(db)

    async def check_capacity(self, document: UUID, head: int) -> None:
        """Bound the suggestions still awaiting a decision, under the caller's owner fence.

        An accepted or dismissed suggestion no longer holds a place: nothing but the
        document's deletion removes one, so counting them would close the document for good.
        Nor does a stale one, made on a revision the head has left: it can only be dismissed,
        and counting it would close the document after every save.

        Args:
            document: Document whose pending suggestions are counted.
            head: Its head revision.

        Raises:
            BaseAPIException: 429 ``writing_review_quota`` when the configured number of
                suggestions on the head is still waiting for the person's decision.
        """
        count = await self.db.scalar(
            select(func.count()).where(
                WritingProposal.document_id == document,
                WritingProposal.state == "pending",
                WritingProposal.revision == head,
            )
        )
        if settings.writing_max_proposals and (count or 0) >= settings.writing_max_proposals:
            refuse("writing_review_quota", 429)

    async def propose(
        self,
        owner: UUID,
        document: UUID,
        revision: int,
        scope: WritingScope,
        change: ProposedEdit,
        *,
        proposal_id: UUID | None = None,
    ) -> ProposalView:
        """Store a validated draft while preserving the existing document head.

        A Word proposal was built and checked outside SQL by its run (``check_word_proposal``);
        a text one is applied here once, as a dry run.
        """
        await self.documents.lock_writer(owner)
        row = await self.documents.repository.owned(owner, document)
        if row.archived_at is not None:
            refuse("writing_document_archived")
        await self.check_capacity(document, row.revision)
        source = (await self.documents.read(owner, document, revision)).to_content()
        anchor = capture_scope(source, scope)
        if change.replacement is None and not change.word_edits and not change.note.strip():
            refuse("writing_empty_proposal", 422)
        if change.word_edits and (row.format != "docx" or change.replacement is not None):
            refuse("writing_word_scope_conflict")
        if change.replacement is not None:
            if row.format == "docx":
                refuse("writing_word_scope_conflict")
            replace_scope(source, anchor, change.replacement)
        encrypted = encrypt_data(ReviewPayload(anchor=anchor, change=change).model_dump_json())
        _, size = await self.documents.repository.capacity(owner)
        require_writing_storage(size + len(encrypted))
        row.stored_bytes += len(encrypted)
        proposal = WritingProposal(
            id=proposal_id,
            document_id=document,
            revision=revision,
            state="pending",
            payload_encrypted=encrypted,
        )
        self.db.add(proposal)
        await self.db.flush()
        return _view(proposal, row.revision)

    async def listing(self, owner: UUID, document: UUID) -> ProposalListing:
        """Read every proposal of an authorized document, newest first, payloads sealed."""
        row = await self.documents.repository.owned(owner, document)
        proposals = await self.db.scalars(
            select(WritingProposal)
            .where(WritingProposal.document_id == row.id)
            .order_by(WritingProposal.created_at.desc(), WritingProposal.id.desc())
        )
        return ProposalListing(
            head=row.revision,
            proposals=tuple(
                ListedProposal(
                    id=proposal.id,
                    revision=proposal.revision,
                    state=proposal.state,
                    created_at=proposal.created_at,
                    applied_revision=proposal.applied_revision,
                    payload_encrypted=proposal.payload_encrypted,
                )
                for proposal in proposals
            ),
        )

    async def _proposal(self, document: UUID, suggestion: UUID) -> WritingProposal:
        proposal = await self.db.scalar(
            select(WritingProposal).where(
                WritingProposal.id == suggestion, WritingProposal.document_id == document
            )
        )
        if proposal is None:
            refuse("writing_proposal_not_found", 404)
        return proposal

    async def material(self, owner: UUID, document: UUID, suggestion: UUID) -> ProposalMaterial:
        """Read a proposal and the immutable revision it was made on, to be shown."""
        await self.documents.repository.owned(owner, document)
        proposal = await self._proposal(document, suggestion)
        snapshot = await self.documents.read(owner, document, proposal.revision)
        source = (
            await self.documents.native_source(owner, snapshot)
            if snapshot.document.format == "docx"
            else None
        )
        return ProposalMaterial(_payload(proposal), snapshot, source)

    async def acceptance_material(
        self,
        owner: UUID,
        document: UUID,
        suggestion: UUID,
        command: RevisionCommand,
        *,
        fingerprint: bytes | None = None,
    ) -> ProposalMaterial | DocumentView:
        """Read what accepting a Word proposal needs, or the replay of an acceptance already made.

        Args:
            owner: Account.
            document: Document.
            suggestion: Proposal accepted.
            command: The acceptance, holding the head the person saw.
            fingerprint: Uploaded packages the receipt is bound to; None for an unmodified one.

        Returns:
            The proposal, its revision and source; or the recorded result of this very command.
        """
        row, _, replay = await self._prepare(
            owner, document, suggestion, command, fingerprint, accepting=True
        )
        if replay is not None:
            return replay
        if row.format != "docx":
            # A text proposal is decided as text (``decide``), never from uploaded packages.
            refuse("writing_word_scope_conflict")
        proposal = await self._pending(row, suggestion, command.expected_revision)
        snapshot = await self.documents.read(owner, document, proposal.revision)
        source = await self.documents.native_source(owner, snapshot)
        return ProposalMaterial(_payload(proposal), snapshot, source)

    async def accept_word(
        self,
        owner: UUID,
        document: UUID,
        suggestion: UUID,
        command: RevisionCommand,
        content: Content,
        *,
        fingerprint: bytes | None = None,
    ) -> DocumentView:
        """Commit an acceptance admitted outside SQL, conditioned on the head it was built on."""
        row, digest, replay = await self._prepare(
            owner, document, suggestion, command, fingerprint, accepting=True
        )
        if replay is not None:
            return replay
        proposal = await self._pending(row, suggestion, command.expected_revision)
        result = await self.documents.append(row, content, "review")
        proposal.state = "accepted"
        proposal.applied_revision = result.document.revision
        self.documents.record_receipt(owner, command.command_id, digest, result)
        return result

    async def decide(
        self, owner: UUID, document: UUID, suggestion: UUID, command: ReviewCommand
    ) -> DocumentView:
        """Dismiss a suggestion, or accept a text one (as proposed or as the person modified it)."""
        row, digest, replay = await self._prepare(
            owner, document, suggestion, command, None, accepting=command.decision == "accept"
        )
        if replay is not None:
            return replay
        if command.decision == "reject":
            self.documents.require_head(row, command.expected_revision, allow_archived=True)
            proposal = await self._proposal(document, suggestion)
            if proposal.state != "pending":
                refuse("writing_proposal_decided")
            proposal.state = "rejected"
            result = await self.documents.read(owner, document)
        else:
            if row.format == "docx":
                refuse("writing_word_scope_conflict")
            proposal = await self._pending(row, suggestion, command.expected_revision)
            current = await self.documents.read(owner, document)
            content = _accepted_text(current.to_content(), _payload(proposal), command)
            result = await self.documents.append(row, content, "review")
            proposal.state = "accepted"
            proposal.applied_revision = result.document.revision
        self.documents.record_receipt(owner, command.command_id, digest, result)
        return result

    async def _prepare(
        self,
        owner: UUID,
        document: UUID,
        suggestion: UUID,
        command: Command,
        fingerprint: bytes | None,
        *,
        accepting: bool,
    ) -> tuple[WritingDocument, str, DocumentView | None]:
        if fingerprint is None:
            return await self.documents.prepare(
                owner, document, command, reference=suggestion, require_enabled=accepting
            )
        return await self.documents.prepare(
            owner, document, command, fingerprint_bytes=suggestion.bytes + fingerprint
        )

    async def _pending(
        self, row: WritingDocument, suggestion: UUID, expected_revision: int
    ) -> WritingProposal:
        """The proposal, still pending, on the head the person accepted."""
        self.documents.require_head(row, expected_revision)
        proposal = await self._proposal(row.id, suggestion)
        if proposal.state != "pending":
            refuse("writing_proposal_decided")
        if row.revision != proposal.revision:
            refuse("writing_selection_conflict")
        if row.format == "docx" and not settings.writing_docx_enabled:
            refuse("writing_word_unavailable", 403)
        return proposal


def _accepted_text(current: Content, payload: ReviewPayload, command: ReviewCommand) -> Content:
    """A text proposal as proposed, or the whole document as the person modified it.

    A proposal that is only a note proposes nothing to accept: it is dismissed, even with text;
    so is a modification that gives the document back unchanged (``writing_review_unchanged``).
    """
    if payload.change.replacement is None:
        refuse("writing_review_note_only")
    if command.text is not None:
        # Every change withdrawn: nothing is accepted, the person dismisses the proposal instead.
        if command.text == current.text:
            refuse("writing_review_unchanged")
        require_text_capacity(len(command.text))
        return current.model_copy(update={"text": command.text})
    return replace_scope(current, payload.anchor, payload.change.replacement)
