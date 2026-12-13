"""What the runner hands the dispatcher from a task's result.

A task knows what its notification is about; the dispatcher only knew its task
type, so every heartbeat reached the lock screen under one generic title
whatever it said (measured 2026-12-08, six languages). The result names what the
task knows, and the runner hands it on unchanged.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.infrastructure.proactive.base import ProactiveTaskResult
from src.infrastructure.proactive.notification import NotificationResult
from src.infrastructure.proactive.runner import ProactiveTaskRunner

pytestmark = pytest.mark.unit


async def _handed_to_the_dispatcher(result: ProactiveTaskResult) -> dict[str, object]:
    """Dispatch one result through a real runner and return what the dispatcher got."""
    dispatcher = MagicMock()
    dispatcher.dispatch = AsyncMock(return_value=NotificationResult())
    task = MagicMock()
    task.task_type = "heartbeat"
    runner = ProactiveTaskRunner(task=task, dispatcher=dispatcher)

    await runner._dispatch_notification(
        user=SimpleNamespace(id=uuid4()), result=result, target=None, db=MagicMock()
    )

    return dict(dispatcher.dispatch.await_args.kwargs)


async def test_a_title_the_task_names_reaches_the_dispatcher() -> None:
    handed = await _handed_to_the_dispatcher(
        ProactiveTaskResult(success=True, content="c", target_id="t", title="Departure")
    )

    assert handed["title"] == "Departure"


async def test_a_result_naming_no_title_leaves_the_task_types_own() -> None:
    """``None`` is what makes the dispatcher resolve the task type's title."""
    handed = await _handed_to_the_dispatcher(
        ProactiveTaskResult(success=True, content="c", target_id="t")
    )

    assert handed["title"] is None
