"""The boot's liveness lock has one owner: started early in the lifespan, released at its shutdown.

ADR-378 amendment 2026-12-04. The lock must be held before anything can admit a turn —
the scheduler, the Telegram bot, the first request — or those turns go unattested; and
the boot never waits for it.
"""

from __future__ import annotations

import ast
import inspect
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src import main
from src.core.config import settings
from src.core.worker_identity import WORKER_BOOT_ID
from src.infrastructure.startup import liveness, shutdown

pytestmark = pytest.mark.unit


def _lifespan_call_lines() -> dict[str, int]:
    """The first line each ``module.step(...)`` call of the lifespan appears on."""
    tree = ast.parse(inspect.getsource(main.lifespan))
    lines: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            name = node.func.attr
            lines[name] = min(lines.get(name, node.lineno), node.lineno)
    return lines


def test_start_holds_this_boots_lock_on_the_application_database() -> None:
    holder_class = MagicMock()
    with patch.object(liveness, "WorkerLiveness", holder_class):
        holder = liveness.start_worker_liveness()
    holder_class.assert_called_once_with(WORKER_BOOT_ID, str(settings.database_url))
    holder_class.return_value.start.assert_called_once_with()
    assert holder is holder_class.return_value


async def test_shutdown_releases_the_lock_it_was_handed() -> None:
    holder = MagicMock()
    holder.stop = AsyncMock()
    await liveness.stop_worker_liveness(holder)
    holder.stop.assert_awaited_once_with()


async def test_shutdown_tolerates_a_holder_that_never_started() -> None:
    await liveness.stop_worker_liveness(None)


async def test_shutdown_survives_a_holder_that_fails_to_stop() -> None:
    holder = MagicMock()
    holder.stop = AsyncMock(side_effect=RuntimeError("loop closed"))
    await liveness.stop_worker_liveness(holder)  # must not raise


def test_the_handles_carry_the_holder_to_shutdown() -> None:
    assert "worker_liveness" in shutdown.StartupHandles.__dataclass_fields__


def test_the_lock_is_held_before_anything_can_admit_a_turn() -> None:
    lines = _lifespan_call_lines()
    start = lines["start_worker_liveness"]
    assert lines["run_failfast_validations"] < start
    for admitter in ("init_telegram_bot", "init_scheduler", "init_agent_graph"):
        assert start < lines[admitter], admitter
