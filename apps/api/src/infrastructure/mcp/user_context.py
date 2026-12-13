"""
User MCP Session Context Manager — Per-request setup of user MCP tools.

Sets up the ContextVar `user_mcp_tools_ctx` with UserMCPToolAdapter
instances and ToolManifests for all enabled+active user MCP servers.

Provides two APIs:
- user_mcp_session(): async context manager for simple use
- setup_user_mcp_tools() / cleanup_user_mcp_tools(): standalone pair
  for integration into existing blocks without adding indentation

Key properties:
- Short-circuits when mcp_user_enabled=false (no DB query)
- Resilient: one server failure doesn't block the chat
- ContextVar is cleaned up in finally/cleanup

Phase: evolution F2.1 — MCP Per-User
Created: 2026-02-28
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import asynccontextmanager
from contextvars import Token
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from langchain_core.tools import StructuredTool
from pydantic import JsonValue

from src.core.config import settings
from src.core.constants import (
    EXECUTION_ENGINES,
    MCP_ITERATIVE_TASK_SUFFIX,
    MCP_USER_TOOL_NAME_PREFIX,
)
from src.core.context import UserMCPToolsContext, user_mcp_tools_ctx
from src.domains.agents.effects.runtime import gated
from src.domains.agents.registry.confirmation_rule import task_requires_confirmation
from src.domains.agents.registry.domain_taxonomy import deduplicate_mcp_slugs
from src.infrastructure.mcp.auth import build_auth_for_server
from src.infrastructure.mcp.confirmation import (
    NO_TOOL_CHOICES,
    ServerToolConfirmations,
    StoredToolChoice,
    dedicated_agents_available,
    resolve_server_confirmation,
)
from src.infrastructure.mcp.gated_tool import ungated_names
from src.infrastructure.mcp.rate_limit import MCPServerPausedError
from src.infrastructure.mcp.reference_content import reference_source
from src.infrastructure.mcp.registration import (
    get_admin_mcp_domains,
    record_tool_registration_failure,
)
from src.infrastructure.mcp.task_identity import bind_task_identity
from src.infrastructure.mcp.tool_aliases import allocate_user_prefixes, user_tool_aliases
from src.infrastructure.mcp.user_catalogue import describe_user_server, publish_user_server
from src.infrastructure.mcp.user_pool import PoolEntry, get_user_mcp_pool
from src.infrastructure.mcp.user_preparation import (
    EventSink,
    ServerPreparation,
    preparation_ceiling_seconds,
    prepare_user_servers,
)
from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter
from src.infrastructure.mcp.utils import offered_to_model

if TYPE_CHECKING:

    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.user_mcp.models import UserMCPServer
    from src.domains.user_mcp.repository import UserMCPServerRepository

logger = structlog.get_logger(__name__)


# ============================================================================
# Standalone setup / cleanup (for flat integration without nesting)
# ============================================================================


async def setup_user_mcp_tools(user_id: UUID, *, on_event: EventSink | None = None) -> Token | None:
    """Prepare the account's servers and install them as the request context.

    Args:
        user_id: The account.
        on_event: Receives each server's preparation phases.

    Returns:
        ContextVar token for cleanup (None if nothing was set).
        Caller MUST pass this to cleanup_user_mcp_tools() in a finally block.
    """
    ctx = await prepare_user_mcp_context(user_id, on_event=on_event)
    return None if ctx is None else user_mcp_tools_ctx.set(ctx)


async def prepare_user_mcp_context(
    user_id: UUID, *, on_event: EventSink | None = None
) -> UserMCPToolsContext | None:
    """
    Build the user MCP tools context for a chat request — without installing it.

    Queries enabled+active servers, prepares them in parallel under one ceiling
    (spec 2026-10-21 §5.3: from this worker's memory or the persisted catalogue
    when it can, over the network otherwise), builds tool adapters and
    manifests in the servers' order. The servers are read in a session of their
    own, closed before any server is connected: it used to run on the turn's
    session, which then waited on every MCP handshake — and on the embedding
    refresh it wrote there (ADR-304). The caller installs the context
    (``setup_user_mcp_tools``, or the turn once its notices are streamed):
    built in a task of its own, it never touches the request's ``ContextVar``.

    Args:
        user_id: The account.
        on_event: Receives each server's preparation phases (progress notices).

    Returns:
        The context, or None when no server brings a tool.
    """
    # Short-circuit: feature disabled → no-op
    if not getattr(settings, "mcp_user_enabled", False):
        return None

    # Query enabled + active servers from DB
    from src.domains.user_mcp.platforms import usable_servers
    from src.domains.user_mcp.repository import UserMCPServerRepository
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        repository = UserMCPServerRepository(db)
        # A platform's server is inert while its platform is unavailable (ADR-413).
        servers = await usable_servers(
            db, user_id, await repository.get_enabled_active_for_user(user_id)
        )
        preferences = await _read_tool_preferences(repository, user_id, servers)

    if not servers:
        logger.debug(
            "user_mcp_no_active_servers",
            user_id=str(user_id),
        )
        return None

    pool = get_user_mcp_pool()
    if pool is None:
        logger.warning(
            "user_mcp_session_pool_not_initialized",
            user_id=str(user_id),
        )
        return None

    # Build tools context (resilient: individual server failures are logged and skipped)
    ctx = UserMCPToolsContext()
    # F2.2: Per-server domain slugs for targeted domain routing
    domains = deduplicate_mcp_slugs([s.name for s in servers], reserved=get_admin_mcp_domains())
    from src.domains.agents.tools.tool_registry import list_tool_names

    prefixes = allocate_user_prefixes([s.id for s in servers], reserved=list_tool_names())
    preparations = await prepare_user_servers(
        user_id,
        servers,
        pool,
        on_event=on_event,
        ceiling_s=preparation_ceiling_seconds(),
        auth_for=build_auth_for_server,
    )
    for server, prepared in zip(servers, preparations, strict=True):
        _register_prepared(
            server,
            prepared,
            user_id,
            ctx,
            domains[server.name],
            prefixes[server.id],
            preferences.account_confirmation,
            preferences.tool_choices.get(server.id, NO_TOOL_CHOICES),
            preferences.disabled_tools.get(server.id, frozenset()),
        )
    _refuse_ungated_tools(ctx, user_id)

    # A context only if we have at least one tool
    if not ctx.tool_instances:
        return None

    logger.info(
        "user_mcp_session_ready",
        user_id=str(user_id),
        tool_count=len(ctx.tool_instances),
        server_count=len(
            {
                inst.server_id
                for inst in ctx.tool_instances.values()
                if isinstance(inst, UserMCPToolAdapter)
            }
        ),
    )

    return ctx


def _refuse_ungated_tools(ctx: UserMCPToolsContext, user_id: UUID) -> None:
    """Refuse any instance of the turn that does not go through the effect gate (spec D3).

    The registry's boot assert never sees a per-request tool, so this is its
    per-request counterpart. Outside production a miss raises, like a swallowed
    tool-module import; in production the instance and its manifests leave the
    turn — fail closed — and the miss is logged by count.

    Args:
        ctx: The context being built, mutated in place.
        user_id: The account, for the log line.

    Raises:
        RuntimeError: Outside production, when an instance is ungated.
    """
    ungated = ungated_names(ctx.tool_instances)
    if not ungated:
        return
    logger.error("mcp_user_tool_ungated", user_id=str(user_id), count=len(ungated))
    if not settings.is_production:
        raise RuntimeError(f"User MCP tool(s) bypass the effect gate: {ungated}")
    dropped = set(ungated)
    for name in dropped:
        ctx.tool_instances.pop(name, None)
        ctx.reactive_tool_manifests.pop(name, None)
    ctx.tool_manifests[:] = [m for m in ctx.tool_manifests if m.name not in dropped]


@dataclass(frozen=True, slots=True)
class _ToolPreferences:
    """What the person chose for a run's servers, read once with them.

    Attributes:
        account_confirmation: The account's confirmation strategy, if any.
        tool_choices: The tools' own confirmation choices, by server.
        disabled_tools: The tools the person switched off, by server.
    """

    account_confirmation: bool | None = None
    tool_choices: Mapping[UUID, Mapping[str, StoredToolChoice]] = field(default_factory=dict)
    disabled_tools: Mapping[UUID, frozenset[str]] = field(default_factory=dict)


async def _read_tool_preferences(
    repository: UserMCPServerRepository, user_id: UUID, servers: Sequence[UserMCPServer]
) -> _ToolPreferences:
    """The account's strategy, the tools' choices and switched-off tools, read with its servers.

    Spec 2026-10-30 D1, D6: read once per run, on the run's short session. Forgiving:
    what cannot be read as choices falls through to the levels below; what cannot be read
    as switched-off tools leaves every tool on.
    """
    if not servers:
        return _ToolPreferences()
    server_ids = [server.id for server in servers]
    account = await repository.account_confirmation(user_id)
    choices = await repository.tool_choices(server_ids)
    disabled = await repository.disabled_tools(server_ids)
    return _ToolPreferences(
        account_confirmation=account,
        tool_choices=choices if isinstance(choices, dict) else {},
        disabled_tools=disabled if isinstance(disabled, dict) else {},
    )


def _register_prepared(
    server: UserMCPServer,
    prepared: ServerPreparation,
    user_id: UUID,
    ctx: UserMCPToolsContext,
    domain: str,
    server_prefix: str,
    account_confirmation: bool | None = None,
    tool_choices: Mapping[str, StoredToolChoice] = NO_TOOL_CHOICES,
    disabled_tools: frozenset[str] = frozenset(),
) -> None:
    """Register one prepared server, or say why it is absent from this turn.

    A tool's confirmation is its own choice, else the server's, else the account's,
    else the instance default (spec 2026-10-30 D1, D6). A tool the person switched off
    is never registered, in any mode.
    """
    if prepared.outcome != "ready" or prepared.entry is None:
        _log_absent(server, prepared, user_id)
        return
    confirmation = resolve_server_confirmation(server.hitl_required, account_confirmation)
    hitl_required = confirmation.always
    register = (
        _register_user_iterative_server
        if dedicated_agents_available() and server.iterative_mode
        else _register_user_standard_server
    )
    try:
        register(
            server,
            prepared.entry,
            user_id,
            ctx,
            hitl_required,
            prepared.embeddings,
            domain,
            server_prefix,
            tool_choices=tool_choices,
            follow_declarations=confirmation.authorizes_declared_non_destructive,
            disabled_tools=disabled_tools,
        )
    except Exception:
        logger.warning(
            "user_mcp_server_registration_failed",
            user_id=str(user_id),
            server_id=str(server.id),
            exc_info=True,
        )


def _log_absent(server: UserMCPServer, prepared: ServerPreparation, user_id: UUID) -> None:
    if isinstance(prepared.error, MCPServerPausedError):
        # A known state, not a new failure (point 29): the server failed to
        # connect earlier and waits out its pause — no traceback every turn.
        logger.info(
            "user_mcp_server_paused",
            user_id=str(user_id),
            server_id=str(server.id),
            retry_in_seconds=prepared.error.retry_in_seconds,
        )
    elif prepared.outcome == "deferred":
        # Q2 (a): still discovering at the ceiling; it publishes for the next turn.
        logger.info(
            "user_mcp_server_deferred",
            user_id=str(user_id),
            server_id=str(server.id),
            waited_seconds=round(prepared.duration_s, 3),
        )
    else:
        logger.warning(
            "user_mcp_server_connect_failed",
            user_id=str(user_id),
            server_id=str(server.id),
            outcome=prepared.outcome,
            exc_info=prepared.error,
        )


def _register_user_standard_server(
    server: UserMCPServer,
    entry: PoolEntry,
    user_id: UUID,
    ctx: UserMCPToolsContext,
    hitl_required: bool,
    embeddings_cache: Mapping[str, dict[str, JsonValue]],
    domain: str,
    server_prefix: str | None = None,
    *,
    tool_choices: Mapping[str, StoredToolChoice] = NO_TOOL_CHOICES,
    follow_declarations: bool = False,
    disabled_tools: frozenset[str] = frozenset(),
) -> None:
    """Register usable individuals and describe exactly those current capabilities."""
    # A platform's declarations loosen nothing but a declared read (ADR-413, Q5).
    confirmations = ServerToolConfirmations(
        hitl_required, tool_choices, follow_declarations, declarations_trusted=not server.managed_by
    )
    registered: list[Mapping[str, object]] = []
    from src.domains.agents.tools.tool_registry import list_tool_names
    from src.domains.user_mcp.platforms import declared_output_schema, result_envelope_of

    aliases = user_tool_aliases(
        server.id,
        [str(tool.get("name", "")) for tool in entry.tools],
        server_prefix=server_prefix,
        reserved=list_tool_names(),
    )
    for tool_data in entry.tools:
        if not offered_to_model(tool_data, disabled_tools):
            continue
        try:
            adapter = UserMCPToolAdapter.from_discovered_tool(
                server_id=server.id,
                user_id=user_id,
                server_name=server.name,
                tool_name=tool_data["name"],
                description=tool_data.get("description", ""),
                input_schema=tool_data.get("input_schema", {}),
                timeout_seconds=server.timeout_seconds,
                app_resource_uri=tool_data.get("app_resource_uri"),
                annotations=tool_data.get("annotations"),
                server_url=server.url,
                output_schema=declared_output_schema(server, tool_data),
                server_prefix=server_prefix,
                built_from=entry.catalogue_fingerprint,
                declaration=tool_data,
                tool_alias=aliases[str(tool_data["name"])],
                result_envelope=result_envelope_of(server),
            )
            confirmation = confirmations.for_tool(tool_data)
            manifest = _build_user_tool_manifest(
                adapter_name=adapter.name,
                tool_name=tool_data["name"],
                description=tool_data.get("description", ""),
                input_schema=tool_data.get("input_schema", {}),
                server_name=server.name,
                server_domain=domain,
                hitl_required=confirmation.hitl_required,
                standing_approval=confirmation.standing_approval,
                annotations=tool_data.get("annotations"),
                output_schema=declared_output_schema(server, tool_data),
                server_key=str(server.id),
                execution_modes=EXECUTION_ENGINES,
            )
            ctx.tool_manifests.append(manifest)
            ctx.tool_instances[adapter.name] = adapter
            registered.append(tool_data)
            raw_name = tool_data["name"]
            if raw_name in embeddings_cache:
                ctx.tool_embeddings[adapter.name] = embeddings_cache[raw_name]
        except Exception as exc:
            record_tool_registration_failure(
                scope="user_standard",
                server=str(server.id),
                tool_name=str(tool_data.get("name", "unknown")),
                exc=exc,
                user_id=str(user_id),
            )
    if registered:
        publish_user_server(
            ctx,
            server.name,
            domain,
            describe_user_server(
                server.name,
                server.domain_description,
                registered,
                from_snapshot=entry.from_snapshot is True,
            ),
        )
        source = reference_source(server, entry, user_id=user_id, domain=domain)
        if source is not None:
            ctx.server_reference_sources[server.name] = source


def cleanup_user_mcp_tools(token: Token | None) -> None:
    """
    Reset the user MCP tools ContextVar.

    Must be called in a finally block after setup_user_mcp_tools().
    """
    if token is not None:
        user_mcp_tools_ctx.reset(token)


# ============================================================================
# Context manager (convenience wrapper)
# ============================================================================


@asynccontextmanager
async def user_mcp_session(user_id: UUID) -> AsyncGenerator[None]:
    """
    Setup user MCP tools for a chat request (context manager variant).

    Wraps setup_user_mcp_tools / cleanup_user_mcp_tools for simple use cases.

    Args:
        user_id: Current authenticated user

    Yields:
        None — tools are accessible via user_mcp_tools_ctx ContextVar
    """
    token = await setup_user_mcp_tools(user_id)
    try:
        yield
    finally:
        cleanup_user_mcp_tools(token)


# ============================================================================
# Iterative mode registration (ADR-062)
# ============================================================================


def _count_user_tool_instances(ctx: UserMCPToolsContext, server_id: UUID) -> int:
    return sum(
        isinstance(instance, UserMCPToolAdapter) and instance.server_id == server_id
        for instance in ctx.tool_instances.values()
    )


def _register_user_iterative_server(
    server: UserMCPServer,
    entry: PoolEntry,
    user_id: UUID,
    ctx: UserMCPToolsContext,
    hitl_required: bool,
    embeddings_cache: Mapping[str, dict[str, JsonValue]],
    domain: str | None = None,
    server_prefix: str | None = None,
    *,
    tool_choices: Mapping[str, StoredToolChoice] = NO_TOOL_CHOICES,
    follow_declarations: bool = False,
    disabled_tools: frozenset[str] = frozenset(),
) -> None:
    """Register a user MCP server in iterative (ReAct) mode.

    Individual tools are stored in ctx.tool_instances (for the ReAct agent
    to use), but the planner sees only a single per-server task tool manifest.

    Args:
        server: User MCP server model instance.
        entry: Pool entry with discovered tools.
        user_id: Current user UUID.
        ctx: UserMCPToolsContext being built.
        hitl_required: The server's resolved confirmation, applied to each individual;
            the task asks when one of them would (owner decision 2026-10-31).
        embeddings_cache: Pre-computed embeddings from DB.
        tool_choices: The tools' own choices, applied to each individual.
        follow_declarations: The resolved strategy's non-destructive permission.
        disabled_tools: The tools the person switched off, never registered.
    """
    # A platform's declarations loosen nothing but a declared read (ADR-413, Q5).
    confirmations = ServerToolConfirmations(
        hitl_required, tool_choices, follow_declarations, declarations_trusted=not server.managed_by
    )
    from src.domains.agents.tools.mcp_react_tools import (
        account_scope_note,
        iterative_task_tool_description,
        mcp_user_server_task_tool,
    )
    from src.domains.user_mcp.models import UserMCPAuthType
    from src.domains.user_mcp.platforms import declared_output_schema, result_envelope_of

    domain = domain or ctx.server_domains.get(server.name, "mcp_unnamed")
    server_id_prefix = server_prefix or str(server.id)[:8]

    # A user server's credential is the USER'S OWN (oauth2 grant, personal
    # bearer/API key): its calls are account-scoped, and the model must read
    # that where it reads the server's capabilities. Derived from auth_type —
    # never asserted in a prompt, which would be false for 'none' servers
    # (2026-09-02: "my repos" ended in a hallucinated username for lack of it).
    account_scoped = server.auth_type != UserMCPAuthType.NONE.value
    # 1. Register individual tools in ctx (ReAct agent needs them)
    registered: list[Mapping[str, object]] = []
    individuals: list[ToolManifest] = []
    from src.domains.agents.tools.tool_registry import list_tool_names

    aliases = user_tool_aliases(
        server.id,
        [str(tool.get("name", "")) for tool in entry.tools],
        server_prefix=server_id_prefix,
        reserved=[
            *list_tool_names(),
            f"{MCP_USER_TOOL_NAME_PREFIX}_{server_id_prefix}{MCP_ITERATIVE_TASK_SUFFIX}",
        ],
    )
    for tool_data in entry.tools:
        if not offered_to_model(tool_data, disabled_tools):
            continue

        try:
            adapter = UserMCPToolAdapter.from_discovered_tool(
                server_id=server.id,
                user_id=user_id,
                server_name=server.name,
                tool_name=tool_data["name"],
                description=tool_data.get("description", ""),
                input_schema=tool_data.get("input_schema", {}),
                timeout_seconds=server.timeout_seconds,
                app_resource_uri=tool_data.get("app_resource_uri"),
                annotations=tool_data.get("annotations"),
                server_url=server.url,
                output_schema=declared_output_schema(server, tool_data),
                server_prefix=server_id_prefix,
                built_from=entry.catalogue_fingerprint,
                declaration=tool_data,
                tool_alias=aliases[str(tool_data["name"])],
                reserved_aliases=(
                    f"{MCP_USER_TOOL_NAME_PREFIX}_{server_id_prefix}{MCP_ITERATIVE_TASK_SUFFIX}",
                ),
                result_envelope=result_envelope_of(server),
            )
            confirmation = confirmations.for_tool(tool_data)
            manifest = _build_user_tool_manifest(
                adapter_name=adapter.name,
                tool_name=tool_data["name"],
                description=tool_data.get("description") or tool_data["name"],
                input_schema=tool_data.get("input_schema", {}),
                output_schema=declared_output_schema(server, tool_data),
                server_name=server.name,
                server_domain=domain,
                hitl_required=confirmation.hitl_required,
                standing_approval=confirmation.standing_approval,
                annotations=tool_data.get("annotations"),
                server_key=str(server.id),
            )
            ctx.tool_instances[adapter.name] = adapter
            ctx.reactive_tool_manifests[adapter.name] = manifest
            registered.append(tool_data)
            individuals.append(manifest)

            # Re-key embeddings for individual tools
            raw_tool_name = tool_data["name"]
            if raw_tool_name in embeddings_cache:
                ctx.tool_embeddings[adapter.name] = embeddings_cache[raw_tool_name]

        except Exception as exc:
            record_tool_registration_failure(
                scope="user_iterative",
                server=str(server.id),
                tool_name=str(tool_data.get("name", "unknown")),
                exc=exc,
                user_id=str(user_id),
            )

    if not registered:
        return
    catalogue = describe_user_server(
        server.name,
        server.domain_description,
        registered,
        from_snapshot=entry.from_snapshot is True,
    )

    # 2. Create per-server task tool instance (named copy of the generic tool).
    # The description must speak the SERVER'S domain: bind_tools serializes
    # the instance, not the manifest, so a name-only copy left the model
    # staring at "Execute a multi-step task on a user MCP server" for the
    # user's bank (2026-09-02 — ReAct refused what the pipeline could plan).
    task_tool_name = f"{MCP_USER_TOOL_NAME_PREFIX}_{server_id_prefix}{MCP_ITERATIVE_TASK_SUFFIX}"
    if (
        not isinstance(mcp_user_server_task_tool, StructuredTool)
        or mcp_user_server_task_tool.coroutine is None
    ):
        raise TypeError("MCP task delegation requires an async StructuredTool")
    # Gated under its OWN name (spec D3): no registry ever sees this per-request
    # copy, so nothing else would install the gate — with the server's
    # confirmation on, its whole sub-loop ran unasked (probe H5, 2026-10-29).
    # Gated BEFORE the identity binding, which therefore stays outermost: a call
    # aimed at another server is refused, never turned into a question.
    named_task_tool = mcp_user_server_task_tool.model_copy(
        update={
            "name": task_tool_name,
            "coroutine": gated(task_tool_name, mcp_user_server_task_tool.coroutine),
            "metadata": {
                "mcp_origin": "user",
                "mcp_server_key": str(server.id),
                "mcp_server_name": server.name,
            },
            "description": iterative_task_tool_description(
                server.name,
                catalogue.description,
                server_id_prefix=server_id_prefix,
                account_scoped=account_scoped,
            ),
        },
    )
    named_task_tool = bind_task_identity(
        named_task_tool, {"server_name": server.name, "server_id_prefix": server_id_prefix}
    )
    # 3. Build task tool manifest (planner sees only this). The manifest is
    # the planner's whole knowledge of the server, so the account-scope fact
    # travels here too — a routing surface that says "public" while the
    # instance says "your account" is two authorities on one question.
    manifest_description = catalogue.description
    if account_scoped:
        manifest_description = f"{manifest_description} {account_scope_note(server.name)}"
    task_manifest = _build_user_iterative_task_manifest(
        task_tool_name=task_tool_name,
        server_id_prefix=server_id_prefix,
        server_name=server.name,
        server_domain=domain,
        description=manifest_description,
        hitl_required=task_requires_confirmation(individuals),
        server_key=str(server.id),
        react_expand=server.react_expand_iterative,
    )
    ctx.tool_manifests.append(task_manifest)
    ctx.tool_instances[task_tool_name] = named_task_tool
    publish_user_server(ctx, server.name, domain, catalogue)
    if account_scoped:
        ctx.account_scoped_prefixes.add(server_id_prefix)

    logger.info(
        "user_mcp_server_registered_iterative",
        server_id=str(server.id),
        server_name=server.name,
        task_tool=task_tool_name,
        individual_tools=_count_user_tool_instances(ctx, server.id),
    )


def _build_user_iterative_task_manifest(
    task_tool_name: str,
    server_id_prefix: str,
    server_name: str,
    server_domain: str,
    description: str,
    hitl_required: bool,
    server_key: str | None = None,
    react_expand: bool | None = None,
) -> ToolManifest:
    """Build a ToolManifest for the user MCP ReAct task tool.

    Delegates to the shared build_mcp_react_task_manifest() factory with
    user-specific parameter schema (server_id_prefix + server_name + task).

    Args:
        task_tool_name: Per-server tool name (e.g., "mcp_user_37e4468e_task").
        server_id_prefix: Allocated unique UUID prefix for this request's registered server.
        server_name: Human-readable server name.
        server_domain: Domain slug for agent routing.
        description: Server description for LLM context.
        hitl_required: Whether the task is asked before it starts (one of its tools
            would ask — owner decision 2026-10-31).
        react_expand: The server's stored ReAct shape (None follows the instance
            default).

    Returns:
        ToolManifest for the iterative task tool.
    """
    from src.domains.agents.registry.catalogue import (
        ParameterConstraint,
        ParameterSchema,
    )
    from src.infrastructure.mcp.registration import build_mcp_react_task_manifest

    return build_mcp_react_task_manifest(
        tool_name=task_tool_name,
        agent_name=f"{server_domain}_agent",
        server_name=server_name,
        description=description,
        parameters=[
            ParameterSchema(
                name="server_id_prefix",
                type="string",
                required=True,
                description=(f"User MCP server ID prefix. MUST be exactly '{server_id_prefix}'."),
                constraints=[
                    ParameterConstraint(kind="enum", value=[server_id_prefix]),
                ],
            ),
            ParameterSchema(
                name="server_name",
                type="string",
                required=True,
                description=(f"Human-readable server name. MUST be exactly '{server_name}'."),
                constraints=[
                    ParameterConstraint(kind="enum", value=[server_name]),
                ],
            ),
            ParameterSchema(
                name="task",
                type="string",
                required=True,
                description="Natural language description of the task to accomplish",
            ),
        ],
        semantic_keywords=[server_name, server_domain, "task", "iterative", "react"],
        hitl_required=hitl_required,
        mcp_origin="user",
        mcp_server_key=server_key,
        react_expand=react_expand,
    )


# ============================================================================
# Manifest builder
# ============================================================================


def _build_user_tool_manifest(
    adapter_name: str,
    tool_name: str,
    description: str,
    input_schema: dict,
    server_name: str,
    server_domain: str,
    hitl_required: bool,
    annotations: dict | None = None,
    output_schema: dict | None = None,
    server_key: str | None = None,
    execution_modes: frozenset[str] = EXECUTION_ENGINES,
    standing_approval: bool = False,
) -> ToolManifest:
    """Build a ToolManifest for a user MCP tool.

    Delegates to the shared build_mcp_tool_manifest() factory from registration.py,
    with user-specific naming and per-server domain routing (F2.2).

    Args:
        server_domain: Per-server domain slug (e.g., "mcp_huggingface_hub").
        annotations: Server-declared behaviour hints: they name the tool's category
            (``declared_tool_category``) and grant nothing by themselves.
        execution_modes: The modes that may run the tool (ADR-249).
        standing_approval: Authority resolved from a valid per-tool choice or
            the selected follow-declarations strategy.
    """
    from src.infrastructure.mcp.registration import (
        build_mcp_tool_manifest,
        build_semantic_keywords_from_description,
    )

    semantic_keywords = [
        server_name,
        server_domain,
        tool_name,
        MCP_USER_TOOL_NAME_PREFIX,
        *build_semantic_keywords_from_description(description),
    ]

    return build_mcp_tool_manifest(
        adapter_name=adapter_name,
        agent_name=f"{server_domain}_agent",  # F2.2: Per-server agent for domain extraction
        tool_name=tool_name,
        description=description,
        input_schema=input_schema,
        semantic_keywords=semantic_keywords,
        hitl_required=hitl_required,
        annotations=annotations,
        output_schema=output_schema,
        mcp_origin="user",
        mcp_server_key=server_key,
        execution_modes=execution_modes,
        standing_approval=standing_approval,
    )
