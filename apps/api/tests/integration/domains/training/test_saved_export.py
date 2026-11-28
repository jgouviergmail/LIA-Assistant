"""Native account archives preserve chosen words without extending transient content lifetime."""

import json
import zipfile
from collections.abc import AsyncGenerator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceNotFoundError
from src.domains.account_export import builder, executor
from src.domains.account_export.downloads import read_owned_archive
from src.domains.account_export.models import AccountExportJob
from src.domains.training.saved import TrainingSaved
from src.domains.training.saved_schemas import UpdateSavedOutcome
from src.domains.training.schemas import RevisionCommand
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.training.test_saved_outcomes import _review, _selection

pytestmark = pytest.mark.integration


async def _job(engine: AsyncEngine, owner: UUID) -> UUID:
    """Create a real running archive job after its source has been committed."""
    identity = uuid4()
    async with AsyncSession(engine) as db:
        db.add(AccountExportJob(id=identity, user_id=owner, status="running"))
        await db.commit()
    return identity


async def test_mixed_archive_is_readable_bounded_and_revoked_then_saved_only_archive_is_independent(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    # This test is about a deadline: the deployment promises one (0, the default, keeps
    # a rehearsal until its owner deletes it — see test_training_kept_until_deleted.py).
    monkeypatch.setattr(settings, "training_retention_seconds", 3600)
    monkeypatch.setattr(settings, "exports_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    source = await _review(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await TrainingSaved(db).save(owner, source.id, _selection(source))
        await db.commit()
    identity = await _job(async_engine, owner)
    archive, size = await builder.build_export_archive(owner, identity)
    with zipfile.ZipFile(archive) as zipped:
        transient = json.loads(zipped.read("data/training_payloads.json"))
        retained = json.loads(zipped.read("data/training_saved_outcomes.json"))
        assert "UNSELECTED DOCUMENT FACT" in transient[0]["content_encrypted"]
        assert "Friday" in retained[0]["content_encrypted"]
        assert "UNSELECTED" not in retained[0]["content_encrypted"]
    assert await executor._finish_job(identity, "done", str(archive), size)
    async with AsyncSession(async_engine) as db:
        job = await db.get(AccountExportJob, identity)
        assert job is not None and job.expires_at == source.expires_at
        await TrainingService(db).delete(
            owner, source.id, RevisionCommand(command_id=uuid4(), revision=source.revision)
        )
        await db.commit()
        await db.refresh(job)
        assert job.status == "expired"
        with pytest.raises(ResourceNotFoundError):
            await read_owned_archive(db, owner, identity)
    fresh = await _job(async_engine, owner)
    archive, size = await builder.build_export_archive(owner, fresh)
    assert await executor._finish_job(fresh, "done", str(archive), size)
    async with AsyncSession(async_engine) as db:
        job = await db.get(AccountExportJob, fresh)
        assert job is not None and job.expires_at is not None and job.expires_at > source.expires_at
    with zipfile.ZipFile(archive) as zipped:
        assert json.loads(zipped.read("data/training_payloads.json")) == []
        assert len(json.loads(zipped.read("data/training_saved_outcomes.json"))) == 1


async def test_retained_edit_during_build_revokes_already_read_words_before_publication(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "exports_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    source = await _review(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        result = await TrainingSaved(db).save(owner, source.id, _selection(source))
        await db.commit()
    identity = await _job(async_engine, owner)
    original = builder._iter_table_rows

    async def change_after_read(table: str, account: UUID) -> AsyncGenerator[dict[str, object]]:
        async for row in original(table, account):
            yield row
        if table == "training_saved_outcomes":
            async with AsyncSession(async_engine) as db:
                await TrainingSaved(db).edit(
                    owner,
                    result.resource_id,
                    UpdateSavedOutcome(command_id=uuid4(), revision=1, wording="Only this now"),
                )
                await db.commit()

    monkeypatch.setattr(builder, "_iter_table_rows", change_after_read)
    with pytest.raises(builder.ExportInvalidatedError):
        await builder.build_export_archive(owner, identity)
    assert not list(tmp_path.rglob("*.zip"))
    assert not await executor._finish_job(identity, "done", "unpublished.zip", 1)
