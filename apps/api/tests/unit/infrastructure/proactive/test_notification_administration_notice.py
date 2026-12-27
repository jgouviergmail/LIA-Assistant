"""Who archives a notice of the instance's administration says so (ADR-416).

The exchange history keeps what was said in a discussion, never the instance's own
notices to its operator (an incident report, a contract that moved). It reads no
notification registry: the dispatcher, which archives every notification and knows
the event each one speaks for, declares the notice at the archive's door.

One event can speak to a person AND to the administration: a ticket of the Workboard
is somebody's own, or a report the administrators hold (ADR-276 amendment 2026-12-24).
Such a notice declares itself in its metadata, and the dispatcher repeats it.

Every test runs the REAL ``dispatch`` over scripted channels.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_ADMINISTRATION_NOTICE
from src.domains.shared.notification_events import (
    EVENT_SPECS,
    TASK_TYPE_EVENTS,
    TASK_TYPES_OUTSIDE_GRID,
    NotificationGroup,
)
from tests.helpers.notifications import ScriptedChannels, ScriptedDispatcher

pytestmark = pytest.mark.unit

_ADMINISTRATION = sorted(
    task_type
    for task_type, event in TASK_TYPE_EVENTS.items()
    if EVENT_SPECS[event].group is NotificationGroup.ADMINISTRATION
)
_SAID_TO_THE_PERSON = sorted(set(TASK_TYPE_EVENTS) - set(_ADMINISTRATION))


async def _declared(task_type: str, metadata: dict[str, Any] | None = None) -> list[bool]:
    channels = ScriptedChannels(archived=True, message_id=uuid4())
    await ScriptedDispatcher(channels).dispatch(
        user=SimpleNamespace(id=uuid4(), language="en"),
        content="A notification.",
        task_type=task_type,
        target_id="target-1",
        metadata=metadata or {},
        db=AsyncMock(spec=AsyncSession),
        title="LIA",
    )
    return channels.administration_notices


def test_the_registry_files_notices_under_its_administration() -> None:
    """The cases below would prove nothing over an empty list."""
    assert _ADMINISTRATION and _SAID_TO_THE_PERSON


@pytest.mark.parametrize("task_type", _ADMINISTRATION)
async def test_a_notice_of_the_administration_is_declared_at_the_archive(task_type: str) -> None:
    assert await _declared(task_type) == [True]


@pytest.mark.parametrize("task_type", _SAID_TO_THE_PERSON)
async def test_what_lia_says_to_the_person_is_archived_as_an_exchange(task_type: str) -> None:
    assert await _declared(task_type) == [False]


@pytest.mark.parametrize("task_type", sorted(TASK_TYPES_OUTSIDE_GRID))
async def test_a_notification_outside_the_grid_is_no_notice_of_the_administration(
    task_type: str,
) -> None:
    assert await _declared(task_type) == [False]


@pytest.mark.parametrize("task_type", _SAID_TO_THE_PERSON)
async def test_a_notice_that_declares_itself_is_one_whatever_its_event(task_type: str) -> None:
    """The event says who is usually spoken to; the notice says who THIS one speaks to."""
    assert await _declared(task_type, {FIELD_ADMINISTRATION_NOTICE: True}) == [True]


@pytest.mark.parametrize("value", [False, None, 1, "true"])
async def test_only_the_declaration_itself_counts(value: object) -> None:
    """A boolean the producer wrote, never a value's truthiness."""
    assert await _declared("workboard", {FIELD_ADMINISTRATION_NOTICE: value}) == [False]
