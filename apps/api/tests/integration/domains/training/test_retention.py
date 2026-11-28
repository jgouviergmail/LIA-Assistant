"""Real erasure and native export reads obey creation-based expiry."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.account_export.builder import _table_query
from src.domains.training.models import TrainingAttempt, TrainingCommandReceipt, TrainingPayload
from src.domains.training.repository import lock_owner
from src.domains.training.retention import purge_owner
from src.domains.training.schemas import CreateAttempt, Preparation
from src.domains.training.service import TrainingService
from src.domains.users.account_deletion_service import build_purge_statements
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_native_export_and_cleanup_share_the_original_deadline(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        command = CreateAttempt(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            preparation=Preparation(title="Private", goal="Set a limit"),
        )
        await service.create(owner, command)
        await db.commit()
        for table in ("training_attempts", "training_payloads"):
            rows = (await db.execute(_table_query(table, owner))).mappings().all()
            assert len(rows) == 1 and rows[0]["expires_at"] is not None
        await db.execute(
            update(TrainingAttempt)
            .where(TrainingAttempt.id == grant.resource_id)
            .values(
                created_at=func.clock_timestamp() - timedelta(days=2),
                expires_at=func.clock_timestamp() - timedelta(days=1),
            )
        )
        await db.commit()
        for table in ("training_attempts", "training_payloads"):
            assert (await db.execute(_table_query(table, owner))).all() == []
        await db.rollback()
        now = await lock_owner(db, owner)
        await purge_owner(db, owner, now)
        await db.commit()
        assert await db.get(TrainingPayload, grant.resource_id) is None
        assert await db.get(TrainingAttempt, grant.resource_id) is None
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingCommandReceipt)
                .where(TrainingCommandReceipt.user_id == owner)
            )
            == 1
        )
        assert (await service.create(owner, command)).replayed


async def test_native_account_purge_removes_payloads_attempts_and_replay_receipts(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Private", goal="Say no"),
            ),
        )
        await db.commit()
        statements = build_purge_statements(owner)
        relevant = [
            (name, statement) for name, statement in statements if name.startswith("training_")
        ]
        assert {name for name, _ in relevant} == {
            "training_attempts",
            "training_payloads",
            "training_command_receipts",
            "training_checkpoints",
            "training_lineage",
            "training_saved_outcomes",
            "training_mail_handoffs",
            "training_mail_payloads",
            "training_live_usage",
        }
        for _, statement in relevant:
            await db.execute(statement)
        await db.commit()
        for model in (TrainingAttempt, TrainingPayload, TrainingCommandReceipt):
            assert (
                await db.scalar(
                    select(func.count()).select_from(model).where(model.user_id == owner)
                )
                == 0
            )
