"""
Central Tool Registry with Auto-Registration Decorator.

This module provides a decorator-based approach for tool registration,
eliminating the need for hardcoded tool lists in multiple files.

Architecture:
    - @registered_tool decorator wraps @tool and auto-registers
    - Global registry accessible via get_all_tools() / get_tool()
    - Thread-safe singleton pattern
    - Lazy loading support

Usage:
    # In any *_tools.py module:
    from src.domains.agents.tools.tool_registry import registered_tool

    @registered_tool
    async def my_new_tool(param: str) -> dict:
        '''Tool description for LLM.'''
        return {"result": "value"}

    # The tool is automatically registered and available everywhere!

    # To access tools:
    from src.domains.agents.tools.tool_registry import get_all_tools, get_tool
    all_tools = get_all_tools()  # Returns dict[str, BaseTool]
    my_tool = get_tool("my_new_tool")  # Returns single tool or None

Best Practices (2025):
    - Use @registered_tool instead of @tool for all agent tools
    - Tools auto-register on module import
    - No manual registration needed anywhere
    - Single source of truth

Migration:
    Replace: from langchain_core.tools import tool
             @tool
             async def my_tool(...):

    With:    from src.domains.agents.tools.tool_registry import registered_tool
             @registered_tool
             async def my_tool(...):
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import TYPE_CHECKING, Any, TypeVar, overload

import structlog
from langchain_core.tools import BaseTool, StructuredTool
from langchain_core.tools import tool as langchain_tool

if TYPE_CHECKING:
    pass

logger = structlog.get_logger(__name__)

# =============================================================================
# Global Registry (Thread-Safe Singleton)
# =============================================================================

_TOOL_REGISTRY: dict[str, BaseTool] = {}
_REGISTRY_LOCK = threading.RLock()
_INITIALIZED = False

F = TypeVar("F", bound=Callable[..., Any])


# =============================================================================
# Decorator: @registered_tool
# =============================================================================


@overload
def registered_tool[F: Callable[..., Any]](func: F) -> StructuredTool: ...


@overload
def registered_tool(
    *,
    return_direct: bool = False,
    args_schema: type | None = None,
    infer_schema: bool = True,
) -> Callable[[F], StructuredTool]: ...


def registered_tool[F: Callable[..., Any]](
    func: F | None = None,
    *,
    return_direct: bool = False,
    args_schema: type | None = None,
    infer_schema: bool = True,
) -> StructuredTool | Callable[[F], StructuredTool]:
    """
    Decorator that creates a LangChain tool AND auto-registers it.

    This is a drop-in replacement for @tool that also registers the tool
    in the global registry, making it available throughout the application.

    Args:
        func: The function to wrap (when used without parentheses)
        return_direct: Whether to return the tool output directly
        args_schema: Pydantic model for argument validation
        infer_schema: Whether to infer schema from function signature

    Returns:
        StructuredTool instance (registered in global registry)

    Example:
        @registered_tool
        async def get_weather(city: str) -> dict:
            '''Get weather for a city.'''
            return {"temp": 20}

        # Or with options:
        @registered_tool(return_direct=True)
        async def search_tool(query: str) -> str:
            '''Search for information.'''
            return "results"
    """

    def decorator(fn: F) -> StructuredTool:
        # Apply LangChain's @tool decorator
        wrapped_tool = langchain_tool(
            fn,
            return_direct=return_direct,
            args_schema=args_schema,
            infer_schema=infer_schema,
        )

        # Auto-register in global registry
        _register_tool(wrapped_tool)

        return wrapped_tool

    # Handle both @registered_tool and @registered_tool(...) syntax
    if func is not None:
        return decorator(func)
    return decorator


def _register_tool(tool_instance: BaseTool) -> None:
    """
    Register a tool in the global registry.

    Thread-safe registration with duplicate detection.

    Args:
        tool_instance: LangChain BaseTool to register
    """
    with _REGISTRY_LOCK:
        tool_name = tool_instance.name

        if tool_name in _TOOL_REGISTRY:
            # Already registered (can happen with module reloads)
            logger.debug(
                "tool_already_registered",
                tool_name=tool_name,
            )
            return

        _install_effect_gate(tool_instance)
        _TOOL_REGISTRY[tool_name] = tool_instance
        logger.debug(
            "tool_auto_registered",
            tool_name=tool_name,
            tool_type=type(tool_instance).__name__,
        )


def _bind_mcp_task_identity(tool_instance: BaseTool) -> None:
    """Keep a trusted task target guard outside the confirmation gate."""
    if not isinstance(tool_instance, StructuredTool) or not tool_instance.metadata:
        return
    from src.infrastructure.mcp.task_identity import (
        MCP_TASK_IDENTITY_METADATA_KEY,
        bind_task_identity,
    )

    identity: object = tool_instance.metadata.get(MCP_TASK_IDENTITY_METADATA_KEY)
    if identity is None:
        return
    if not isinstance(identity, Mapping):
        raise ValueError("MCP task identity metadata must be a string mapping")
    expected: dict[str, str] = {}
    for key, value in identity.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ValueError("MCP task identity metadata must be a string mapping")
        expected[key] = value
    bound = bind_task_identity(tool_instance, expected)
    tool_instance.func = bound.func
    tool_instance.coroutine = bound.coroutine


def _install_effect_gate(tool_instance: BaseTool) -> None:
    """Wrap the tool's coroutine with the effect gate, IN PLACE (ADR-263).

    In place, not on a copy: modules keep their own references to the tool
    objects they declared (``skills_tools`` is a module-level list, and the
    ReAct wrapper holds ``_original_tool``), so a copy would leave every one of
    those references pointing at an ungated capability. Mutating the instance
    is what makes "registered" and "gated" the same thing.

    Every registration path lands here — the ``@registered_tool`` decorator for
    natives and ``register_external_tool`` for MCP adapters — which is the point:
    a gate its callers must remember to invoke is a gate that will be forgotten
    (measured: three call sites reach a tool today, through two different APIs).

    Args:
        tool_instance: The tool being registered; mutated in place.
    """
    from src.domains.agents.effects.runtime import (
        EFFECT_GATED_ATTR,
        EFFECT_GATED_NAME_ATTR,
        gated,
    )

    coroutine = getattr(tool_instance, "coroutine", None)
    if getattr(coroutine, EFFECT_GATED_ATTR, False) and (
        getattr(coroutine, EFFECT_GATED_NAME_ATTR, tool_instance.name) == tool_instance.name
    ):
        # Already gated under its own name — a second registration, or a family
        # that gates itself because its ``coroutine`` is a read-only property
        # (the MCP adapters, reached through three doors that all meet inside
        # ``_arun``). Writing to that property raises, so ask before assigning.
        # A gate bound to ANOTHER name falls through: ``registration.py`` makes
        # a renamed ``model_copy`` per MCP server, and a copy acting under the
        # original's identity would be policed and recorded as the wrong tool.
        _bind_mcp_task_identity(tool_instance)
        return
    if coroutine is None:
        # Every registered tool is an async StructuredTool today (measured:
        # 119/119). A synchronous one would need its own gate rather than a
        # silent exemption, so it is refused loudly at the boot assert.
        _bind_mcp_task_identity(tool_instance)
        return
    tool_instance.coroutine = gated(tool_instance.name, coroutine)
    _bind_mcp_task_identity(tool_instance)


def register_external_tool(tool_instance: BaseTool) -> None:
    """
    Register an externally-created tool (e.g. MCP) into the central registry.

    Unlike @registered_tool (decorator for static tools defined at import time),
    this function supports dynamic tool registration at runtime. Used by MCP
    integration to register tools discovered from external servers.

    Thread-safe: delegates to _register_tool() which uses _REGISTRY_LOCK.

    Args:
        tool_instance: A BaseTool instance to register.

    Example:
        adapter = MCPToolAdapter.from_mcp_tool(server_name, tool_name, ...)
        register_external_tool(adapter)
    """
    _register_tool(tool_instance)


# =============================================================================
# Registry Access Functions
# =============================================================================


def get_tool(name: str) -> BaseTool | None:
    """
    Get a tool by name from the global registry.

    Args:
        name: Tool name (e.g., "get_contacts_tool")

    Returns:
        BaseTool instance or None if not found

    Example:
        tool = get_tool("get_route_tool")
        if tool:
            result = await tool.ainvoke(args, config)
    """
    with _REGISTRY_LOCK:
        return _TOOL_REGISTRY.get(name)


def get_tool_strict(name: str) -> BaseTool:
    """
    Get a tool by name, raising KeyError if not found.

    Args:
        name: Tool name

    Returns:
        BaseTool instance

    Raises:
        KeyError: If tool not found
    """
    with _REGISTRY_LOCK:
        if name not in _TOOL_REGISTRY:
            available = ", ".join(sorted(_TOOL_REGISTRY.keys()))
            raise KeyError(f"Tool '{name}' not found. Available: {available}")
        return _TOOL_REGISTRY[name]


def get_all_tools() -> dict[str, BaseTool]:
    """
    Get all registered tools.

    Returns:
        Dict mapping tool names to BaseTool instances

    Example:
        all_tools = get_all_tools()
        for name, tool in all_tools.items():
            print(f"{name}: {tool.description}")
    """
    with _REGISTRY_LOCK:
        return dict(_TOOL_REGISTRY)


def list_tool_names() -> list[str]:
    """
    List all registered tool names.

    Returns:
        Sorted list of tool names
    """
    with _REGISTRY_LOCK:
        return sorted(_TOOL_REGISTRY.keys())


def has_tool(name: str) -> bool:
    """Check if a tool is registered."""
    with _REGISTRY_LOCK:
        return name in _TOOL_REGISTRY


def tool_count() -> int:
    """Get the number of registered tools."""
    with _REGISTRY_LOCK:
        return len(_TOOL_REGISTRY)


# =============================================================================
# Initialization & Import Trigger
# =============================================================================


def ensure_tools_loaded() -> None:
    """
    Ensure all tool modules are imported (triggering auto-registration).

    Call this once at application startup to ensure all tools are registered.
    Tools auto-register on import, so this just imports all *_tools modules.

    This is called automatically by get_all_tools() if registry is empty,
    but can be called explicitly for eager loading.
    """
    global _INITIALIZED

    if _INITIALIZED:
        return

    with _REGISTRY_LOCK:
        if _INITIALIZED:
            return

        logger.info("tool_registry_loading_all_modules")

        # Import all tool modules to trigger @registered_tool decorators
        # Order doesn't matter - each module registers its own tools
        _import_tool_modules()

        _INITIALIZED = True

        logger.info(
            "tool_registry_initialized",
            total_tools=len(_TOOL_REGISTRY),
            tools=list(_TOOL_REGISTRY.keys()),
        )


#: Tool modules registered only where their feature ships: ``(settings flag,
#: module path, module name)``. A disabled instance must not register tools
#: whose manifests, routes or sweeps are absent — one line of data per family
#: rather than one branch each (the function had reached the complexity cap).
_FLAG_GATED_TOOL_MODULES: tuple[tuple[str, str, str], ...] = (
    # Skills (the SKILLS sandbox).
    ("skills_enabled", "src.domains.skills.tools", "skills_tools"),
    # Sub-agent delegation (F6).
    ("sub_agents_enabled", "src.domains.agents.tools.sub_agent_tools", "sub_agent_tools"),
    # Image generation.
    (
        "image_generation_enabled",
        "src.domains.agents.tools.image_generation_tools",
        "image_generation_tools",
    ),
    # Document generation (ADR-226).
    (
        "document_generation_enabled",
        "src.domains.agents.tools.document_generation_tools",
        "document_generation_tools",
    ),
    # Interactive pages (ADR-370).
    (
        "interactive_page_enabled",
        "src.domains.agents.tools.interactive_page_tools",
        "interactive_page_tools",
    ),
    # DevOps: Claude CLI remote server management.
    ("devops_enabled", "src.domains.agents.tools.devops_tools", "devops_tools"),
    # Ephemeral Python: the agent's calculator (ADR-249, ReAct only).
    (
        "python_sandbox_tool_enabled",
        "src.domains.agents.tools.python_sandbox_tools",
        "python_sandbox_tools",
    ),
    # Peers: user-to-user connections (relay drafts + shared-domain reads).
    ("peers_enabled", "src.domains.agents.tools.peers_tools", "peers_tools"),
    ("peers_enabled", "src.domains.agents.tools.peers_read_tools", "peers_read_tools"),
    # Workboard (ADR-276): flag-gated like its router, its sweep and its manifests.
    ("workboard_enabled", "src.domains.agents.tools.workboard_tools", "workboard_tools"),
    # LIA's own journal as an active lookup (ADR-318), under the manifest's flag.
    (
        "journals_enabled",
        "src.domains.agents.tools.journal_search_tools",
        "journal_search_tools",
    ),
    # Health Metrics (v1.17.2): seven tools owned by the unified health_agent.
    ("health_metrics_enabled", "src.domains.agents.tools.health_tools", "health_tools"),
    ("sms_enabled", "src.domains.agents.tools.sms_tools", "sms_tools"),
    ("news_enabled", "src.domains.agents.tools.news_tools", "news_tools"),
    # The Media section (lot F): the TV guide's and the cinema's tools, under its flag.
    ("media_enabled", "src.domains.agents.tools.media_tools", "media_tools"),
    ("media_enabled", "src.domains.agents.tools.media_watchlist_tools", "media_watchlist_tools"),
    ("media_enabled", "src.domains.agents.tools.stream_tools", "stream_tools"),
    ("media_enabled", "src.domains.agents.tools.series_tools", "series_tools"),
    # « Films of the director » (ADR-401 amendment 2026-12-17): the makers' works.
    ("media_enabled", "src.domains.agents.tools.media_makers_tools", "media_makers_tools"),
    # The inbox analysis read for the assistant (L10b), under its router's flag.
    (
        "mail_analysis_enabled",
        "src.domains.agents.tools.mail_analysis_tools",
        "mail_analysis_tools",
    ),
    # Sending through the iPhone (spec 2026-11-18): offered per turn by its live conditions.
    ("sms_enabled", "src.domains.agents.tools.sms_send_tools", "sms_send_tools"),
    # Telephony: agentic outbound calls (per-user connector) and the owner's own.
    ("telephony_enabled", "src.domains.agents.tools.telephony_tools", "telephony_tools"),
    (
        "telephony_enabled",
        "src.domains.agents.tools.telephony_self_tools",
        "telephony_self_tools",
    ),
)


def _import_tool_modules() -> None:
    """
    Import all tool modules and auto-register their tools.

    Supports two modes:
    1. Tools decorated with @registered_tool auto-register on import
    2. Tools decorated with @tool (legacy) are collected and registered

    This provides backward compatibility while encouraging migration
    to @registered_tool for new tools.
    """

    # List of (module_path, module_name) to import
    tool_modules = [
        # Google Services (OAuth)
        ("src.domains.agents.tools.calendar_tools", "calendar_tools"),
        ("src.domains.agents.tools.availability_tools", "availability_tools"),
        ("src.domains.agents.tools.drive_tools", "drive_tools"),
        ("src.domains.agents.tools.workspace_docs_tools", "workspace_docs_tools"),
        ("src.domains.agents.tools.emails_tools", "emails_tools"),
        ("src.domains.agents.tools.email_self_tools", "email_self_tools"),  # ADR-314
        ("src.domains.agents.tools.email_attachment_tools", "email_attachment_tools"),
        ("src.domains.agents.tools.mailbox_drafts_tools", "mailbox_drafts_tools"),  # ADR-344
        ("src.domains.agents.tools.mailbox_draft_edit_tools", "mailbox_draft_edit_tools"),
        ("src.domains.agents.tools.mailbox_draft_send_tools", "mailbox_draft_send_tools"),
        ("src.domains.agents.tools.email_read_state_tools", "email_read_state_tools"),  # ADR-369
        ("src.domains.agents.tools.email_organize_tools", "email_organize_tools"),  # ADR-369
        ("src.domains.agents.tools.calendar_answer_tools", "calendar_answer_tools"),  # ADR-369
        ("src.domains.agents.tools.file_organize_tools", "file_organize_tools"),  # ADR-369
        ("src.domains.agents.tools.file_share_tools", "file_share_tools"),  # ADR-369
        ("src.domains.agents.tools.mailbox_settings_tools", "mailbox_settings_tools"),
        ("src.domains.agents.tools.google_contacts_tools", "google_contacts_tools"),
        ("src.domains.agents.tools.contact_groups_tools", "contact_groups_tools"),
        ("src.domains.agents.tools.labels_tools", "labels_tools"),
        ("src.domains.agents.tools.tasks_tools", "tasks_tools"),
        ("src.domains.agents.tools.task_organize_tools", "task_organize_tools"),
        # Google Services (API Key)
        ("src.domains.agents.tools.places_tools", "places_tools"),
        ("src.domains.agents.tools.routes_tools", "routes_tools"),
        # External APIs
        ("src.domains.agents.tools.brave_tools", "brave_tools"),
        ("src.domains.agents.tools.perplexity_tools", "perplexity_tools"),
        ("src.domains.agents.tools.weather_tools", "weather_tools"),
        ("src.domains.agents.tools.environment_tools", "environment_tools"),
        ("src.domains.agents.tools.web_search_tools", "web_search_tools"),
        ("src.domains.agents.tools.web_fetch_tools", "web_fetch_tools"),
        ("src.domains.agents.tools.wikipedia_tools", "wikipedia_tools"),
        # Smart Home
        ("src.domains.agents.tools.hue_tools", "hue_tools"),
        # Browser Automation (F7 — always registered, activation via admin connector panel)
        ("src.domains.agents.tools.browser_tools", "browser_tools"),
        # Cross-domain reads (their manifests are registered unconditionally,
        # so the module MUST be imported here — a catalogue entry without an
        # implementation makes the planner select a tool the executor cannot
        # find, and the whole plan dies AFTER the plan was committed. Observed
        # in production 2026-07-31 on `get_person_overview_tool`; pinned by
        # tests/unit/domains/agents/tools/test_catalogue_registry_parity.py).
        ("src.domains.agents.tools.person_tools", "person_tools"),
        ("src.domains.agents.tools.relation_read_tools", "relation_read_tools"),
        ("src.domains.agents.tools.documents_tools", "documents_tools"),
        ("src.domains.agents.tools.documents_dataset_tools", "documents_dataset_tools"),
        # Long-term memory as an active lookup (ADR-313).
        ("src.domains.agents.tools.memory_search_tools", "memory_search_tools"),
        ("src.domains.agents.tools.conversation_search_tools", "conversation_search_tools"),
        # Exact arithmetic, dates and currency conversion (ADR-318).
        ("src.domains.agents.tools.calculation_tools", "calculation_tools"),
        # LIA's own registers and gallery as lookups (ADR-318).
        ("src.domains.agents.tools.activity_tools", "activity_tools"),
        ("src.domains.agents.tools.generated_files_tools", "generated_files_tools"),
        ("src.domains.agents.tools.automation_tools", "automation_tools"),
        # Internal Tools
        ("src.domains.agents.tools.context_tools", "context_tools"),
        ("src.domains.agents.tools.application_read_tools", "application_read_tools"),
        ("src.domains.agents.tools.application_action_tools", "application_action_tools"),
        ("src.domains.agents.tools.application_memory_tools", "application_memory_tools"),
        ("src.domains.agents.tools.application_open_loop_tools", "application_open_loop_tools"),
        ("src.domains.agents.tools.application_habit_tools", "application_habit_tools"),
        ("src.domains.agents.tools.application_journal_tools", "application_journal_tools"),
        (
            "src.domains.agents.tools.application_psyche_reset_tools",
            "application_psyche_reset_tools",
        ),
        ("src.domains.agents.tools.application_psyche_tools", "application_psyche_tools"),
        ("src.domains.agents.tools.application_health_tools", "application_health_tools"),
        ("src.domains.agents.tools.application_sms_tools", "application_sms_tools"),
        ("src.domains.agents.tools.application_relation_tools", "application_relation_tools"),
        ("src.domains.agents.tools.application_peer_tools", "application_peer_tools"),
        ("src.domains.agents.tools.application_workboard_tools", "application_workboard_tools"),
        ("src.domains.agents.tools.application_space_tools", "application_space_tools"),
        (
            "src.domains.agents.tools.application_source_options_tools",
            "application_source_options_tools",
        ),
        ("src.domains.agents.tools.application_source_link_tools", "application_source_link_tools"),
        (
            "src.domains.agents.tools.application_source_unlink_tools",
            "application_source_unlink_tools",
        ),
        ("src.domains.agents.tools.application_source_sync_tools", "application_source_sync_tools"),
        (
            "src.domains.agents.tools.application_source_delete_tools",
            "application_source_delete_tools",
        ),
        ("src.domains.agents.tools.application_gallery_tools", "application_gallery_tools"),
        ("src.domains.agents.tools.application_email_share_tools", "application_email_share_tools"),
        ("src.domains.agents.tools.application_skill_tools", "application_skill_tools"),
        ("src.domains.agents.tools.application_plugin_tools", "application_plugin_tools"),
        (
            "src.domains.agents.tools.application_meeting_lifecycle_tools",
            "application_meeting_lifecycle_tools",
        ),
        (
            "src.domains.agents.tools.application_recording_device_tools",
            "application_recording_device_tools",
        ),
        (
            "src.domains.agents.tools.application_meeting_delivery_tools",
            "application_meeting_delivery_tools",
        ),
        (
            "src.domains.agents.tools.application_meeting_report_tools",
            "application_meeting_report_tools",
        ),
        (
            "src.domains.agents.tools.application_meeting_transcript_tools",
            "application_meeting_transcript_tools",
        ),
        (
            "src.domains.agents.tools.application_meeting_template_tools",
            "application_meeting_template_tools",
        ),
        (
            "src.domains.agents.tools.application_meeting_read_tools",
            "application_meeting_read_tools",
        ),
        (
            "src.domains.agents.tools.application_meeting_preference_tools",
            "application_meeting_preference_tools",
        ),
        (
            "src.domains.agents.tools.application_personal_mcp_tools",
            "application_personal_mcp_tools",
        ),
        (
            "src.domains.agents.tools.application_composio_tools",
            "application_composio_tools",
        ),
        (
            "src.domains.agents.tools.application_skill_library_tools",
            "application_skill_library_tools",
        ),
        ("src.domains.agents.tools.application_bookmark_tools", "application_bookmark_tools"),
        ("src.domains.agents.tools.application_personality_tools", "application_personality_tools"),
        (
            "src.domains.agents.tools.application_habit_action_tools",
            "application_habit_action_tools",
        ),
        (
            "src.domains.agents.tools.application_writing_style_tools",
            "application_writing_style_tools",
        ),
        (
            "src.domains.agents.tools.application_open_loop_action_tools",
            "application_open_loop_action_tools",
        ),
        (
            "src.domains.agents.tools.application_management_export_tools",
            "application_management_export_tools",
        ),
        ("src.domains.agents.tools.application_interest_tools", "application_interest_tools"),
        (
            "src.domains.agents.tools.application_interest_lifecycle_tools",
            "application_interest_lifecycle_tools",
        ),
        ("src.domains.agents.tools.application_layout_tools", "application_layout_tools"),
        ("src.domains.agents.tools.application_heartbeat_tools", "application_heartbeat_tools"),
        ("src.domains.agents.tools.application_discussion_tools", "application_discussion_tools"),
        ("src.domains.agents.tools.application_location_tools", "application_location_tools"),
        ("src.domains.agents.tools.application_channel_tools", "application_channel_tools"),
        ("src.domains.agents.tools.application_connector_tools", "application_connector_tools"),
        ("src.domains.agents.tools.application_shared_mcp_tools", "application_shared_mcp_tools"),
        ("src.domains.agents.tools.application_connection_tools", "application_connection_tools"),
        (
            "src.domains.agents.tools.application_notification_tools",
            "application_notification_tools",
        ),
        ("src.domains.agents.tools.application_live_tools", "application_live_tools"),
        ("src.domains.agents.tools.application_security_tools", "application_security_tools"),
        ("src.domains.agents.tools.application_export_tools", "application_export_tools"),
        ("src.domains.agents.tools.application_routine_tools", "application_routine_tools"),
        ("src.domains.agents.tools.application_reminder_tools", "application_reminder_tools"),
        (
            "src.domains.agents.tools.application_weather_alert_tools",
            "application_weather_alert_tools",
        ),
        ("src.domains.agents.tools.application_session_tools", "application_session_tools"),
        ("src.domains.agents.tools.application_phone_tools", "application_phone_tools"),
        (
            "src.domains.agents.tools.application_phone_history_tools",
            "application_phone_history_tools",
        ),
        (
            "src.domains.agents.tools.application_live_connector_tools",
            "application_live_connector_tools",
        ),
        (
            "src.domains.agents.tools.application_live_options_tools",
            "application_live_options_tools",
        ),
        ("src.domains.agents.tools.reminder_tools", "reminder_tools"),
        ("src.domains.agents.tools.local_query_tool", "local_query_tool"),
    ]

    # Tool families that ship only where their feature does (one line each in
    # _FLAG_GATED_TOOL_MODULES, the domain_availability table's shape).
    from src.core.config import get_settings

    current = get_settings()
    tool_modules.extend(
        (module_path, module_name)
        for flag, module_path, module_name in _FLAG_GATED_TOOL_MODULES
        if getattr(current, flag, False)
    )

    # MCP ReAct tools (ADR-062): loaded by _register_iterative_task_tool()
    # in registration.py at MCP startup, NOT here. The generic mcp_server_task_tool
    # is registered under per-server names (e.g., mcp_excalidraw_task) via model_copy.
    # Loading it here would create a ghost "mcp_server_task_tool" entry used by no manifest.

    # Fail LOUDLY outside production (audit wave 2, C9): a swallowed import
    # error silently removes an entire tool family from the registry. In
    # production the failure is logged + counted (resilience over crash).
    fail_loudly = not get_settings().is_production

    for module_path, module_name in tool_modules:
        try:
            # Dynamic import
            import importlib

            module = importlib.import_module(module_path)

            # Auto-collect tools from module (backward compatibility)
            # This finds tools decorated with @tool (not @registered_tool)
            _collect_tools_from_module(module, module_name)

        except Exception as e:
            from src.infrastructure.observability.metrics_agents import (
                tool_module_import_failures,
            )

            tool_module_import_failures.labels(module=module_name).inc()
            logger.error(
                "tool_module_import_failed",
                module=module_name,
                error_type=type(e).__name__,
            )
            if fail_loudly:
                raise RuntimeError(
                    f"Tool module '{module_path}' failed to import — an entire "
                    f"tool family would silently disappear from the registry. "
                    f"Fix the module ({type(e).__name__})."
                ) from None


def _collect_tools_from_module(module: Any, module_name: str) -> None:
    """
    Collect and register BaseTool instances from a module.

    This provides backward compatibility for tools using @tool decorator
    instead of @registered_tool.

    Args:
        module: Imported module object
        module_name: Module name for logging
    """
    collected_count = 0

    for attr_name in dir(module):
        # Skip private attributes
        if attr_name.startswith("_"):
            continue

        # Skip attributes that can't be accessed
        with suppress(Exception):
            attr = getattr(module, attr_name)

            # Check if it's a BaseTool instance (from @tool decorator)
            if isinstance(attr, BaseTool):
                tool_name = attr.name

                # Register if not already registered
                with _REGISTRY_LOCK:
                    if tool_name not in _TOOL_REGISTRY:
                        # ADR-263: the SECOND registration path. It used to write
                        # straight into the dict, so 114 of the 122 tools entered
                        # the registry without the effect gate — found by the
                        # completeness assert, which is exactly what it is for.
                        _install_effect_gate(attr)
                        _TOOL_REGISTRY[tool_name] = attr
                        collected_count += 1
                        logger.debug(
                            "tool_collected_from_module",
                            tool_name=tool_name,
                            module=module_name,
                        )

    if collected_count > 0:
        logger.debug(
            "tools_collected_from_module",
            module=module_name,
            count=collected_count,
        )


# =============================================================================
# Reset (for testing)
# =============================================================================


def reset_registry() -> None:
    """
    Reset the global registry (for testing only).

    WARNING: Only use in tests! This clears all registered tools.
    """
    global _INITIALIZED
    with _REGISTRY_LOCK:
        _TOOL_REGISTRY.clear()
        _INITIALIZED = False
        logger.warning("tool_registry_reset")
