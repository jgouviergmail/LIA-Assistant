"""The notification events exist in two languages and must say the same thing (ADR-406).

The settings grid, the banner's icons and the toasts read
``apps/web/src/lib/notifications/events.ts``; the API stores and serves what
``domains/shared/notification_events.py`` declares. An event the API serves and the web
does not know is a row nobody can switch and a notice without its icon; one the web
offers and the API refuses is a 422 on every switch. The backend is the authority,
in the same ORDER (the grid's).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.domains.shared.notification_events import (
    EVENT_SPECS,
    NotificationChannel,
    NotificationGroup,
)
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _frontend_source() -> str:
    path = (
        Path(repo_root_or_skip()) / "apps" / "web" / "src" / "lib" / "notifications" / "events.ts"
    )
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path.read_text(encoding="utf-8")


def _tuple(source: str, name: str) -> list[str]:
    match = re.search(rf"export const {name} = \[(.*?)\] as const", source, re.S)
    assert match, f"{name} is not declared as an `as const` tuple"
    return re.findall(r"'([a-z_]+)'", match.group(1))


def test_the_events_are_the_same_in_the_same_order() -> None:
    assert _tuple(_frontend_source(), "NOTIFICATION_EVENTS") == [e.value for e in EVENT_SPECS]


def test_the_groups_and_channels_are_the_same() -> None:
    source = _frontend_source()

    assert _tuple(source, "NOTIFICATION_GROUPS") == [group.value for group in NotificationGroup]
    assert _tuple(source, "NOTIFICATION_CHANNELS") == [c.value for c in NotificationChannel]


def test_every_event_has_its_icon() -> None:
    source = _frontend_source()
    match = re.search(r"NOTIFICATION_EVENT_ICONS[^=]*= \{(.*?)\};", source, re.S)
    assert match

    assert re.findall(r"^\s+([a-z_]+):", match.group(1), re.M) == [e.value for e in EVENT_SPECS]
