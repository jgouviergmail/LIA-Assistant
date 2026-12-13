"""
MCP ReAct Tools — Iterative MCP interaction via ReAct sub-agent.

When an MCP server is configured with ``iterative_mode=true``, the planner sees
a single ``mcp_server_task`` tool instead of individual server tools. This tool
launches a ReAct agent that interacts with the server iteratively:

1. If a documentation tool exists (e.g., read_me), call it first
2. Plan the approach based on documentation or tool descriptions
3. Execute tools in logical order with error recovery

The ``_MCPReActWrapper`` converts ``UnifiedToolOutput`` to string for the ReAct LLM
while accumulating registry items (e.g., MCP App HTML widgets) for propagation
back to the parent graph.

Supports both admin MCP (``mcp_server_task_tool``) and per-user MCP
(``mcp_user_server_task_tool``) servers.

Phase: ADR-062 — Agent Initiative Phase + MCP Iterative Support
Created: 2026-03-24
"""

from __future__ import annotations

import asyncio
from contextlib import nullcontext, suppress
from itertools import count
from operator import itemgetter
from typing import Annotated, Any, Final

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, InjectedToolArg, tool
from pydantic import PrivateAttr

from src.core.config import settings
from src.core.tool_outcome import explicit_success
from src.domains.agents.context.runtime_context import LiaRuntimeContext, tool_runtime_context
from src.domains.agents.data_registry.merge import merge_registry_items_into
from src.domains.agents.effects.scope import current_scope, effect_scope, sub_call_scope
from src.domains.agents.orchestration.step_results import PENDING_DRAFTS_KEY, drafts_of
from src.domains.agents.tools.mcp_task_record import pending_approval_line, with_record
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import (
    ReactSubAgentRunner,
    SubAgentOutcome,
    failure_code_of,
    failure_sentence,
    partial_fields,
)
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.agents.tools.sub_loop_outcomes import record_failure, record_outcome
from src.domains.agents.tools.tool_registry import get_all_tools
from src.domains.agents.utils.rate_limiting import rate_limit
from src.infrastructure.mcp.iterative_identity import user_tools_for_prefix
from src.infrastructure.mcp.tool_adapter import MCPToolAdapter
from src.infrastructure.mcp.tool_aliases import allocate_tool_aliases
from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)

logger = structlog.get_logger(__name__)

_AGENT_NAME = "mcp_react"

#: Private keyword carrying the model's call id from ``_to_args_and_kwargs`` to
#: ``_arun`` inside ONE call (spec D4); popped before the server is reached.
_SUB_CALL_ID_KWARG: Final[str] = "__lia_sub_call_id__"

#: One clock for every wrapper of the process: each inner call takes its number
#: when it STARTS, so a task's drafts and acts read back in the model's call
#: order, across wrappers and for concurrent calls alike.
_CALL_ORDER = count()


# =============================================================================
# MCP ReAct Wrapper — String output + registry capture for ReAct loop
# =============================================================================


class _MCPReActWrapper(BaseTool):
    """Wrapper that converts MCP tool adapter output to string for ReAct LLM.

    The ReAct agent needs string results to reason about tool outputs.
    MCPToolAdapter/UserMCPToolAdapter return UnifiedToolOutput (rich object
    with registry items).

    This wrapper:
    - Returns ``result.message`` (string) to the ReAct LLM
    - Accumulates all ``registry_updates`` (e.g., MCP App HTML widgets) in a
      PrivateAttr for later propagation to the parent graph
    - Keeps every confirmation an inner call owes for the END of the task and
      returns one technical line instead (spec D5), and notes each call that
      succeeded — the task's code-written record reads both (spec D6). Since the
      owner's decision of 2026-10-31 a task one of whose tools would ask is asked
      before it starts, so its approved scope covers every inner call: this is the
      safety net of a task run unapproved, never a confirmation lost
    - Exposes the original tool's ``args_schema`` for correct tool calling
    - Uses the short MCP tool name (``create_view``, not ``mcp_excalidraw_create_view``)
    """

    _inner: MCPToolAdapter | UserMCPToolAdapter = PrivateAttr()
    _accumulated_registry: dict[str, Any] = PrivateAttr(default_factory=dict)
    # Spec D5/D6: the confirmations this tool's calls queued, and the calls that
    # succeeded — each stamped with its call's place in the task and named by
    # this tool's own (sanitised) name, the name the sub-agent called.
    _pending: list[tuple[int, str, dict[str, Any]]] = PrivateAttr(default_factory=list)
    _performed: list[tuple[int, str]] = PrivateAttr(default_factory=list)

    def __init__(
        self, inner: MCPToolAdapter | UserMCPToolAdapter, *, model_alias: str | None = None
    ) -> None:
        """Initialize wrapper from an MCPToolAdapter or UserMCPToolAdapter.

        Args:
            inner: The original MCP tool adapter to wrap.
        """
        server_key = str(getattr(inner, "server_id", None) or getattr(inner, "server_name", ""))
        name = (
            model_alias
            or allocate_tool_aliases({(server_key, inner.mcp_tool_name): inner.mcp_tool_name})[
                (server_key, inner.mcp_tool_name)
            ]
        )
        super().__init__(
            name=name,
            description=inner.description,
            args_schema=inner.args_schema,
        )
        self._inner = inner

    @property
    def tool_call_schema(self) -> dict[str, Any]:
        """Keep the original MCP aliases through the ReAct wrapper as well."""
        return self._inner.tool_call_schema

    def _to_args_and_kwargs(
        self, tool_input: str | dict[str, Any], tool_call_id: str | None
    ) -> tuple[tuple[str, ...], dict[str, Any]]:
        """Use the adapter's wire projection, and carry the call's own id along.

        The id rides the call's arguments to ``_arun`` (spec D4). LangChain
        prepares them BEFORE it copies the context, so a ``ContextVar`` set here
        would survive the call and hand its id to the next one.
        """
        args, kwargs = self._inner._to_args_and_kwargs(tool_input, tool_call_id)
        return args, {**kwargs, _SUB_CALL_ID_KWARG: tool_call_id}

    async def _arun(self, **kwargs: Any) -> str:
        """Execute the inner MCP tool and return string result.

        The inner call runs under its OWN ledger key, derived from the scope in
        force and the model's call id (``sub_call_scope``): two acts of one
        task are two effects, never one served to the other.

        Captures registry items (MCP App widgets, etc.) in _accumulated_registry
        for later collection by ReactSubAgentRunner.

        Errors are caught and returned as string messages so the ReAct agent
        can reason about them and retry with corrected parameters.

        Args:
            **kwargs: Tool arguments, plus the private call id the wrapper
                attached in ``_to_args_and_kwargs`` (never sent to the server).

        Returns:
            String representation of the tool result for ReAct LLM context.
        """
        child = sub_call_scope(current_scope(), kwargs.pop(_SUB_CALL_ID_KWARG, None))
        order = next(_CALL_ORDER)
        try:
            with effect_scope(child) if child is not None else nullcontext():
                result = await self._inner._arun(**kwargs)
        except asyncio.CancelledError:
            # A user stop must cancel the whole ReAct loop, never become a
            # tool-error string the agent reasons about.
            raise
        except BaseException as exc:
            # Return error as string so the ReAct agent can reason and retry
            # instead of crashing the entire sub-agent loop; its message is marked failed.
            record_failure()
            return self._error_line(exc)
        record_outcome(result)
        return self._settle(result, order)

    def _error_line(self, exc: BaseException) -> str:
        """What the sub-agent reads for a call that raised, and its log line."""
        error_msg = _innermost_message(exc)
        # The user adapter already recorded this failed operation. Keep
        # wrapper unwinding available without multiplying retained errors.
        log_failure = (
            logger.debug if isinstance(self._inner, UserMCPToolAdapter) else logger.warning
        )
        log_failure(
            "mcp_react_wrapper_tool_error",
            tool_name=self.name,
            error=error_msg,
            error_type=type(exc).__name__,
        )
        return f"ERROR: {error_msg}"

    def _settle(self, result: Any, order: int) -> str:
        """Keep what the call produced for the task; return what the sub-agent reads.

        Args:
            result: The inner tool's result.
            order: The call's place in the task (``_CALL_ORDER``).

        Returns:
            The text for the sub-agent's context.
        """
        # Capture registry items (MCP App HTML, etc.) — a queued draft's card too.
        if hasattr(result, "registry_updates") and result.registry_updates:
            merge_registry_items_into(self._accumulated_registry, result.registry_updates)

        # Spec D5: a call that owes the person's approval is kept for the end of
        # the task; the sub-agent reads one technical line, never the person's
        # preview — told nothing, it announced 11 times in 50 an act not done.
        drafts = drafts_of(result, self._inner.name, None)
        if drafts:
            self._pending.extend((order, self.name, draft) for draft in drafts)
            return pending_approval_line()
        if explicit_success(result):
            self._performed.append((order, self.name))

        # Return string for ReAct LLM. The MCP adapters keep `message` to a
        # count summary and put the rows in structured_data/registry for the
        # pipeline's registry-aware response node — a message-only return
        # left the sub-agent unable to restitute ANY detail (measured
        # 2026-09-02: "les transactions ont ete identifiees, mais leurs
        # details ne me sont pas restitues", or a fabricated table). Same
        # contract as ReactToolWrapper: message + Data block projected item by
        # item under the token budget (ADR-286), third-party payloads wrapped
        # as external content.
        if hasattr(result, "message"):
            return compose_tool_message(result, tool_name=self.name)
        return str(result)

    def _run(self, **kwargs: Any) -> str:
        """MCP tools are async only."""
        raise NotImplementedError("MCP ReAct wrapper is async only.")


# =============================================================================
# Helpers
# =============================================================================


def _innermost_message(exc: BaseException) -> str:
    """The message of the error an ExceptionGroup nests, or the error's own."""
    error_msg = str(exc)
    # ExceptionGroup nests the real error — extract it
    if hasattr(exc, "exceptions"):
        for sub in exc.exceptions:
            if hasattr(sub, "exceptions"):
                for inner in sub.exceptions:
                    error_msg = str(inner)
            else:
                error_msg = str(sub)
    return error_msg


def _wrap_server_tools(
    adapters: list[MCPToolAdapter] | list[UserMCPToolAdapter],
) -> list[_MCPReActWrapper]:
    preferred = {
        (
            str(getattr(adapter, "server_id", None) or getattr(adapter, "server_name", "")),
            adapter.mcp_tool_name,
        ): adapter.mcp_tool_name
        for adapter in adapters
    }
    aliases = allocate_tool_aliases(preferred)
    return [
        _MCPReActWrapper(
            adapter,
            model_alias=aliases[
                (
                    str(getattr(adapter, "server_id", None) or getattr(adapter, "server_name", "")),
                    adapter.mcp_tool_name,
                )
            ],
        )
        for adapter in adapters
    ]


def _get_mcp_server_tools_for_react(server_name: str) -> list[_MCPReActWrapper]:
    """Get MCP tools wrapped for ReAct consumption.

    Selects the exact owning server on each actual adapter and wraps its RPCs.

    Args:
        server_name: MCP server name (e.g., "excalidraw").

    Returns:
        List of _MCPReActWrapper instances with short tool names.
    """
    all_tools = get_all_tools()
    adapters: list[MCPToolAdapter] = []
    for tool_instance in all_tools.values():
        if isinstance(tool_instance, MCPToolAdapter) and tool_instance.server_name == server_name:
            adapters.append(tool_instance)
    return _wrap_server_tools(adapters)


def _get_user_mcp_server_tools_for_react(server_id_prefix: str) -> list[_MCPReActWrapper]:
    """Get user MCP tools from ContextVar, wrapped for ReAct consumption.

    Resolves the registered prefix to one full UUID and wraps that server's tools.

    Args:
        server_id_prefix: Allocated unique prefix published by the registered task.

    Returns:
        List of _MCPReActWrapper instances with short tool names.
    """
    from src.core.context import user_mcp_tools_ctx

    user_ctx = user_mcp_tools_ctx.get()
    if not user_ctx:
        return []

    return _wrap_server_tools(user_tools_for_prefix(server_id_prefix, user_ctx.tool_instances))


# =============================================================================
# Shared ReAct execution logic
# =============================================================================


def _has_mcp_app_tools(server_tools: list[_MCPReActWrapper]) -> bool:
    """Check if any tool in the list has an MCP App resource URI.

    MCP App servers expose interactive HTML widgets (e.g., Excalidraw diagrams).
    They benefit from a more capable LLM for the ReAct loop.

    Args:
        server_tools: Wrapped MCP tools to check.

    Returns:
        True if at least one tool has an app_resource_uri.
    """
    return any(getattr(tool._inner, "app_resource_uri", None) for tool in server_tools)


def _journal(
    server_tools: list[_MCPReActWrapper],
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """What a task's calls queued for approval and performed, in the model's call order.

    Args:
        server_tools: The task's own wrappers.

    Returns:
        The queued drafts, the tool name of each, and the tool name of each call
        that succeeded — the sub-loop's own names, sanitised by
        ``allocate_tool_aliases``.
    """
    by_order = itemgetter(0)
    pending = sorted((entry for tool in server_tools for entry in tool._pending), key=by_order)
    performed = sorted((entry for tool in server_tools for entry in tool._performed), key=by_order)
    return (
        [draft for _order, _name, draft in pending],
        [name for _order, name, _draft in pending],
        [name for _order, name in performed],
    )


def _task_closing(message: str, server_tools: list[_MCPReActWrapper]) -> tuple[str, dict[str, Any]]:
    """The task's message with the code's record of its calls, and what it asks to confirm.

    Spec D5/D6: every confirmation the sub-loop queued is handed up (the
    pipeline queues each draft of a step, ReAct queues all but the first), and
    the record — written from the calls, never from the model's account — closes
    the message the next reader trusts over the narrative.

    Args:
        message: The sub-agent's answer, or the failure the code wrote.
        server_tools: The task's own wrappers.

    Returns:
        The message to publish, and the output metadata (empty when nothing awaits).
    """
    pending, awaiting, performed = _journal(server_tools)
    # The record is presented as the system's: it names calls by the sub-loop's
    # sanitised tool names, never by an RPC name a third-party server chose —
    # text the record would otherwise vouch for.
    record = with_record(message, performed, awaiting)
    metadata: dict[str, Any] = (
        {"requires_confirmation": True, PENDING_DRAFTS_KEY: pending} if pending else {}
    )
    return record, metadata


async def _run_mcp_react_task(
    server_tools: list[_MCPReActWrapper],
    server_name: str,
    task: str,
    thread_prefix: str,
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    extra_structured_data: dict[str, Any] | None = None,
    account_scoped: bool = False,
) -> UnifiedToolOutput:
    """Run a ReAct agent on a set of MCP tools.

    Shared core logic for both admin and user MCP iterative task tools.
    Automatically selects a more capable LLM for MCP App servers (those with
    interactive HTML widgets like Excalidraw).

    Args:
        server_tools: Wrapped MCP tools for the ReAct agent.
        server_name: Human-readable server name (for prompt and display).
        task: Natural language task description.
        thread_prefix: Unique prefix for the ReAct thread.
        runtime: Parent ToolRuntime for callback propagation.
        extra_structured_data: Additional fields for structured_data output.
        account_scoped: True when the server's credential is the user's own —
            fills the prompt's ``{auth_context}`` variable with
            :func:`account_scope_note`. Kept empty otherwise: the fact is
            derived from ``auth_type``, never asserted (2026-09-02).

    Returns:
        UnifiedToolOutput with ReAct result and accumulated registry items.
    """
    # MCP App servers (with interactive widgets) use a dedicated, more capable LLM
    llm_type = "mcp_app_react_agent" if _has_mcp_app_tools(server_tools) else "mcp_react_agent"
    prompt_vars = {
        "server_name": server_name,
        "auth_context": account_scope_note(server_name) if account_scoped else "",
    }
    runner = ReactSubAgentRunner(llm_type, "mcp_react_agent_prompt")
    react_result = await runner.run(
        task=task,
        tools=server_tools,
        prompt_vars=prompt_vars,
        parent_runtime=runtime,
        thread_prefix=thread_prefix,
        recursion_limit=settings.mcp_react_max_iterations,
        display_name=f"MCP Iterative: {server_name}",
    )

    if (
        react_result.outcome is SubAgentOutcome.ANSWERED
        and react_result.iteration_count == 0
        and server_tools
    ):
        # The sub-agent exists solely to operate this server's tools, so a
        # completion with ZERO tool calls almost certainly speculated instead
        # of acting (measured 2026-09-02 on GitHub: 3 runs out of 4 answered
        # "I need your username" without ever trying search_repositories).
        # The pipeline's step retry hid exactly this while ReAct surfaced the
        # first answer — one deterministic retry gives both modes the same
        # robustness. Single retry only: a second speculative answer stands,
        # the model must not buy iterations with refusals (ADR-248 doctrine).
        # Only an ANSWER is retried: a failed run also counts zero tool calls,
        # and replaying it would buy a second loop with a provider's failure.
        logger.info(
            "mcp_react_zero_iteration_retry",
            server_name=server_name,
        )
        react_result = await runner.run(
            task=task,
            tools=server_tools,
            prompt_vars=prompt_vars,
            parent_runtime=runtime,
            thread_prefix=thread_prefix,
            recursion_limit=settings.mcp_react_max_iterations,
            display_name=f"MCP Iterative: {server_name}",
        )

    # Prometheus: MCP ReAct invocations + iteration distribution (dashboard 10)
    with suppress(Exception):
        from src.infrastructure.observability.metrics_mcp import (
            mcp_react_invocations_total,
            mcp_react_iterations_histogram,
        )

        answered = react_result.outcome is SubAgentOutcome.ANSWERED
        status = "success" if answered else "error"
        mcp_react_invocations_total.labels(server_name=server_name, status=status).inc()
        mcp_react_iterations_histogram.labels(server_name=server_name).observe(
            react_result.iteration_count
        )

    structured_data: dict[str, Any] = {
        "server_name": server_name,
        "task": task,
        "iterations": react_result.iteration_count,
        "duration_ms": react_result.duration_ms,
    }
    if extra_structured_data:
        structured_data.update(extra_structured_data)

    if react_result.outcome is not SubAgentOutcome.ANSWERED:
        # A failure still carries what the loop produced before it ended: a
        # widget it created exists, an act it performed happened, and a call it
        # queued still awaits the person — hiding them would hide real effects.
        failure = (
            f"MCP task on '{server_name}' {failure_sentence(react_result)} after "
            f"{react_result.iteration_count} step(s)."
        )
        message, metadata = _task_closing(failure, server_tools)
        return UnifiedToolOutput(
            success=False,
            message=message,
            error_message=failure,
            error_code=failure_code_of(react_result),
            registry_updates=react_result.accumulated_registry,
            structured_data=structured_data,
            metadata=metadata,
        )

    message, metadata = _task_closing(react_result.final_message, server_tools)
    return UnifiedToolOutput.data_success(
        message=message,
        registry_updates=react_result.accumulated_registry,
        structured_data={**structured_data, **partial_fields(react_result)},
        metadata=metadata,
    )


def account_scope_note(server_name: str) -> str:
    """The sentence published when a server's calls carry the USER'S OWN identity.

    Derived from ``auth_type`` by the caller, never asserted in a prompt: the
    sub-agent prompt used to hardcode "already authenticated on the user's
    behalf", which was false for every ``auth_type='none'`` server. Its absence
    was measured too (2026-09-02, GitHub): with no identity tool in the toolset
    and no signal that "my" needs no identifier, the model asked the user for
    their username, or hallucinated one from context (``user:jeyswork``).

    Args:
        server_name: Human-readable server name.

    Returns:
        The account-scope sentence for that server.
    """
    return (
        f"Calls to '{server_name}' are authenticated as the user's own "
        "account: requests about the user's data ('my', 'mine') refer to "
        "that account and need no username or identifier."
    )


def _account_scoped_for_prefix(server_id_prefix: str) -> bool:
    """Whether the per-request context marks this server as account-scoped.

    Reads ``UserMCPToolsContext.account_scoped_prefixes``, populated at
    registration time where ``auth_type`` is in hand. Defaults to False when
    the context is absent — publishing no affordance is safe, inventing one
    is not.

    Args:
        server_id_prefix: Allocated unique prefix published by the registered task.

    Returns:
        True when the server's credential is the user's own.
    """
    from src.core.context import user_mcp_tools_ctx

    user_ctx = user_mcp_tools_ctx.get()
    if not user_ctx:
        return False
    return server_id_prefix in user_ctx.account_scoped_prefixes


def iterative_task_tool_description(
    server_name: str,
    server_description: str,
    server_id_prefix: str | None = None,
    *,
    account_scoped: bool = False,
) -> str:
    """Model-facing description for a per-server iterative task tool.

    ``bind_tools`` serializes the INSTANCE — the rich per-server description in
    the catalogue manifest only ever reaches the planner and the selector.
    Before this helper, a per-server task tool was a ``model_copy`` of the
    generic tool with only the NAME changed, so the reasoning model saw
    ``mcp_user_<hex>_task`` described as "Execute a multi-step task on a user
    MCP server", could not connect "my last expenses" to the user's BANK, and
    honestly answered "I have no access" (2026-09-02, ReAct only — the
    pipeline's orchestrator executes plan steps without reading instance
    descriptions).

    The description leads with the DOMAIN (what the model matches the user's
    request against), then the delegation mechanics, then the exact parameter
    constants so the model never has to guess a hex prefix.

    Args:
        server_name: Human-readable server name (e.g. ``"Era banque"``).
        server_description: The server's domain description; pass the server
            name again when none is curated.
        server_id_prefix: For USER servers, the exact ``server_id_prefix``
            value the tool call must carry. Admin task tools have no such
            parameter — omit it.
        account_scoped: True when the server's credential is the USER'S OWN
            (user servers with ``auth_type != none``) — appends
            :func:`account_scope_note`. Admin servers stay False: their
            credential is the platform's, not the user's.

    Returns:
        The instance description to set via ``model_copy(update=...)``.
    """
    call_hint = (
        f"Call it with server_id_prefix='{server_id_prefix}' and " f"server_name='{server_name}'."
        if server_id_prefix
        else f"Call it with server_name='{server_name}'."
    )
    scope_note = f" {account_scope_note(server_name)}" if account_scoped else ""
    return (
        f"{server_description} "
        f"This tool delegates to the '{server_name}' MCP server: describe the "
        "task in natural language in `task`; a sub-agent holding that "
        f"server's tools executes it and returns the result. {call_hint}{scope_note}"
    )


# =============================================================================
# Admin MCP Server Task Tool
# =============================================================================


@tool
@track_tool_metrics(
    tool_name="mcp_server_task",
    agent_name=_AGENT_NAME,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: 5,
    window_seconds=lambda: 60,
    scope="user",
)
async def mcp_server_task_tool(
    server_name: Annotated[str, "The MCP server to interact with"],
    task: Annotated[str, "Natural language description of the task to accomplish"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Execute a multi-step task on an MCP server using a ReAct agent.

    Launches a ReAct agent with access to all tools from the specified MCP server.
    The agent follows the native MCP workflow: read documentation first, then
    execute tools based on the documentation.

    Use this for MCP servers requiring iterative interaction (e.g., Excalidraw:
    read format reference, then create diagram with correct elements).

    Examples:
        - server_name="excalidraw", task="Create a diagram of the water cycle"
        - server_name="google_flights", task="Find cheapest flight Paris to Tokyo next week"
    """
    from src.infrastructure.mcp.access_policy import authorize_shared_mcp

    context = tool_runtime_context(runtime)
    await authorize_shared_mcp(server_name, actor_id=context.user_id if context else None)
    server_tools = _get_mcp_server_tools_for_react(server_name)
    if not server_tools:
        logger.warning("mcp_react_no_tools", server_name=server_name)
        return UnifiedToolOutput.failure(
            message=f"No tools found for MCP server '{server_name}'",
            error_code="CONFIGURATION_ERROR",
        )

    return await _run_mcp_react_task(
        server_tools=server_tools,
        server_name=server_name,
        task=task,
        thread_prefix=f"mcp_react_{server_name}",
        runtime=runtime,
    )


# =============================================================================
# User MCP Server Task Tool
# =============================================================================


@tool
@track_tool_metrics(
    tool_name="mcp_user_server_task",
    agent_name=_AGENT_NAME,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: 5,
    window_seconds=lambda: 60,
    scope="user",
)
async def mcp_user_server_task_tool(
    server_id_prefix: Annotated[str, "Exact unique prefix published by this user MCP task"],
    server_name: Annotated[str, "Human-readable server name for display"],
    task: Annotated[str, "Natural language description of the task to accomplish"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Execute a multi-step task on a user MCP server using a ReAct agent.

    Launches a ReAct agent with access to all tools from the specified user MCP
    server. The agent follows the native MCP workflow: read documentation first,
    then execute tools based on the documentation.

    This is the per-user equivalent of mcp_server_task_tool for user-configured
    MCP servers with iterative_mode=true.
    """
    server_tools = _get_user_mcp_server_tools_for_react(server_id_prefix)
    if not server_tools:
        logger.warning(
            "mcp_user_react_no_tools",
            server_id_prefix=server_id_prefix,
            server_name=server_name,
        )
        return UnifiedToolOutput.failure(
            message=f"No tools found for user MCP server '{server_name}'",
            error_code="CONFIGURATION_ERROR",
        )

    return await _run_mcp_react_task(
        server_tools=server_tools,
        server_name=server_name,
        task=task,
        thread_prefix=f"mcp_user_react_{server_id_prefix}",
        runtime=runtime,
        extra_structured_data={"server_id_prefix": server_id_prefix},
        account_scoped=_account_scoped_for_prefix(server_id_prefix),
    )
