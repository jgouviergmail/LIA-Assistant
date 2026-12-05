"""File work left by a dead worker is freed by whoever needs it (ADR-378 amendment 2026-12-04).

On real PostgreSQL. Each file claim is made through the production code, as the worker
``boot`` makes it, while that boot holds its liveness lock; leaving ``living`` ends its
session, as a SIGKILL does. The account's erasure frees what dead boots left of the
account — an upload being written, a writer of its directory, a RAG path — and a RAG
cleanup frees, in its own spaces, the paths it waits for.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.orphan_work import OrphanWork
from src.domains.attachments import file_repository as attachment_files
from src.domains.attachments.file_contracts import UploadMetadata
from src.domains.attachments.file_repository import AttachmentFileRepository
from src.domains.attachments.models import Attachment, AttachmentStatus
from src.domains.rag_spaces import file_lifecycle
from src.domains.rag_spaces import file_repository as rag_files
from src.domains.rag_spaces.file_lifecycle import cleanup_retired_files
from src.domains.rag_spaces.file_models import RAGFileIntent, RAGFileStatus
from src.domains.rag_spaces.file_repository import RAGFileRepository
from src.domains.users import file_writers
from src.domains.users.account_cleanup import refuse_account_writers
from src.domains.users.file_writer_models import AccountFileWriter
from src.infrastructure import account_cleanup_runtime
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_UPLOAD = UploadMetadata("Fixture.png", "image/png", "image", ".png")


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch, async_engine: AsyncEngine, tmp_path: Path) -> None:
    """Recovery on, its sessions on the test database, RAG files under a scratch root."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    for module in (account_cleanup_runtime, file_lifecycle):
        monkeypatch.setattr(module, "get_db_context", session)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))


async def write_as(
    engine: AsyncEngine, owner: UUID, boot: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``boot`` starts writing the account's directory and never joins: its start committed."""
    with monkeypatch.context() as patch:
        patch.setattr(file_writers, "WORKER_BOOT_ID", boot)
        await file_writers._start(async_sessionmaker(engine), owner, uuid4())


async def upload_as(
    engine: AsyncEngine, owner: UUID, boot: UUID, monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """``boot`` claims an upload of the account and never publishes it."""
    with monkeypatch.context() as patch:
        patch.setattr(attachment_files, "WORKER_BOOT_ID", boot)
        async with AsyncSession(engine) as db:
            ticket = await AttachmentFileRepository(db).stage_upload(owner, _UPLOAD, None)
            await db.commit()
    return ticket.attachment_id


async def reserve_path_as(
    engine: AsyncEngine, owner: UUID, space: UUID, boot: UUID, monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """``boot`` reserves a RAG path to write and never publishes or abandons it."""
    with monkeypatch.context() as patch:
        patch.setattr(rag_files, "WORKER_BOOT_ID", boot)
        async with AsyncSession(engine) as db:
            ticket = await RAGFileRepository(db).reserve(owner, space, f"{uuid4().hex}.pdf")
            await db.commit()
    return ticket.id


async def claim_removal_as(
    engine: AsyncEngine, owner: UUID, space: UUID, boot: UUID, monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """A retired path whose removal ``boot`` claims and never settles."""
    async with AsyncSession(engine) as db:
        retired = await RAGFileRepository(db).retire(owner, space, f"{uuid4().hex}.pdf", None)
        await db.commit()
    with monkeypatch.context() as patch:
        patch.setattr(rag_files, "WORKER_BOOT_ID", boot)
        async with AsyncSession(engine) as db:
            ticket = await RAGFileRepository(db).claim_removal(only_ids=(retired,))
            await db.commit()
    assert ticket is not None and ticket.id == retired
    return retired


async def writers_of(engine: AsyncEngine, owner: UUID) -> set[tuple[UUID, bool]]:
    async with AsyncSession(engine) as db:
        rows = await db.execute(
            select(AccountFileWriter.worker_id, AccountFileWriter.liveness_attested).where(
                AccountFileWriter.user_id == owner
            )
        )
    return {(row.worker_id, row.liveness_attested) for row in rows}


async def upload(engine: AsyncEngine, identity: UUID) -> Attachment:
    async with AsyncSession(engine) as db:
        row = await db.get(Attachment, identity)
    assert row is not None
    return row


async def path(engine: AsyncEngine, identity: UUID) -> RAGFileIntent:
    async with AsyncSession(engine) as db:
        row = await db.get(RAGFileIntent, identity)
    assert row is not None
    return row


async def owner_of_path(engine: AsyncEngine, identity: UUID) -> UUID | None:
    """Who owns the path now; None once nobody does, or once it is gone."""
    async with AsyncSession(engine) as db:
        row = await db.get(RAGFileIntent, identity)
    return row.worker_id if row is not None else None


def recovered() -> float:
    return float(lia_orphan_work_recovered_total.labels(work=OrphanWork.FILE_WRITES)._value.get())


async def test_each_file_claim_is_attested_only_while_its_boot_holds_its_lock(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    space, unheld, held = uuid4(), uuid4(), uuid4()
    await write_as(async_engine, owner, unheld, monkeypatch)
    unheld_upload = await upload_as(async_engine, owner, unheld, monkeypatch)
    unheld_path = await reserve_path_as(async_engine, owner, space, unheld, monkeypatch)
    async with living(database_url_of(async_engine), held):
        await write_as(async_engine, owner, held, monkeypatch)
        held_upload = await upload_as(async_engine, owner, held, monkeypatch)
        held_path = await reserve_path_as(async_engine, owner, space, held, monkeypatch)
        held_removal = await claim_removal_as(async_engine, owner, space, held, monkeypatch)

    assert await writers_of(async_engine, owner) == {(unheld, False), (held, True)}
    assert not (await upload(async_engine, unheld_upload)).io_liveness_attested
    assert (await upload(async_engine, held_upload)).io_liveness_attested
    assert not (await path(async_engine, unheld_path)).liveness_attested
    assert (await path(async_engine, held_path)).liveness_attested
    assert (await path(async_engine, held_removal)).liveness_attested


@pytest.mark.usefixtures("attester")
async def test_an_erasure_frees_the_file_work_dead_boots_left_of_the_account_alone(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    neighbour = await commit_owner(async_engine, committed_user_ids)
    space, dead, unattested, peer = uuid4(), uuid4(), uuid4(), uuid4()
    async with living(database_url_of(async_engine), dead):
        await write_as(async_engine, owner, dead, monkeypatch)
        await write_as(async_engine, neighbour, dead, monkeypatch)
        stuck_upload = await upload_as(async_engine, owner, dead, monkeypatch)
        stuck_path = await reserve_path_as(async_engine, owner, space, dead, monkeypatch)
    await write_as(async_engine, owner, unattested, monkeypatch)
    before = recovered()
    async with living(database_url_of(async_engine), peer):
        await write_as(async_engine, owner, peer, monkeypatch)
        living_upload = await upload_as(async_engine, owner, peer, monkeypatch)
        living_path = await reserve_path_as(async_engine, owner, space, peer, monkeypatch)

        assert await account_cleanup_runtime.release_dead_file_work(owner) == 3

        assert await writers_of(async_engine, owner) == {(unattested, False), (peer, True)}
        kept = await upload(async_engine, living_upload)
        assert (kept.status, kept.io_worker_id) == (AttachmentStatus.UPLOADED, peer)
        assert await owner_of_path(async_engine, living_path) == peer
    assert await writers_of(async_engine, neighbour) == {(dead, True)}
    released = await upload(async_engine, stuck_upload)
    assert (released.status, released.io_worker_id) == (AttachmentStatus.DELETING, None)
    retired = await path(async_engine, stuck_path)
    assert (retired.status, retired.worker_id) == (RAGFileStatus.RETIRED, None)
    assert recovered() == before + 3


@pytest.mark.usefixtures("attester")
async def test_the_erasure_is_no_longer_held_back_by_a_dead_writer(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    dead = uuid4()
    async with living(database_url_of(async_engine), dead):
        await write_as(async_engine, owner, dead, monkeypatch)
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException):
            await refuse_account_writers(db, owner)
    assert await account_cleanup_runtime.release_dead_file_work(owner) == 1
    async with AsyncSession(async_engine) as db:
        await refuse_account_writers(db, owner)


@pytest.mark.usefixtures("attester")
async def test_a_removal_a_dead_boot_claimed_is_taken_up_by_the_next_cleanup(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    dead = uuid4()
    async with living(database_url_of(async_engine), dead):
        stuck = await claim_removal_as(async_engine, owner, uuid4(), dead, monkeypatch)
    assert await owner_of_path(async_engine, stuck) == dead

    await cleanup_retired_files(only_ids=(stuck,))

    assert await owner_of_path(async_engine, stuck) != dead


@pytest.mark.usefixtures("attester")
async def test_a_cleanup_frees_dead_paths_in_its_own_spaces_and_the_sweep_everywhere(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    asked, elsewhere, dead = uuid4(), uuid4(), uuid4()
    async with AsyncSession(async_engine) as db:
        retirement = await RAGFileRepository(db).retire(owner, asked, "old.pdf", None)
        await db.commit()
    async with living(database_url_of(async_engine), dead):
        in_scope = await reserve_path_as(async_engine, owner, asked, dead, monkeypatch)
        out_of_scope = await reserve_path_as(async_engine, owner, elsewhere, dead, monkeypatch)

    assert await file_lifecycle.release_dead_file_effects(only_ids=(retirement,)) == 1
    assert await owner_of_path(async_engine, in_scope) is None
    assert await owner_of_path(async_engine, out_of_scope) == dead

    assert await file_lifecycle.release_dead_file_effects(only_ids=None) == 1
    assert await owner_of_path(async_engine, out_of_scope) is None


@pytest.mark.usefixtures("attester")
async def test_switched_off_nothing_is_freed(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    dead = uuid4()
    async with living(database_url_of(async_engine), dead):
        await write_as(async_engine, owner, dead, monkeypatch)
        stuck = await claim_removal_as(async_engine, owner, uuid4(), dead, monkeypatch)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)

    assert await account_cleanup_runtime.release_dead_file_work(owner) == 0
    await cleanup_retired_files(only_ids=(stuck,))

    assert await writers_of(async_engine, owner) == {(dead, True)}
    assert await owner_of_path(async_engine, stuck) == dead
