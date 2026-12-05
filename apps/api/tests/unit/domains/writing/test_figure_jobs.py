"""A figure is admitted like an assist, and its receipt names a picture, never a proposal.

What must hold: only the person's own, unarchived Word document takes a figure, and a
refusal reserves nothing; a replayed command answers with what it already admitted; a
command id that named something else is refused; a finished figure names its picture only
while the generated file is still the owner's to read; an assist's receipt and listing never
show a figure as a proposal.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import WRITING_ASSIST_LEASE_GRACE_SECONDS
from src.core.exceptions import BaseAPIException
from src.domains.attachments.models import Attachment, AttachmentOrigin, AttachmentStatus
from src.domains.writing import figure_jobs
from src.domains.writing.assist_jobs import WritingJobs, assist_receipt
from src.domains.writing.figure_jobs import FigureDispatch, FigureJobs, figure_receipt
from src.domains.writing.figure_schemas import ChartSelection, FigureCommand
from src.domains.writing.models import WritingAssistJob, WritingDocument

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _image_command() -> FigureCommand:
    return FigureCommand(command_id=uuid4(), kind="image", description="Un phare au crépuscule")


def _chart_command() -> FigureCommand:
    return FigureCommand(
        command_id=uuid4(), kind="chart", selection=ChartSelection(text="janvier 12, février 15")
    )


def _document(owner: UUID, *, format: str = "docx", archived: bool = False) -> WritingDocument:
    return WritingDocument(
        id=uuid4(),
        user_id=owner,
        format=format,
        revision=3,
        stored_bytes=1,
        has_original=True,
        title_encrypted="",
        archived_at=NOW if archived else None,
    )


def _admission(
    monkeypatch: pytest.MonkeyPatch, head: WritingDocument, *, usage: tuple[int, ...] = (0,) * 6
) -> tuple[FigureJobs, AsyncMock]:
    """Open the admission door on a quiet account: no receipt, no usage, nothing waiting."""
    db = AsyncMock(spec=AsyncSession)
    db.scalar.return_value = None
    counted = MagicMock()
    counted.one.return_value = usage
    db.execute.return_value = counted
    jobs = FigureJobs(db)

    async def fence(*_args: object, **_kwargs: object) -> None:
        return None

    async def owned(_owner: UUID, _document: UUID) -> WritingDocument:
        return head

    monkeypatch.setattr(figure_jobs, "hold_owner_lock", fence)
    monkeypatch.setattr(jobs.documents, "lock_writer", fence)
    monkeypatch.setattr(jobs.documents.repository, "owned", owned)
    return jobs, db


def _job(owner: UUID, *, kind: str = "image", state: str = "ready") -> WritingAssistJob:
    return WritingAssistJob(
        id=uuid4(),
        user_id=owner,
        document_id=uuid4(),
        command_id=uuid4(),
        fingerprint="f" * 64,
        state=state,
        kind=kind,
        cost_micros=40_000,
        deadline_at=NOW + timedelta(minutes=5),
    )


def _file(owner: UUID, **overrides: object) -> Attachment:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": owner,
        "original_filename": "writing_image.png",
        "stored_filename": "stored.png",
        "mime_type": "image/png",
        "file_size": 10,
        "file_path": "owner/stored.png",
        "content_type": "image",
        "origin": AttachmentOrigin.GENERATED_IMAGE.value,
        "title": "Un phare au crépuscule",
        "status": AttachmentStatus.READY,
        "expires_at": NOW + timedelta(hours=1),
    }
    return Attachment(**{**values, **overrides})


@pytest.mark.parametrize("command", [_image_command(), _chart_command()])
async def test_a_figure_is_admitted_on_the_owners_word_document(
    monkeypatch: pytest.MonkeyPatch, command: FigureCommand
) -> None:
    owner = uuid4()
    head = _document(owner)
    jobs, db = _admission(monkeypatch, head)

    receipt, ticket = await jobs.admit_figure(
        owner, head.id, command, cost_micros=40_000, timeout=180
    )

    assert (receipt.state, receipt.kind, receipt.figure) == ("running", command.kind, None)
    assert ticket == FigureDispatch(owner, head.id, receipt.id, ticket.started_at, command)
    job = db.add.call_args.args[0]
    assert (job.kind, job.cost_micros, job.state) == (command.kind, 40_000, "running")
    # The lease outlives the generation's own wall clock by the assists' grace.
    lease = (job.deadline_at - ticket.started_at).total_seconds()
    assert lease == 180 + WRITING_ASSIST_LEASE_GRACE_SECONDS


@pytest.mark.parametrize(
    ("head_kwargs", "code"),
    [
        ({"format": "md"}, "writing_figure_format"),
        ({"format": "txt"}, "writing_figure_format"),
        ({"archived": True}, "writing_document_archived"),
    ],
)
async def test_a_document_that_cannot_take_a_picture_reserves_nothing(
    monkeypatch: pytest.MonkeyPatch, head_kwargs: dict[str, object], code: str
) -> None:
    owner = uuid4()
    head = _document(owner, **head_kwargs)  # type: ignore[arg-type]
    jobs, db = _admission(monkeypatch, head)

    with pytest.raises(BaseAPIException) as refused:
        await jobs.admit_figure(owner, head.id, _image_command(), cost_micros=1, timeout=1)

    assert refused.value.detail == {"error_code": code}
    db.add.assert_not_called()


async def test_an_account_already_waiting_is_refused_before_anything_is_reserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = uuid4()
    head = _document(owner)
    # One request of this account is still awaited (the fourth figure of the quota read).
    jobs, db = _admission(monkeypatch, head, usage=(1, 0, 0, 1, 1, 1))

    with pytest.raises(BaseAPIException) as refused:
        await jobs.admit_figure(owner, head.id, _chart_command(), cost_micros=1, timeout=1)

    assert refused.value.status_code == 429
    assert refused.value.detail == {"error_code": "writing_assist_busy"}
    db.add.assert_not_called()


async def test_a_replayed_command_answers_with_what_it_admitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = uuid4()
    head = _document(owner)
    jobs, db = _admission(monkeypatch, head)
    command = _image_command()
    first, ticket = await jobs.admit_figure(owner, head.id, command, cost_micros=1, timeout=60)
    assert ticket is not None
    db.scalar.return_value = db.add.call_args.args[0]
    db.get.return_value = None

    again, second_ticket = await jobs.admit_figure(
        owner, head.id, command, cost_micros=1, timeout=60
    )

    # One generation per command: the replay hands back the receipt and no second ticket.
    assert (again.id, again.state, second_ticket) == (first.id, "running", None)
    assert db.add.call_count == 1


async def test_a_command_id_that_named_another_request_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = uuid4()
    head = _document(owner)
    jobs, db = _admission(monkeypatch, head)
    command = _image_command()
    await jobs.admit_figure(owner, head.id, command, cost_micros=1, timeout=60)
    admitted = db.add.call_args.args[0]
    db.scalar.return_value = admitted

    other_words = command.model_copy(update={"description": "Un autre sujet"})
    with pytest.raises(BaseAPIException) as refused:
        await jobs.admit_figure(owner, head.id, other_words, cost_micros=1, timeout=60)
    assert refused.value.detail == {"error_code": "writing_command_reused"}

    # The same identity as an assist's: never read as a figure.
    admitted.kind = "assist"
    with pytest.raises(BaseAPIException) as refused:
        await jobs.admit_figure(owner, head.id, command, cost_micros=1, timeout=60)
    assert refused.value.detail == {"error_code": "writing_command_reused"}


def test_a_finished_figure_names_its_picture_while_the_file_is_kept() -> None:
    owner = uuid4()
    job, file = _job(owner), _file(owner)

    receipt = figure_receipt(job, file, NOW)

    assert receipt.state == "ready" and receipt.figure is not None
    assert receipt.figure.attachment_id == file.id
    assert (receipt.figure.mime_type, receipt.figure.alt) == ("image/png", file.title)


@pytest.mark.parametrize(
    "overrides",
    [
        {"expires_at": NOW - timedelta(seconds=1)},
        {"status": AttachmentStatus.DELETING},
        {"origin": AttachmentOrigin.UPLOAD.value},
        {"user_id": uuid4()},
    ],
)
def test_a_picture_no_longer_the_owners_to_read_is_not_named(overrides: dict[str, object]) -> None:
    owner = uuid4()

    receipt = figure_receipt(_job(owner), _file(owner, **overrides), NOW)

    # The request did finish: only its picture is gone.
    assert receipt.state == "ready" and receipt.figure is None


def test_a_kept_picture_has_no_deadline_and_stays_named() -> None:
    owner = uuid4()
    assert figure_receipt(_job(owner), _file(owner, expires_at=None), NOW).figure is not None


def test_a_figure_still_running_past_its_deadline_reads_unknown() -> None:
    owner = uuid4()
    job = _job(owner, state="running")
    job.deadline_at = NOW - timedelta(seconds=1)

    receipt = figure_receipt(job, None, NOW)

    assert (receipt.state, receipt.error_code) == ("unknown", "writing_assist_unknown")


async def test_a_picture_is_named_only_while_the_job_still_has_authority() -> None:
    owner = uuid4()
    db = AsyncMock(spec=AsyncSession)
    jobs = FigureJobs(db)
    call = FigureDispatch(owner, uuid4(), uuid4(), NOW, _image_command())
    picture = uuid4()

    running = _job(owner, state="running")
    running.deadline_at = datetime.now(UTC) + timedelta(minutes=1)
    db.scalar.return_value = running
    assert await jobs.publish_figure(call, picture) is True
    assert (running.state, running.figure_attachment_id) == ("ready", picture)
    assert running.finished_at is not None

    for lost in ("cancelled", "failed", "unknown"):
        withdrawn = _job(owner, state=lost)
        db.scalar.return_value = withdrawn
        assert await jobs.publish_figure(call, picture) is False
        assert (withdrawn.state, withdrawn.figure_attachment_id) == (lost, None)

    late = _job(owner, state="running")
    late.deadline_at = datetime.now(UTC) - timedelta(seconds=1)
    db.scalar.return_value = late
    assert await jobs.publish_figure(call, picture) is False
    assert late.figure_attachment_id is None


def test_an_assist_receipt_never_reads_a_finished_figure_as_a_proposal() -> None:
    owner = uuid4()

    assert assist_receipt(_job(owner, kind="chart"), NOW).proposal_id is None
    finished_assist = _job(owner, kind="assist")
    assert assist_receipt(finished_assist, NOW).proposal_id == finished_assist.id


async def test_the_assists_listing_and_routes_leave_figures_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = uuid4()
    head = _document(owner)
    db = AsyncMock(spec=AsyncSession)
    listed = MagicMock()
    listed.__iter__.return_value = iter(())
    db.scalars.return_value = listed
    db.scalar.return_value = None
    jobs = WritingJobs(db)

    async def owned(_owner: UUID, _document: UUID) -> WritingDocument:
        return head

    monkeypatch.setattr(jobs.documents.repository, "owned", owned)

    def _sql(statement: object) -> str:
        compiled = statement.compile(  # type: ignore[attr-defined]
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
        return str(compiled)

    await jobs.recent(owner, head.id)
    assert "writing_assist_jobs.kind = 'assist'" in _sql(db.scalars.call_args.args[0])

    # An assist's route asked for a figure's identity finds nothing.
    with pytest.raises(BaseAPIException) as refused:
        await jobs.read(owner, head.id, uuid4())
    assert refused.value.status_code == 404
    assert "writing_assist_jobs.kind IN ('assist')" in _sql(db.scalar.call_args.args[0])
