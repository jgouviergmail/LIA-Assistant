"""A killed file producer leaves durable recoverable work, never anonymous private bytes."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Literal
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from scripts.data.recover_file_writes import _recover
from src.core.config import settings
from src.domains.rag_spaces.models import RAGDocument, RAGSpace
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.infrastructure.scheduler.rag_maintenance import rag_maintenance_tick
from tests.helpers.committed_users import commit_owner
from tests.helpers.rag_crash_writer import CRASH_EXIT

pytestmark = pytest.mark.integration

# The real writer and operator are asyncio subprocesses. The database fixtures use asyncpg.
REQUIRES_ASYNC_SUBPROCESSES = True


async def _operator(command: list[str], environment: dict[str, str]) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "scripts.data.recover_file_writes",
        *command,
        env=environment,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=30)
    finally:
        if process.returncode is None:
            process.kill()
            await process.communicate()
    assert process.returncode is not None
    return process.returncode, (stdout + stderr).decode(errors="replace")


@pytest.mark.parametrize(
    "mode",
    [
        "before_commit",
        "after_queue",
        "upload_before_commit",
        "move_before_commit",
        "restore_before_commit",
    ],
)
async def test_stopped_worker_recovery_removes_only_unpublished_candidate_bytes(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mode: Literal[
        "before_commit",
        "after_queue",
        "upload_before_commit",
        "move_before_commit",
        "restore_before_commit",
    ],
) -> None:
    """The child exits inside the real writer, without finally blocks or graceful shutdown."""
    owner = await commit_owner(async_engine, committed_user_ids)
    storage = tmp_path / "storage"
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(storage))
    async with AsyncSession(async_engine, expire_on_commit=False) as setup:
        space = RAGSpace(user_id=owner, name="Killed writer proof")
        setup.add(space)
        await setup.flush()
        original: RAGDocument | None = None
        if mode in {"after_queue", "move_before_commit", "restore_before_commit"}:
            original = RAGDocument(
                user_id=owner,
                space_id=space.id,
                filename="serving.txt",
                original_filename="Serving.txt",
                source_type="drive",
                file_size=7,
                content_type="text/plain",
                status="ready",
            )
            setup.add(original)
        await setup.commit()
        space_id = space.id
        old_path = stored_file_path(owner, space_id, "serving.txt")
        if original is not None and mode != "restore_before_commit":
            old_path.parent.mkdir(parents=True)
            old_path.write_bytes(b"serving")
        boot_path = tmp_path / "stopped-boot.txt"
        command = [
            sys.executable,
            "-m",
            "tests.helpers.rag_crash_writer",
            "--owner",
            str(owner),
            "--space",
            str(space_id),
            "--storage",
            str(storage),
            "--boot-evidence",
            str(boot_path),
            "--mode",
            mode,
        ]
        if original is not None:
            command.extend(("--original", str(original.id)))
        environment = dict(os.environ)
        environment["DATABASE_URL"] = async_engine.url.render_as_string(hide_password=False)
        process = await asyncio.create_subprocess_exec(
            *command,
            env=environment,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(process.communicate(), timeout=30)
        finally:
            if process.returncode is None:
                process.kill()
                await process.communicate()
        assert process.returncode == CRASH_EXIT, stderr.decode(errors="replace")[-2000:]
        if mode == "restore_before_commit":
            assert not old_path.exists(), "A partially restored original must never be published"
        candidates = set(storage.rglob("*.txt")) - {old_path}
        assert len(candidates) == 1, "The real child must have written an unpublished candidate"
        # Waiting for process exit proves this exact boot and its disk threads stopped.
        boot = UUID(boot_path.read_text(encoding="ascii"))
        if mode == "before_commit":
            code, output = await _operator(["inspect", "--worker", str(boot)], environment)
            assert code == 0, output[-2000:]
            records = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
            report = next(
                row for row in records if row.get("event") == "attachment_writer_recovery_completed"
            )
            assert report["rag_file_count"] == 1
            code, _ = await _operator(["retire", "--worker", str(boot)], environment)
            assert code == 2
            assert (await _recover("inspect", boot)).rag_file_count == 1
            code, output = await _operator(
                ["retire", "--worker", str(boot), "--confirm-worker-stopped", str(boot)],
                environment,
            )
            assert code == 0, output[-2000:]
            assert all(
                path.exists() for path in candidates
            ), "The operator command performs no disk effect"
        else:
            await _recover("retire", boot)
        await rag_maintenance_tick()
        async with AsyncSession(async_engine) as observer:
            published = list(
                await observer.scalars(
                    select(RAGDocument.filename).where(RAGDocument.space_id == space_id)
                )
            )
        assert published == (["serving.txt"] if original is not None else [])
        if original is not None and mode != "restore_before_commit":
            assert old_path.read_bytes() == b"serving"
        assert not any(path.exists() for path in candidates), "Stopped candidates have no recovery"
