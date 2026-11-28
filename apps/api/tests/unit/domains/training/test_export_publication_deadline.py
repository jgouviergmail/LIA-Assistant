"""Publication rechecks transient expiry after off-loop filesystem work returns."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.domains.account_export.publication import ExportInvalidatedError, publish_archive

pytestmark = pytest.mark.unit


async def test_expiry_while_atomic_rename_waits_withdraws_the_file(tmp_path: Path) -> None:
    """The second DB clock observation is after expiry; no hosted pointer may survive."""
    now = datetime.now(UTC)
    deadline = now + timedelta(seconds=1)
    actor = SimpleNamespace(is_active=True, is_deleted=False, extraction_revision=1)
    job = SimpleNamespace(status="running", file_path=None, expires_at=None)
    db = AsyncMock()
    db.scalar.side_effect = [actor, job]
    before, after = MagicMock(), MagicMock()
    before.scalar_one.return_value = now
    after.scalar_one.return_value = deadline
    db.execute.side_effect = [before, after]
    built, final = tmp_path / "building.zip", tmp_path / "final.zip"
    built.write_bytes(b"PK private content")
    with pytest.raises(ExportInvalidatedError, match="export_content_expired"):
        await publish_archive(db, uuid4(), uuid4(), 1, built, final, content_deadline=deadline)
    assert not built.exists() and not final.exists() and job.file_path is None
    db.flush.assert_not_awaited()
