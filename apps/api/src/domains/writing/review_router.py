"""LIA's proposals: listed, shown in the reader, accepted or dismissed by their owner.

A Word proposal's packages are built and admitted on CPU workers between two short sessions:
the first reads (and answers a replayed command), the second commits under the account fence,
conditioned on the head the person accepted.
"""

import asyncio
import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import WRITING_WORD_MAX_PACKAGE_BYTES
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.users.models import User
from src.domains.writing.errors import refuse
from src.domains.writing.proposal_word import (
    accepted_word_content,
    modified_word_content,
    proposal_review,
)
from src.domains.writing.review import ProposalMaterial, WritingReview
from src.domains.writing.review_schemas import (
    AcceptWordProposal,
    ProposalReview,
    ProposalView,
    ReviewCommand,
)
from src.domains.writing.schemas import DocumentView, RevisionCommand
from src.domains.writing.service import WritingService
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter()
# An acceptance uploads whole packages: bounded like any other document source.
_acceptance_dependencies = (
    [
        Depends(
            create_user_rate_limiter(
                "writing_source",
                max_calls=settings.writing_source_requests_per_minute,
                authenticate=get_current_active_session_for_stream,
            )
        )
    ]
    if settings.writing_source_requests_per_minute
    else []
)


@router.get("/{document_id}/proposals", response_model=list[ProposalView])
async def read_proposals(
    document_id: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> list[ProposalView]:
    """Read private pending and decided suggestions."""
    async with get_db_context() as db:
        listing = await WritingReview(db).listing(user.id, document_id)
    return await asyncio.to_thread(listing.views)


@router.get("/{document_id}/proposals/{suggestion_id}/review", response_model=ProposalReview)
async def read_proposal_review(
    document_id: UUID,
    suggestion_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> ProposalReview:
    """Read a proposal as the reader shows it: before, as revisions and after."""
    async with get_db_context() as db:
        material = await WritingReview(db).material(user.id, document_id, suggestion_id)
    return await asyncio.to_thread(
        proposal_review,
        material.source,
        material.snapshot,
        material.payload.anchor,
        material.payload.change,
        identity=str(document_id),
        proposal=suggestion_id,
        upload_max_bytes=_package_limit(),
    )


@router.post("/{document_id}/proposals/{suggestion_id}/decision", response_model=DocumentView)
async def decide_proposal(
    document_id: UUID,
    suggestion_id: UUID,
    payload: ReviewCommand,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Dismiss a proposal, or accept it as LIA proposed it (a text one as the person modified it)."""
    async with get_db_context() as db:
        head = await WritingService(db).repository.owned(user.id, document_id)
        word = head.format == "docx"
    if payload.decision == "reject" or not word:
        async with get_db_context() as db:
            return await WritingReview(db).decide(user.id, document_id, suggestion_id, payload)
    if payload.text is not None:
        refuse("writing_word_scope_conflict")
    return await _accept_word(user.id, document_id, suggestion_id, payload, None, None)


@router.post(
    "/{document_id}/proposals/{suggestion_id}/acceptance",
    response_model=DocumentView,
    dependencies=_acceptance_dependencies,
)
async def accept_modified_proposal(
    document_id: UUID,
    suggestion_id: UUID,
    command: str = Form(description="Acceptance identity and the head the person reviewed"),
    file: UploadFile = File(description="The document once the person accepted the changes"),
    tracked: UploadFile | None = File(
        default=None, description="The same change as Word revisions, for the tracked download"
    ),
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Accept a Word proposal the person modified, as the packages their reader exported."""
    if not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    try:
        payload = AcceptWordProposal.model_validate_json(command)
    except ValidationError:
        refuse("writing_invalid_file", 422)
    final = await _package(file)
    rendition = await _package(tracked) if tracked is not None else None
    return await _accept_word(user.id, document_id, suggestion_id, payload, final, rendition)


def _package_limit() -> int:
    """The largest acceptance request admitted: the request body bounds every package together."""
    return min(settings.max_request_body_bytes, WRITING_WORD_MAX_PACKAGE_BYTES)


async def _package(upload: UploadFile) -> bytes:
    limit = _package_limit()
    raw = await upload.read(limit + 1)
    if len(raw) > limit:
        refuse("writing_file_too_large", 413)
    return raw


def _fingerprint(final: bytes, tracked: bytes | None) -> bytes:
    """What a receipt of an uploaded acceptance is bound to: both packages, exactly."""
    return hashlib.sha256(final).digest() + hashlib.sha256(tracked or b"").digest()


async def _accept_word(
    owner: UUID,
    document: UUID,
    suggestion: UUID,
    command: RevisionCommand,
    final: bytes | None,
    tracked: bytes | None,
) -> DocumentView:
    """Read, admit outside SQL, then commit an acceptance of a Word proposal."""
    fingerprint = None if final is None else await asyncio.to_thread(_fingerprint, final, tracked)
    async with get_db_context() as db:
        material = await WritingReview(db).acceptance_material(
            owner, document, suggestion, command, fingerprint=fingerprint
        )
    if not isinstance(material, ProposalMaterial):
        return material
    if not material.payload.change.word_edits:
        refuse("writing_review_note_only")
    if final is None:
        content = await asyncio.to_thread(
            accepted_word_content,
            material.source,
            material.snapshot,
            material.payload.anchor,
            material.payload.change,
            command_id=command.command_id,
        )
    else:
        content = await asyncio.to_thread(
            modified_word_content,
            material.source,
            material.snapshot,
            final,
            tracked,
            command_id=command.command_id,
        )
    async with get_db_context() as db:
        return await WritingReview(db).accept_word(
            owner, document, suggestion, command, content, fingerprint=fingerprint
        )
