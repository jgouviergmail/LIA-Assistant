"""The radio's readers of the Focus and Theatre weeks say why they have nothing to tell.

What must hold (ADR-263, ADR-292): a week read is one fact; an empty week is no fact and still
a read; a workspace that could not be read is a FAILED read, never an empty week; and a
workspace its own reader finds switched off — the operator's switch, asked at call time — was
never opened, so the listener's day files no consultation for it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from src.core.constants import PRIVATE_SESSIONS_WINDOW_DAYS
from src.domains.radio.facts import FactKind, Sensitivity
from src.domains.radio.personal import PersonalDraft
from src.domains.radio.readers import private_sessions
from src.domains.radio.readers.private_sessions import read_focus, read_theatre
from src.domains.shared.consultation_surfaces import SourceNotOpened
from src.domains.shared.private_sessions import (
    SessionKind,
    SessionsSummary,
    SummaryStatus,
    TitleGroup,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)


def _answering(monkeypatch: pytest.MonkeyPatch, status: SummaryStatus) -> list[SessionKind]:
    """Make the workspaces' shared reader answer ``status``; return the kinds it was asked."""
    asked: list[SessionKind] = []

    async def week(kind: SessionKind, user_id: UUID, *, now: datetime) -> SessionsSummary:
        asked.append(kind)
        groups = (TitleGroup(title="Rapport", count=2, seconds=3_000, last_at=NOW),)
        return SessionsSummary(
            kind=kind,
            status=status,
            window_days=PRIVATE_SESSIONS_WINDOW_DAYS,
            total=2 if status == "used" else 0,
            seconds=3_000 if status == "used" else None,
            groups=groups if status == "used" else (),
        )

    monkeypatch.setattr(private_sessions, "read_sessions", week)
    return asked


async def test_a_week_read_is_one_fact_per_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _answering(monkeypatch, "used")

    focus = await read_focus(uuid4(), now=NOW, tz=UTC)
    theatre = await read_theatre(uuid4(), now=NOW, tz=UTC)

    assert asked == ["focus", "theatre"]
    assert [(draft.kind, draft.sensitivity) for draft in focus] == [
        (FactKind.PRACTICE, Sensitivity.PERSONAL)
    ]
    # A rehearsal is named after a difficult conversation: voiced only while alone.
    assert [draft.sensitivity for draft in theatre] == [Sensitivity.SENSITIVE]


async def test_an_empty_week_is_read_and_tells_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _answering(monkeypatch, "empty")

    assert await read_focus(uuid4(), now=NOW, tz=UTC) == []


async def test_a_workspace_that_could_not_be_read_is_a_failed_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answering(monkeypatch, "unavailable")

    with pytest.raises(RuntimeError, match="theatre_sessions_unavailable"):
        await read_theatre(uuid4(), now=NOW, tz=UTC)


@pytest.mark.parametrize("reader", [read_focus, read_theatre], ids=["focus", "theatre"])
async def test_a_workspace_switched_off_was_never_opened(
    monkeypatch: pytest.MonkeyPatch, reader: Callable[..., Awaitable[list[PersonalDraft]]]
) -> None:
    _answering(monkeypatch, "disabled")

    with pytest.raises(SourceNotOpened):
        await reader(uuid4(), now=NOW, tz=UTC)
