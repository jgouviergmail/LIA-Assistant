"""Real SQL proves producer ownership, retained privacy and no replayed dispatch."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request

from src.core.config import settings
from src.core.constants import FOCUS_COACH_HTTP_CEILING_SECONDS
from src.core.exceptions import BaseAPIException
from src.domains.account_export.models import AccountExportJob
from src.domains.focus import coach_router
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_reads import read_attempt
from src.domains.focus.attempt_schemas import CoachAnswer, CoachRequest
from src.domains.focus.attempts import FocusAttempts
from src.domains.focus.coach_config import coach_config, http_wait_seconds
from src.domains.focus.context import selected_ticket
from src.domains.focus.export import focus_export_query
from src.domains.focus.models import FocusOutcome
from src.domains.focus.recovery import close_stopped_worker
from src.domains.focus.schemas import CreateInterval, FocusCommand, PrivateContent
from src.domains.focus.service import FocusService
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.service import write_setting
from src.domains.users.models import AdminAuditLog, User
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.service import WorkboardService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def prepared(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[tuple[UUID, UUID]]:
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "focus_coaching_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        grant = await FocusService(db).grant(owner)
        await FocusService(db).create(
            owner,
            CreateInterval(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                content=PrivateContent(intention="Fictional task"),
            ),
        )
        await db.commit()
    monkeypatch.setattr("src.domains.system_settings.service.invalidate_setting_cache", AsyncMock())
    try:
        yield owner, grant.resource_id
    finally:
        async with AsyncSession(async_engine) as db:
            await db.execute(delete(FocusExecution).where(FocusExecution.user_id == owner))
            await db.execute(
                delete(SystemSetting).where(
                    SystemSetting.key == SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED
                )
            )
            await db.execute(delete(AdminAuditLog).where(AdminAuditLog.admin_user_id == owner))
            await db.commit()


def request() -> CoachRequest:
    return CoachRequest(
        command_id=uuid4(),
        revision=1,
        purpose="prepare",
        selected_text="Fictional task",
        consent=True,
    )


async def test_cancel_withdraws_context_and_hosted_export_without_releasing_capacity(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID]
) -> None:
    owner, interval = prepared
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        identity, reservation = await FocusAttempts(db).reserve(owner, interval, request())
        assert reservation is not None
        archive = AccountExportJob(
            user_id=owner, status="done", expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
        db.add(archive)
        await db.commit()
        await FocusAttempts(db).cancel(owner, identity)
        await db.commit()
        payload = await db.get(FocusAttempt, identity)
        execution = await db.get(FocusExecution, identity)
        await db.refresh(archive)
        assert (
            payload is not None
            and payload.input_encrypted is None
            and payload.result_encrypted is None
        )
        assert execution is not None and execution.closed_at is None
        assert archive.status == "expired"
        with pytest.raises(BaseAPIException):
            await FocusAttempts(db).claim_dispatch(reservation)


async def test_exact_worker_attestation_closes_unknown_execution_and_never_replays_it(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID]
) -> None:
    owner, interval = prepared
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        command = request()
        identity, reservation = await FocusAttempts(db).reserve(owner, interval, command)
        assert reservation is not None
        await FocusAttempts(db).claim_dispatch(reservation)
        await db.commit()
        execution = await db.get(FocusExecution, identity)
        assert execution is not None
        worker = execution.worker_boot_id
        with pytest.raises(ValueError, match="attestation"):
            await close_stopped_worker(db, worker, uuid4())
        assert execution.closed_at is None
        assert await close_stopped_worker(db, worker, worker) == 1
        await db.commit()
        assert execution.closed_at is not None and execution.outcome == "unknown"
        assert execution.usage_state == "unavailable"
        assert await FocusAttempts(db).reserve(owner, interval, command) == (identity, None)
        assert not await FocusAttempts(db).publish(
            reservation, CoachAnswer(suggestion="late", next_step="late")
        )
        assert await close_stopped_worker(db, worker, worker) == 0


async def test_native_source_deletion_erases_derived_attempt_and_export_but_keeps_explicit_copy(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, interval = prepared
    monkeypatch.setattr(settings, "workboard_enabled", True)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        actor = await db.get(User, owner)
        assert actor is not None
        ticket = WorkboardTicket(
            owner_user_id=owner, title="Fictional source", description="Selected content"
        )
        db.add(ticket)
        await db.commit()
        preview = await selected_ticket(db, owner, ticket.id)
        await db.commit()
        await FocusService(db).command(
            owner, interval, FocusCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        identity, reservation = await FocusAttempts(db).reserve(
            owner,
            interval,
            request().model_copy(
                update={
                    "revision": 2,
                    "purpose": "help",
                    "ticket_id": ticket.id,
                    "ticket_digest": preview.digest,
                }
            ),
        )
        assert reservation is not None
        await db.commit()
        await FocusAttempts(db).claim_dispatch(reservation)
        await db.commit()
        answer = CoachAnswer(
            suggestion="A fictional source-derived suggestion", next_step="Read one page"
        )
        assert await FocusAttempts(db).publish(reservation, answer)
        await FocusAttempts(db).close(
            reservation, outcome="answered", usage_state="available", decision_available=False
        )
        await db.commit()
        await FocusService(db).command(
            owner, interval, FocusCommand(command_id=uuid4(), revision=2, action="finish")
        )
        await db.commit()
        saved = await FocusService(db).command(
            owner,
            interval,
            FocusCommand(command_id=uuid4(), revision=3, action="save", coach_attempt_id=identity),
        )
        archive = AccountExportJob(
            user_id=owner, status="done", expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
        db.add(archive)
        await db.commit()
        assert (await read_attempt(db, owner, identity)).answer == answer
        await db.commit()
        assert await WorkboardService(db).delete(actor, ticket.id) == 1
        await db.commit()
        archive_id = archive.id
        db.expire_all()
        assert (await read_attempt(db, owner, identity)).answer is None
        assert (await db.execute(focus_export_query("focus_attempts", owner))).all() == []
        copy = await db.get(FocusOutcome, saved.result_id)
        assert copy is not None and copy.coach_encrypted is not None
        current_archive = await db.get(AccountExportJob, archive_id)
        assert current_archive is not None and current_archive.status == "expired"


async def test_lost_ack_replay_never_returns_another_producer(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID]
) -> None:
    owner, interval = prepared
    payload = request()
    async with AsyncSession(async_engine) as db:
        identity, reservation = await FocusAttempts(db).reserve(owner, interval, payload)
        assert reservation is not None
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert await FocusAttempts(db).reserve(owner, interval, payload) == (identity, None)
        with pytest.raises(BaseAPIException):
            await FocusAttempts(db).reserve(owner, interval, request())
    async with AsyncSession(async_engine) as db:
        await FocusAttempts(db).claim_dispatch(reservation)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException):
            await FocusAttempts(db).claim_dispatch(reservation)
        await db.rollback()
        await FocusAttempts(db).close(
            reservation, outcome="failed", usage_state="unavailable", decision_available=False
        )
        await db.commit()


async def test_erasure_revokes_payload_but_never_frees_unjoined_producer(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID]
) -> None:
    owner, interval = prepared
    async with AsyncSession(async_engine) as db:
        identity, reservation = await FocusAttempts(db).reserve(owner, interval, request())
        assert reservation is not None
        await db.commit()
        await FocusService(db).command(
            owner, interval, FocusCommand(command_id=uuid4(), revision=1, action="delete")
        )
        await db.commit()
        execution = await db.get(FocusExecution, identity)
        payload = await db.get(FocusAttempt, identity)
        assert (
            execution is not None
            and execution.closed_at is None
            and execution.revoked_at is not None
        )
        assert payload is not None and payload.input_encrypted is None
        assert not await FocusAttempts(db).publish(
            reservation, CoachAnswer(suggestion="Late", next_step="No")
        )
        await FocusAttempts(db).close(
            reservation, outcome="revoked", usage_state="unavailable", decision_available=False
        )
        await db.commit()


async def test_off_on_rejects_old_permission_but_retained_answer_stays_readable(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, interval = prepared
    async with AsyncSession(async_engine) as db:
        identity, reservation = await FocusAttempts(db).reserve(owner, interval, request())
        assert reservation is not None
        await db.commit()
        await FocusAttempts(db).claim_dispatch(reservation)
        answer = CoachAnswer(suggestion="One step", next_step="Begin")
        assert await FocusAttempts(db).publish(reservation, answer)
        await FocusAttempts(db).close(
            reservation, outcome="answered", usage_state="unavailable", decision_available=False
        )
        await db.commit()
        monkeypatch.setattr(settings, "focus_coaching_enabled", False)
        assert (await read_attempt(db, owner, identity)).answer == answer
        monkeypatch.setattr(settings, "focus_coaching_enabled", True)
        other, pending = await FocusAttempts(db).reserve(owner, interval, request())
        assert pending is not None
        await db.commit()
    async with AsyncSession(async_engine) as db:
        await write_setting(
            db,
            SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED,
            False,
            action="test_focus_policy",
            admin_user_id=owner,
            request=Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)}),
            change_reason=None,
        )
        await db.commit()
        await write_setting(
            db,
            SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED,
            True,
            action="test_focus_policy",
            admin_user_id=owner,
            request=Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)}),
            change_reason=None,
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException):
            await FocusAttempts(db).claim_dispatch(pending)
        await db.rollback()
        await FocusAttempts(db).close(
            pending, outcome="not_sent", usage_state="not_sent", decision_available=False
        )
        await db.commit()
        execution = await db.scalar(select(FocusExecution).where(FocusExecution.id == other))
        assert execution is not None and execution.dispatched_at is None


async def test_saving_current_words_revokes_pending_recap_without_freeing_its_capacity(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID]
) -> None:
    owner, interval = prepared
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        service = FocusService(db)
        for revision, action in ((1, "start"), (2, "finish")):
            await service.command(
                owner, interval, FocusCommand(command_id=uuid4(), revision=revision, action=action)
            )
        identity, reservation = await FocusAttempts(db).reserve(
            owner, interval, request().model_copy(update={"revision": 3, "purpose": "recap"})
        )
        assert reservation is not None
        await db.commit()
        await FocusAttempts(db).claim_dispatch(reservation)
        await db.commit()
        words = PrivateContent(intention="Fictional task", recap="New personal observation")
        await service.command(
            owner,
            interval,
            FocusCommand(command_id=uuid4(), revision=3, action="save", content=words),
        )
        await db.commit()
        execution = await db.get(FocusExecution, identity)
        assert (
            execution is not None
            and execution.revoked_at is not None
            and execution.closed_at is None
        )
        assert not await FocusAttempts(db).publish(
            reservation, CoachAnswer(suggestion="Outdated", next_step="No")
        )
        assert (await service.view(owner)).outcomes[0].content == words


async def test_explicit_proposal_copy_enriches_an_existing_recap_without_replacing_personal_words(
    async_engine: AsyncEngine, prepared: tuple[UUID, UUID]
) -> None:
    owner, interval = prepared
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        service = FocusService(db)
        for revision, action in ((1, "start"), (2, "finish")):
            await service.command(
                owner, interval, FocusCommand(command_id=uuid4(), revision=revision, action=action)
            )
        words = PrivateContent(intention="Fictional task", recap="My own recap")
        saved = await service.command(
            owner,
            interval,
            FocusCommand(command_id=uuid4(), revision=3, action="save", content=words),
        )
        await db.commit()
        identity, reservation = await FocusAttempts(db).reserve(
            owner, interval, request().model_copy(update={"revision": 4, "purpose": "recap"})
        )
        assert reservation is not None
        await FocusAttempts(db).claim_dispatch(reservation)
        answer = CoachAnswer(suggestion="Optional proposal", next_step="One further step")
        assert await FocusAttempts(db).publish(reservation, answer)
        await FocusAttempts(db).close(
            reservation, outcome="answered", usage_state="available", decision_available=False
        )
        await db.commit()
        command = FocusCommand(
            command_id=uuid4(), revision=4, action="save", coach_attempt_id=identity
        )
        copied = await service.command(owner, interval, command)
        await db.commit()
        assert copied.result_id == saved.result_id
        view = await service.view(owner)
        assert len(view.outcomes) == 1 and view.outcomes[0].content == words
        assert view.outcomes[0].coach == answer
        assert (await service.command(owner, interval, command)).replayed


@pytest.mark.parametrize("budget", ["missing", "stale", "too_long"])
async def test_route_refuses_inadequate_http_budget_before_committing_or_dispatching(
    async_engine: AsyncEngine,
    prepared: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    budget: str,
) -> None:
    owner, interval = prepared
    snapshot = coach_config()
    wait = http_wait_seconds(snapshot)
    reported = None if budget == "missing" else wait + 1
    if budget == "too_long":
        snapshot = snapshot.model_copy(update={"timeout_seconds": FOCUS_COACH_HTTP_CEILING_SECONDS})
        reported = http_wait_seconds(snapshot)

    @asynccontextmanager
    async def transaction() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db:
            yield db
            await db.commit()

    monkeypatch.setattr(coach_router, "get_db_context", transaction)
    monkeypatch.setattr(coach_router, "coach_config", lambda: snapshot)
    producer = AsyncMock(side_effect=AssertionError("a refused budget cannot dispatch"))
    monkeypatch.setattr(coach_router, "serve_coach", producer)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        actor = await db.get(User, owner)
        assert actor is not None
    with pytest.raises(BaseAPIException) as error:
        await coach_router.request_coach(
            interval,
            request().model_copy(update={"wait_seconds": reported}),
            Request({"type": "http"}),
            actor,
        )
    assert error.value.status_code == 409
    producer.assert_not_called()
    async with transaction() as db:
        assert (
            await db.scalars(select(FocusExecution.id).where(FocusExecution.user_id == owner))
        ).all() == []
