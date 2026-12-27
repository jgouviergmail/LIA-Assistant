"""A proactive surface's work, done by the agents' loop with every reading tool (2026-12-26).

What the heartbeat retained is worked here before anyone is told: the loop reads and
searches with every reading tool the account's chat offers (``build_turn_catalogue`` with
``read_only=True``: no tool that acts, no third-party tool), whatever the heartbeat's
source switches say — they decide what may trigger a notification, never what the work may
read (owner rule 2026-12-26). It writes the finished message itself, or declares that
nothing is worth telling (``<lia_nothing_new/>``, read through ``answer_declarations``).

What is this module's own:

- **the person.** No turn carries the loop, so it is given their context explicitly
  (identity, language, zone, connectors, a dependency container closed here).
- **the tools.** Deferred where the slot's model defers them (one declaration per provider,
  the chat's groups); else the most relevant to the task under the slot's eager ceiling.
  Never a tool that carries SMS (``SMS_EVIDENCE_TOOLS``): a loop of its own revalidates none.
- **the guards.** An address never read is refused unrun (``react_runner_provenance``); a
  call is asked only while the account's ceilings allow it (``spend_blocked``); after each
  tool result the rules are repeated (a rule said once at the start loses against the task,
  measured 2026-12-25).
- **the accounting.** Every call of the loop, and every model call a tool makes on the loop's
  config, is captured and handed back to the caller, which bills it once with what it
  decides; a work that is cancelled or outlives its clock bills what it spent itself.
- **the reading.** A finished message, nothing, or a failure: an erroring, declined, cut or
  empty loop, one that outlived its clock or met a ceiling, is never a message.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

import structlog
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.types import Command

from src.core.config import settings
from src.core.context import (
    active_connector_types_ctx,
    get_request_tool_manifests,
    request_tool_manifests_ctx,
)
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.tool_capacity import eager_tool_ceiling, slot_tool_capacity
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.context.store import get_tool_context_store
from src.domains.agents.dependencies import ToolDependencies
from src.domains.agents.nodes.react_tool_binding import tool_groups, tool_groups_block
from src.domains.agents.nodes.react_turn_layout import slot_provider
from src.domains.agents.registry.agent_registry import get_global_registry
from src.domains.agents.services.answer_declarations import split_declarations
from src.domains.agents.services.nothing_new import NOTHING_NEW_TAG_NAME, is_complete_declaration
from src.domains.agents.services.react_tool_selector import wrap_react_tools
from src.domains.agents.services.turn_catalogue import build_turn_catalogue
from src.domains.agents.sms.schemas import SMS_EVIDENCE_TOOLS
from src.domains.agents.tools.connector_requirements import active_connector_types_of
from src.domains.agents.tools.react_runner import (
    ReactSubAgentResult,
    ReactSubAgentRunner,
    SubAgentOutcome,
)
from src.domains.agents.tools.react_runner_budget import recursion_limit_for_rounds
from src.domains.agents.tools.react_runner_closing import ClosingState
from src.domains.agents.tools.react_runner_deferral import DeferredToolsMiddleware
from src.domains.agents.tools.react_runner_provenance import UrlProvenanceMiddleware
from src.domains.shared.proactive_work import (
    WorkOutcome,
    WorkReading,
    WorkRequest,
    install_proactive_worker,
)
from src.domains.usage_limits.enforcement import spend_blocked
from src.infrastructure.database import get_db_context
from src.infrastructure.llm.token_capture import TokenCaptureHandler
from src.infrastructure.llm.tool_deferral import deferral_mechanism
from src.infrastructure.owner_identity_reader import load_owner_identity
from src.infrastructure.proactive.tracking import ambient_run_id, capture_spend_on_failure

logger = structlog.get_logger(__name__)

#: The thread prefix of a work's loop: what it saves as context is filed under it alone.
_THREAD_PREFIX: Final = "proactive_work"
#: How the ledger names a work's spend when the work had to bill it itself.
_SPEND_TARGET: Final = "proactive_work"


class _SpendWatch(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Asks the account's ceilings before each call; a no ends the loop with no call."""

    def __init__(self, user_id: UUID) -> None:
        super().__init__()
        self._user_id = user_id
        self.stopped = False

    async def awrap_model_call(
        self,
        request: ModelRequest[LiaRuntimeContext],
        handler: Callable[[ModelRequest[LiaRuntimeContext]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        """Ask for the reply, or end the loop in its place when a ceiling is reached."""
        if await spend_blocked(self._user_id):
            self.stopped = True
            return ModelResponse(result=[AIMessage(content="")])
        return await handler(request)


class _Reminder(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Repeats the rules after each tool result, inside it: nothing follows the results."""

    def __init__(self, reminder: str) -> None:
        super().__init__()
        self._reminder = reminder.strip()

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        """Run the call, then append the reminder to what it returned."""
        result = await handler(request)
        if not self._reminder or not isinstance(result, ToolMessage):
            return result
        if isinstance(result.content, str):
            return result.model_copy(update={"content": f"{result.content}\n\n{self._reminder}"})
        blocks = [*result.content, {"type": "text", "text": self._reminder}]
        return result.model_copy(update={"content": blocks})


@dataclass(frozen=True, slots=True)
class _Binding:
    """How the loop offers its tools: which, through what, and what its prompt announces."""

    tools: list[BaseTool]
    middleware: tuple[AgentMiddleware[ClosingState, LiaRuntimeContext], ...]
    announcement: str


async def _ranked(tools: Sequence[BaseTool], task: str, manifests: Sequence[Any]) -> list[BaseTool]:
    """The tools, most relevant to the task first; their order when it cannot be read."""
    try:
        from src.domains.agents.services.tool_selector import get_tool_selector

        selector = await get_tool_selector()
        order = selector.rank_tools(await selector.embed_query(task), manifests)
    except Exception as exc:  # noqa: BLE001 — a ranking that fails keeps the declared order
        logger.warning("proactive_work_ranking_unavailable", error_type=type(exc).__name__)
        return list(tools)
    position = {name: index for index, name in enumerate(order)}
    return sorted(tools, key=lambda tool: position.get(tool.name, len(position)))


async def _binding(
    slot: str, tools: Sequence[BaseTool], task: str, manifests: Sequence[Any]
) -> _Binding:
    """Deferred where the slot's model defers tools, else the relevant ones under its ceiling."""
    mechanism = deferral_mechanism(slot_provider(slot)) if slot_tool_capacity(slot).defers else None
    if mechanism is not None:
        groups = tool_groups(tools)
        return _Binding(
            list(tools),
            (DeferredToolsMiddleware(mechanism, groups),),
            tool_groups_block(groups) if mechanism.announces_groups else "",
        )
    ceiling = eager_tool_ceiling(slot)
    if len(tools) <= ceiling:
        return _Binding(list(tools), (), "")
    return _Binding((await _ranked(tools, task, manifests))[:ceiling], (), "")


async def _loop(
    request: WorkRequest, capture: TokenCaptureHandler, watch: _SpendWatch
) -> ReactSubAgentResult:
    """The loop, for its person, on the tools their chat would offer a reading.

    Args:
        request: What to work on.
        capture: Accounts every call.
        watch: Asks the ceilings before every call.

    Returns:
        How the runner says the loop ended.
    """
    user_id = request.user_id
    connectors = await active_connector_types_of(user_id)
    async with get_db_context() as db:
        # One container for the work, owned and closed here: it caches the connector
        # clients a tool opens, whose sockets must not outlive the work (ADR-283).
        deps = ToolDependencies(db_session=db)
        connectors_token = active_connector_types_ctx.set(connectors)
        manifests_token = None
        try:
            # The work's catalogue, read-only by the catalogue's own last filter: the loop's
            # groups and every tool's own checks read it, a delegated sub-agent included.
            manifests_token = request_tool_manifests_ctx.set(
                await build_turn_catalogue(
                    get_global_registry(), user_id, connectors, read_only=True
                )
            )
            manifests = get_request_tool_manifests()
            # A loop of its own revalidates no SMS: it never binds a tool that carries one.
            tools = [t for t in wrap_react_tools(manifests) if t.name not in SMS_EVIDENCE_TOOLS]
            binding = await _binding(request.slot, tools, request.task, manifests)
            thread = f"{_THREAD_PREFIX}_{user_id}"
            person = LiaRuntimeContext(
                user_id=user_id,
                thread_id=thread,
                conversation_id=thread,
                store=await get_tool_context_store(),
                language=request.language,
                timezone=request.timezone,
                deps=deps,
                is_automated_source=True,
                owner_identity=await load_owner_identity(user_id),
            )
            values = {**request.prompt_values, "tool_groups": binding.announcement}
            return await ReactSubAgentRunner(request.slot, request.prompt_name).run(
                task=request.task,
                tools=binding.tools,
                prompt_vars=values,
                thread_prefix=_THREAD_PREFIX,
                recursion_limit=recursion_limit_for_rounds(request.max_rounds),
                callbacks=[capture],
                middleware=[
                    watch,
                    _Reminder(request.reminder),
                    UrlProvenanceMiddleware("\n".join(values.values())),
                    *binding.middleware,
                ],
                context=person,
            )
        finally:
            if manifests_token is not None:
                request_tool_manifests_ctx.reset(manifests_token)
            active_connector_types_ctx.reset(connectors_token)
            await deps.aclose()


def _failed(failure: str, rounds: int, capture: TokenCaptureHandler, model: str) -> WorkReading:
    return WorkReading(WorkOutcome.FAILED, failure=failure, rounds=rounds, **_spent(capture, model))


def _spent(capture: TokenCaptureHandler, model: str) -> dict[str, Any]:
    return {
        "tokens_in": capture.tokens_in,
        "tokens_out": capture.tokens_out,
        "tokens_cache": capture.tokens_cache,
        "tokens_cache_write": capture.tokens_cache_write,
        "billing_records": capture.get_billing_records(model),
    }


def _failure_of(result: ReactSubAgentResult, watch: _SpendWatch) -> str | None:
    """Why a finished loop gives no message, or None when it may: the most telling first."""
    if watch.stopped:
        return "spend_blocked"
    if result.outcome is SubAgentOutcome.ERROR:
        return result.failure_kind or "error"
    if result.refusal is not None:
        return "refused"
    if result.truncated:
        return "truncated"
    if result.outcome is SubAgentOutcome.EMPTY:
        return "empty"
    return None


def _reading(
    result: ReactSubAgentResult, watch: _SpendWatch, capture: TokenCaptureHandler, model: str
) -> WorkReading:
    """What a finished loop means, with what it spent."""
    rounds = result.iteration_count
    failure = _failure_of(result, watch)
    if failure is not None:
        return _failed(failure, rounds, capture, model)
    text, declarations = split_declarations(result.final_message)
    if any(
        reading.name == NOTHING_NEW_TAG_NAME and is_complete_declaration(reading.raw)
        for reading in declarations
    ):
        return WorkReading(WorkOutcome.NOTHING, rounds=rounds, **_spent(capture, model))
    if not text.strip():
        return _failed("empty", rounds, capture, model)
    return WorkReading(
        WorkOutcome.MESSAGE, message=text.strip(), rounds=rounds, **_spent(capture, model)
    )


async def run_proactive_work(request: WorkRequest) -> WorkReading:
    """Work on what a proactive surface retained, and say how it ended.

    Args:
        request: What to work on, and how to write it.

    Returns:
        The reading. Every failure is a reading; what a failure that escaped the loop
        spent (its clock, its setup) was billed here, so the reading carries none of it.

    Raises:
        asyncio.CancelledError: The work was cancelled; what it spent is billed first.
    """
    model = get_llm_config_for_agent(settings, request.slot).model
    capture = TokenCaptureHandler(model)
    watch = _SpendWatch(request.user_id)
    try:
        async with capture_spend_on_failure(
            capture,
            user_id=request.user_id,
            task_type=request.spend_task_type,
            target_id=_SPEND_TARGET,
            model_name=model,
            source="proactive",
            run_id=ambient_run_id(),
        ):
            async with asyncio.timeout(request.bound_seconds):
                result = await _loop(request, capture, watch)
    except TimeoutError:
        logger.warning("proactive_work_timeout", user_id=str(request.user_id))
        return WorkReading(WorkOutcome.FAILED, failure="timeout")
    except Exception as exc:
        logger.warning(
            "proactive_work_failed", user_id=str(request.user_id), error_type=type(exc).__name__
        )
        return WorkReading(WorkOutcome.FAILED, failure="setup")
    reading = _reading(result, watch, capture, model)
    logger.info(
        "proactive_work_done",
        user_id=str(request.user_id),
        outcome=reading.outcome.value,
        failure=reading.failure,
        rounds=reading.rounds,
        message_length=len(reading.message),
        tokens_in=reading.tokens_in,
        tokens_out=reading.tokens_out,
    )
    return reading


install_proactive_worker(run_proactive_work)

__all__ = ["run_proactive_work"]
