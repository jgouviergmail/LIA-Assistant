"""A discussion LIA opens that read the week of Focus or Theatre says so (ADR-263).

What must hold: reading a private workspace's week for a discussion is a consultation on LIA's
own initiative, filed like every other native source's — answered when the workspace has a week
or an empty one, failed when it could not be read. A workspace switched off, and a source the
person did not consent to, open nothing and file nothing. A rehearsal's title never reaches the
evidence.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from src.domains.agents.effects.treatment_labels import treatment_domain
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.proactive_discussions.schemas import DiscussionPolicy
from src.domains.proactive_discussions.source_gateway import SourceGateway
from src.domains.shared.discussion_sources import (
    ResearchRequest,
    SourceKey,
    SourceReadRequest,
    SourceSnapshot,
)
from src.domains.shared.private_sessions import (
    SessionKind,
    SessionsSummary,
    SummaryStatus,
    TitleGroup,
)
from src.infrastructure.proactive import private_session_discussion as module
from src.infrastructure.proactive.discussion_sources import discussion_readers
from tests.unit.domains.proactive_discussions.test_source_authority import NOW, OWNER, request

pytestmark = pytest.mark.unit

WORKSPACES: list[tuple[SessionKind, SourceKey]] = [
    ("focus", SourceKey.FOCUS),
    ("theatre", SourceKey.THEATRE),
]
TITLE = "Entretien annuel avec Claire"


def _week(kind: SessionKind, status: SummaryStatus) -> SessionsSummary:
    """One workspace's week, as its reader answered."""
    if status != "used":
        return SessionsSummary(kind=kind, status=status, window_days=7)
    group = TitleGroup(title=TITLE, count=2, seconds=3_600, last_at=NOW - timedelta(days=1))
    return SessionsSummary(
        kind=kind, status="used", window_days=7, total=2, seconds=3_600, groups=(group,)
    )


def _asked(source: SourceKey) -> SourceReadRequest:
    return request(source).model_copy(
        update={
            "request": ResearchRequest(source=source, operation="recent"),
            "timeout_seconds": 5.0,
        }
    )


async def _read(
    monkeypatch: pytest.MonkeyPatch,
    kind: SessionKind,
    source: SourceKey,
    status: SummaryStatus,
    *,
    consent: bool = True,
) -> tuple[SourceSnapshot, AsyncMock]:
    """One read through the real gateway and the real source, its workspace answering ``status``."""

    class _Session:
        async def scalar(self, statement: object) -> str:
            # A zone away from UTC: the day a session is dated on is the person's.
            return "Asia/Tokyo"

    @asynccontextmanager
    async def session() -> AsyncIterator[_Session]:
        yield _Session()

    async def policy(owner: UUID) -> DiscussionPolicy:
        return DiscussionPolicy(enabled=True, sources=(source,) if consent else (), revision=1)

    reader = AsyncMock(return_value=_week(kind, status))
    monkeypatch.setattr(module, "get_db_context", session)
    monkeypatch.setattr(module, "require_active_owner_read", AsyncMock())
    monkeypatch.setattr(module, "read_sessions", reader)
    snapshot = await SourceGateway(discussion_readers(), policy).read(_asked(source))
    return snapshot, reader


@pytest.mark.parametrize(("kind", "source"), WORKSPACES)
@pytest.mark.parametrize(
    ("status", "answered", "outcome"),
    [("used", "ok", "ok"), ("empty", "empty", "ok"), ("unavailable", "unavailable", "failed")],
)
async def test_a_week_that_was_read_is_one_consultation_of_lias_own_initiative(
    monkeypatch: pytest.MonkeyPatch,
    kind: SessionKind,
    source: SourceKey,
    status: SummaryStatus,
    answered: str,
    outcome: str,
) -> None:
    with treatment_collector(run_id="discussion-run") as rows:
        snapshot, reader = await _read(monkeypatch, kind, source, status)

    reader.assert_awaited_once()
    assert snapshot.status == answered
    assert len(rows) == 1
    row = rows[0]
    assert (row.tool_name, row.outcome) == (f"discussion:{kind}", outcome)
    # Nobody asked: it reads under « LIA's own initiative », in the person's own register.
    assert (row.source, row.user_id, row.run_id) == ("proactive", str(OWNER), "discussion-run")
    assert treatment_domain(row.tool_name) == kind


@pytest.mark.parametrize(("kind", "source"), WORKSPACES)
async def test_a_workspace_switched_off_opens_nothing_and_files_nothing(
    monkeypatch: pytest.MonkeyPatch, kind: SessionKind, source: SourceKey
) -> None:
    with treatment_collector(run_id="discussion-run") as rows:
        snapshot, reader = await _read(monkeypatch, kind, source, "disabled")

    reader.assert_awaited_once()
    assert snapshot.status == "disabled" and rows == []


@pytest.mark.parametrize(("kind", "source"), WORKSPACES)
async def test_a_source_the_person_did_not_tick_is_never_read(
    monkeypatch: pytest.MonkeyPatch, kind: SessionKind, source: SourceKey
) -> None:
    with treatment_collector(run_id="discussion-run") as rows:
        snapshot, reader = await _read(monkeypatch, kind, source, "used", consent=False)

    reader.assert_not_awaited()
    assert snapshot.status == "disabled" and rows == []


async def test_a_rehearsals_title_never_reaches_a_discussion_and_a_sessions_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    focus, _ = await _read(monkeypatch, "focus", SourceKey.FOCUS, "used")
    theatre, _ = await _read(monkeypatch, "theatre", SourceKey.THEATRE, "used")

    # A rehearsal is named after a difficult conversation, and an opening is announced by a push.
    assert TITLE in focus.items[0].excerpt
    assert TITLE not in theatre.items[0].excerpt
