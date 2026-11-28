"""Real SQL proves private command replay, ownership, concurrency and retention."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import make_transient

from src.core.config import settings
from src.core.constants import FOCUS_HISTORY_PAGE_SIZE
from src.core.exceptions import BaseAPIException
from src.domains.focus.models import FocusCommandReceipt, FocusInterval, FocusOutcome
from src.domains.focus.schemas import CreateInterval, FocusCommand, PrivateContent
from src.domains.focus.service import FocusService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """Own a committed account; all transactions use the disposable test database."""
    monkeypatch.setattr(settings, "focus_enabled", True)
    return await commit_owner(async_engine, committed_user_ids)


async def _preparation(engine: AsyncEngine, owner: UUID) -> CreateInterval:
    async with AsyncSession(engine) as db:
        grant = await FocusService(db).grant(owner)
        await db.commit()
    return CreateInterval(
        command_id=uuid4(),
        resource_id=grant.resource_id,
        grant=grant.grant,
        content=PrivateContent(intention="Private fictional work"),
    )


async def test_creation_replay_survives_lost_ack_but_not_changed_payload(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        original = await FocusService(db).create(owner, request)
        await db.commit()  # The response is deliberately discarded.
    async with AsyncSession(async_engine) as db:
        replay = await FocusService(db).create(owner, request)
        assert replay.replayed and replay.resource_id == original.resource_id
        with pytest.raises(BaseAPIException) as error:
            await FocusService(db).create(
                owner, request.model_copy(update={"duration_seconds": request.duration_seconds + 1})
            )
        assert error.value.status_code == 409
        rows = (await db.scalars(select(FocusInterval).where(FocusInterval.user_id == owner))).all()
        assert len(rows) == 1 and rows[0].phase == "prepared" and rows[0].started_at is None
        assert "Private fictional work" not in (rows[0].content_encrypted or "")


async def test_two_tabs_create_exactly_one_unfinished_interval(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    requests = [await _preparation(async_engine, owner) for _ in range(2)]

    async def create(request: CreateInterval) -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await FocusService(db).create(owner, request)
                await db.commit()
                return 201
            except BaseAPIException as error:
                await db.rollback()
                return error.status_code

    assert sorted(await asyncio.gather(*(create(request) for request in requests))) == [201, 409]


async def test_history_pages_have_exact_totals_and_never_hide_the_current_preparation(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    for _ in range(FOCUS_HISTORY_PAGE_SIZE + 1):
        request = await _preparation(async_engine, owner)
        async with AsyncSession(async_engine) as db:
            service = FocusService(db)
            await service.create(owner, request)
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=1, action="start"),
            )
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=2, action="finish"),
            )
            await db.commit()
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        await db.commit()
        first = await service.view(owner)
        second = await service.view(owner, offset=FOCUS_HISTORY_PAGE_SIZE)
        beyond = await service.view(owner, offset=FOCUS_HISTORY_PAGE_SIZE * 2)
        assert (
            first.history_total
            == second.history_total
            == beyond.history_total
            == FOCUS_HISTORY_PAGE_SIZE + 2
        )
        assert len(first.intervals) == FOCUS_HISTORY_PAGE_SIZE and len(second.intervals) == 2
        assert beyond.intervals == []
        assert not {row.id for row in first.intervals} & {row.id for row in second.intervals}
        assert all(
            page.current is not None and page.current.id == request.resource_id
            for page in (first, second, beyond)
        )


async def test_saved_copy_survives_interval_erasure_and_off_switch(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        await db.commit()
        for revision, action in enumerate(("start", "finish", "save", "delete"), start=1):
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=revision, action=action),
            )
            await db.commit()
        monkeypatch.setattr(settings, "focus_enabled", False)
        view = await service.view(owner)
        assert not view.can_create and view.intervals == []
        assert len(view.outcomes) == 1
        assert view.outcomes[0].content.intention == request.content.intention
        await service.remove_outcome(owner, view.outcomes[0].id)
        await db.commit()
        assert (
            await db.scalars(select(FocusOutcome).where(FocusOutcome.user_id == owner))
        ).all() == []


async def test_expiry_uses_original_end_and_stranger_cannot_read_or_change(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    request = await _preparation(async_engine, owner)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        await service.command(
            owner, request.resource_id, FocusCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        row = await db.get(FocusInterval, request.resource_id)
        assert row is not None and row.deadline_at is not None
        row.deadline_at -= timedelta(days=2)
        row.expires_at = row.deadline_at + timedelta(seconds=row.resume_seconds)
        original_expiry = row.expires_at
        await db.commit()
        assert (await service.view(owner)).intervals == []
        await db.commit()
        await db.refresh(row)
        assert row.expires_at == original_expiry and row.content_encrypted is None
        assert (await service.view(stranger)).intervals == []
        with pytest.raises(BaseAPIException) as error:
            await service.command(
                stranger,
                row.id,
                FocusCommand(command_id=uuid4(), revision=row.revision, action="delete"),
            )
        assert error.value.status_code == 404


async def test_save_copies_the_submitted_recap_atomically_and_reports_it_as_kept(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        for revision, action in ((1, "start"), (2, "finish")):
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=revision, action=action),
            )
        words = PrivateContent(
            intention=request.content.intention,
            recap="Draft completed",
            next_step="Add examples",
            self_report="progress",
        )
        command = FocusCommand(command_id=uuid4(), revision=3, action="save", content=words)
        receipt = await service.command(owner, request.resource_id, command)
        await db.commit()
        again = await service.command(owner, request.resource_id, command)
        assert again.replayed and again.result_id == receipt.result_id
        view = await service.view(owner)
        assert view.intervals[0].saved
        assert len(view.outcomes) == 1 and view.outcomes[0].content == words


async def test_prepared_duration_is_editable_but_a_started_deadline_never_moves(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        service = FocusService(db)
        await service.create(owner, request)
        row = await db.get(FocusInterval, request.resource_id)
        assert row is not None
        expiry = row.expires_at
        duration = request.duration_seconds + 60
        change = FocusCommand(
            command_id=uuid4(), revision=1, action="edit", duration_seconds=duration
        )
        await service.command(owner, row.id, change)
        await db.commit()
        assert (await service.command(owner, row.id, change)).replayed
        await db.refresh(row)
        assert (
            row.duration_seconds == duration and row.started_at is None and row.expires_at == expiry
        )
        await service.command(
            owner, row.id, FocusCommand(command_id=uuid4(), revision=2, action="start")
        )
        await db.commit()
        await db.refresh(row)
        assert row.deadline_at is not None and row.started_at is not None
        assert (row.deadline_at - row.started_at).total_seconds() == duration
        with pytest.raises(BaseAPIException) as error:
            await service.command(
                owner,
                row.id,
                FocusCommand(
                    command_id=uuid4(), revision=3, action="edit", duration_seconds=duration + 60
                ),
            )
        assert error.value.status_code == 409


@pytest.mark.parametrize("via_copy", [False, True])
async def test_history_deletion_atomically_removes_session_and_its_saved_recap(
    async_engine: AsyncEngine, owner: UUID, via_copy: bool
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        for revision, action in ((1, "start"), (2, "finish")):
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=revision, action=action),
            )
        saved = await service.command(
            owner, request.resource_id, FocusCommand(command_id=uuid4(), revision=3, action="save")
        )
        await db.commit()
        if via_copy:
            await service.remove_outcome(owner, saved.result_id, delete_interval=True)
        else:
            command = FocusCommand(
                command_id=uuid4(), revision=4, action="delete", delete_saved=True
            )
            await service.command(owner, request.resource_id, command)
            assert (await service.command(owner, request.resource_id, command)).replayed
        await db.commit()
        view = await service.view(owner)
        assert view.intervals == [] and view.outcomes == [] and view.current is None


async def test_cancelling_preparation_frees_the_next_session_without_starting_a_clock(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        await service.command(
            owner,
            request.resource_id,
            FocusCommand(command_id=uuid4(), revision=1, action="discard"),
        )
        await db.commit()
        old = await db.get(FocusInterval, request.resource_id)
        assert old is not None and old.started_at is None and old.content_encrypted is None
    following = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await FocusService(db).create(owner, following)
        await db.commit()
        view = await FocusService(db).view(owner)
        assert view.current is not None and view.current.id == following.resource_id


async def test_pause_is_durable_without_recap_and_two_resumes_spend_remaining_time_once(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _preparation(async_engine, owner)
    pause = FocusCommand(command_id=uuid4(), revision=2, action="pause")
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        await service.command(
            owner, request.resource_id, FocusCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        await service.command(owner, request.resource_id, pause)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        row = await db.get(FocusInterval, request.resource_id)
        assert row is not None and row.phase == "active" and row.paused_at is None
        await FocusService(db).command(owner, request.resource_id, pause)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        view = await service.view(owner)
        current = view.current
        assert current is not None and current.phase == "paused"
        assert (
            current.ended_at is None
            and current.paused_at is not None
            and current.deadline_at is not None
        )
        assert view.outcomes == []
        remaining = current.deadline_at - current.paused_at
        assert (await service.command(owner, request.resource_id, pause)).replayed
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException):
            await FocusService(db).command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=3, action="save"),
            )
        await db.rollback()

    async def resume() -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await FocusService(db).command(
                    owner,
                    request.resource_id,
                    FocusCommand(command_id=uuid4(), revision=3, action="resume"),
                )
                await db.commit()
                return 200
            except BaseAPIException as error:
                await db.rollback()
                return error.status_code

    assert sorted(await asyncio.gather(resume(), resume())) == [200, 409]
    async with AsyncSession(async_engine) as db:
        row = await db.get(FocusInterval, request.resource_id)
        receipt = await db.scalar(
            select(FocusCommandReceipt).where(
                FocusCommandReceipt.resource_id == request.resource_id,
                FocusCommandReceipt.operation == "resume",
            )
        )
        assert row is not None and receipt is not None
        assert row.phase == "active" and row.paused_at is None and row.ended_at is None
        assert row.deadline_at == receipt.issued_at + remaining
        assert row.started_at == current.started_at and row.revision == 4


async def _started_then_paused(engine: AsyncEngine, owner: UUID) -> CreateInterval:
    request = await _preparation(engine, owner)
    async with AsyncSession(engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        for revision, action in ((1, "start"), (2, "pause")):
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(command_id=uuid4(), revision=revision, action=action),
            )
        await db.commit()
    return request


async def test_a_paused_session_waits_beside_a_new_one_and_one_clock_runs_at_a_time(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """Owner rule 2026-11-19: a pause never blocks a new session; the open clock is unique."""
    first = await _started_then_paused(async_engine, owner)
    # A new session is prepared beside the paused one, which stays paused.
    second = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await FocusService(db).create(owner, second)
        await db.commit()
        view = await FocusService(db).view(owner)
        assert view.current is not None and view.current.id == second.resource_id
        paused = await db.get(FocusInterval, first.resource_id)
        assert paused is not None and paused.phase == "paused"
    # The open clock is held: neither a third preparation nor the paused one's resume.
    third = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as refused:
            await FocusService(db).create(owner, third)
        assert refused.value.status_code == 409
        await db.rollback()
        with pytest.raises(BaseAPIException) as refused:
            await FocusService(db).command(
                owner,
                first.resource_id,
                FocusCommand(command_id=uuid4(), revision=3, action="resume"),
            )
        assert refused.value.status_code == 409
        await db.rollback()
    # The new session runs, then pauses: two sessions wait, the last paused shows.
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        for revision, action in ((1, "start"), (2, "pause")):
            await service.command(
                owner,
                second.resource_id,
                FocusCommand(command_id=uuid4(), revision=revision, action=action),
            )
        await db.commit()
        view = await service.view(owner)
        assert view.current is not None and view.current.id == second.resource_id
    # The clock is free again: the first session resumes where it stopped.
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.command(
            owner,
            first.resource_id,
            FocusCommand(command_id=uuid4(), revision=3, action="resume"),
        )
        await db.commit()
        view = await service.view(owner)
        assert view.current is not None and view.current.id == first.resource_id
        assert view.current.phase == "active"
        waiting = await db.get(FocusInterval, second.resource_id)
        assert waiting is not None and waiting.phase == "paused"


async def test_the_database_holds_one_open_clock_per_account(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """Below the service, the index refuses a second prepared or running session."""
    first = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await FocusService(db).create(owner, first)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        clone = await db.get(FocusInterval, first.resource_id)
        assert clone is not None
        db.expunge(clone)
        make_transient(clone)
        clone.id = uuid4()
        db.add(clone)
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()


@pytest.mark.parametrize("action", ["finish", "delete"])
async def test_paused_session_can_finish_or_be_deleted_with_capability_off(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    request = await _preparation(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        await service.create(owner, request)
        await service.command(
            owner, request.resource_id, FocusCommand(command_id=uuid4(), revision=1, action="start")
        )
        await service.command(
            owner, request.resource_id, FocusCommand(command_id=uuid4(), revision=2, action="pause")
        )
        await db.commit()
        monkeypatch.setattr(settings, "focus_enabled", False)
        command = FocusCommand.model_validate(
            {"command_id": uuid4(), "revision": 3, "action": action}
        )
        await service.command(owner, request.resource_id, command)
        await db.commit()
        view = await service.view(owner)
        assert view.current is None and view.outcomes == []
        if action == "finish":
            assert view.intervals[0].phase == "stopped" and view.intervals[0].ended_at is not None
        else:
            assert view.intervals == []
