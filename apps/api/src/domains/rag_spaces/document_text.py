"""A knowledge-space document read whole, from the passages the search reads (owner request 2026-11-26).

The search answers excerpts; summarising a document needs all of it. Every indexed document holds
its whole text already, cut into passages that overlap (``RecursiveCharacterTextSplitter`` with
``rag_spaces_chunk_overlap``): laid back in their order, each overlap with the previous passage
removed, they ARE the text the search reads, for every document indexed so far, the ones whose
original file is gone included (ADR-395). No second copy is stored.

Only the account's own documents are read, by id, and a document not found answers as one that does
not exist (no existence leak); one still being indexed says so. Several are read in one call
(``read_documents_text``): a request about a set of documents reads them one after the other.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.infrastructure.database.session import get_db_context

#: The shortest overlap trusted as one: a shorter match could be a common word.
_ANCHOR: Final = 20


class DocumentTextRefusal(StrEnum):
    """Why a document's text is not read."""

    NOT_FOUND = "not_found"
    NOT_READY = "not_ready"


@dataclass(frozen=True, slots=True)
class DocumentText:
    """A document of a space, and its whole text."""

    document_id: str
    filename: str
    space_name: str
    text: str


def _rest_after_overlap(previous: str, passage: str) -> str:
    """What ``passage`` adds after ``previous``: its overlap with it removed."""
    head = passage[:_ANCHOR]
    at = previous.find(head)
    while at != -1:
        if passage.startswith(previous[at:]):
            return passage[len(previous) - at :]
        at = previous.find(head, at + 1)
    # No overlap: the splitter cut at a separator its strip dropped.
    return "\n" + passage


def joined_passages(passages: Sequence[str]) -> str:
    """The text the passages were cut from, each overlap with the previous one removed.

    Args:
        passages: The document's passages, in their reading order.

    Returns:
        The whole text.
    """
    parts: list[str] = []
    previous = ""
    for passage in passages:
        parts.append(passage if not parts else _rest_after_overlap(previous, passage))
        previous = passage
    return "".join(parts)


async def read_documents_text(
    user_id: UUID, document_ids: Sequence[UUID]
) -> list[DocumentText | DocumentTextRefusal]:
    """The whole text of several of the account's documents, on one session of its own.

    A few indexed reads in a row. Each document answers for itself: one that is gone, or
    still being indexed, leaves the others read.

    Args:
        user_id: The account.
        document_ids: The documents, as a listing or a search excerpt names them.

    Returns:
        For each document, in the order given: the document and its text, or why it is
        not read.
    """
    async with get_db_context() as db:
        return [await document_text_of(db, user_id, document_id) for document_id in document_ids]


async def document_text_of(
    db: AsyncSession, user_id: UUID, document_id: UUID
) -> DocumentText | DocumentTextRefusal:
    """The whole text of one of the account's documents, read on ``db``.

    Args:
        db: The session (nothing is written).
        user_id: The account: another's document answers as one that does not exist.
        document_id: The document.

    Returns:
        The document and its text, or why it is not read.
    """
    row = (
        await db.execute(
            select(RAGDocument, RAGSpace.name)
            .join(RAGSpace, RAGSpace.id == RAGDocument.space_id)
            .where(RAGDocument.id == document_id, RAGDocument.user_id == user_id)
        )
    ).first()
    if row is None:
        return DocumentTextRefusal.NOT_FOUND
    document, space_name = row
    if document.status != RAGDocumentStatus.READY:
        return DocumentTextRefusal.NOT_READY
    passages = await RAGChunkRepository(db).passages_of(document.id, document.embedding_model)
    return DocumentText(
        document_id=str(document.id),
        filename=document.original_filename,
        space_name=str(space_name),
        text=joined_passages(passages),
    )


__all__ = [
    "DocumentText",
    "DocumentTextRefusal",
    "document_text_of",
    "joined_passages",
    "read_documents_text",
]
