"""An account's files leave from EVERY per-account storage root the registry declares.

The deletion listed five roots by hand and forgot the account exports: their
rows cascade with the user and the sweep reads rows only, so a deleted
account's complete archive stayed on disk (found 2026-11-19). The purge now
reads ``src/core/storage_roots.py``: a root declared per-account is purged, one
count each, and a new one cannot be forgotten.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from src.core.config import settings
from src.core.storage_roots import per_account_roots
from src.domains.users.account_files import purge_account_files

pytestmark = pytest.mark.unit


@pytest.fixture
def roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Path]:
    """Every per-account root on a disposable directory, keyed by its purge count."""
    located: dict[str, Path] = {}
    for root in per_account_roots():
        base = tmp_path / root.setting
        base.mkdir()
        monkeypatch.setattr(settings, root.setting, str(base))
        assert root.purge_count_key is not None
        located[root.purge_count_key] = base
    return located


async def test_every_per_account_root_is_purged(roots: dict[str, Path]) -> None:
    owner = uuid.uuid4()
    for base in roots.values():
        (base / str(owner) / "nested").mkdir(parents=True)
        (base / str(owner) / "nested" / "file.bin").write_bytes(b"x")

    counts = await purge_account_files(owner)

    assert counts == dict.fromkeys(roots, 1)
    assert not any((base / str(owner)).exists() for base in roots.values())


async def test_the_exports_are_among_them(roots: dict[str, Path]) -> None:
    assert "export_files" in roots


async def test_another_account_is_untouched(roots: dict[str, Path]) -> None:
    owner, neighbour = uuid.uuid4(), uuid.uuid4()
    for base in roots.values():
        (base / str(neighbour)).mkdir()
        (base / str(neighbour) / "keep.txt").write_text("keep", encoding="utf-8")

    counts = await purge_account_files(owner)

    assert counts == dict.fromkeys(roots, 0)
    assert all((base / str(neighbour) / "keep.txt").is_file() for base in roots.values())
