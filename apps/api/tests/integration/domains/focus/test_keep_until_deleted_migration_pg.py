"""The revision that lifts the living sessions and rehearsals, on a real PostgreSQL.

What must hold: what is alive and readable is kept until its owner deletes it;
what lapsed, was deleted, lost its words, or inherits words that already lapsed
is left to the sweep; a deployment that still states a deadline lifts nothing;
and the downgrade hands every kept record a deadline the previous code can read.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.retention import KEPT_UNTIL_DELETED
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.models import FocusInterval
from src.domains.training.models import (
    TrainingAttempt,
    TrainingCheckpoint,
    TrainingLineage,
    TrainingPayload,
)
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "alembic"
    / "versions"
    / "2026_11_18_1600-a3c7e5f91b24_keep_private_sessions_until_deleted.py"
)
_DAY = 86400


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("keep_private_sessions", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    """Run one direction of the revision on the test's own connection."""

    def _run(sync_session: Any) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


def _session(owner: UUID, now: datetime, **fields: Any) -> FocusInterval:
    """A finished session created under the former one-day retention."""
    values: dict[str, Any] = {
        "id": uuid4(),
        "user_id": owner,
        "revision": 3,
        "generation": 3,
        "phase": "stopped",
        "duration_seconds": 1500,
        "resume_seconds": _DAY,
        "started_at": now - timedelta(hours=2),
        "ended_at": now - timedelta(hours=1),
        "expires_at": now + timedelta(hours=23),
        "content_encrypted": "ciphertext",
        "edits": 0,
        "created_at": now - timedelta(hours=3),
        "updated_at": now,
    }
    values.update(fields)
    return FocusInterval(**values)


def _proposal(owner: UUID, session: FocusInterval, now: datetime, *, revoked: bool) -> list[Any]:
    """One coaching proposal of a session, published or withdrawn."""
    identity = uuid4()
    return [
        FocusExecution(
            id=identity,
            user_id=owner,
            interval_id=session.id,
            generation=3,
            run_id="focus_" + identity.hex,
            owner_token=uuid4(),
            worker_boot_id=uuid4(),
            phase="closed",
            outcome="revoked" if revoked else "answered",
            focus_revision=0,
            coaching_revision=0,
            revoked_at=now if revoked else None,
            closed_at=now,
            usage_state="unavailable",
            decision_available=False,
            operator_closed=False,
            created_at=now,
            updated_at=now,
        ),
        FocusAttempt(
            id=identity,
            user_id=owner,
            interval_id=session.id,
            purpose="recap",
            input_digest="0" * 64,
            source_kind="none",
            input_encrypted=None if revoked else "ciphertext",
            result_encrypted=None if revoked else "ciphertext",
            expires_at=session.expires_at,
            created_at=now,
            updated_at=now,
        ),
    ]


def _rehearsal(owner: UUID, now: datetime, **fields: Any) -> TrainingAttempt:
    """A rehearsal created under the former one-day retention."""
    values: dict[str, Any] = {
        "id": uuid4(),
        "user_id": owner,
        "exercise_id": uuid4(),
        "revision": 1,
        "phase": "preparing",
        "created_at": now - timedelta(hours=1),
        "updated_at": now,
        "expires_at": now + timedelta(hours=23),
    }
    values.update(fields)
    return TrainingAttempt(**values)


def _words(row: TrainingAttempt, now: datetime) -> TrainingPayload:
    return TrainingPayload(
        id=row.id,
        user_id=row.user_id,
        content_encrypted="ciphertext",
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def _keeps(monkeypatch: pytest.MonkeyPatch) -> None:
    """A deployment on the code's default: nothing states a deadline."""
    monkeypatch.delenv("FOCUS_RESUME_SECONDS", raising=False)
    monkeypatch.delenv("TRAINING_RETENTION_SECONDS", raising=False)


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keeps")
async def test_what_is_alive_and_readable_is_lifted_and_nothing_else(
    async_session: AsyncSession, test_user: User
) -> None:
    session, owner, now = async_session, test_user.id, datetime.now(UTC)
    alive = _session(owner, now)
    deleted = _session(owner, now, deleted_at=now, content_encrypted=None, expires_at=now)
    lapsed = _session(owner, now, expires_at=now - timedelta(minutes=1))
    session.add_all([alive, deleted, lapsed])
    await session.flush()
    published, withdrawn = (
        _proposal(owner, alive, now, revoked=False),
        _proposal(owner, alive, now, revoked=True),
    )
    for execution, payload in (published, withdrawn):
        session.add(execution)
        await session.flush()
        session.add(payload)

    readable = _rehearsal(owner, now)
    wordless = _rehearsal(owner, now)
    expired = _rehearsal(
        owner,
        now,
        created_at=now - timedelta(days=2),
        expires_at=now - timedelta(days=1),
    )
    orphan = _rehearsal(owner, now)
    session.add_all([readable, wordless, expired, orphan])
    await session.flush()
    session.add_all([_words(readable, now), _words(expired, now), _words(orphan, now)])
    # ``orphan`` is a retry built on words that already lapsed: nobody can read it.
    session.add(
        TrainingLineage(
            user_id=owner,
            descendant_id=orphan.id,
            ancestor_id=expired.id,
            created_at=now,
            updated_at=now,
        )
    )
    checkpoint = TrainingCheckpoint(
        id=uuid4(),
        user_id=owner,
        attempt_id=readable.id,
        revision=1,
        watermark=0,
        evidence_ids=[],
        prefix_digest="0" * 64,
        policy_version="v1",
        resistance="balanced",
        expires_at=readable.expires_at,
        created_at=now,
        updated_at=now,
    )
    session.add(checkpoint)
    await session.flush()
    untouched = {row.id: row.expires_at for row in (deleted, lapsed, wordless, expired, orphan)}

    await _migrate(session, MIGRATION.upgrade)

    session.expire_all()
    for row in (alive, readable, checkpoint, published[1]):
        await session.refresh(row)
        assert row.expires_at == KEPT_UNTIL_DELETED
    assert alive.resume_seconds == 0
    for row in (deleted, lapsed, wordless, expired, orphan):
        await session.refresh(row)
        assert row.expires_at == untouched[row.id]
    assert (deleted.resume_seconds, lapsed.resume_seconds) == (_DAY, _DAY)
    await session.refresh(withdrawn[1])
    assert withdrawn[1].expires_at != KEPT_UNTIL_DELETED

    # A second run changes nothing: the kept rows are no longer « alive under a deadline ».
    await _migrate(session, MIGRATION.upgrade)
    await session.refresh(alive)
    assert alive.expires_at == KEPT_UNTIL_DELETED and alive.resume_seconds == 0

    # The downgrade hands every kept record a deadline the previous code can read.
    await _migrate(session, MIGRATION.downgrade)
    session.expire_all()
    for row in (alive, readable, checkpoint, published[1]):
        await session.refresh(row)
        assert now < row.expires_at < now + timedelta(days=1, minutes=5)
    assert alive.resume_seconds == _DAY
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(_session(owner, now, resume_seconds=0))
            await session.flush()

    # ... and the upgrade accepts a retention of 0 again.
    await _migrate(session, MIGRATION.upgrade)
    session.add(_session(owner, now, resume_seconds=0, expires_at=KEPT_UNTIL_DELETED))
    await session.flush()


@pytest.mark.asyncio
async def test_a_deployment_that_states_a_deadline_lifts_nothing(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FOCUS_RESUME_SECONDS", "86400")
    monkeypatch.setenv("TRAINING_RETENTION_SECONDS", "3600")
    session, owner, now = async_session, test_user.id, datetime.now(UTC)
    alive, readable = _session(owner, now), _rehearsal(owner, now)
    session.add_all([alive, readable])
    await session.flush()
    session.add(_words(readable, now))
    await session.flush()
    promised = (alive.expires_at, readable.expires_at)

    await _migrate(session, MIGRATION.upgrade)

    await session.refresh(alive)
    await session.refresh(readable)
    assert (alive.expires_at, readable.expires_at) == promised
    assert alive.resume_seconds == _DAY
