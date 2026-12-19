"""One ReAct call: guards, approval, bounded invocation and atomic outcome booking."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Protocol

import structlog
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.errors import GraphInterrupt

from src.core.config import get_settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.i18n import resolve_language
from src.domains.agents.browser.address_provenance import records_in_reach
from src.domains.agents.constants import STATE_KEY_REACT_ASKING_CALL
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.data_registry.merge import merge_registry_items
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.effects.gate import (
    UNATTENDED_REFUSAL_MESSAGE,
    turn_has_nobody_to_ask,
)
from src.domains.agents.effects.label_targets import publishing_label_items
from src.domains.agents.effects.preapproval import is_preapproved
from src.domains.agents.effects.runtime import record_loop_refusal
from src.domains.agents.effects.scope import current_turn_source, effect_scope, react_call_scope
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.react_message_handoff import queued_drafts
from src.domains.agents.nodes.react_observed_gaps import requested_requirements
from src.domains.agents.nodes.react_read_reuse import read_evidence
from src.domains.agents.nodes.react_result_reading import (
    activated_skill_of,
    call_artifact,
    is_productive_result,
    tool_message_metadata,
    tool_message_status,
)
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.semantic.argument_guard import guard_tool_arguments
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.param_guard import (
    config_with_binding_evidence,
    turn_person_names,
    turn_request,
)
from src.domains.agents.semantic.plan_proof_scope import (
    effective_source_cutoff,
    effective_source_revision,
    file_readings,
    plan_proof_config,
    plan_proof_scope,
)
from src.domains.agents.semantic.registry_value_bindings import registry_source_observations
from src.domains.agents.services.connector_error_notice import emit_connector_notice_for_exception
from src.domains.agents.services.hitl.protocols import HitlInteractionType
from src.domains.agents.services.outcome_evidence import observe_requested_outcome
from src.domains.agents.tools.call_resume import CALL_REPORT_FIELD
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.python_sandbox_tools import runs_spent, seed_turn
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper, item_counts
from src.domains.agents.tools.tool_resolution import classify_unresolved_tool_call
from src.domains.agents.utils.loop_guard import (
    compute_call_digest,
    register_call,
    repeated_call_message,
)
from src.domains.agents.utils.message_filters import tool_call_not_run
from src.domains.agents.utils.rate_regulation import regulated_call
from src.domains.agents.utils.react_budget import TIMEOUT_ATTRIBUTION_MARGIN, tool_timeout_message
from src.domains.agents.utils.react_execution_contracts import ReadEvidence
from src.infrastructure.observability.metrics_react import (
    react_agent_hitl_interrupts_total,
    react_agent_tools_called_total,
    react_repeated_calls_total,
    react_unknown_tool_calls_total,
)

logger = structlog.get_logger(__name__)

#: What a recovery pass runs (ADR-336 decision 6), in the words its directive publishes
#: (``react_recovery_directive.txt``, held to them by a test): enforced means published.
RECOVERY_READ_ONLY_RULE: Final = "from now on in this turn only tools that read run"


class Invoke(Protocol):
    async def __call__(
        self,
        wrapper: ReactToolWrapper,
        injected_args: Mapping[str, object],
        *,
        timeout: float,
        state: Mapping[str, object],
        tool_name: str,
    ) -> object: ...


class RuntimeBuilder(Protocol):
    def __call__(
        self,
        tool: BaseTool,
        args: dict[str, object],
        config: RunnableConfig,
        store: object,
    ) -> dict[str, object]: ...


@dataclass(frozen=True)
class CallPorts:
    wrappers: Callable[[list[str], dict[str, bool]], list[ReactToolWrapper]]
    invoke: Invoke
    runtime: RuntimeBuilder
    interrupt: Callable[[object], object]
    timeout: Callable[[str, int | None], float]
    draft: Callable[[object, str], list[dict[str, Any]]]
    result_budget: int
    store: object


@dataclass
class Executed:
    message: ToolMessage
    seconds: float = 0.0
    registry: dict[str, object] = field(default_factory=dict)
    drafts: list[dict[str, object]] = field(default_factory=list)
    activated_skill: str | None = None
    productive: bool = False
    evidence: ReadEvidence = field(default_factory=lambda: {"outcome": "failed"})
    requested_evidence: dict[str, object] | None = None
    source_valid_after: str | None = None
    source_revision: str | None = None
    registry_proofs: dict[str, dict[str, object]] = field(default_factory=dict)


def _mapping(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


async def _semantic_guard(
    call: ToolCall, state: MessagesState, config: RunnableConfig
) -> ToolMessage | None:
    violation = await guard_tool_arguments(
        call["name"],
        call["args"],
        config_with_binding_evidence(config, state),
        person_names=turn_person_names(state),
        request=turn_request(state),
        execution_mode="react",
    )
    if violation is None:
        return None
    return ToolMessage(
        content=f"ERROR: {violation.llm_message()}",
        tool_call_id=call["id"],
        name=call["name"],
        status="error",
    )


def _repetition_guard(
    call: ToolCall,
    state: MessagesState,
) -> tuple[dict[str, int], ToolMessage | None, bool]:
    settings = get_settings()
    digests, verdict = register_call(
        dict(state.get("react_call_digests") or {}),
        compute_call_digest(call["name"], call["args"], settings.secret_key),
        block_threshold=settings.react_repeated_call_block_threshold,
        terminal_threshold=settings.react_repeated_call_terminal_threshold,
    )
    if verdict == "allow":
        return digests, None, False
    react_repeated_calls_total.labels(tool_name=call["name"], verdict=verdict).inc()
    logger.warning("react_repeated_call_blocked", tool_name=call["name"], verdict=verdict)
    return (
        digests,
        tool_call_not_run(repeated_call_message(verdict), call["id"], call["name"]),
        verdict == "terminal",
    )


def _recovery_guard(call: ToolCall, state: MessagesState) -> ToolMessage | None:
    if not state.get("react_recovery_passes"):
        return None
    manifest = available_manifest(call["name"])
    if manifest is not None and is_pure_read_tool(manifest):
        return None
    # The rule, then what the answer tells: the act's state as the person sees it. Told the
    # mechanism alone, a loop wrote it into the answer, « this pass only allows reading the
    # site » (production, 2026-12-11; ADR-336 amendment 2026-12-11).
    return tool_call_not_run(
        f"This call was not executed: {RECOVERY_READ_ONLY_RULE}, and this one can act. "
        "The action stays as the earlier calls of this turn left it (done, awaiting the "
        "person, or not done): tell them that state and, when it is not done, what blocked "
        "it and what they can do; never this refusal.",
        call["id"],
        call["name"],
    )


def _journey_guard(call: ToolCall, state: MessagesState) -> ToolMessage | None:
    """No other journey of its kind starts once the person answered about one.

    A call that asked the person an act and went on to its end — or stopped on
    their refusal — closes its exclusive scope for the turn (ADR-059 amendment
    (k), owner decision): the rest of the request runs, no second journey does.
    The asking call itself is never refused: it is the one that goes on.
    """
    asking = state.get(STATE_KEY_REACT_ASKING_CALL)
    if not asking or asking["call"]["id"] == call["id"]:
        return None
    scope = _exclusive_scope(call["name"])
    if scope is None or scope != _exclusive_scope(asking["call"]["name"]):
        return None
    logger.info("react_journey_closed_for_turn", tool_name=call["name"], scope=scope)
    return tool_call_not_run(
        "Not run: the person already answered about an act of a task of this kind in this "
        "turn, and no other one starts after that. Report what was done and what remains; "
        "the person can ask for the rest in a new message.",
        call["id"],
        call["name"],
    )


def _exclusive_scope(tool_name: str) -> str | None:
    manifest = available_manifest(tool_name)
    return manifest.exclusive_scope if manifest is not None else None


def asked_in_the_loop(tool_name: str, state: MessagesState) -> bool:
    """Whether the loop asks the person before this call (``react_hitl_map``).

    A call the running routine pre-approved is never asked — nobody is there —
    and never filed as the person's confirmation: it reaches the gate unapproved
    and the gate files the routine's pre-approval (spec 2026-10-29 D9).
    """
    asked = bool(state.get("react_hitl_map", {}).get(tool_name, False))
    return asked and not is_preapproved(tool_name)


async def _approve(
    call: ToolCall, state: MessagesState, ports: CallPorts, config: RunnableConfig
) -> ToolMessage | None:
    if not asked_in_the_loop(call["name"], state):
        return None
    if turn_has_nobody_to_ask():
        # N10: a question nobody can answer would wait on the person's thread
        # and read their next message as its answer. Refuse as the gate does,
        # and file it as the gate does, under the call's own scope.
        with effect_scope(react_call_scope(config, call["id"], approved=False)):
            await record_loop_refusal(
                call["name"], dict(call["args"]), source=current_turn_source()
            )
        return tool_call_not_run(UNATTENDED_REFUSAL_MESSAGE, call["id"], call["name"])
    decision = ports.interrupt(
        {
            "action_requests": [
                {"type": "tool_confirmation", "tool_name": call["name"], "tool_args": call["args"]}
            ],
            "generate_question_streaming": True,
            "user_language": resolve_language(state.get("user_language")),
            "user_timezone": state.get("user_timezone", DEFAULT_USER_DISPLAY_TIMEZONE),
            "hitl_type": HitlInteractionType.TOOL_CONFIRMATION.value,
        }
    )
    action = decision.get("action") if isinstance(decision, Mapping) else None
    approved = action in ("confirm", "approve")
    react_agent_hitl_interrupts_total.labels(
        tool_name=call["name"], decision="approve" if approved else "reject"
    ).inc()
    if approved:
        return None
    return tool_call_not_run(
        f"Action '{call['name']}' was declined by the user.", call["id"], call["name"]
    )


def _unknown(call: ToolCall) -> Executed:
    reason = classify_unresolved_tool_call(call["name"])
    react_unknown_tool_calls_total.labels(reason=reason).inc()
    logger.warning("react_tool_call_unresolved", tool_name=call["name"], reason=reason)
    return Executed(
        ToolMessage(
            content=f"Tool '{call['name']}' not found.",
            tool_call_id=call["id"],
            name=call["name"],
            status="error",
        )
    )


def _observe(call: ToolCall, state: MessagesState, raw: object) -> dict[str, object] | None:
    return observe_requested_outcome(
        call["name"],
        call["args"],
        raw,
        requirements=requested_requirements(state),
        timezone=state.get("user_timezone") or DEFAULT_USER_DISPLAY_TIMEZONE,
    )


def _process(
    call: ToolCall, raw: object, wrapper: ReactToolWrapper, ports: CallPorts, state: MessagesState
) -> Executed:
    wrapper._accumulated_registry.clear()
    content, block = wrapper._render_result(raw, budget_tokens=ports.result_budget)
    drafts = ports.draft(raw, call["name"])
    status = tool_message_status(raw)
    answer = ToolMessage(
        content=content,
        tool_call_id=call["id"],
        name=call["name"],
        status="error" if status == "error" else "success",
        artifact=call_artifact(raw),
        # Beside the failure's code, what the read returned (integers only): the
        # live trace shows it under the call's line.
        response_metadata={**tool_message_metadata(raw), **item_counts(block)},
    )
    return Executed(
        answer,
        registry=_mapping(wrapper._accumulated_registry),
        drafts=[_mapping(draft) for draft in drafts],
        activated_skill=activated_skill_of(raw),
        productive=is_productive_result(raw),
        evidence=read_evidence(raw),
        requested_evidence=_observe(call, state, raw),
    )


def _timeout(call: ToolCall, bound: float, elapsed: float, state: MessagesState) -> Executed:
    logger.warning(
        "react_execute_tools_timeout",
        tool_name=call["name"],
        timeout_seconds=bound,
        elapsed_seconds=round(elapsed, 1),
        enforced_by="react_budget" if elapsed >= bound * TIMEOUT_ATTRIBUTION_MARGIN else "tool",
    )
    return Executed(
        ToolMessage(
            content=tool_timeout_message(call["name"], bound_s=bound, elapsed_s=elapsed),
            tool_call_id=call["id"],
            name=call["name"],
            status="error",
        ),
        requested_evidence=_observe(
            call,
            state,
            {"success": False, "error_code": ToolErrorCode.TIMEOUT.value},
        ),
    )


def _failure(call: ToolCall, error: Exception, state: MessagesState) -> Executed:
    # An exception text may quote a provider answer or an argument (ADR-317): the
    # loop reads a structural failure, the log its type; a connector notice says the rest.
    logger.warning(
        "react_execute_tools_error",
        tool_name=call["name"],
        error_type=type(error).__name__,
    )
    emit_connector_notice_for_exception(error, tool_name=call["name"])
    return Executed(
        ToolMessage(
            content="INTERNAL_ERROR: The tool failed.",
            tool_call_id=call["id"],
            name=call["name"],
            status="error",
        ),
        requested_evidence=_observe(
            call,
            state,
            {"success": False, "error_code": ToolErrorCode.INTERNAL_ERROR.value},
        ),
    )


async def _invoke(
    call: ToolCall,
    state: MessagesState,
    config: RunnableConfig,
    ports: CallPorts,
) -> Executed:
    wrappers = ports.wrappers(
        state.get("react_tool_names") or [], state.get("react_hitl_map") or {}
    )
    wrapper = next((value for value in wrappers if value.name == call["name"]), None)
    if wrapper is None:
        return _unknown(call)
    tool_timeout = ports.timeout(call["name"], None)
    started = time.perf_counter()
    invocation_config = plan_proof_config(config_with_binding_evidence(config, state))
    before = effective_source_revision(invocation_config)
    try:
        injected = ports.runtime(
            wrapper._original_tool, dict(call["args"]), invocation_config, ports.store
        )
        approved = asked_in_the_loop(call["name"], state)
        with (
            effect_scope(react_call_scope(invocation_config, call["id"], approved=approved)),
            plan_proof_scope(invocation_config) as proof_window,
            records_in_reach(state.get("registry")),
            # What an effect's label names when its call carries only an id (ADR-367).
            publishing_label_items(state.get("registry")),
        ):
            # A pure read its tool's own window refused is run again once a slot frees,
            # as the pipeline does (ADR-017 amendment 2026-12-13).
            raw = await regulated_call(
                lambda: ports.invoke(
                    wrapper, injected, timeout=tool_timeout, state=state, tool_name=call["name"]
                ),
                tool_name=call["name"],
            )
        result = _process(call, raw, wrapper, ports, state)
        # Each reading's proof, then its epoch (ADR-022 amendment 2026-12-04).
        filed = file_readings(proof_window, result.registry, result=raw)
        result.registry_proofs, result.registry = filed.proofs, filed.registry or {}
    except GraphInterrupt:
        raise
    except TimeoutError:
        result = _timeout(call, tool_timeout, time.perf_counter() - started, state)
    except Exception as error:
        result = _failure(call, error, state)
    result.seconds = time.perf_counter() - started
    after = effective_source_revision(invocation_config)
    result.source_valid_after = (
        effective_source_cutoff(invocation_config) if after != before else None
    )
    result.source_revision = after
    react_agent_tools_called_total.labels(tool_name=call["name"]).inc()
    return result


def _draft_update(call: ToolCall, outcome: Executed, state: MessagesState) -> dict[str, object]:
    """The drafts a call prepared, on their way to the person's cards, one at a time (ADR-288).

    One call can hand up several: an iterative MCP task returns every
    confirmation its sub-loop queued (spec 2026-10-29 D5). They are never a
    pre-approved lot, so the dispatch asks for each in turn. A call that
    prepared none leaves the drafts of its message as they are.

    Outside a journey, the drafts join their message's hand-off: the loop goes on
    with the message's other calls and hands it off once nothing else may run
    (ADR-288 amendment 2026-12-12, ``react_execution.handoff_closing``).

    A call whose acts are steps of a journey states its record on them (ADR-059
    amendment (k)): the state keeps the call and that record, the drafts go to
    their cards without it, and the loop is NOT over — once the person answered,
    the same call runs its next part (``react_call_resume``) and the loop goes on.
    """
    record = next(
        (
            stated
            for draft in outcome.drafts
            if (stated := draft.get(CALL_REPORT_FIELD)) is not None
        ),
        None,
    )
    drafts = [
        {key: value for key, value in draft.items() if key != CALL_REPORT_FIELD}
        for draft in outcome.drafts
    ]
    if not drafts:
        return {}
    if record is None:
        return queued_drafts(state, str(call["id"]), drafts)
    return {
        "pending_draft_critique": drafts[0],
        "pending_drafts_queue": list(drafts[1:]),
        "pending_drafts_grouped": False,
        "confirmed_drafts": [],
        STATE_KEY_REACT_ASKING_CALL: {
            "call": {"id": call["id"], "name": call["name"], "args": dict(call["args"])},
            "record": record,
        },
    }


def _book(
    outcome: Executed, state: MessagesState, digests: dict[str, int], terminal: bool
) -> dict[str, object]:
    requested = list(state.get("requested_outcome_evidence") or [])
    if outcome.requested_evidence is not None:
        requested.append(outcome.requested_evidence)
    result: dict[str, object] = {
        "messages": [outcome.message],
        "react_call_digests": digests,
        "react_execution_evidence": outcome.evidence,
        "requested_outcome_evidence": requested,
        "react_script_runs": runs_spent(),
    }
    if outcome.seconds:
        result["react_tool_seconds"] = (
            float(state.get("react_tool_seconds") or 0.0) + outcome.seconds
        )
    if outcome.productive:
        result["react_productive_iterations"] = (
            int(state.get("react_productive_iterations") or 0) + 1
        )
    if terminal:
        result["react_iteration"] = get_settings().react_agent_max_iterations
    if outcome.source_valid_after is not None:
        result["semantic_source_valid_after"] = outcome.source_valid_after
        result["semantic_source_revision"] = outcome.source_revision
    if outcome.registry_proofs:
        result["semantic_registry_proofs"] = outcome.registry_proofs
        result["semantic_source_revision"] = outcome.source_revision
    if outcome.registry:
        result["registry"] = outcome.registry
        result["current_turn_registry"] = merge_registry_items(
            state.get("current_turn_registry"), outcome.registry
        )
    return result


def _sandbox_update(state: MessagesState, outcome: Executed) -> dict[str, object]:
    result: dict[str, object] = {}
    if outcome.activated_skill:
        result["react_activated_skills"] = [
            *(state.get("react_activated_skills") or []),
            outcome.activated_skill,
        ]
    return result


def _semantic_source_update(outcome: Executed, state: MessagesState) -> dict[str, object]:
    context = runtime_context_if_running()
    if context is None or not outcome.registry:
        return {}
    observed = registry_source_observations(
        outcome.registry,
        str(context.user_id),
        valid_after=outcome.source_valid_after or state.get("semantic_source_valid_after"),
        revision=outcome.source_revision,
        proofs=outcome.registry_proofs,
    )
    sources = dict(state.get("semantic_source_observations") or {})
    sources.update({ref: value.model_dump(mode="json") for ref, value in observed.items()})
    return {"semantic_source_observations": sources}


def _sandbox_items(registry: Mapping[str, object]) -> dict[str, object]:
    """Keep actual canonical records as JSON data rather than BaseModel repr strings."""
    return {
        key: value.model_dump(mode="json") if isinstance(value, RegistryItem) else value
        for key, value in registry.items()
    }


async def execute_call(
    state: MessagesState, config: RunnableConfig, ports: CallPorts
) -> dict[str, object]:
    """One call per invocation, with no mutable wrapper shared across tasks."""
    request = state["messages"][-1]
    if not isinstance(request, AIMessage) or not request.tool_calls:
        return {}
    call = request.tool_calls[0]
    seed_turn(
        runs_spent=int(state.get("react_script_runs") or 0),
        items=_sandbox_items(state.get("current_turn_registry") or {}),
    )
    digests, refused, terminal = _repetition_guard(call, state)
    refused = (
        refused
        or _recovery_guard(call, state)
        or _journey_guard(call, state)
        or await _semantic_guard(call, state, config)
    )
    if refused is None:
        refused = await _approve(call, state, ports, config)
    outcome = (
        Executed(refused) if refused is not None else await _invoke(call, state, config, ports)
    )
    return _booked(call, outcome, state, digests, terminal)


async def run_next_part(
    call: ToolCall, state: MessagesState, config: RunnableConfig, ports: CallPorts
) -> dict[str, object]:
    """Invoke again a call the person's answer resumed, and book what it returns.

    The call already passed the loop's guards when its first part ran: it is no
    repetition and asks no second approval. The caller publishes the record it
    resumes with and the key of the part it runs (``react_call_resume``).
    """
    outcome = await _invoke(call, state, config, ports)
    digests = dict(state.get("react_call_digests") or {})
    return _booked(call, outcome, state, digests, terminal=False)


def _booked(
    call: ToolCall,
    outcome: Executed,
    state: MessagesState,
    digests: dict[str, int],
    terminal: bool,
) -> dict[str, object]:
    result = _book(outcome, state, digests, terminal)
    result.update(_draft_update(call, outcome, state))
    result.update(_sandbox_update(state, outcome))
    result.update(_semantic_source_update(outcome, state))
    return result
