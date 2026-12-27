"""What a search's result covers of what it searched, counted in the search's own snapshot.

A search answers a few passages. Told nothing else, a model takes them for the documents
they come from: measured on a real turn (2026-12-23), a page asked about every value of
thirteen documents was built on five passages of four of them, and nothing in the turn said
that the space held nine more. A result therefore states its coverage: the passages it shows
against those that matched, what each space it touches holds, and the place of each passage
in its document (a document of one passage is held whole).

The sizes are read from the documents' own rows, beside the candidates and in the same
snapshot: each document keeps the number of passages it holds, which every ready document
of production agreed with when measured (2026-12-23), whatever the embedding generations a
rebuild stores. The words are the retrieved-context labels (``rag_context_format.txt``):
one wording for the block a message is given and for the search tool's result.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus

logger = structlog.get_logger(__name__)


class CoveredPassage(Protocol):
    """What the coverage reads of a passage."""

    @property
    def document_id(self) -> str | None:
        """The document the passage was cut from."""

    @property
    def space_name(self) -> str:
        """The display name of the space that document is in."""

    @property
    def chunk_index(self) -> int:
        """The passage's place in its document, from 0."""


@dataclass(frozen=True, slots=True)
class SpaceSize:
    """What a space holds: its ready documents, and the passages they were cut into."""

    documents: int
    passages: int


@dataclass(frozen=True, slots=True)
class CorpusSizes:
    """The sizes read beside a search's candidates, in its snapshot.

    Attributes:
        parts: Document -> the passages it holds.
        space_of: Document -> its space.
        spaces: Space -> what it holds.
    """

    parts: Mapping[UUID, int] = field(default_factory=dict)
    space_of: Mapping[UUID, UUID] = field(default_factory=dict)
    spaces: Mapping[UUID, SpaceSize] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SpaceCoverage:
    """What a result shows of one space: the documents its passages come from, of its total."""

    name: str
    documents_shown: int
    documents: int
    passages: int


@dataclass(frozen=True, slots=True)
class SearchCoverage:
    """What a result shows of what its search matched and of what the spaces hold.

    Attributes:
        shown: Passages in the result.
        matched: Passages the search admitted or served; never below ``shown``.
        more_may_match: The search stopped looking at its bound: ``matched`` is a floor.
        spaces: Each space a shown passage comes from, in the order they come.
        sample: Whether the result holds less than the documents and the spaces it touches.
        document_parts: The passages each shown document holds, by the id its passages carry.
    """

    shown: int
    matched: int
    more_may_match: bool
    spaces: tuple[SpaceCoverage, ...]
    sample: bool
    document_parts: Mapping[str, int] = field(default_factory=dict)

    @property
    def partial(self) -> bool:
        """Whether a passage that matched was left out of the result."""
        return self.more_may_match or self.shown < self.matched

    def place_of(self, passage: CoveredPassage) -> tuple[int, int] | None:
        """Where a passage lies in its document: ``(part, parts)``, the first part being 1.

        None when its document was not counted, or for a place the count denies: nothing
        rather than a wrong figure.
        """
        parts = self.document_parts.get(passage.document_id or "")
        if parts is None or not 0 <= passage.chunk_index < parts:
            return None
        return passage.chunk_index + 1, parts


def _document(document_id: str | None) -> UUID | None:
    if not document_id:
        return None
    try:
        return UUID(document_id)
    except ValueError:
        return None


async def read_sizes(db: AsyncSession, owner: UUID, document_ids: Iterable[UUID]) -> CorpusSizes:
    """Read what the given documents and their spaces hold, in the caller's snapshot.

    Two indexed reads of the documents' rows: the passages each document holds, then the
    ready documents of their spaces and the passages those hold. The ids come from passages
    the search already read in its own scope; the first read holds to the account all the
    same, so a document of another account, were one ever named, says nothing of itself nor
    of its space (a space belongs to one account).

    Args:
        db: The search's session, inside its snapshot.
        owner: The account whose spaces were searched.
        document_ids: The documents of the search's candidates.

    Returns:
        The sizes; empty when no document was given.
    """
    wanted = set(document_ids)
    if not wanted:
        return CorpusSizes()
    documents = (
        await db.execute(
            select(RAGDocument.id, RAGDocument.space_id, RAGDocument.chunk_count).where(
                RAGDocument.id.in_(wanted), RAGDocument.user_id == owner
            )
        )
    ).all()
    space_of = {document: space for document, space, _parts in documents}
    totals = (
        await db.execute(
            select(
                RAGDocument.space_id,
                func.count(),
                func.coalesce(func.sum(RAGDocument.chunk_count), 0),
            )
            .where(
                RAGDocument.space_id.in_(set(space_of.values())),
                RAGDocument.status == RAGDocumentStatus.READY,
            )
            .group_by(RAGDocument.space_id)
        )
    ).all()
    return CorpusSizes(
        parts={document: parts for document, _space, parts in documents},
        space_of=space_of,
        spaces={space: SpaceSize(int(count), int(passages)) for space, count, passages in totals},
    )


async def snapshot_sizes(
    db: AsyncSession, owner: UUID, passages: Iterable[CoveredPassage]
) -> CorpusSizes:
    """The sizes behind a search's candidates, read under a savepoint of its snapshot.

    A coverage is an enrichment of the search, never a condition of it: a failed read is
    rolled back to its savepoint, the snapshot keeps serving, the result then says what it
    shows and what matched and nothing of what the spaces hold. Only the error's type is
    logged (an SQL error's text may quote values, ADR-317).

    Args:
        db: The search's session, inside its snapshot.
        owner: The account whose spaces were searched.
        passages: The search's candidates.

    Returns:
        The sizes; empty when they could not be read.
    """
    documents = {document for passage in passages if (document := _document(passage.document_id))}
    try:
        async with db.begin_nested():
            return await read_sizes(db, owner, documents)
    except Exception as error:
        logger.warning("rag_coverage_sizes_failed", error_type=type(error).__name__)
        return CorpusSizes()


def coverage_of(
    passages: Sequence[CoveredPassage],
    sizes: CorpusSizes,
    *,
    matched: int,
    more_may_match: bool,
) -> SearchCoverage:
    """What the served passages cover of what matched and of what their spaces hold.

    Args:
        passages: The passages served, in their order.
        sizes: The sizes read in the search's snapshot.
        matched: How many passages the search matched: the ones it admitted, and the ones
            a reranking let in beside them (``rerank_offer.matched_count``).
        more_may_match: Whether the search stopped looking at its bound.

    Returns:
        The coverage. A passage whose document was not counted names no space and makes
        the result a sample: nothing says it is whole.
    """
    touched: dict[UUID, tuple[str, set[UUID]]] = {}
    parts: dict[str, int] = {}
    whole = True
    for passage in passages:
        document = _document(passage.document_id)
        space = sizes.space_of.get(document) if document is not None else None
        if document is None or space is None or space not in sizes.spaces:
            whole = False
            continue
        touched.setdefault(space, (passage.space_name, set()))[1].add(document)
        parts[str(document)] = sizes.parts.get(document, 0)
        whole = whole and parts[str(document)] == 1
    spaces = tuple(
        SpaceCoverage(
            name=name,
            documents_shown=len(documents),
            documents=sizes.spaces[space].documents,
            passages=sizes.spaces[space].passages,
        )
        for space, (name, documents) in touched.items()
    )
    shown = len(passages)
    partial = more_may_match or shown < matched
    return SearchCoverage(
        shown=shown,
        matched=max(matched, shown),
        more_may_match=more_may_match,
        spaces=spaces,
        sample=bool(passages)
        and (partial or not whole or any(s.documents_shown < s.documents for s in spaces)),
        document_parts=parts,
    )


def place_lines(
    labels: Mapping[str, str], coverage: SearchCoverage | None, passage: CoveredPassage
) -> list[str]:
    """The line saying where a passage lies in its document; none when it cannot be said.

    Args:
        labels: The retrieved-context labels.
        coverage: The result's coverage; None for a result that states none.
        passage: The passage.

    Returns:
        ``Part k of n``, or the whole-document line for a document of one passage.
    """
    place = coverage.place_of(passage) if coverage is not None else None
    if place is None:
        return []
    part, parts = place
    if parts == 1:
        return [labels["chunk_whole"]]
    return [labels["chunk_part"].format(part=part, parts=parts)]


def coverage_statement(
    labels: Mapping[str, str], coverage: SearchCoverage, *, name_spaces: bool = True
) -> str:
    """The coverage in words: what is shown of what matched, where from, and what it means.

    Args:
        labels: The retrieved-context labels.
        coverage: The coverage to state.
        name_spaces: Whether each touched space is said with its name. A tool's own header
            leaves the names to its data: a name is data, never the tool's words.

    Returns:
        One line; empty for a result that shows nothing.
    """
    if coverage.shown == 0:
        return ""
    if not coverage.partial:
        head = labels["coverage_all"].format(shown=coverage.shown)
    else:
        key = "coverage_at_least" if coverage.more_may_match else "coverage"
        head = labels[key].format(shown=coverage.shown, matched=coverage.matched)
    said = [head]
    if name_spaces:
        said += [
            labels["coverage_space"].format(
                space_name=space.name,
                documents_shown=space.documents_shown,
                documents=space.documents,
                passages=space.passages,
            )
            for space in coverage.spaces
        ]
    if coverage.sample:
        said.append(labels["coverage_meaning"])
    return " ".join(said)


def statement_lines(labels: Mapping[str, str], coverage: SearchCoverage | None) -> list[str]:
    """The coverage statement as a block's closing line; none when there is nothing to say."""
    said = coverage_statement(labels, coverage) if coverage is not None else ""
    return [said] if said else []
