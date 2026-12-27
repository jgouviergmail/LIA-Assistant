"""The shutdown starts nothing new, and stops the scheduler before its jobs' needs (point 23).

The scheduler used to stop AFTER the push relay and Langfuse had closed: a job
firing in between notified through a closed relay, and its model calls lost
their traces. The order is a contract, read from the function itself: running
the sequence in a unit test would tear down process-wide state its neighbours
rely on.
"""

from __future__ import annotations

import ast
import inspect

import pytest

from src.infrastructure.startup import shutdown

pytestmark = pytest.mark.unit


def _first_lines() -> dict[str, int]:
    """The first line each call of ``shutdown_application`` appears on."""
    tree = ast.parse(inspect.getsource(shutdown.shutdown_application))
    lines: dict[str, int] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            owner = func.value
            name = func.attr
            if isinstance(owner, ast.Attribute) and owner.attr == "leader_elector":
                name = f"leader_elector.{func.attr}"
        elif isinstance(func, ast.Name):
            name = func.id
        else:
            continue
        lines[name] = min(lines.get(name, node.lineno), node.lineno)
    return lines


def test_nothing_new_starts_once_the_shutdown_begins() -> None:
    lines = _first_lines()
    assert lines["leader_elector.pause_jobs"] < lines["drain_held_executions"]


def test_every_held_execution_closes_while_its_pools_are_open() -> None:
    """Uvicorn kills the worker once the lifespan returns (ADR-117 amendment 2026-12-04).

    A close not run inside the sequence never runs: the drain that stops what still
    runs, and the report of what is left open, both precede the pools they need.
    """
    lines = _first_lines()
    for dependency in ("cleanup_checkpointer", "close_db", "close_redis"):
        assert lines["drain_held_executions"] < lines[dependency], dependency
    assert lines["drain_held_executions"] < lines["wait_all_background_tasks"]
    assert lines["leader_elector.shutdown"] < lines["report_executions_left_open"]
    assert lines["wait_all_background_tasks"] < lines["report_executions_left_open"]
    assert lines["report_executions_left_open"] < lines["close_db"]


def test_the_lived_in_accounts_stop_before_the_turns_they_run_are_drained() -> None:
    """A session holds the turn it is in, and would start another once that one ends.

    Stopped first, it cancels its turn; its close is awaited with the worker's other
    background tasks, whose wait is already in the stop budget, before any pool closes.
    """
    lines = _first_lines()
    assert lines["leader_elector.pause_jobs"] < lines["stop_resident_sessions"]
    assert lines["stop_resident_sessions"] < lines["drain_held_executions"]
    assert lines["stop_resident_sessions"] < lines["wait_all_background_tasks"]


def test_the_liveness_lock_goes_once_what_the_worker_leaves_open_is_named() -> None:
    """ADR-378 amendment 2026-12-04: from its release on, PostgreSQL attests the boot is gone.

    Released earlier, another worker could free an execution this one was still closing.
    """
    lines = _first_lines()
    assert lines["report_executions_left_open"] < lines["stop_worker_liveness"]
    assert lines["stop_worker_liveness"] < lines["close_db"]


def test_the_scheduler_stops_after_the_drain_and_before_every_dependency_of_its_jobs() -> None:
    lines = _first_lines()
    stop = lines["leader_elector.shutdown"]
    # Jobs already running finish during the drain; whatever still runs is
    # cancelled before anything a job needs goes away.
    assert lines["wait_all_background_tasks"] < stop
    for dependency in (
        "close_push_relay",
        "shutdown_callback_factory",
        "cleanup_checkpointer",
        "close_db",
        "close_redis",
    ):
        assert stop < lines[dependency], dependency


def test_the_tools_shared_window_leaves_with_its_redis_client() -> None:
    """ADR-017 amendment 2026-12-13: the lifespan installs it at startup, removes it here.

    Removed once nothing still runs a tool, before the client closes: a tool called
    later counts in its worker's own window, never reopening a client nobody closes.
    """
    lines = _first_lines()
    removed = lines["use_shared_window"]
    for still_running in ("drain_held_executions", "wait_all_background_tasks"):
        assert lines[still_running] < removed, still_running
    assert lines["leader_elector.shutdown"] < removed
    assert removed < lines["close_redis"]
