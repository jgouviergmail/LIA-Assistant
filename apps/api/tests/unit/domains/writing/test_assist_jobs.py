"""Admission decides what a request may read and reserve before any model is called."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import get_args
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ClauseElement

from src.core.config import settings
from src.core.constants import (
    WRITING_ASSIST_DAY_REQUESTS,
    WRITING_ASSIST_INSTANCE_ACTIVE,
    WRITING_ASSIST_INSTANCE_EUR_MICROS,
    WRITING_ASSIST_RECENT_RECEIPTS,
    WRITING_ASSIST_USER_EUR_MICROS,
    WRITING_ASSIST_WITHDRAWN_IN_FLIGHT_MAX,
    WRITING_MICROS_PER_EUR,
)
from src.core.exceptions import BaseAPIException
from src.domains.writing import assist_jobs
from src.domains.writing.assist_jobs import WritingJobs
from src.domains.writing.assist_schemas import AssistCommand, WritingOperation
from src.domains.writing.models import WritingAssistJob, WritingDocument
from src.domains.writing.review_schemas import ProposedEdit, WritingScope
from src.domains.writing.schemas import DocumentSummary, DocumentView, WordBlock

pytestmark = pytest.mark.unit

# The tasks whose result is a note: they read their scope and replace nothing.
READING_TASKS = ("verify", "summarize", "outline")
LOCKED_SCOPES = (
    WritingScope(block_id=1),
    WritingScope(block_id=1, start=7, end=12),
    WritingScope(block_id=1, start=6, end=6),
)
# A fixed noon: the quota reads the UTC day, and no test may straddle midnight.
NOON = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
RESERVED = 100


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


def _admission(
    monkeypatch: pytest.MonkeyPatch, owner: UUID, snapshot: DocumentView
) -> tuple[WritingJobs, AsyncMock]:
    """Open the admission door on a quiet account: no receipt, no usage, nothing waiting."""
    db = AsyncMock(spec=AsyncSession)
    db.scalar.return_value = None
    usage = MagicMock()
    usage.one.return_value = (0, 0, 0, 0, 0, 0)
    db.execute.return_value = usage
    jobs = WritingJobs(db)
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

    async def read(_owner: UUID, _document: UUID, _revision: int | None = None) -> DocumentView:
        return snapshot

    monkeypatch.setattr(assist_jobs, "hold_owner_lock", fence)
    monkeypatch.setattr(jobs.documents, "lock_writer", fence)
    monkeypatch.setattr(jobs.documents.repository, "owned", owned)
    monkeypatch.setattr(jobs.documents, "read", read)
    return jobs, db


def _command(operation: WritingOperation, scope: WritingScope) -> AssistCommand:
    return AssistCommand(command_id=uuid4(), expected_revision=1, operation=operation, scope=scope)


@pytest.mark.parametrize("operation", READING_TASKS)
@pytest.mark.parametrize("scope", LOCKED_SCOPES)
async def test_a_reading_task_is_admitted_on_a_locked_word_paragraph(
    monkeypatch: pytest.MonkeyPatch, operation: WritingOperation, scope: WritingScope
) -> None:
    owner, document = uuid4(), uuid4()
    snapshot = _word_snapshot(document)
    jobs, db = _admission(monkeypatch, owner, snapshot)

    receipt, dispatch = await jobs.admit(
        owner, document, _command(operation, scope), cost_micros=1, timeout=1
    )

    assert receipt.state == "running" and dispatch is not None
    assert dispatch.anchor.block_id == 1
    assert dispatch.anchor.before in ("Locked field text", "field", "")
    assert db.add.call_count == 1


@pytest.mark.parametrize(
    "operation", [task for task in get_args(WritingOperation) if task not in READING_TASKS]
)
async def test_an_edit_of_a_locked_word_paragraph_is_refused_before_anything_is_reserved(
    monkeypatch: pytest.MonkeyPatch, operation: WritingOperation
) -> None:
    owner, document = uuid4(), uuid4()
    jobs, db = _admission(monkeypatch, owner, _word_snapshot(document))

    for scope in LOCKED_SCOPES:
        with pytest.raises(BaseAPIException) as refused:
            await jobs.admit(owner, document, _command(operation, scope), cost_micros=1, timeout=1)
        assert refused.value.status_code == 409
        assert refused.value.detail == {"error_code": "writing_word_locked"}
    # No job row means no reservation and no dispatch: the model is never called.
    db.add.assert_not_called()

    # The same task stays available on the paragraph the parser admitted for editing.
    receipt, dispatch = await jobs.admit(
        owner, document, _command(operation, WritingScope(block_id=0)), cost_micros=1, timeout=1
    )
    assert receipt.state == "running" and dispatch is not None


async def test_stopping_publication_withdraws_the_request_without_settling_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, document = uuid4(), uuid4()
    jobs, db = _admission(monkeypatch, owner, _word_snapshot(document))
    receipt, dispatch = await jobs.admit(
        owner, document, _command("verify", WritingScope()), cost_micros=1, timeout=1
    )
    assert dispatch is not None
    job = db.add.call_args.args[0]
    db.scalar.return_value = job

    cancelled = await jobs.cancel(owner, document, receipt.id)

    assert cancelled.state == "cancelled" and job.state == "cancelled"
    # The provider call may still be billed: only the runner settles the attempt, so the
    # usage panel keeps saying it can still settle and the instance keeps counting it.
    assert job.finished_at is None
    # The withdrawn request can no longer publish anything.
    assert await jobs.publish(dispatch, ProposedEdit(note="Too late.")) is False
    assert job.state == "cancelled" and db.add.call_count == 1


@pytest.fixture
def ledger(monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """Hold admitted attempts under the code's default ceilings, whatever the environment."""
    monkeypatch.setattr(settings, "writing_assist_day_requests", WRITING_ASSIST_DAY_REQUESTS)
    monkeypatch.setattr(settings, "writing_assist_instance_active", WRITING_ASSIST_INSTANCE_ACTIVE)
    monkeypatch.setattr(
        settings,
        "writing_assist_user_daily_budget_eur",
        Decimal(WRITING_ASSIST_USER_EUR_MICROS) / WRITING_MICROS_PER_EUR,
    )
    monkeypatch.setattr(
        settings,
        "writing_assist_instance_daily_budget_eur",
        Decimal(WRITING_ASSIST_INSTANCE_EUR_MICROS) / WRITING_MICROS_PER_EUR,
    )
    # `closing`: a sqlite3 connection's own `with` ends its TRANSACTION, never the
    # connection, which the garbage collector then closes with a ResourceWarning.
    with closing(sqlite3.connect(":memory:")) as connection:
        # The quota runs the actual SQLAlchemy statement. Unrelated PostgreSQL
        # column types and constraints are unnecessary for this read-only fixture.
        columns = ", ".join(f'"{column.name}"' for column in WritingAssistJob.__table__.columns)
        connection.execute(f"CREATE TABLE writing_assist_jobs ({columns})")
        yield connection


def _stamp(instant: datetime) -> str:
    """An instant as SQLAlchemy's SQLite dialect writes and compares it."""
    return instant.strftime("%Y-%m-%d %H:%M:%S.%f")


def _attempt(
    connection: sqlite3.Connection,
    owner: UUID,
    state: str,
    *,
    settled: bool = False,
    expired: bool = False,
    cost: int = RESERVED,
) -> None:
    """Record one attempt admitted a minute ago, as the admission and the runner leave it."""
    created = NOON - timedelta(minutes=1)
    deadline = NOON - timedelta(seconds=1) if expired else NOON + timedelta(minutes=5)
    connection.execute(
        "INSERT INTO writing_assist_jobs "
        "(id, user_id, state, created_at, deadline_at, finished_at, cost_micros) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            uuid4().hex,
            owner.hex,
            state,
            _stamp(created),
            _stamp(deadline),
            _stamp(NOON - timedelta(seconds=30)) if settled else None,
            cost,
        ),
    )


def _quota(connection: sqlite3.Connection) -> WritingJobs:
    async def execute(statement: ClauseElement) -> MagicMock:
        # The production dialect must accept the statement SQLite evaluates here.
        statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        sql = str(
            statement.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True})
        )
        result = MagicMock()
        result.one.return_value = connection.execute(sql).fetchone()
        return result

    db = AsyncMock(spec=AsyncSession)
    db.execute.side_effect = execute
    return WritingJobs(db)


async def _refusal(jobs: WritingJobs, owner: UUID, cost: int = RESERVED) -> str | None:
    """The code the quota answers a new request of this cost with, or None when it admits."""
    try:
        await jobs._quota(owner, NOON, cost)
    except BaseAPIException as refused:
        assert refused.status_code == 429
        detail: object = refused.detail
        assert isinstance(detail, dict)
        code: object = detail.get("error_code")
        assert isinstance(code, str)
        return code
    return None


async def test_a_withdrawn_request_no_longer_blocks_the_person_next_one(
    ledger: sqlite3.Connection,
) -> None:
    owner = uuid4()
    # "Stop publication": the person withdrew it, its provider call has not settled yet.
    _attempt(ledger, owner, "cancelled")

    assert await _refusal(_quota(ledger), owner) is None


async def test_withdrawn_calls_still_in_flight_never_stack_for_one_account(
    ledger: sqlite3.Connection,
) -> None:
    owner, stranger = uuid4(), uuid4()
    # Stopped, corrected, stopped again: two provider calls may still be running.
    _attempt(ledger, owner, "cancelled")
    _attempt(ledger, owner, "cancelled")
    jobs = _quota(ledger)

    assert WRITING_ASSIST_WITHDRAWN_IN_FLIGHT_MAX == 1
    assert await _refusal(jobs, owner) == "writing_assist_busy"
    assert await _refusal(jobs, stranger) is None
    # Once one of them is settled, the person may ask again.
    ledger.execute(
        "UPDATE writing_assist_jobs SET finished_at = ? WHERE rowid = "
        "(SELECT MIN(rowid) FROM writing_assist_jobs WHERE user_id = ?)",
        (_stamp(NOON), owner.hex),
    )
    assert await _refusal(jobs, owner) is None


async def test_a_request_the_person_still_waits_for_blocks_the_next_one(
    ledger: sqlite3.Connection,
) -> None:
    owner, stranger = uuid4(), uuid4()
    _attempt(ledger, owner, "running")
    jobs = _quota(ledger)

    assert await _refusal(jobs, owner) == "writing_assist_busy"
    # One account at work leaves the others free, below the instance's ceiling.
    assert await _refusal(jobs, stranger) is None


@pytest.mark.parametrize(
    ("state", "settled", "expired"),
    [
        ("cancelled", True, False),
        ("ready", True, False),
        ("failed", True, False),
        ("unknown", True, False),
        # A runner that died leaves its row running: past its deadline it holds nothing.
        ("running", False, True),
        ("cancelled", False, True),
    ],
)
async def test_a_settled_or_expired_request_blocks_nobody(
    ledger: sqlite3.Connection, state: str, settled: bool, expired: bool
) -> None:
    owner = uuid4()
    _attempt(ledger, owner, state, settled=settled, expired=expired)

    assert await _refusal(_quota(ledger), owner) is None


async def test_a_withdrawn_request_still_holds_its_place_among_the_instance_calls(
    ledger: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, stranger, newcomer = uuid4(), uuid4(), uuid4()
    # Its provider call may still be running: it counts as one of the instance's calls.
    _attempt(ledger, owner, "cancelled")
    _attempt(ledger, stranger, "running")
    jobs = _quota(ledger)

    monkeypatch.setattr(settings, "writing_assist_instance_active", 2)
    assert await _refusal(jobs, owner) == "writing_assist_busy"
    assert await _refusal(jobs, newcomer) == "writing_assist_busy"

    monkeypatch.setattr(settings, "writing_assist_instance_active", 3)
    assert await _refusal(jobs, owner) is None
    assert await _refusal(jobs, newcomer) is None


async def test_a_withdrawn_request_still_counts_in_every_spending_ceiling(
    ledger: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, stranger = uuid4(), uuid4()
    _attempt(ledger, owner, "cancelled")
    jobs = _quota(ledger)
    reserved = Decimal(RESERVED) / WRITING_MICROS_PER_EUR
    one_more = Decimal(RESERVED + 1) / WRITING_MICROS_PER_EUR

    # It was admitted today: it is one of the day's requests.
    monkeypatch.setattr(settings, "writing_assist_day_requests", 1)
    assert await _refusal(jobs, owner) == "writing_assist_quota"
    monkeypatch.setattr(settings, "writing_assist_day_requests", 2)
    assert await _refusal(jobs, owner) is None

    # Its reservation stays in the account's day: the next one must fit beside it.
    monkeypatch.setattr(settings, "writing_assist_user_daily_budget_eur", reserved)
    assert await _refusal(jobs, owner, cost=1) == "writing_assist_quota"
    monkeypatch.setattr(settings, "writing_assist_user_daily_budget_eur", one_more)
    assert await _refusal(jobs, owner, cost=1) is None
    assert await _refusal(jobs, owner, cost=2) == "writing_assist_quota"

    # And in the instance's day, for every account.
    monkeypatch.setattr(settings, "writing_assist_instance_daily_budget_eur", reserved)
    assert await _refusal(jobs, stranger, cost=1) == "writing_assist_instance_quota"
    monkeypatch.setattr(settings, "writing_assist_instance_daily_budget_eur", one_more)
    assert await _refusal(jobs, stranger, cost=1) is None


async def test_a_reopened_workspace_reconnects_to_its_latest_receipts_only(
    ledger: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, document = uuid4(), uuid4()
    mine = [uuid4() for _ in range(WRITING_ASSIST_RECENT_RECEIPTS + 3)]
    rows = [(job, owner, document, minutes, "assist") for minutes, job in enumerate(mine, start=1)]
    # Another document of the same account and another account never appear here.
    rows += [(uuid4(), owner, uuid4(), 0, "assist"), (uuid4(), uuid4(), document, 0, "assist")]
    # Nor does a figure of this very document, however recent: it is no proposal to reopen.
    rows += [(uuid4(), owner, document, 0, "image"), (uuid4(), owner, document, 0, "chart")]
    ledger.executemany(
        "INSERT INTO writing_assist_jobs (id, user_id, document_id, state, kind, created_at) "
        "VALUES (?, ?, ?, 'cancelled', ?, ?)",
        [
            (job.hex, account.hex, where.hex, kind, _stamp(NOON - timedelta(minutes=minutes)))
            for job, account, where, minutes, kind in rows
        ],
    )

    async def scalars(statement: ClauseElement) -> list[WritingAssistJob]:
        statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        sql = str(
            statement.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True})
        )
        cursor = ledger.execute(sql)
        names = [description[0] for description in cursor.description]
        found = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [
            WritingAssistJob(id=UUID(hex=row["id"]), state=row["state"], deadline_at=NOON)
            for row in found
        ]

    async def owned(_owner: UUID, _document: UUID) -> None:
        return None

    db = AsyncMock(spec=AsyncSession)
    db.scalars.side_effect = scalars
    jobs = WritingJobs(db)
    monkeypatch.setattr(jobs.documents.repository, "owned", owned)

    latest = await jobs.recent(owner, document)
    assert [receipt.id for receipt in latest] == mine[:WRITING_ASSIST_RECENT_RECEIPTS]
    assert {receipt.state for receipt in latest} == {"cancelled"}

    # The bound is the one constant: a lower one is what the next reading returns.
    monkeypatch.setattr(assist_jobs, "WRITING_ASSIST_RECENT_RECEIPTS", 2)
    assert [receipt.id for receipt in await jobs.recent(owner, document)] == mine[:2]
