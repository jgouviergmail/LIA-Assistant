"""Run the published recovery command after a real disposable worker has exited."""

import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.account_export.models import AccountExportJob
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _command(environment: dict[str, str], *args: str) -> tuple[int, str]:
    """Join the CLI process and collect its bounded content-free diagnostic output."""
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "scripts.data.recover_focus", *args],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
    )
    return result.returncode, result.stdout.decode("utf-8", errors="replace")


async def test_operator_cli_closes_only_the_stopped_boot_and_withdraws_exports(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], tmp_path: Path
) -> None:
    """CLI composition must work without the web lifespan installing its adapters."""
    owners = [await commit_owner(async_engine, committed_user_ids) for _ in range(2)]
    environment = {
        **os.environ,
        "DATABASE_URL": str(settings.database_url),
        "DATABASE_URL_SYNC": str(settings.database_url).replace("+asyncpg", "+psycopg"),
        "FOCUS_ENABLED": "true",
        "FOCUS_COACHING_ENABLED": "true",
    }
    worker_log = tmp_path / "worker.log"
    # Acquire the child before the next cancellation point. The child inherits
    # its own output handle; the parent's handle closes even if spawning fails.
    with worker_log.open("wb") as output_file:
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "tests.helpers.focus_recovery_worker",
                json.dumps([str(owner) for owner in owners]),
            ],
            env=environment,
            stdout=output_file,
            stderr=subprocess.STDOUT,
        )
    try:
        async with asyncio.timeout(60):
            while True:
                diagnostic = await asyncio.to_thread(worker_log.read_text, encoding="utf-8")
                assert worker.poll() is None, diagnostic
                if "FIXTURE_READY" in diagnostic:
                    break
                await asyncio.sleep(0.05)
        async with AsyncSession(async_engine) as db:
            rows = (
                await db.scalars(select(FocusExecution).where(FocusExecution.user_id.in_(owners)))
            ).all()
            assert len(rows) == 2 and len({row.worker_boot_id for row in rows}) == 1
            boot = str(rows[0].worker_boot_id)
            archive = AccountExportJob(
                user_id=owners[0], status="done", expires_at=datetime.now(UTC) + timedelta(hours=1)
            )
            db.add(archive)
            await db.commit()
        code, output = await _command(environment, "inspect", "--worker", boot)
        assert code == 0 and output.count('"event": "focus_unclosed_execution"') == 2
        worker.kill()
        await asyncio.to_thread(worker.wait, timeout=10)
        assert worker.returncode is not None
        code, _ = await _command(
            environment, "close", "--worker", boot, "--confirm-worker-stopped", str(uuid4())
        )
        assert code == 2
        code, output = await _command(
            environment, "close", "--worker", boot, "--confirm-worker-stopped", boot
        )
        assert code == 0, output
        async with AsyncSession(async_engine) as db:
            rows = (
                await db.scalars(select(FocusExecution).where(FocusExecution.user_id.in_(owners)))
            ).all()
            assert {row.outcome for row in rows} == {"not_sent", "unknown"}
            assert {row.usage_state for row in rows} == {"not_sent", "unavailable"}
            assert all(row.operator_closed and row.closed_at is not None for row in rows)
            payloads = (
                await db.scalars(select(FocusAttempt).where(FocusAttempt.user_id.in_(owners)))
            ).all()
            assert all(
                row.input_encrypted is None and row.result_encrypted is None for row in payloads
            )
            assert (
                await db.scalar(
                    select(AccountExportJob.status).where(AccountExportJob.user_id == owners[0])
                )
                == "expired"
            )
        code, output = await _command(
            environment, "close", "--worker", boot, "--confirm-worker-stopped", boot
        )
        assert code == 0 and '"count": 0' in output
    finally:
        if worker.poll() is None:
            worker.kill()
            await asyncio.to_thread(worker.wait, timeout=10)
