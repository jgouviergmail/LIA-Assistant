"""Real SQL proves explicit lineage, unique history entries and individual erasure."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_HISTORY_PAGE_SIZE
from src.core.exceptions import BaseAPIException
from src.domains.focus.grants import fingerprint
from src.domains.focus.models import FocusCommandReceipt, FocusInterval, FocusOutcome
from src.domains.focus.schemas import (
    CreateInterval,
    FocusCommand,
    PrivateContent,
    ResumeSource,
    UpdateOutcome,
)
from src.domains.focus.service import FocusService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_saved_duration_excludes_pause_and_survives_source_deletion_and_edits(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    instant = now

    async def clock(db: AsyncSession) -> datetime:
        return instant

    monkeypatch.setattr("src.domains.focus.service.database_now", clock)
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        request = await _request(db, owner, "Measured session")
        await service.create(owner, request)
        for revision, (action, offset) in enumerate(
            (("start", 0), ("pause", 180), ("resume", 3780), ("finish", 3900)), start=1
        ):
            instant = now + timedelta(seconds=offset)
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(
                    command_id=uuid4(),
                    revision=revision,
                    action=action,
                ),
            )
            await db.commit()
        result = await service.command(
            owner,
            request.resource_id,
            FocusCommand(
                command_id=uuid4(),
                revision=5,
                action="save",
            ),
        )
        await db.commit()
        view = await service.view(owner)
        measured = view.outcomes[0].duration
        assert measured is not None and measured.elapsed_seconds == 300
        assert measured.planned_seconds == request.duration_seconds
        await service.update_outcome(
            owner,
            result.result_id,
            UpdateOutcome(
                revision=1,
                content=PrivateContent(intention="Measured session", recap="Updated"),
            ),
        )
        source = await db.get(FocusInterval, request.resource_id)
        assert source is not None
        await db.delete(source)
        await db.commit()
        db.expire_all()
        saved = (await service.view(owner)).outcomes[0]
        assert saved.interval_id is None and saved.duration == measured
        assert saved.content.recap == "Updated"


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """Create one real account in the disposable database and enable deterministic Focus."""
    monkeypatch.setattr(settings, "focus_enabled", True)
    return await commit_owner(async_engine, committed_user_ids)


async def _request(
    db: AsyncSession, owner: UUID, title: str, source: ResumeSource | None = None
) -> CreateInterval:
    """Obtain a native grant for one explicit creation."""
    grant = await FocusService(db).grant(owner)
    return CreateInterval(
        command_id=uuid4(),
        resource_id=grant.resource_id,
        grant=grant.grant,
        content=PrivateContent(intention=title),
        resume_from=source,
    )


async def _keep(db: AsyncSession, owner: UUID, request: CreateInterval) -> UUID:
    """Finish and keep one interval through its real revisioned commands."""
    service = FocusService(db)
    await service.create(owner, request)
    for revision, action in ((1, "start"), (2, "finish")):
        await service.command(
            owner,
            request.resource_id,
            FocusCommand(
                command_id=uuid4(),
                revision=revision,
                action=action,
            ),
        )
    kept = await service.command(
        owner,
        request.resource_id,
        FocusCommand(
            command_id=uuid4(),
            revision=3,
            action="save",
            content=PrivateContent(
                intention=request.content.intention,
                recap="My progress",
                next_step="Choose examples",
                self_report="progress",
            ),
        ),
    )
    await db.flush()
    return kept.result_id


async def test_explicit_step_keeps_its_title_after_individual_source_erasure(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        root = await _request(db, owner, "Prepare my report")
        outcome_id = await _keep(db, owner, root)
        source = ResumeSource(kind="outcome", id=outcome_id, revision=1)
        continuation = await _request(db, owner, "Choose examples", source)
        child_outcome = await _keep(db, owner, continuation)
        await db.commit()
        await FocusService(db).remove_outcome(owner, outcome_id, delete_interval=True)
        await db.commit()
        view = await FocusService(db).view(owner)
        assert view.history_total == 1
        assert len(view.outcomes) == 1 and view.outcomes[0].id == child_outcome
        assert view.outcomes[0].session.id == root.resource_id
        assert view.outcomes[0].session.title == "Prepare my report"
        assert view.outcomes[0].content.intention == "Choose examples"
        replay = await FocusService(db).create(owner, continuation)
        assert replay.replayed and replay.resource_id == continuation.resource_id
        stored = await db.get(FocusOutcome, child_outcome)
        assert stored is not None and "Prepare my report" not in stored.content_encrypted
        # Equal words alone never merge independent sessions.
        independent = await _request(db, owner, "Prepare my report")
        await FocusService(db).create(owner, independent)
        current = (await FocusService(db).view(owner)).current
        assert current is not None and current.session.id == independent.resource_id
        assert current.session.id != root.resource_id


async def test_continuation_refuses_foreign_stale_and_erased_sources(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        root = await _request(db, owner, "Private title")
        outcome_id = await _keep(db, owner, root)
        await db.commit()
    for actor, revision, expected in ((stranger, 1, 404), (owner, 2, 409)):
        async with AsyncSession(async_engine) as db:
            request = await _request(
                db, actor, "Next", ResumeSource(kind="outcome", id=outcome_id, revision=revision)
            )
            with pytest.raises(BaseAPIException) as error:
                await FocusService(db).create(actor, request)
            assert error.value.status_code == expected
            await db.rollback()
    async with AsyncSession(async_engine) as db:
        await FocusService(db).remove_outcome(owner, outcome_id, delete_interval=True)
        await db.commit()
        request = await _request(
            db, owner, "Next", ResumeSource(kind="interval", id=root.resource_id, revision=5)
        )
        with pytest.raises(BaseAPIException) as error:
            await FocusService(db).create(owner, request)
        assert error.value.status_code == 404


async def test_saved_and_transient_history_is_one_exact_page_after_source_expiry(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        for index in range(FOCUS_HISTORY_PAGE_SIZE + 1):
            request = await _request(db, owner, f"Session {index}")
            await _keep(db, owner, request)
        first_interval = await db.scalar(
            select(FocusInterval)
            .where(FocusInterval.user_id == owner)
            .order_by(FocusInterval.created_at)
        )
        assert first_interval is not None
        first_interval.expires_at = first_interval.created_at - timedelta(seconds=1)
        await db.commit()
        first = await FocusService(db).view(owner)
        second = await FocusService(db).view(owner, offset=FOCUS_HISTORY_PAGE_SIZE)
        beyond = await FocusService(db).view(owner, offset=FOCUS_HISTORY_PAGE_SIZE * 2)
        assert (
            first.history_total
            == second.history_total
            == beyond.history_total
            == FOCUS_HISTORY_PAGE_SIZE + 1
        )
        assert len(first.outcomes) == FOCUS_HISTORY_PAGE_SIZE and len(second.outcomes) == 1
        assert not {row.id for row in first.outcomes} & {row.id for row in second.outcomes}
        assert beyond.outcomes == [] and beyond.intervals == []
        assert second.outcomes[0].content.intention == "Session 0"
        assert second.intervals == []  # The retained copy survives its expired source.


async def test_discarded_preparation_cannot_be_recreated_by_an_edit(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        request = await _request(db, owner, "Cancelled title")
        service = FocusService(db)
        await service.create(owner, request)
        await service.command(
            owner,
            request.resource_id,
            FocusCommand(command_id=uuid4(), revision=1, action="discard"),
        )
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await service.command(
                owner,
                request.resource_id,
                FocusCommand(
                    command_id=uuid4(), revision=2, action="edit", content=request.content
                ),
            )
        assert error.value.status_code == 410
        await db.rollback()
        row = await db.get(FocusInterval, request.resource_id)
        assert row is not None and row.content_encrypted is None and row.phase == "discarded"


async def test_legacy_creation_receipt_still_replays_after_lineage_is_added(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        request = await _request(db, owner, "Existing session")
        await FocusService(db).create(owner, request)
        receipt = await db.scalar(
            select(FocusCommandReceipt).where(FocusCommandReceipt.command_id == request.command_id)
        )
        assert receipt is not None
        assert receipt.digest == fingerprint(request.model_dump_json(exclude={"resume_from"}))
        await db.commit()
        assert (await FocusService(db).create(owner, request)).replayed
