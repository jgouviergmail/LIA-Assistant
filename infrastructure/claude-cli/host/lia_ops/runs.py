"""Where a run lives on the host: its progress, its hook's lines, its one verdict.

A run outlives the connection that started it — the action may restart LIA
itself — so what it leaves on disk is what a later connection reads: compact
progress events in order, and a verdict that is whole or absent (written to a
temporary file, then renamed).

What is NOT kept: the prompt, the CLI's raw stream (its tool results are
copies of logs), what it wrote on stderr beyond its last words, and the
credential. A settled run is removed after ``RETENTION_SECONDS``; a run with
no verdict is never removed here — the gate settles it first, so
« interrupted » is said rather than erased.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

#: The kit's state on a host, owned by the operations account.
STATE_DIR = Path("/var/lib/lia-ops")
RETENTION_SECONDS = 7 * 86_400

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_PRIVATE = 0o700


class RunExists(Exception):
    """A run of this id was already started."""


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _write_json(path: Path, value: dict[str, Any]) -> None:
    """Whole or absent: a reader never sees half a file."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value), encoding="utf-8")
    os.replace(temporary, path)


def _lines(path: Path) -> list[dict[str, Any]]:
    """The complete JSON-object lines of a file; a line being written is not one yet."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    complete = text[: text.rfind("\n") + 1]
    records: list[dict[str, Any]] = []
    for line in complete.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


class RunStore:
    """The runs of one host."""

    def __init__(self, root: Path = STATE_DIR) -> None:
        self.root = root
        self.lock_path = root / "run.lock"
        self.selftest_path = root / "selftest.json"
        self._runs = root / "runs"

    def run_dir(self, run_id: str) -> Path:
        """The directory of a run.

        Raises:
            ValueError: When the id is not a lowercase UUID — it arrives from
                the network and becomes a path.
        """
        if not isinstance(run_id, str) or not _UUID.fullmatch(run_id):
            raise ValueError("a run id is a lowercase UUID")
        return self._runs / run_id

    def exists(self, run_id: str) -> bool:
        try:
            return self.run_dir(run_id).is_dir()
        except ValueError:
            return False

    def create(self, run_id: str) -> Path:
        """Create a run's directory, private to the account.

        Raises:
            RunExists: When a run of this id was already started.
        """
        directory = self.run_dir(run_id)
        self._runs.mkdir(parents=True, exist_ok=True, mode=_PRIVATE)
        try:
            directory.mkdir(mode=_PRIVATE)
        except FileExistsError as exc:
            raise RunExists(run_id) from exc
        return directory

    def workspace(self) -> Path:
        """The directory the CLI runs in, created when missing."""
        directory = self.root / "workspace"
        directory.mkdir(parents=True, exist_ok=True, mode=_PRIVATE)
        return directory

    def append_event(self, run_id: str, event: dict[str, Any]) -> None:
        with open(self.run_dir(run_id) / "events.jsonl", "a", encoding="utf-8") as events:
            events.write(json.dumps(event) + "\n")

    def events(self, run_id: str, offset: int) -> list[dict[str, Any]]:
        """The progress events of a run, from the ``offset``-th on."""
        return _lines(self.run_dir(run_id) / "events.jsonl")[max(offset, 0) :]

    def hook_log(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "hook.jsonl"

    def hook_records(self, run_id: str) -> list[dict[str, Any]]:
        return _lines(self.hook_log(run_id))

    def stderr_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "stderr.log"

    def drop_stderr(self, run_id: str) -> None:
        """Remove what the CLI wrote on stderr once the run is settled.

        Nothing reads that file line by line, so nothing redacts it: its last
        words are kept in the verdict, where the credential is replaced, and
        the file itself does not stay.
        """
        try:
            self.stderr_path(run_id).unlink()
        except OSError:
            return

    def write_verdict(self, run_id: str, verdict: dict[str, Any]) -> None:
        _write_json(self.run_dir(run_id) / "verdict.json", verdict)

    def verdict(self, run_id: str) -> dict[str, Any] | None:
        return _read_json(self.run_dir(run_id) / "verdict.json")

    def unsettled(self) -> list[str]:
        """The runs with no verdict, oldest first."""
        try:
            directories = sorted(self._runs.iterdir(), key=lambda path: path.stat().st_mtime)
        except OSError:
            return []
        return [
            path.name
            for path in directories
            if _UUID.fullmatch(path.name) and not (path / "verdict.json").is_file()
        ]

    def purge(self, now: float | None = None) -> int:
        """Remove the settled runs past their retention.

        Args:
            now: The current time (epoch seconds); the clock's by default.

        Returns:
            How many runs were removed.
        """
        limit = (time.time() if now is None else now) - RETENTION_SECONDS
        removed = 0
        try:
            directories = list(self._runs.iterdir())
        except OSError:
            return 0
        for path in directories:
            settled = (path / "verdict.json").is_file()
            if _UUID.fullmatch(path.name) and settled and path.stat().st_mtime < limit:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
        return removed

    def selftest(self) -> dict[str, Any] | None:
        return _read_json(self.selftest_path)

    def write_selftest(self, record: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=_PRIVATE)
        _write_json(self.selftest_path, record)
