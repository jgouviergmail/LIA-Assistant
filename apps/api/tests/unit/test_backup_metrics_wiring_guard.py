"""Guard: the backup's own record reaches the rule that reads it (ADR-119, 2026-12-26).

BackupFailed asks the sidecar's health page, which holds the last run in memory:
a restart forgets a failure, and a schedule that no longer runs never fails.
BackupStale reads when the last dump succeeded and what it weighs, and that fact
travels through a hook, a volume, node-exporter and a rule. The hook is EXECUTED
here, by the shell the sidecar gives it; the rest of the path is held equal.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
HOOK = REPO_ROOT / "infrastructure" / "observability" / "backup" / "90-lia-backup-metrics"
RULES = REPO_ROOT / "infrastructure" / "observability" / "prometheus" / "alerts-core.yml"
PREPARE = REPO_ROOT / "scripts" / "deploy" / "prepare-prod.ps1"
VOLUME = "backup_metrics"
#: Where the sidecar writes and node-exporter reads: one path in both containers.
METRICS_DIR = "/backup-metrics"
_METRIC = re.compile(r"\blia_backup_[a-z_]+")
_SH = shutil.which("sh")
needs_a_shell = pytest.mark.skipif(
    _SH is None or os.name == "nt", reason="the hook runs in a Linux container"
)


def _compose() -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(
        (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    )
    return document


def _run(
    event: str, backups: Path, metrics: Path, databases: str = "lia"
) -> subprocess.CompletedProcess[str]:
    assert _SH is not None
    return subprocess.run(
        [_SH, str(HOOK), event],
        env={
            "PATH": os.environ["PATH"],
            "POSTGRES_DB": databases,
            "BACKUP_DIR": str(backups),
            "BACKUP_SUFFIX": ".sql.gz",
            "LIA_BACKUP_METRICS_DIR": str(metrics),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _dump(backups: Path, content: bytes, database: str = "lia") -> None:
    """What the image leaves after a success: the dump and its ``latest`` link."""
    last = backups / "last"
    last.mkdir(parents=True, exist_ok=True)
    name = f"{database}-20261226-000000.sql.gz"
    (last / name).write_bytes(content)
    link = last / f"{database}-latest.sql.gz"
    link.unlink(missing_ok=True)
    link.symlink_to(name)


def _samples(metrics: Path) -> dict[str, float]:
    lines = (metrics / "lia_backup.prom").read_text(encoding="utf-8").splitlines()
    return {
        name: float(value)
        for name, value in (line.split(" ") for line in lines if not line.startswith("#"))
    }


@needs_a_shell
class TestTheHookRecordsWhatARestoreNeeds:
    def test_a_success_writes_its_instant_and_the_weight_of_the_dump(self, tmp_path: Path) -> None:
        backups, metrics = tmp_path / "backups", tmp_path / "metrics"
        metrics.mkdir()
        _dump(backups, b"x" * 20_000)
        before = int(time.time())

        result = _run("post-backup", backups, metrics)

        samples = _samples(metrics)
        assert result.returncode == 0
        assert before <= samples["lia_backup_last_success_timestamp_seconds"] <= time.time()
        assert samples["lia_backup_last_size_bytes"] == 20_000

    def test_node_exporter_can_read_it_and_never_sees_a_half_written_file(
        self, tmp_path: Path
    ) -> None:
        """It runs as nobody, and reads every ``*.prom`` it finds at any instant."""
        backups, metrics = tmp_path / "backups", tmp_path / "metrics"
        metrics.mkdir()
        _dump(backups, b"x" * 20_000)

        _run("post-backup", backups, metrics)

        assert [path.name for path in metrics.iterdir()] == ["lia_backup.prom"]
        assert (metrics / "lia_backup.prom").stat().st_mode & 0o777 == 0o644

    def test_the_lightest_of_several_databases_is_the_one_told(self, tmp_path: Path) -> None:
        backups, metrics = tmp_path / "backups", tmp_path / "metrics"
        metrics.mkdir()
        _dump(backups, b"x" * 20_000, "lia")
        _dump(backups, b"x" * 30, "other")

        _run("post-backup", backups, metrics, databases="lia,other")

        assert _samples(metrics)["lia_backup_last_size_bytes"] == 30

    @pytest.mark.parametrize("event", ["pre-backup", "error", ""])
    def test_only_a_success_is_recorded(self, tmp_path: Path, event: str) -> None:
        """The image calls the same hook before a run and on its failure."""
        backups, metrics = tmp_path / "backups", tmp_path / "metrics"
        metrics.mkdir()
        _dump(backups, b"x" * 20_000)

        result = _run(event, backups, metrics)

        assert result.returncode == 0
        assert list(metrics.iterdir()) == []

    def test_a_record_it_cannot_write_never_fails_the_backup(self, tmp_path: Path) -> None:
        """``run-parts --exit-on-error`` would skip the health page's own hook, and
        BackupFailed would call a good dump a failure. The record grows old
        instead, and BackupStale says so."""
        backups = tmp_path / "backups"
        _dump(backups, b"x" * 20_000)

        result = _run("post-backup", backups, tmp_path / "absent")

        assert result.returncode == 0
        assert "lia-backup-metrics" in result.stderr

    def test_a_dump_it_cannot_find_leaves_the_former_record_alone(self, tmp_path: Path) -> None:
        backups, metrics = tmp_path / "backups", tmp_path / "metrics"
        backups.mkdir()
        metrics.mkdir()
        (metrics / "lia_backup.prom").write_text("former\n", encoding="utf-8")

        result = _run("post-backup", backups, metrics)

        assert result.returncode == 0
        assert "lia-backup-metrics" in result.stderr
        assert (metrics / "lia_backup.prom").read_text(encoding="utf-8") == "former\n"


class TestTheRecordTravelsOnePath:
    def test_the_sidecar_runs_the_hook_and_shares_the_volume(self) -> None:
        sidecar = _compose()["services"]["postgres-backup"]
        source = f"./{HOOK.relative_to(REPO_ROOT).as_posix()}"

        assert f"{source}:/hooks/{HOOK.name}:ro" in sidecar["volumes"]
        assert f"{VOLUME}:{METRICS_DIR}" in sidecar["volumes"]
        assert sidecar["environment"]["LIA_BACKUP_METRICS_DIR"] == METRICS_DIR
        # run-parts skips, in silence, a name holding anything else.
        assert re.fullmatch(r"[A-Za-z0-9_-]+", HOOK.name)

    def test_node_exporter_reads_the_same_volume(self) -> None:
        """A named volume, not a host path: Docker Desktop refuses to mount a host
        path it does not share, and the backup must start on every host."""
        compose = _compose()
        exporter = compose["services"]["node-exporter"]

        assert VOLUME in compose["volumes"]
        assert f"{VOLUME}:{METRICS_DIR}:ro" in exporter["volumes"]
        assert f"--collector.textfile.directory={METRICS_DIR}" in exporter["command"]

    def test_the_deployment_makes_the_hook_executable(self) -> None:
        """run-parts skips, in silence, a file it may not execute, and a bundle
        prepared on Windows carries no such bit."""
        relative = HOOK.relative_to(REPO_ROOT).as_posix()

        assert f"chmod 755 {relative}" in PREPARE.read_text(encoding="utf-8")

    def test_what_the_hook_writes_is_what_the_rule_reads(self) -> None:
        groups = yaml.safe_load(RULES.read_text(encoding="utf-8"))["groups"]
        (rule,) = [r for g in groups for r in g["rules"] if r.get("alert") == "BackupStale"]

        assert set(_METRIC.findall(rule["expr"])) == set(
            _METRIC.findall(HOOK.read_text(encoding="utf-8"))
        )
