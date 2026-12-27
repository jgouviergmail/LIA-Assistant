"""A proactive surface's work, offered by the agents without a reverse import (2026-12-26).

The heartbeat decides WHAT to tell; the work that makes it useful before anyone is told
(read, search, prepare, then write the message) is a loop over every reading tool of the
account, which only the agents own (``agents/services/proactive_work``). ``heartbeat``
imports nothing of ``agents`` (which imports it), so the work is OFFERED here: the agents
install their worker at boot (``startup/proactive_work``), and the boot refuses a
deployment that switched the work on without one (:func:`assert_proactive_worker`).

The contract is plain data both ways: what to work on and how to write it, then how the
work ended and what it cost, so the caller bills it once with what it decides.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from src.core.llm_usage import LLMBillingRecord


class WorkOutcome(StrEnum):
    """How a work ended: only MESSAGE carries a message."""

    #: The loop wrote the finished message.
    MESSAGE = "message"
    #: The loop declared that nothing is worth telling.
    NOTHING = "nothing"
    #: No usable message: an error, a cut or declined answer, the clock, a ceiling.
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class WorkRequest:
    """What to work on, and how.

    Attributes:
        user_id: The person the work is for.
        language: Their language code.
        timezone: Their IANA zone.
        slot: The LLM slot that runs the loop.
        prompt_name: The loop's system prompt, a versioned file.
        prompt_values: Its placeholders, but ``current_datetime`` and ``tool_groups``,
            which the loop writes.
        task: What to work on: the loop's opening message.
        reminder: The rules repeated after each tool result (a rule said once at the
            start loses against the task, measured 2026-12-25).
        max_rounds: The most rounds of tool calls before the closing pass.
        bound_seconds: The longest the whole work may last.
        spend_task_type: Whose ledger a spend the work could not hand back is filed in.
    """

    user_id: UUID
    language: str
    timezone: str
    slot: str
    prompt_name: str
    prompt_values: Mapping[str, str]
    task: str
    reminder: str
    max_rounds: int
    bound_seconds: float
    spend_task_type: str


@dataclass(frozen=True, slots=True)
class WorkReading:
    """How a work ended, and what its model calls cost (to be billed by the caller).

    Attributes:
        outcome: How it ended.
        message: The finished message (MESSAGE only).
        failure: Why it failed, a bounded code (FAILED only).
        rounds: The rounds of tool calls it made.
        tokens_in: Input tokens of every call it made.
        tokens_out: Output tokens.
        tokens_cache: The part of ``tokens_in`` read from the provider's cache.
        tokens_cache_write: The part of ``tokens_in`` written to it.
        billing_records: Every call, priced once.
    """

    outcome: WorkOutcome
    message: str = ""
    failure: str | None = None
    rounds: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cache: int = 0
    tokens_cache_write: int = 0
    billing_records: tuple[LLMBillingRecord, ...] = field(default_factory=tuple)


ProactiveWorker = Callable[[WorkRequest], Awaitable[WorkReading]]

_installed: list[ProactiveWorker] = []


def install_proactive_worker(worker: ProactiveWorker) -> None:
    """Offer the work (the agents' boot step). Idempotent for the same worker.

    Args:
        worker: The agents' work.

    Raises:
        RuntimeError: Another worker is already installed: two would answer one door.
    """
    if _installed and _installed[0] is not worker:
        raise RuntimeError("proactive_worker_already_installed")
    _installed[:] = [worker]


def proactive_worker() -> ProactiveWorker | None:
    """The installed work, or None before the boot installed it (a unit test, a script)."""
    return _installed[0] if _installed else None


def assert_proactive_worker(enabled: bool) -> None:
    """Refuse a deployment that switched the work on with nobody to do it.

    Args:
        enabled: Whether the deployment switched the work on.

    Raises:
        RuntimeError: The work is on and no worker is installed.
    """
    if enabled and not _installed:
        raise RuntimeError("proactive_worker_not_installed")


__all__ = [
    "ProactiveWorker",
    "WorkOutcome",
    "WorkReading",
    "WorkRequest",
    "assert_proactive_worker",
    "install_proactive_worker",
    "proactive_worker",
]
