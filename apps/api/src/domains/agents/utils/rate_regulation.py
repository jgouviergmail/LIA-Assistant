"""A tool's own rate window regulates a planned read, never refuses it (ADR-017 amendment 2026-12-13).

The tool decorator refuses a call over its window BEFORE the tool runs, and says when a
slot frees (``refused_before_run``, ``retry_after_seconds``). ADR-254 already holds the
doctrine for provider calls — a limiter is a regulator, never a gate — and the tools'
own window gated a fan-out a plan had decided: a 06:30 routine reading web pages met the
fetch tool's window (10 calls a minute) and 11 of its reads were refused within one minute
(production, 2026-12-07). Now a pure read refused that way is run again once the window
frees a slot, the window consulted again each time, within ONE bound for all the waits of
a call (``tool_rate_limit_max_wait_seconds``); past it, the refusal stands and is said as
before. The wait sits between attempts, outside the tool's own timeout. Only a pure read
is re-run: it cannot repeat an act (ADR-221 doctrine).

The pipeline's step runner and the ReAct loop both call ``regulated_call``, which reads a
refusal through ONE predicate (``core.tool_outcome.refusal_wait_of``): one rule in every
mode.
"""

from __future__ import annotations

from asyncio import sleep
from collections.abc import Awaitable, Callable
from typing import TypeVar

from src.core.config import get_settings
from src.core.tool_outcome import refusal_wait_of
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.semantic.manifest_semantics import available_manifest

Outcome = TypeVar("Outcome")


def regulated_read(tool_name: str | None) -> bool:
    """Whether a tool's refused call may be run again: a declared pure read only.

    Args:
        tool_name: The tool, as the plan or the loop names it.

    Returns:
        True for a tool whose manifest declares a pure read.
    """
    if not tool_name:
        return False
    manifest = available_manifest(tool_name)
    return manifest is not None and is_pure_read_tool(manifest)


def _same(outcome: object) -> object:
    """An outcome read as it is (the ReAct loop reads the tool's own output)."""
    return outcome


async def regulated_call(
    attempt: Callable[[], Awaitable[Outcome]],
    *,
    tool_name: str | None,
    payload_of: Callable[[Outcome], object] = _same,
) -> Outcome:
    """Run one tool call; a pure read its own window refused runs again within the bound.

    ONE rule in every mode: the pipeline's step runner and the ReAct loop call it.

    Args:
        attempt: One run of the call, its own timeout included.
        tool_name: The tool, as the plan or the loop names it.
        payload_of: Where an outcome carries the tool's answer (the step payload).

    Returns:
        The last outcome: a result, another failure, or the refusal that did not fit.
    """
    budget = get_settings().tool_rate_limit_max_wait_seconds if regulated_read(tool_name) else 0
    return await run_regulated(
        attempt, lambda outcome: refusal_wait_of(payload_of(outcome)), budget_seconds=budget
    )


async def run_regulated(
    attempt: Callable[[], Awaitable[Outcome]],
    delay_of: Callable[[Outcome], float | None],
    *,
    budget_seconds: float,
) -> Outcome:
    """Run ``attempt``, and again after each refusal whose delay still fits the budget.

    Args:
        attempt: One run of the call, its own timeout included.
        delay_of: The delay an outcome names when it is a rate refusal, else None.
        budget_seconds: The bound of all the waits of this call.

    Returns:
        The last outcome: a result, another failure, or the refusal that did not fit.
    """
    waited = 0.0
    outcome = await attempt()
    while (delay := delay_of(outcome)) is not None and waited + delay <= budget_seconds:
        await sleep(delay)
        waited += delay
        outcome = await attempt()
    return outcome
