"""Native backups exclude exactly the declared transient data, retaining its schema."""

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[6]


def test_both_native_backups_always_exclude_declared_transient_payloads() -> None:
    declarations = (
        (ROOT / "infrastructure/docker/backup/transient-tables.txt").read_text().splitlines()
    )
    transient = {line for line in declarations if line and not line.startswith("#")}
    # A rehearsal is kept until its owner deletes it: its words are durable, and a
    # restore that lost them would leave rows nobody can read (owner rule 2026-11-18).
    assert transient == {"training_mail_payloads"}
    for name in ("docker-compose.dev.yml", "docker-compose.prod.yml"):
        compose = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
        options = compose["services"]["postgres-backup"]["environment"]["POSTGRES_EXTRA_OPTS"]
        mandatory = options.split("}", 1)[1].split()
        assert set(mandatory) == {f"--exclude-table-data=public.{table}" for table in transient}
        assert "--exclude-table=" not in options
