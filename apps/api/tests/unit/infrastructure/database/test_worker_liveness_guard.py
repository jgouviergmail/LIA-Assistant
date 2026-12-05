"""The liveness key space has one door, and nothing in it ever waits (ADR-378 amendment 2026-12-04).

Measured on PostgreSQL 16 before the design was accepted: a session WAITING on an advisory
lock holds a snapshot, which ``CREATE INDEX CONCURRENTLY`` waits for — the three-way
deadlock ``setup_lock.py`` records. So every advisory function the liveness door names is
a ``pg_try_`` form, and no other module touches the key space: a second door would be a
place where a blocking acquisition, or an exclusive reading, could be written.
"""

from __future__ import annotations

import re

import pytest

from tests._repo_paths import find_apps_api_root

pytestmark = pytest.mark.unit

SRC = find_apps_api_root() / "src"
DOOR = SRC / "infrastructure" / "database" / "worker_liveness.py"
DEFINITION = SRC / "core" / "constants.py"

#: Every PostgreSQL advisory-lock ACQUISITION, session or transaction, exclusive or shared
#: (an unlock never waits, and is not one).
_ADVISORY = re.compile(r"\bpg_(?:try_)?advisory_(?:xact_)?lock(?:_shared)?\b")


def blocking_advisory_calls(source: str) -> list[str]:
    """The advisory acquisitions ``source`` names that are not ``pg_try_`` forms."""
    return [name for name in _ADVISORY.findall(source) if not name.startswith("pg_try_")]


def test_the_door_never_waits_on_the_key_space() -> None:
    source = DOOR.read_text(encoding="utf-8")
    assert _ADVISORY.findall(source), "the door must name its advisory functions"
    assert blocking_advisory_calls(source) == []


def test_the_reading_is_shared_and_held_for_its_transaction_only() -> None:
    source = DOOR.read_text(encoding="utf-8")
    assert "pg_try_advisory_xact_lock_shared" in source
    assert "pg_try_advisory_xact_lock(" not in source


def test_the_key_space_has_one_door() -> None:
    readers = sorted(
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if path not in (DOOR, DEFINITION)
        and "WORKER_LIVENESS_LOCK_SPACE" in path.read_text(encoding="utf-8")
    )
    assert readers == [], f"the liveness key space is read outside its door: {readers}"


@pytest.mark.parametrize(
    "blocking",
    [
        "SELECT pg_advisory_lock(1, 2)",
        "SELECT pg_advisory_xact_lock(1, 2)",
        "SELECT pg_advisory_lock_shared(1, 2)",
        "SELECT pg_advisory_xact_lock_shared(1, 2)",
    ],
)
def test_the_guard_sees_a_blocking_acquisition(blocking: str) -> None:
    assert blocking_advisory_calls(blocking) != []


def test_the_guard_lets_a_try_pass() -> None:
    assert blocking_advisory_calls("SELECT pg_try_advisory_xact_lock_shared(1, 2)") == []
