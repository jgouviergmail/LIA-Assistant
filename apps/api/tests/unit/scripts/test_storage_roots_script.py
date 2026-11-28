"""The deploy learns the durable roots from the NEW image, on lines it can pick out.

``scripts/deploy/lib/deploy_volume_carry.sh`` keeps only the lines tagged
``STORAGE_ROOT<TAB>``: whatever else the import prints (the logging pipeline
writes JSON to stdout) must never be mistaken for a path, and every durable
root must be there, absolute.
"""

from __future__ import annotations

import pytest

from scripts.storage_roots import LINE_TAG, main
from src.core.storage_roots import durable_roots, storage_root_path

pytestmark = pytest.mark.unit


def test_every_durable_root_is_printed_tagged_and_absolute(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main() == 0

    tagged = [
        line.split("\t", 1)[1]
        for line in capsys.readouterr().out.splitlines()
        if line.startswith(f"{LINE_TAG}\t")
    ]

    assert tagged == [storage_root_path(root).as_posix() for root in durable_roots()]
    assert all(path.startswith("/") or path[1:3] == ":/" for path in tagged)
