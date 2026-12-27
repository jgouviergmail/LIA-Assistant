"""Which documents a request about a SET is about: an exact list, or a ranking by subject.

A search answers passages. A request about « every sheet of the season » or « all my
invoices » needs the documents themselves: which ones, before any of them is read. Two
readings of the account's READY documents, in the spaces its chat searches (the active ones):

- the exact list (``list_documents``): by space then file name, paged, its total exact;
- a ranking by subject (``rank_documents``): EVERY document ordered by its best passage for
  the subject, computed exactly over all of their passages: no approximate index, and no
  threshold, which does not define a set (measured 2026-12-23 on a real question: 850
  passages of 214 documents stood above the search's own, while the thirteen documents the
  question was about were the first thirteen of the ranking, for seven questions of seven).
  A ranking is never a selection: whoever reads it chooses.

A listed document comes with its opening words: two documents no file name tells apart are
told apart by them (``rag_spaces_document_opening_chars``).

The ranking reads in the search's own discipline (``retrieval.read_consistently``): the
subject is embedded with no session open, then the spaces and the passages are read in one
snapshot. Its one provider call is that embedding, once per generation the spaces serve.
"""

from __future__ import annotations

import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from pgvector.sqlalchemy import Vector
from sqlalchemy import String, and_, any_, cast, func, literal, literal_column, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.core.config import settings
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.repository import RAGSpaceRepository
from src.domains.rag_spaces.retrieval import (
    SearchFacts,
    Snapshot,
    read_active_spaces,
    read_consistently,
)
from src.domains.shared.text_normalization import normalize_search_text
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    restore_embedding_context,
    set_embedding_context,
)

logger = structlog.get_logger(__name__)

#: The session a ranking's embedding is filed under when no turn's tracker holds it.
_RANK_SESSION: Final = "rag_documents_rank"


@dataclass(frozen=True, slots=True)
class DocumentFilter:
    """What narrows a listing: words of a space's name, words of a file's name.

    Both are matched as a person searches a name on screen: anywhere in the name, whatever
    the case and the accents (``normalize_search_text``). None narrows nothing.
    """

    space: str | None = None
    name_contains: str | None = None


@dataclass(frozen=True, slots=True)
class ListedDocument:
    """One document of a listing.

    Attributes:
        document_id: What a whole read of the document takes.
        filename: Its display name.
        space_name: The space it is in.
        parts: The passages it was cut into: its size, in the unit a search's excerpts say
            their place in (« part 2 of 13 »).
        opening: Its first words, on one line, bounded.
        relevance: Its best passage's similarity to the subject, for a ranking; None for an
            exact list.
    """

    document_id: UUID
    filename: str
    space_name: str
    parts: int
    opening: str
    relevance: float | None = None


@dataclass(frozen=True, slots=True)
class DocumentPage:
    """A page of a listing, beside the exact size of the whole.

    Attributes:
        documents: The page, in the listing's order.
        total: How many documents the whole listing holds (ADR-185).
        offset: Where the page starts.
        next_offset: Where the next page starts; None once the end is reached.
        unknown_space: Whether a space was named that no active space of the account bears.
        active_spaces: The names of the account's active spaces, in name order.
    """

    documents: tuple[ListedDocument, ...] = ()
    total: int = 0
    offset: int = 0
    next_offset: int | None = None
    unknown_space: bool = False
    active_spaces: tuple[str, ...] = ()


def _folded(text: str | None) -> str:
    """A name, or the words looked for in it, as they are compared."""
    return normalize_search_text(text or "").strip()


def _named(spaces: Mapping[UUID, str], words: str | None) -> dict[UUID, str]:
    """The spaces whose name holds ``words``; all of them when none is given."""
    needle = _folded(words)
    if not needle:
        return dict(spaces)
    return {identity: name for identity, name in spaces.items() if needle in _folded(name)}


def _ready(
    owner: UUID, space_ids: Collection[UUID], names: Sequence[str] | None
) -> list[ColumnElement[bool]]:
    """The account's READY documents of these spaces, narrowed to these raw file names."""
    filters: list[ColumnElement[bool]] = [
        RAGDocument.user_id == owner,
        RAGDocument.space_id.in_(space_ids),
        RAGDocument.status == RAGDocumentStatus.READY,
    ]
    if names is not None:
        # One array parameter, whatever the number of names an account's needle matches.
        filters.append(RAGDocument.original_filename == any_(literal(list(names), ARRAY(String))))
    return filters


async def _file_names(
    db: AsyncSession, owner: UUID, space_ids: Collection[UUID], words: str | None
) -> list[str] | None:
    """The raw file names that hold ``words`` in the scope; None when none is looked for.

    Folding has one implementation (ADR-185): the scope's distinct raw names are read,
    folded here, and matched exactly in SQL. A wildcard is then a character like another,
    and the narrowing is never stricter than the comparison it serves (ADR-276).
    """
    needle = _folded(words)
    if not needle:
        return None
    rows = await db.scalars(
        select(RAGDocument.original_filename).where(*_ready(owner, space_ids, None)).distinct()
    )
    return [name for name in rows if needle in _folded(name)]


def _opening(first_passage: str | None) -> str:
    """A document's first words on one line, bounded by the setting."""
    return " ".join((first_passage or "").split())[: settings.rag_spaces_document_opening_chars]


async def _described(
    db: AsyncSession,
    ids: Sequence[UUID],
    space_names: Mapping[UUID, str],
    relevance: Mapping[UUID, float] | None,
) -> tuple[ListedDocument, ...]:
    """The documents of a page, in the page's order, each with its opening words.

    ``ids`` are the account's own, read by the caller in this very snapshot. The opening
    is the start of the document's first passage in its own generation: the start of the
    very text a whole read returns (``document_text``).
    """
    if not ids:
        return ()
    rows = await db.execute(
        select(
            RAGDocument.id,
            RAGDocument.original_filename,
            RAGDocument.space_id,
            RAGDocument.chunk_count,
            RAGChunk.content,
        )
        .outerjoin(
            RAGChunk,
            and_(
                RAGChunk.document_id == RAGDocument.id,
                RAGChunk.chunk_index == 0,
                RAGChunk.embedding_model == RAGDocument.embedding_model,
            ),
        )
        .where(RAGDocument.id.in_(ids))
    )
    found: dict[UUID, ListedDocument] = {}
    for identity, filename, space_id, parts, first_passage in rows:
        found.setdefault(
            identity,
            ListedDocument(
                document_id=identity,
                filename=filename,
                space_name=space_names.get(space_id, ""),
                parts=parts,
                opening=_opening(first_passage),
                relevance=None if relevance is None else round(relevance[identity], 3),
            ),
        )
    return tuple(found[identity] for identity in ids if identity in found)


def _page(
    documents: tuple[ListedDocument, ...], total: int, offset: int, spaces: Mapping[UUID, str]
) -> DocumentPage:
    end = offset + len(documents)
    return DocumentPage(
        documents=documents,
        total=total,
        offset=offset,
        next_offset=end if end < total else None,
        active_spaces=tuple(sorted(spaces.values())),
    )


def _nothing(spaces: Mapping[UUID, str], narrowed: DocumentFilter, offset: int) -> DocumentPage:
    """The listing of no space: an account with none active, or a name none of them bears."""
    return DocumentPage(
        offset=offset,
        unknown_space=bool(_folded(narrowed.space)),
        active_spaces=tuple(sorted(spaces.values())),
    )


async def list_documents(
    owner: UUID, narrowed: DocumentFilter, *, limit: int, offset: int
) -> DocumentPage:
    """The exact list of the account's ready documents, by space then file name.

    No provider call. The spaces, the total, the page and its openings are read in one
    snapshot, so the total is the size of the very set the page is cut from.

    Args:
        owner: The account.
        narrowed: Words of a space's name and of a file's name; an empty filter lists
            every active space.
        limit: Page size.
        offset: Page start.

    Returns:
        The page and the exact total.
    """
    started = time.monotonic()
    async with get_db_context() as db:
        await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        active = {
            space.id: space.name
            for space in await RAGSpaceRepository(db).get_active_for_user(owner)
        }
        wanted = _named(active, narrowed.space)
        if not wanted:
            return _nothing(active, narrowed, offset)
        names = await _file_names(db, owner, wanted, narrowed.name_contains)
        filters = _ready(owner, wanted, names)
        total = await db.scalar(select(func.count()).select_from(RAGDocument).where(*filters))
        ids = await db.scalars(
            select(RAGDocument.id)
            .join(RAGSpace, RAGSpace.id == RAGDocument.space_id)
            .where(*filters)
            .order_by(RAGSpace.name, RAGDocument.original_filename, RAGDocument.id)
            .limit(limit)
            .offset(offset)
        )
        documents = await _described(db, list(ids), active, None)
    page = _page(documents, int(total or 0), offset, active)
    logger.info(
        "rag_documents_listed",
        user_id=str(owner),
        spaces=len(wanted),
        total=page.total,
        returned=len(page.documents),
        database_ms=round((time.monotonic() - started) * 1000),
    )
    return page


async def _best_passages(
    db: AsyncSession,
    owner: UUID,
    space_ids: Sequence[UUID],
    generation: EmbeddingGeneration,
    vector: list[float],
    names: Sequence[str] | None,
) -> list[tuple[UUID, float]]:
    """Each ready document's best passage for the subject, over EVERY passage of the scope.

    An aggregate, never a nearest-neighbour read: the approximate index visits a bounded
    neighbourhood, and a ranking of documents must not lose the ones it did not visit.
    """
    dimensions = len(vector)
    distance = cast(RAGChunk.embedding, Vector(dimensions)).cosine_distance(vector)
    rows = await db.execute(
        select(RAGChunk.document_id, func.min(distance))
        .join(RAGDocument, RAGDocument.id == RAGChunk.document_id)
        .where(
            RAGChunk.user_id == owner,
            RAGChunk.space_id.in_(space_ids),
            RAGChunk.embedding_model == generation.model,
            func.vector_dims(RAGChunk.embedding) == literal_column(str(dimensions)),
            *_ready(owner, space_ids, names),
        )
        .group_by(RAGChunk.document_id)
    )
    return [(document, max(0.0, 1.0 - float(nearest))) for document, nearest in rows]


async def _ranked(
    snapshot: Snapshot, owner: UUID, narrowed: DocumentFilter, limit: int, offset: int
) -> DocumentPage:
    """A page of the ranking, read in the search's snapshot.

    The spaces are the snapshot's own: one paused while the subject was embedded is not
    ranked.
    """
    names_of = {space.id: space.name for space in snapshot.spaces}
    wanted = _named(names_of, narrowed.space)
    if not wanted:
        return _nothing(names_of, narrowed, offset)
    names = await _file_names(snapshot.db, owner, wanted, narrowed.name_contains)
    best: dict[UUID, float] = {}
    for generation, identities in snapshot.groups.items():
        scope = [identity for identity in identities if identity in wanted]
        if not scope:
            continue
        for document, score in await _best_passages(
            snapshot.db, owner, scope, generation, snapshot.vectors[generation], names
        ):
            best[document] = max(best.get(document, 0.0), score)
    # Most relevant first; the identifier settles a tie, so a page is stable.
    order = sorted(best, key=lambda document: (-best[document], str(document)))
    described = await _described(snapshot.db, order[offset : offset + limit], names_of, best)
    return _page(described, len(order), offset, names_of)


async def rank_documents(
    owner: UUID,
    subject: str,
    narrowed: DocumentFilter,
    *,
    limit: int,
    offset: int,
    run_id: str | None = None,
) -> DocumentPage:
    """Every ready document of the account, ordered by its best passage for a subject.

    Args:
        owner: The account.
        subject: What the documents are about, in the documents' language: the subject of
            a request, never its instruction.
        narrowed: Words of a space's name and of a file's name the ranking is held to.
        limit: Page size.
        offset: Page start.
        run_id: The turn the embedding's cost is filed with, when there is one.

    Returns:
        The page, most relevant first, and the exact number of documents ranked.
    """
    async with get_db_context() as db:
        spaces = await read_active_spaces(db, owner, False)
    active = {space.id: space.name for space in spaces}
    if not _named(active, narrowed.space):
        # Nothing to rank: no embedding is bought for it.
        return _nothing(active, narrowed, offset)
    facts = SearchFacts()
    previous = get_embedding_context()
    set_embedding_context(user_id=str(owner), session_id=_RANK_SESSION, run_id=run_id)
    try:
        _read, page, generations = await read_consistently(
            spaces,
            lambda snapshot: _ranked(snapshot, owner, narrowed, limit, offset),
            user_id=owner,
            system_only=False,
            query=subject,
            only_space_ids=None,
            facts=facts,
        )
    finally:
        # A nested lookup must not erase its caller's accounting identity.
        restore_embedding_context(previous)
    logger.info(
        "rag_documents_ranked",
        user_id=str(owner),
        generations=generations,
        total=page.total,
        returned=len(page.documents),
        embed_ms=round(facts.embed_ms),
        database_ms=round(facts.database_ms),
    )
    return page
