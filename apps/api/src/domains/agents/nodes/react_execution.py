"""Checkpoint boundaries and bounded batches for the native ReAct executor.

An interruptible/exclusive call is always alone in a node invocation. Completed
reads therefore reach the checkpointer before a later approval can suspend the
graph. Parallel calls get independent wrappers via the singleton execution seam.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.runnables import RunnableConfig
from langgraph.graph.message import add_messages

from src.domains.agents.constants import (
    STATE_KEY_CURRENT_TURN_ID,
    STATE_KEY_REACT_MESSAGE_HANDOFF,
)
from src.domains.agents.data_registry.merge import (
    merge_registry_items,
    merge_registry_items_into,
    with_read_epochs,
)
from src.domains.agents.data_registry.state import stamped_with_turn
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.react_final_message import scratchpad_repairs
from src.domains.agents.nodes.react_message_handoff import (
    MessageHandoff,
    may_run_now,
    waits_for_answers,
)
from src.domains.agents.nodes.react_observed_gaps import (
    requested_requirements,
    unprepared_actions,
)
from src.domains.agents.nodes.react_read_reuse import (
    bound_read_cache,
    cache_entry,
    cached_answer,
    normalized_call,
    read_signature,
)
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.observation_clock import aware_timestamp
from src.domains.agents.utils.react_budget import abandoned_call_message, react_exit_reason
from src.domains.agents.utils.react_execution_contracts import (
    CachedRead,
    ReadEvidence,
    ReadObservation,
)

# A fixed upper bound also applies when an old checkpoint/config has no setting.
logger = structlog.get_logger(__name__)

MAX_PARALLEL_READS = 4
# The revision and cutoff a batch leaves to the next invocation's proof clock.
_SOURCE_EPOCH_KEYS = ("semantic_source_valid_after", "semantic_source_revision")
ExecuteCall = Callable[[MessagesState, RunnableConfig], Awaitable[Mapping[str, object]]]
#: Runs the next part of a call the person's answer resumed (ADR-059 amendment (k)).
RunPart = Callable[[ToolCall, MessagesState, RunnableConfig], Awaitable[Mapping[str, object]]]


def latest_answered_calls(messages: Sequence[BaseMessage]) -> set[str]:
    answered: set[str] = set()
    for message in reversed(messages):
        if isinstance(message, (AIMessage, HumanMessage)):
            break
        if isinstance(message, ToolMessage):
            answered.add(message.tool_call_id)
    return answered


def pending_calls(state: Mapping[str, Any]) -> tuple[AIMessage | None, list[ToolCall]]:
    """Only the latest model request is live; previous turns never buy work."""
    messages = state.get("messages") or []
    answered: set[str] = set()
    for message in reversed(messages):
        if isinstance(message, ToolMessage):
            answered.add(message.tool_call_id)
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, AIMessage):
            calls = [
                normalized_call(call)
                for call in message.tool_calls
                if call.get("id") and call["id"] not in answered
            ]
            return message, calls
    return None, []


def step_for_calls(
    state: Mapping[str, Any],
) -> Literal["react_execute_tools", "react_call_model"] | None:
    """Where the calls of the latest reply send the loop, or None when it made none.

    They run. One whose arguments did not read was answered with the reply that wrote it
    (``utils/unreadable_calls``): with nothing left to run, the model writes it again.

    Args:
        state: The graph state.

    Returns:
        The next node, or None when the reply called nothing.
    """
    request, pending = pending_calls(state)
    if request is None or not request.tool_calls:
        return None
    return "react_execute_tools" if pending else "react_call_model"


def runnable_calls(state: Mapping[str, Any]) -> tuple[AIMessage | None, list[ToolCall]]:
    """The live model request, and those of its pending calls the loop may run now.

    Every pending call, unless drafts of the request await the person's answers
    (``react_message_handoff.may_run_now``).

    Args:
        state: The graph state.

    Returns:
        The request (None when there is none) and its runnable calls, in order.
    """
    request, pending = pending_calls(state)
    return request, [call for call in pending if may_run_now(call, state)]


def message_goes_on(state: Mapping[str, Any]) -> bool:
    """While a message's drafts await, whether it still has a call to run now.

    ONE predicate, read by the tools node to decide its hand-off and by the router to route:
    two copies would let the router send the loop back to a node that has nothing to run.

    Args:
        state: The graph state.

    Returns:
        True when a call may still run and no budget stops the loop.
    """
    return bool(runnable_calls(state)[1]) and react_exit_reason(state) is None


def abandoned_tool_outputs(
    messages: Sequence[BaseMessage],
    last_message: BaseMessage | None,
    reason: str,
) -> list[ToolMessage]:
    """Build one explicit result per tool call the loop will never run.

    Args:
        messages: The turn's history, read to find calls a ``ToolMessage``
            already answers — two results for one ``tool_call_id`` would be
            the very malformation this function exists to prevent.
        last_message: The turn's last message — the carrier of the pending calls.
        reason: The already-resolved stop condition, shared verbatim with
            ``react_agent_result.truncation``.

    Returns:
        One ``ToolMessage`` per IDENTIFIED pending call, flagged ``error`` (the
        call did not succeed; the model must not read it as data). A call with
        no id is skipped rather than paired by guesswork — inventing a
        ``tool_call_id`` would corrupt the history this function exists to keep
        valid. The turn-start repair removes those.

        That skip is reachable, not decoration: ``AIMessage`` validates
        ``tool_calls`` at CONSTRUCTION only, so ``id: None`` survives a
        checkpoint round-trip and a post-construction append bypasses the
        check entirely (both measured 2026-09-02).
    """
    answered = latest_answered_calls(messages)
    body = abandoned_call_message(reason)
    return [
        ToolMessage(
            content=body,
            tool_call_id=str(call["id"]),
            name=call.get("name"),
            status="error",
        )
        for call in getattr(last_message, "tool_calls", None) or []
        if isinstance(call, dict) and call.get("id") and call["id"] not in answered
    ]


@dataclass(frozen=True, slots=True)
class HandoffClosing:
    """What a segment adds when its message's drafts go to the person's cards.

    Attributes:
        update: The keys to merge into the segment's update.
        messages: What to append to the segment's messages: an answer for each call a budget
            closed, then the loop's messages without their reasoning.
        resumes: The message carried other calls, or its turn asks to be told something: it
            comes back once answered, and the finalize node counts the turn; otherwise the
            turn is counted now.
    """

    update: dict[str, object]
    messages: list[BaseMessage]
    resumes: bool


def _with_update(state: Mapping[str, Any], update: Mapping[str, object]) -> dict[str, Any]:
    """The state a segment's update leaves, its messages merged as the reducer merges them."""
    view: dict[str, Any] = {**state, **{k: v for k, v in update.items() if k != "messages"}}
    view["messages"] = add_messages(
        list(state.get("messages") or []), _messages(update.get("messages"))
    )
    return view


def _cut_report(
    reason: str | None, iteration: int, abandoned: list[ToolMessage]
) -> dict[str, object]:
    """The finalize node's shape of a cut (``truncation``, ``abandoned_calls``), or nothing."""
    if reason is None:
        return {}
    return {
        "truncation": {"reason": reason, "iterations": iteration},
        "abandoned_calls": [message.name for message in abandoned if message.name],
    }


def handoff_closing(
    state: Mapping[str, Any], update: Mapping[str, object]
) -> HandoffClosing | None:
    """The hand-off a segment ends with, once its message's drafts go to the person.

    The message goes on while a call may still run (``message_goes_on``); then the loop
    hands its drafts to the confirmation sequence. A budget that stopped the loop closes
    every call left, as the finalize node would (they will never run); without one, the
    calls that wait for the answers stay pending.

    Args:
        state: The graph state before the segment.
        update: The segment's update.

    Returns:
        What the segment adds to hand the message off, or None (no drafts await, the
        message goes on, or it was handed off already).
    """
    # The record first: building the view copies the thread, for a turn that has no draft.
    stored = update.get(STATE_KEY_REACT_MESSAGE_HANDOFF, state.get(STATE_KEY_REACT_MESSAGE_HANDOFF))
    handoff = MessageHandoff.from_state(stored)
    if handoff is None or handoff.handed_off:
        return None
    view = _with_update(state, update)
    if not waits_for_answers(view) or message_goes_on(view):
        return None
    request, _ = pending_calls(view)
    reason = react_exit_reason(view)
    iteration = int(view.get("react_iteration") or 0)
    messages = view["messages"]
    abandoned = abandoned_tool_outputs(messages, request, reason) if reason else []
    report = _cut_report(reason, iteration, abandoned)
    calls = tuple(
        str(call["id"]) for call in (request.tool_calls if request else []) if call.get("id")
    )
    # A request asking to be told something is answered in words, even when its reads ran
    # in an earlier message (measured on dev, 2026-12-12: the card alone dropped them); so is
    # one whose act the turn never prepared — the answer says what remains (lot 6's first step).
    unprepared = unprepared_actions(view, _turn_acts(messages))
    if unprepared:
        logger.info("react_handoff_unprepared_acts", unprepared=unprepared)
    tells = bool(unprepared) or any(goal.kind == "read" for goal in requested_requirements(view))
    closed = replace(handoff, calls=calls, report=report, tells=tells)
    return HandoffClosing(
        update={
            "react_agent_result": {
                "final_message": "",
                "iteration_count": iteration,
                "mode": "react",
                **report,
            },
            STATE_KEY_REACT_MESSAGE_HANDOFF: closed.to_state(),
        },
        # Its messages leave the loop without their reasoning (ADR-310 amendment
        # 2026-11-24), as they do through the finalize node.
        messages=[*abandoned, *scratchpad_repairs(messages).values()],
        resumes=closed.resumes,
    )


def _turn_acts(messages: Sequence[BaseMessage]) -> int:
    """How many calls of the current turn may act: every call but a pure read."""
    acts = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                manifest = available_manifest(call["name"])
                acts += manifest is None or not is_pure_read_tool(manifest)
    return acts


def _parallel_read(call: ToolCall, state: MessagesState) -> bool:
    manifest = available_manifest(call["name"])
    return bool(
        manifest is not None
        and manifest.concurrency_safe
        and manifest.exclusive_scope is None
        and is_pure_read_tool(manifest)
        and not state.get("react_hitl_map", {}).get(call["name"], False)
    )


def _segment(calls: list[ToolCall], state: MessagesState) -> list[ToolCall]:
    if not calls or not _parallel_read(calls[0], state):
        return calls[:1]
    selected: list[ToolCall] = []
    signatures: set[str] = set()
    for call in calls[:MAX_PARALLEL_READS]:
        signature = read_signature(call)
        if not _parallel_read(call, state) or signature in signatures:
            break
        signatures.add(signature)
        selected.append(call)
    return selected


def _mapping(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _messages(value: object) -> list[BaseMessage]:
    if not isinstance(value, list):
        return []
    return [message for message in value if isinstance(message, BaseMessage)]


def _evidence(update: Mapping[str, object], message: ToolMessage) -> ReadEvidence:
    evidence = update.get("react_execution_evidence")
    if not isinstance(evidence, Mapping):
        evidence = {}
    outcome = evidence.get("outcome")
    if outcome == "obtained":
        return {"outcome": "obtained"}
    if outcome == "partial":
        return {"outcome": "partial"}
    if outcome == "empty" or message.status != "error":
        return {"outcome": "empty"}
    # A failure keeps its structural code: it decides whether the turn can still act on it.
    code = evidence.get("error_code")
    return {"outcome": "failed", "error_code": code if isinstance(code, str) else None}


async def _execute_one(
    call: ToolCall,
    request: AIMessage,
    state: MessagesState,
    config: RunnableConfig,
    execute: ExecuteCall,
) -> Mapping[str, object]:
    reuse = cached_answer(call, state.get("react_read_results") or {})
    if reuse is not None:
        message, registry = reuse
        return {"messages": [message], "registry": registry, "react_execution_reused": True}
    singleton = state.copy()
    singleton["messages"] = [
        *state["messages"],
        AIMessage(content=request.content, id=request.id, tool_calls=[call]),
    ]
    return await execute(singleton, config)


def _book_read(
    call: ToolCall,
    update: Mapping[str, object],
    cache: dict[str, CachedRead],
    observations: dict[str, ReadObservation],
    message_id: str | None,
) -> None:
    if _invalidates_proof(update):
        # Only an admitted invocation can invalidate previous reads.
        cache.clear()
        return
    manifest = available_manifest(call["name"])
    if manifest is None or not is_pure_read_tool(manifest):
        return
    if call["args"].get("force_refresh") or call["args"].get("use_cache") is False:
        cache.clear()
    if update.get("react_execution_reused"):
        return
    answers = [
        message for message in _messages(update.get("messages")) if isinstance(message, ToolMessage)
    ]
    if not answers or answers[0].artifact is not None:
        return
    signature = read_signature(call)
    evidence = _evidence(update, answers[0])
    # Re-booked at the END: the observations keep the order the reads happened in, which
    # decides whether a later read of the same tool answered a failure (observed_gaps).
    observations.pop(signature, None)
    observations[signature] = ReadObservation(
        tool_name=call["name"],
        signature=signature,
        outcome=evidence["outcome"],
        error_code=evidence.get("error_code"),
        message_id=message_id,
    )
    entry = cache_entry(call, answers[0], _mapping(update.get("registry")), evidence)
    if entry is not None:
        cache[signature] = entry


def _batch_readings(
    update: Mapping[str, object], turn_id: object, effect_in_batch: bool
) -> dict[str, object]:
    """One call's registry items, dated by the turn before any merge (ADR-367).

    Parallel calls run under separate proof clocks, so a reading made beside an
    effect of the same batch cannot tell whether it saw the world before or
    after it: such a batch withdraws its readings' epochs, and none of its cards
    stands in for another reading (ADR-022 amendment 2026-12-04).
    """
    turn = turn_id if isinstance(turn_id, int) and not isinstance(turn_id, bool) else None
    readings = stamped_with_turn(_mapping(update.get("registry")), turn)
    return with_read_epochs(readings, {}) if effect_in_batch else readings


def _collect_updates(
    calls: list[ToolCall],
    updates: list[Mapping[str, object]],
    cache: dict[str, CachedRead],
    observations: dict[str, ReadObservation],
    turn_id: object = None,
    message_id: str | None = None,
) -> tuple[list[BaseMessage], dict[str, object], dict[str, object], bool]:
    messages: list[BaseMessage] = []
    registry: dict[str, object] = {}
    result: dict[str, object] = {}
    productive = False
    effect_in_batch = any(_invalidates_proof(update) for update in updates)
    for call, update in zip(calls, updates, strict=True):
        messages.extend(_messages(update.get("messages")))
        merge_registry_items_into(registry, _batch_readings(update, turn_id, effect_in_batch))
        _book_read(call, update, cache, observations, message_id)
        productive = productive or "react_productive_iterations" in update
        result.update(
            {
                key: value
                for key, value in update.items()
                if key
                not in {
                    "messages",
                    "registry",
                    "current_turn_registry",
                    "react_read_results",
                    "react_execution_evidence",
                    "react_execution_reused",
                    "react_productive_iterations",
                    "react_call_digests",
                    "react_tool_seconds",
                    "semantic_source_observations",
                    "semantic_registry_proofs",
                    *_SOURCE_EPOCH_KEYS,
                }
            }
        )
    result.update(_batch_source_epoch(updates))
    return messages, registry, result, productive


def _batch_source_epoch(updates: list[Mapping[str, object]]) -> dict[str, object]:
    """The revision and cutoff a batch leaves: its latest effect's, as one pair.

    Parallel calls run under separate proof clocks seeded from one state: a read
    reports the revision it began under, an effect the one it created. Copied
    call by call, a read listed after an effect carried the state back to the
    pre-effect revision, and every proof filed before the act matched again. A
    batch without an effect keeps the revision its reads ran under.

    Args:
        updates: The batch's call updates, in call order.

    Returns:
        The source keys the batch writes to the state.
    """
    effects = [update for update in updates if _invalidates_proof(update)]
    if effects:
        latest = max(effects, key=_cutoff_instant)
        return {key: latest[key] for key in _SOURCE_EPOCH_KEYS if key in latest}
    revisions = [
        update[_SOURCE_EPOCH_KEYS[1]] for update in updates if _SOURCE_EPOCH_KEYS[1] in update
    ]
    return {_SOURCE_EPOCH_KEYS[1]: revisions[-1]} if revisions else {}


def _cutoff_instant(update: Mapping[str, object]) -> datetime:
    """When an effect's cutoff fell, as an instant (an unreadable one sorts first)."""
    return aware_timestamp(update.get(_SOURCE_EPOCH_KEYS[0])) or datetime.min.replace(tzinfo=UTC)


def _requested_evidence(
    updates: list[Mapping[str, object]],
    state: MessagesState,
) -> list[dict[str, object]]:
    previous = state.get("requested_outcome_evidence") or []
    evidence = list(previous)
    for update in updates:
        added = update.get("requested_outcome_evidence")
        if isinstance(added, list):
            evidence.extend(
                _mapping(item) for item in added[len(previous) :] if isinstance(item, Mapping)
            )
    return evidence


def _spent_seconds(updates: list[Mapping[str, object]], previous: float) -> float:
    return sum(
        max(0.0, float(seconds) - previous)
        for update in updates
        if isinstance(seconds := update.get("react_tool_seconds"), (int, float))
    )


def _call_digests(updates: list[Mapping[str, object]], state: MessagesState) -> dict[str, int]:
    digests = dict(state.get("react_call_digests") or {})
    for update in updates:
        for key, value in _mapping(update.get("react_call_digests")).items():
            if isinstance(value, int):
                digests[key] = max(digests.get(key, 0), value)
    return digests


def _source_observations(
    updates: list[Mapping[str, object]], state: MessagesState
) -> dict[str, object]:
    if any(_invalidates_proof(update) for update in updates):
        return {}
    sources: dict[str, object] = dict(state.get("semantic_source_observations") or {})
    for update in updates:
        sources.update(_mapping(update.get("semantic_source_observations")))
    return sources


def _invalidates_proof(update: Mapping[str, object]) -> bool:
    return isinstance(update.get("semantic_source_valid_after"), str)


def _progress_update(
    request: AIMessage, state: MessagesState, productive: bool
) -> dict[str, object]:
    generation = request.id or ":".join(call["id"] for call in request.tool_calls)
    if productive and state.get("react_last_productive_message_id") != generation:
        return {
            "react_productive_iterations": int(state.get("react_productive_iterations") or 0) + 1,
            "react_last_productive_message_id": generation,
        }
    return {}


def _merge(
    calls: list[ToolCall],
    updates: list[Mapping[str, object]],
    request: AIMessage,
    state: MessagesState,
) -> dict[str, object]:
    cache = dict(state.get("react_read_results") or {})
    observations = dict(state.get("react_read_observations") or {})
    messages, registry, result, productive = _collect_updates(
        calls,
        updates,
        cache,
        observations,
        state.get(STATE_KEY_CURRENT_TURN_ID),
        message_id=request.id,
    )
    result.update(
        messages=messages,
        react_read_results=bound_read_cache(cache),
        react_read_observations=observations,
    )
    result["requested_outcome_evidence"] = _requested_evidence(updates, state)
    previous_seconds = float(state.get("react_tool_seconds") or 0.0)
    spent_seconds = _spent_seconds(updates, previous_seconds)
    if spent_seconds:
        result["react_tool_seconds"] = previous_seconds + spent_seconds
    result["react_call_digests"] = _call_digests(updates, state)
    result["semantic_source_observations"] = _source_observations(updates, state)
    proofs = dict(state.get("semantic_registry_proofs") or {})
    for update in updates:
        for item_id, value in _mapping(update.get("semantic_registry_proofs")).items():
            proofs[item_id] = _mapping(value)
    result["semantic_registry_proofs"] = proofs
    if any(_invalidates_proof(update) for update in updates):
        result["semantic_value_bindings"] = []
    result.update(_progress_update(request, state, productive))
    if registry:
        # Dated per call by _collect_updates, like the pipeline's items, so a
        # later description can tell which answer showed them (ADR-367).
        result["registry"] = registry
        result["current_turn_registry"] = merge_registry_items(
            state.get("current_turn_registry"), registry
        )
    return result


async def execute_checkpointed_batch(
    state: MessagesState, config: RunnableConfig, execute: ExecuteCall
) -> dict[str, object]:
    """One bounded segment; graph routing checkpoints it before the next segment."""
    request, calls = runnable_calls(state)
    if request is None or not calls:
        return {}
    selected = _segment(calls, state)
    # Safe calls cannot interrupt; the exclusive branch is a singleton and its
    # GraphInterrupt bubbles normally. Each call catches its own errors/timeouts.
    updates = await asyncio.gather(
        *(_execute_one(call, request, state, config, execute) for call in selected)
    )
    return _merge(selected, updates, request, state)


async def resume_checkpointed_call(
    call: ToolCall, state: MessagesState, config: RunnableConfig, run_part: RunPart
) -> dict[str, object]:
    """The next part of a call the person's answer resumed, booked as a segment of its own.

    The call was answered once already (its first part's result stands in the messages),
    so it is no pending call: it is merged like a batch of one, under the model request
    that asked it, and what it reads is dated and cached as any segment's is.

    Args:
        call: The call to invoke again.
        state: The graph state.
        config: The node's config.
        run_part: Runs the part and returns the call's own update.

    Returns:
        The segment's state update.
    """
    update = await run_part(call, state, config)
    return _merge([call], [update], _request_of(call, state), state)


def _request_of(call: ToolCall, state: MessagesState) -> AIMessage:
    """The model request that asked a call; a stand-in when the window no longer holds it."""
    for message in reversed(state.get("messages") or []):
        if isinstance(message, AIMessage) and any(
            asked.get("id") == call["id"] for asked in message.tool_calls
        ):
            return message
    return AIMessage(content="", tool_calls=[call])
