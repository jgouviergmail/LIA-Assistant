"""« Kept until the person deletes it » is ONE named instant, never a NULL and never a guess.

A record's deadline column stays NOT NULL, so every SQL lifetime predicate
(``expires_at > now``) keeps working unchanged; what a client reads is the
absence of a deadline.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.core.retention import KEPT_UNTIL_DELETED, is_kept, lapses_at, published_deadline

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 18, 14, 0, tzinfo=UTC)


def test_zero_keeps_a_record_until_the_person_deletes_it() -> None:
    assert lapses_at(NOW, 0) == KEPT_UNTIL_DELETED
    assert is_kept(lapses_at(NOW, 0))


def test_a_positive_retention_is_a_deadline_counted_from_its_anchor() -> None:
    deadline = lapses_at(NOW, 3600)
    assert deadline == NOW + timedelta(hours=1)
    assert not is_kept(deadline)


def test_a_negative_retention_is_refused() -> None:
    with pytest.raises(ValueError, match="retention"):
        lapses_at(NOW, -1)


def test_a_client_reads_no_deadline_for_a_kept_record() -> None:
    assert published_deadline(KEPT_UNTIL_DELETED) is None
    assert published_deadline(NOW + timedelta(hours=1)) == NOW + timedelta(hours=1)


def test_the_kept_instant_leaves_room_for_every_computation_done_on_a_deadline() -> None:
    """A deadline is compared, converted and added to: none of it may overflow."""
    assert KEPT_UNTIL_DELETED.tzinfo is UTC
    assert KEPT_UNTIL_DELETED + timedelta(days=365 * 100) > KEPT_UNTIL_DELETED
    for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
        assert KEPT_UNTIL_DELETED.astimezone(ZoneInfo(zone)).utcoffset() is not None
    # An inherited deadline is the earliest of two: a kept one never shortens a finite one.
    assert min(KEPT_UNTIL_DELETED, NOW + timedelta(days=1)) == NOW + timedelta(days=1)


def test_the_migration_that_lifts_the_living_records_writes_the_same_instant() -> None:
    """A migration never imports a value the code may move: it freezes a copy, held here."""
    import importlib.util
    from pathlib import Path

    versions = Path(__file__).resolve().parents[3] / "alembic" / "versions"
    (path,) = versions.glob("*a3c7e5f91b24_keep_private_sessions_until_deleted.py")
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module._KEPT == KEPT_UNTIL_DELETED


@pytest.mark.parametrize(
    ("value", "keeps"),
    [(None, True), ("", True), ("  ", True), ("0", True), ("86400", False), ("soon", False)],
)
def test_the_migration_lifts_only_where_the_deployment_keeps(
    value: str | None, keeps: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deployment still stating a positive retention keeps the promise it made."""
    import importlib.util
    from pathlib import Path

    versions = Path(__file__).resolve().parents[3] / "alembic" / "versions"
    (path,) = versions.glob("*a3c7e5f91b24_keep_private_sessions_until_deleted.py")
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    if value is None:
        monkeypatch.delenv("FOCUS_RESUME_SECONDS", raising=False)
    else:
        monkeypatch.setenv("FOCUS_RESUME_SECONDS", value)
    assert module._deployment_keeps("FOCUS_RESUME_SECONDS") is keeps
