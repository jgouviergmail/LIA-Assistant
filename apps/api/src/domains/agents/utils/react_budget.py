"""What a ReAct turn may spend, and the single predicate that says stop.

Two questions live here, and they are the same subject:

- **How many iterations does this turn START with?** :func:`effective_react_budget`
  (ADR-238) — pure math over the query's domain span, the one complexity signal
  the setup node already holds. Unknown complexity falls back to the ceiling: an
  uninformed guess must never under-budget a hard query, so the adaptive path
  only ever SAVES on provably simple ones.
- **May it keep going?** :func:`react_exit_reason` (ADR-170, ADR-248, ADR-256) —
  the arithmetic over what the turn has actually spent, and whether the provider
  cut the model's last output at its budget (ADR-275) or declined to give one
  (ADR-310, amended): neither enters the thread, so the loop has nothing to
  continue from.

The rule this module exists to keep whole: **the stop condition has exactly one
implementation** (ADR-248). The router applies :func:`react_exit_reason` to
decide, ``react_finalize_node`` applies it to EXPLAIN. A second copy would let
the loop stop for a reason the answer never mentions.

Two time budgets, deliberately not one (ADR-256):

- ``react_elapsed_seconds`` counts the model's own REASONING, charged by
  ``react_call_model_node``. Its threshold is ADR-170's and does not move.
- ``react_tool_seconds`` counts DELEGATED work — a sub-agent loop, an iterative
  MCP task, a browser run — each of which opens its own LLM loop behind one
  ``tool_call``. Before ADR-256 that work charged nothing anywhere, so no
  predicate could see it.

Summing the two into one counter was measured and rejected: a single delegation
at its pipeline bound (300 s) equals 100 % of the reasoning budget, so turns
that complete today would start being cut.

Both exclude the wall clock a user spends on a HITL approval, for ADR-170's
structural reason: ``interrupt()`` raises, so an interrupted node never returns
and charges nothing.

**And both restart at zero on every turn, by declaration** (:func:`react_turn_reset`).
Every counter above is charged as ``previous + spent`` and restored by the
checkpoint, so a counter the router does not reset is a debt that runs for the
life of the thread. Measured on production (2026-09-11): ``react_tool_seconds``
was missing from the router's hand-maintained reset list, one conversation
accumulated 913.8 s over six days, and from then on every ReAct turn of that
thread stopped at iteration 1 with its tool calls abandoned — no error, three
identical « ko ». The reset therefore lives HERE, next to the arithmetic that
reads it, and a guard test refuses any key the predicate reads that the
declaration does not name.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from contextlib import suppress
from typing import TYPE_CHECKING, Any, Final, TypedDict

from langchain_core.messages import BaseMessage, ToolMessage

from src.core.llm_config_helper import run_bound_seconds
from src.domains.agents.utils.react_execution_contracts import CachedRead, ReadObservation
from src.infrastructure.llm.output_truncation import is_turn_paused

if TYPE_CHECKING:
    from src.domains.agents.models import MessagesState

__all__ = [
    "MODEL_OUTPUT_STOPS",
    "REACT_TURN_KEYS_OWNED_BY_SETUP",
    "ReactTurnReset",
    "TIMEOUT_ATTRIBUTION_MARGIN",
    "react_compute_budget_seconds",
    "abandoned_call_message",
    "effective_react_budget",
    "loop_compute_seconds",
    "loop_cut_reason",
    "loop_tool_seconds",
    "react_exit_reason",
    "react_iteration_budget",
    "react_turn_reset",
    "slot_tool_result_budget",
    "tool_result_budget_note",
    "tool_result_token_budget",
    "tool_timeout_message",
    "uncharged_wall_seconds",
]


#: Keys the stop predicate reads that the ROUTER does not reset, because their
#: start value is COMPUTED rather than constant and the node holding the input
#: writes them. ``react_max_iterations_effective`` is ADR-238's allowance, derived
#: from the query's domain span in ``react_setup_node`` — a router writing
#: ``None`` there would merely be overwritten one node later. Each entry must be
#: written by ``react_setup_node``; the guard test checks that it is.
REACT_TURN_KEYS_OWNED_BY_SETUP: frozenset[str] = frozenset({"react_max_iterations_effective"})

#: The stop conditions the model's own last output decided, not a budget. That output
#: was never written to the thread and was logged, with its facts, where it was refused.
MODEL_OUTPUT_STOPS: Final[frozenset[str]] = frozenset({"output_refused", "output_truncated"})


class ReactTurnReset(TypedDict):
    """Turn accumulators, including semantic proof shared by both engines.

    A ``TypedDict`` rather than ``dict[str, Any]`` so that ``**react_turn_reset()``
    is accepted inside the ``MessagesState`` constructor under MyPy strict, and so
    that a key renamed in the state fails here at type-check time rather than at
    the first checkpoint that drops it.
    """

    react_iteration: int
    react_elapsed_seconds: float
    react_tool_seconds: float
    react_productive_iterations: int
    react_call_digests: dict[str, int]
    react_read_results: dict[str, CachedRead]
    react_read_observations: dict[str, ReadObservation]
    react_last_productive_message_id: str | None
    requested_outcome_evidence: list[dict[str, object]]
    semantic_value_bindings: list[dict[str, object]]
    semantic_source_observations: dict[str, dict[str, object]]
    semantic_source_valid_after: str | None
    semantic_source_revision: str | None
    semantic_registry_proofs: dict[str, dict[str, object]]
    react_activated_skills: list[str]
    react_recovery_passes: list[dict[str, Any]]
    react_output_truncated: bool
    react_output_refused: bool
    react_turn_notes: list[dict[str, Any]]
    react_asking_call: dict[str, Any] | None
    react_message_handoff: dict[str, Any] | None


def react_turn_reset() -> ReactTurnReset:
    """What a turn STARTS with — the values the router writes for both engines.

    A function rather than a constant so that every call hands out FRESH
    containers: the router's return is merged into the state, and a shared
    ``{}`` instance would let one turn's digests leak into the next through the
    object itself.

    The keys are the accumulators of the loop: every one of them is charged as
    ``previous + spent`` by a ReAct node and restored by the checkpoint, so a key
    absent from this declaration is a counter that never restarts. Two of them
    were, until 2026-09-11 (see the module docstring).

    Returns:
        A new dict, to be spread into the router's state update.
    """
    return ReactTurnReset(
        # ADR-070: the loop counter — the iteration ceiling reads it.
        react_iteration=0,
        # ADR-170: the model's own reasoning time this turn.
        react_elapsed_seconds=0.0,
        # ADR-256: the time spent INSIDE tools this turn (the incident's counter).
        react_tool_seconds=0.0,
        # ADR-248: iterations that brought results back — buys extensions, so a
        # stale value silently inflated every turn's budget to the ceiling.
        react_productive_iterations=0,
        # ADR-170: the repetition brake forgets what the previous turn called.
        react_call_digests={},
        react_read_results={},
        react_read_observations={},
        react_last_productive_message_id=None,
        requested_outcome_evidence=[],
        semantic_value_bindings=[],
        semantic_source_observations={},
        semantic_source_valid_after=None,
        semantic_source_revision=None,
        semantic_registry_proofs={},
        # ADR-327: the skills the loop activated this turn — read by the response
        # node, which must not run the runner for what the loop already ran.
        react_activated_skills=[],
        # ADR-249: what the sandbox ran this turn, for the admin debug panel.
        # Appended to per turn and read back from the checkpoint — the thread is
        # the conversation, so without this line one turn's panel showed the
        # scripts of every earlier turn (measured 2026-09-18).
        # ADR-310: a turn starts with no recovery pass — the recovery predicate
        # counts them, so a stale list would forbid the next turn's pass.
        react_recovery_passes=[],
        # ADR-275 (amended): a cut output ends ITS turn; left set, it would end
        # every later turn of the thread at its first call.
        react_output_truncated=False,
        # ADR-310 (amended): so would a declined one.
        react_output_refused=False,
        # ADR-385: the notes of a turn were folded into ITS question at the loop's
        # exit; carried over, each later call would show them again in place.
        react_turn_notes=[],
        # ADR-059 (k): a journey belongs to its turn. Carried over, the next turn's
        # first browsing call would be refused as « already answered ».
        react_asking_call=None,
        # ADR-288 amendment 2026-12-12: a message's hand-off belongs to its turn.
        # Carried over, the next turn's first draft would join a sequence long answered.
        react_message_handoff=None,
    )


#: How close to its own bound a call must have run for a timeout to be
#: attributed to US rather than to the tool. A margin, not equality: the
#: ``wait_for`` wakes a hair late, and scheduling jitter must not turn our own
#: cut into "the tool timed out by itself".
TIMEOUT_ATTRIBUTION_MARGIN = 0.95


def react_compute_budget_seconds() -> float:
    """The loop's model time: the environment's budget, never below one whole call.

    Returns:
        The budget, in seconds (ADR-221 amendment 2026-11-05).
    """
    from src.core.config import settings as _settings

    return run_bound_seconds(_settings.react_agent_timeout_seconds, "react_agent")


def effective_react_budget(
    domain_count: int, *, base: int, per_extra_domain: int, ceiling: int
) -> int:
    """Iteration budget this turn STARTS with (ADR-238).

    ADR-248 made this the initial allowance rather than the final one: a loop
    that spends it productively earns more (see :func:`react_iteration_budget`).

    Args:
        domain_count: Domains the analyzer attributed to the query
            (0 = unknown — conservative fallback to the ceiling).
        base: Budget of a single-domain query.
        per_extra_domain: Extra iterations granted per additional domain.
        ceiling: Hard cap (the historical ``react_agent_max_iterations``).

    Returns:
        The effective budget, always in ``[1, ceiling]``.
    """
    if domain_count < 1:
        return ceiling
    budget = base + (domain_count - 1) * per_extra_domain
    return max(1, min(budget, ceiling))


def react_iteration_budget(state: Mapping[str, Any]) -> int:
    """Iterations this turn may spend (ADR-238 adaptive value, else the ceiling).

    Args:
        state: Current graph state.

    Returns:
        The effective budget.
    """
    # Late import: the routing tests patch ``src.core.config.settings``, and a
    # module-level binding would ignore the patch (same convention as the router).
    from src.core.config import settings as _settings

    ceiling = int(_settings.react_agent_max_iterations)
    budget = int(state.get("react_max_iterations_effective") or ceiling)
    if not getattr(_settings, "react_progress_extension_enabled", False):
        return min(budget, ceiling)

    # ADR-248: the loop buys more iterations with results, not with promises.
    # Reaching the allowance having spent it PRODUCTIVELY earns another block;
    # a loop that stopped producing stops being extended and ends here.
    step = int(_settings.react_iterations_progress_extension)
    productive = int(state.get("react_productive_iterations", 0) or 0)
    while budget <= productive and budget < ceiling:
        budget += step
    return min(budget, ceiling)


def react_exit_reason(state: Mapping[str, Any]) -> str | None:
    """Why the loop must stop now — ONE predicate, two readers.

    The router applies it to decide, ``react_finalize_node`` applies it to
    EXPLAIN. A second copy of this arithmetic would let the loop stop for a
    reason the answer never mentions, which is how a cut-short investigation
    came to be served as a finished one (2026-08-28).

    The two time budgets are checked separately and named separately. Reporting
    a delegated overrun as ``compute_budget`` would tell the user the model
    thought too long when in fact a sub-agent did — the same invented diagnosis
    ADR-182 removed, pointing the other way.

    A declined or cut output is checked FIRST: when the call that exhausted a budget
    is also the one the provider declined or cut, that is what explains an answer
    with nothing in it.

    Args:
        state: Current graph state.

    Returns:
        ``"output_refused"``, ``"output_truncated"``, ``"max_iterations"``,
        ``"compute_budget"``, ``"tool_budget"``, or None to keep going.
    """
    if state.get("react_output_refused"):
        return "output_refused"
    if state.get("react_output_truncated"):
        return "output_truncated"
    if int(state.get("react_iteration", 0)) >= react_iteration_budget(state):
        return "max_iterations"
    from src.core.config import settings as _settings

    compute_elapsed = float(state.get("react_elapsed_seconds") or 0.0)
    if compute_elapsed > 0.0 and compute_elapsed > react_compute_budget_seconds():
        return "compute_budget"

    tool_elapsed = float(state.get("react_tool_seconds") or 0.0)
    if tool_elapsed > 0.0 and tool_elapsed > _settings.react_tool_budget_seconds:
        return "tool_budget"
    return None


def loop_cut_reason(state: MessagesState, last_message: BaseMessage | None) -> str | None:
    """Why the loop's last message is NOT a finished answer, or None when it is.

    ``react_finalize_node``'s reading of :func:`react_exit_reason` — the same
    predicate the router decided on, never a second one. Three ways to stop short:

    - the last message still carries tool calls nobody will run, or is a reply
      the provider paused mid-turn (ADR-404 amendment): the stop condition that
      ended the loop, or ``pending_tool_calls`` when none did (a draft hand-off,
      a graph interrupt);
    - the provider cut the model's output at its budget, or declined to give one:
      that reply never entered the thread, so the last message is whatever
      preceded it;
    - the last message answers a call, and a budget ended the loop before the model
      read it (ADR-248 amendment 2026-12-22: a tool that spent the whole tool budget ended
      the turn there, and the answer was never told). With no budget reached, a
      resumed message ends on its results by design (``message_concluded``).

    Any other stop condition met ON a final answer is not a cut: a model that
    answered on its last allowed iteration finished, and naming the budget
    there would call a complete answer interrupted.

    Args:
        state: Current graph state.
        last_message: The thread's last message.

    Returns:
        The stop condition to report, or None.
    """
    exit_reason = react_exit_reason(state)
    if getattr(last_message, "tool_calls", None) or is_turn_paused(last_message):
        return exit_reason or "pending_tool_calls"
    if exit_reason in MODEL_OUTPUT_STOPS or isinstance(last_message, ToolMessage):
        return exit_reason
    return None


def loop_compute_seconds(state: MessagesState) -> float:
    """Return the loop's own REASONING time for this turn.

    The wall clock cannot be used for latency either: ``interrupt()`` raises, so
    a node that waits on a HITL approval never returns and never charges
    anything, while ``time.time()`` keeps running. Reporting the difference as
    ReAct latency turns a user's thinking time into a performance regression on
    the dashboards (ADR-170).

    Args:
        state: Current graph state.

    Returns:
        Seconds of model compute charged by the loop's nodes.
    """
    return float(state.get("react_elapsed_seconds") or 0.0)


def loop_tool_seconds(state: MessagesState) -> float:
    """Return the seconds this turn spent INSIDE tools.

    Counted separately from :func:`loop_compute_seconds` because a delegating
    tool opens its own LLM loop: 20 iterations for a sub-agent, 50 for an
    iterative MCP task or a browser run. Before ADR-256 that work charged
    nothing anywhere, so no predicate could see it.

    Args:
        state: Current graph state.

    Returns:
        Seconds charged by tool execution this turn.
    """
    return float(state.get("react_tool_seconds") or 0.0)


def uncharged_wall_seconds(state: MessagesState, charged_s: float) -> float | None:
    """Return the wall time this turn did NOT charge to any node.

    ``wall - charged``. Two things live in there, and the name deliberately
    claims neither: the HITL approval wait when the turn was interrupted, and
    the graph's own overhead (checkpoint writes, node scheduling, routing)
    otherwise. A turn with no interrupt at all still reports ~0.5 s — measured
    in the dev container — so calling this field "hitl_wait" would have made an
    operator read graph overhead as user hesitation.

    It is the quantity the loop budget used to be charged for (ADR-170);
    surfacing it turns the old defect into a signal.

    Args:
        state: Current graph state.
        charged_s: Seconds already charged for this turn (reasoning plus tools).

    Returns:
        Rounded seconds, or None when the turn carries no start stamp.
    """
    start_time = state.get("react_start_time")
    if start_time is None:
        return None
    return round(max(0.0, (time.time() - start_time) - charged_s), 2)


def abandoned_call_message(reason: str) -> str:
    """The result handed back for a call the loop stopped before running.

    English technical message, like every other guard in this package
    (:func:`~src.domains.agents.utils.loop_guard.repeated_call_message`): the
    model reformulates for the user in their own language. It names the stop
    condition and says what to do next — a bare refusal is what a stalled model
    retries verbatim.

    Why it exists at all: without it the ``AIMessage`` keeps ``tool_calls``
    nobody answers, LangGraph persists that, and every later turn on the thread
    is rejected by the provider (measured 2026-09-02: one budget exit, eight
    dead requests on the same call id). Answering the call makes the history
    valid BY CONSTRUCTION instead of relying on the turn-start repair.

    The caller resolves the reason — this function never defaults. A second
    defaulting rule here would let the banner the user reads and the result the
    model is given name different causes, which is ADR-248's "one stop
    condition, one wording" broken at small scale.

    Args:
        reason: The already-resolved stop condition, as it also appears in
            ``react_agent_result.truncation``.

    Returns:
        The ToolMessage body.
    """
    return (
        f"This tool was NOT executed: the reasoning loop stopped first ({reason}). "
        "No result is available and none will arrive — the turn ends here. "
        "Answer with what the other tools already returned, say plainly what "
        "could not be checked, and let the user ask again for the rest."
    )


def tool_timeout_message(tool_name: str, *, bound_s: float, elapsed_s: float) -> str:
    """The result handed back for a call that ran out of time.

    English technical message, like its two siblings
    (:func:`abandoned_call_message`,
    :func:`~src.domains.agents.utils.loop_guard.repeated_call_message`): the
    model reformulates for the user in their own language, and it has to say
    what to do next — a bare refusal is what a stalled model retries verbatim.

    **Which timeout fired is part of the message.** A tool may raise a timeout
    of its own — an inner ``wait_for``, an MCP call hitting the per-server bound
    its owner configured — well before ours would have. Saying "stopped after
    300 s" there states a number the run never reached, which is the invented
    diagnosis ADR-182 removed. The elapsed time decides, with a margin: the
    ``wait_for`` wakes a hair late, and scheduling jitter must not turn our own
    cut into "the tool gave up by itself".

    Args:
        tool_name: The call that did not return.
        bound_s: The budget this call was given (ADR-256 policy).
        elapsed_s: What it actually spent before raising.

    Returns:
        The ToolMessage body.
    """
    if elapsed_s >= bound_s * TIMEOUT_ATTRIBUTION_MARGIN:
        return (
            f"Tool '{tool_name}' was stopped after {bound_s:.0f}s (execution budget). "
            "Its result is unavailable — try a narrower request, or another tool."
        )
    return (
        f"Tool '{tool_name}' timed out on its own after {elapsed_s:.0f}s. "
        "Its result is unavailable — try a narrower request, or another tool."
    )


def tool_result_token_budget(
    window_tokens: int | None, *, ceiling: int, window_fraction: float
) -> int:
    """Tokens ONE tool result may occupy in the loop's context (ADR-286).

    ``min(ceiling, window × fraction)``: the ceiling is the documented
    reference for agent tool results, the fraction keeps a small local window
    from being swallowed by a single result. No window — an unknown model, the
    boot window before the catalogue is loaded — means the ceiling alone.

    Args:
        window_tokens: The ReAct slot's effective context window (ADR-278), or
            ``None`` / ``0`` when it cannot be read.
        ceiling: ``react_tool_result_max_tokens``.
        window_fraction: ``react_tool_result_window_fraction``.

    Returns:
        The budget, always at least 1.
    """
    if window_tokens and window_tokens > 0:
        return max(1, min(ceiling, int(window_tokens * window_fraction)))
    return ceiling


def slot_tool_result_budget(slot: str) -> int:
    """Tokens ONE tool result may occupy in the prompt of the model a slot runs.

    ``min(ceiling, window × fraction)`` (:func:`tool_result_token_budget`) over
    the slot's own effective window (ADR-278): ``react_agent`` for the loop's
    tool messages, ``response`` for the pipeline's data blocks (ADR-347). A
    catalogue hiccup falls back to the ceiling rather than breaking the turn.

    Args:
        slot: The LLM slot whose window bounds the result.

    Returns:
        The budget, always at least 1.
    """
    from src.core.config import settings

    window: int | None = None
    # Best-effort read: an unreadable window means the ceiling alone bounds
    # the result, which is the documented default.
    with suppress(Exception):
        from src.core.llm_config_helper import get_effective_context_window_for_slot

        window = get_effective_context_window_for_slot(slot)
    return tool_result_token_budget(
        window,
        ceiling=settings.react_tool_result_max_tokens,
        window_fraction=settings.react_tool_result_window_fraction,
    )


def tool_result_budget_note(
    *, shown: int, total: int, key: str | None, budget_tokens: int, in_registry: bool
) -> str:
    """What the model is told when a result was cut (technical English, ADR-256).

    A SILENT cut is what sent the loop re-searching each e-mail by subject
    (measured 2026-09-15): the model saw a truncated blob, took the omitted
    items for missing and went looking for them. The note names the count
    shown, the total, and the way to the rest — and says the omitted items
    exist. Only a result with registry items may add that they are complete
    in the registry (and the user's cards): a registry-less tool's omitted
    items are nowhere else (ADR-347).

    Args:
        shown: Items that reached the model, complete.
        total: Items the tool returned.
        key: The item list's key in the structured data, ``None`` when the
            result had no item list and was cut as a whole.
        budget_tokens: The budget that decided the cut.
        in_registry: Whether the result's items also live in the registry.

    Returns:
        One paragraph, appended AFTER the external-content block so it is
        never read as third-party text.
    """
    if key is None:
        return (
            f"[Budget] The result was cut at {budget_tokens} tokens. "
            "Narrow the request to see the rest."
        )
    where = " and are complete in the registry" if in_registry else ""
    return (
        f"[Budget] {shown} of {total} '{key}' items shown (tool result budget: "
        f"{budget_tokens} tokens). The omitted items exist{where}: narrow the query, "
        "lower max_results, or request specific ids. Never report them as missing."
    )
