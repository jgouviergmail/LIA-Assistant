"""What a document can still receive from LIA, and what a suggestion may carry."""

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ClauseElement

from src.core.config import settings
from src.core.constants import WRITING_MAX_PROPOSALS
from src.core.exceptions import BaseAPIException
from src.domains.writing.models import WritingDocument, WritingProposal
from src.domains.writing.review import WritingReview
from src.domains.writing.review_schemas import ProposedEdit, WritingScope
from src.domains.writing.schemas import DocumentSummary, DocumentView, WordBlock

pytestmark = pytest.mark.unit


@pytest.fixture
def proposals() -> Iterator[sqlite3.Connection]:
    """Hold suggestion rows the review's own statement is run against."""
    # `closing`: a sqlite3 connection's own `with` ends its TRANSACTION, never the
    # connection, which the garbage collector then closes with a ResourceWarning.
    with closing(sqlite3.connect(":memory:")) as connection:
        # The count runs the actual SQLAlchemy statement. Unrelated PostgreSQL
        # column types and constraints are unnecessary for this read-only fixture.
        columns = ", ".join(f'"{column.name}"' for column in WritingProposal.__table__.columns)
        connection.execute(f"CREATE TABLE writing_proposals ({columns})")
        yield connection


def _review(connection: sqlite3.Connection) -> WritingReview:
    async def scalar(statement: ClauseElement) -> object:
        # The production dialect must accept the statement SQLite evaluates here.
        statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        sql = str(
            statement.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True})
        )
        row: tuple[object, ...] = connection.execute(sql).fetchone()
        return row[0]

    db = AsyncMock(spec=AsyncSession)
    db.scalar.side_effect = scalar
    return WritingReview(db)


def _store(
    connection: sqlite3.Connection, document: UUID, states: Iterable[str], revision: int = 1
) -> None:
    connection.executemany(
        "INSERT INTO writing_proposals (id, document_id, state, revision) VALUES (?, ?, ?, ?)",
        [(uuid4().hex, document.hex, state, revision) for state in states],
    )


async def test_decided_suggestions_leave_room_for_the_next_request(
    proposals: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit = WRITING_MAX_PROPOSALS
    monkeypatch.setattr(settings, "writing_max_proposals", limit)
    document = uuid4()
    # A long-lived document: every earlier result was accepted or dismissed.
    _store(proposals, document, ["accepted", "rejected"] * limit)

    await _review(proposals).check_capacity(document, 1)


async def test_stale_suggestions_leave_room_once_the_document_moved_on(
    proposals: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit = WRITING_MAX_PROPOSALS
    monkeypatch.setattr(settings, "writing_max_proposals", limit)
    document = uuid4()
    _store(proposals, document, ["pending"] * limit, revision=1)
    review = _review(proposals)
    with pytest.raises(BaseAPIException):
        await review.check_capacity(document, 1)

    # Saved since: they can only be dismissed, so they no longer hold the request back.
    await review.check_capacity(document, 2)


async def test_undecided_suggestions_still_bound_one_document(
    proposals: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit = WRITING_MAX_PROPOSALS
    monkeypatch.setattr(settings, "writing_max_proposals", limit)
    document = uuid4()
    _store(proposals, document, ["pending"] * (limit - 1) + ["accepted"] * limit)
    # Another document's waiting suggestions are not this document's.
    _store(proposals, uuid4(), ["pending"] * limit)
    review = _review(proposals)

    await review.check_capacity(document, 1)

    _store(proposals, document, ["pending"])
    with pytest.raises(BaseAPIException) as refused:
        await review.check_capacity(document, 1)
    assert refused.value.status_code == 429
    assert refused.value.detail == {"error_code": "writing_review_quota"}


async def test_a_disabled_ceiling_admits_any_number_of_waiting_suggestions(
    proposals: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_max_proposals", 0)
    document = uuid4()
    _store(proposals, document, ["pending"] * (WRITING_MAX_PROPOSALS + 1))

    await _review(proposals).check_capacity(document, 1)


def _word_snapshot(document: UUID) -> DocumentView:
    now = datetime.now(UTC)
    blocks = (
        WordBlock(id=0, text="Editable intro", editable=True),
        WordBlock(id=1, text="Locked field text", editable=False),
    )
    summary = DocumentSummary(
        id=document,
        title="Office",
        format="docx",
        revision=1,
        created_at=now,
        updated_at=now,
        archived=False,
        has_original=True,
    )
    return DocumentView(
        document=summary, text="\n".join(block.text for block in blocks), word_blocks=blocks
    )


def _publication(
    monkeypatch: pytest.MonkeyPatch, owner: UUID, snapshot: DocumentView
) -> tuple[WritingReview, list[WritingProposal]]:
    """Open the publication door on one saved Word revision, with room to store."""
    stored: list[WritingProposal] = []

    async def flush() -> None:
        # The database would stamp the identity and the creation instant.
        for row in stored:
            row.id = row.id or uuid4()
            row.created_at = row.created_at or datetime.now(UTC)

    db = AsyncMock(spec=AsyncSession)
    db.scalar.return_value = 0
    db.add.side_effect = stored.append
    db.flush.side_effect = flush
    review = WritingReview(db)
    head = WritingDocument(
        id=snapshot.document.id,
        user_id=owner,
        format=snapshot.document.format,
        revision=snapshot.document.revision,
        stored_bytes=1,
        has_original=True,
        title_encrypted="",
    )

    async def fence(*_args: object, **_kwargs: object) -> None:
        return None

    async def owned(_owner: UUID, _document: UUID) -> WritingDocument:
        return head

    async def capacity(_owner: UUID) -> tuple[int, int]:
        return 1, head.stored_bytes

    async def read(_owner: UUID, _document: UUID, _revision: int | None = None) -> DocumentView:
        return snapshot

    monkeypatch.setattr(review.documents, "lock_writer", fence)
    monkeypatch.setattr(review.documents.repository, "owned", owned)
    monkeypatch.setattr(review.documents.repository, "capacity", capacity)
    monkeypatch.setattr(review.documents, "read", read)
    return review, stored


@pytest.mark.parametrize(
    "scope",
    [
        WritingScope(block_id=1),
        WritingScope(block_id=1, start=7, end=12),
        WritingScope(block_id=1, start=6, end=6),
    ],
)
async def test_a_word_proposal_is_a_note_or_paragraph_edits_never_a_replacement(
    monkeypatch: pytest.MonkeyPatch, scope: WritingScope
) -> None:
    owner, document = uuid4(), uuid4()
    review, stored = _publication(monkeypatch, owner, _word_snapshot(document))

    note = await review.propose(owner, document, 1, scope, ProposedEdit(note="A finding."))

    assert note.state == "pending" and note.summary.note == "A finding."
    assert note.summary.has_changes is False
    assert len(stored) == 1

    for words in ("LIA's words", ""):
        with pytest.raises(BaseAPIException) as refused:
            await review.propose(
                owner, document, 1, scope, ProposedEdit(replacement=words, note="A finding.")
            )
        assert refused.value.status_code == 409
        assert refused.value.detail == {"error_code": "writing_word_scope_conflict"}
    # The refused replacements stored nothing beside the note.
    assert len(stored) == 1
