"""Startup steps: external integrations and optional channels.

MCP client manager (evolution F2), per-user MCP pool (F2.1), Telegram bot
(F3), currency rates startup sync, system RAG space indexing and the native
decision provider's keep-alive client (ADR-325). Every step is non-fatal; the
optional ones are feature-flag gated.

Extracted verbatim from ``src.main.lifespan`` (ADR-123): same structlog
events, same exception handling, same feature-flag guards.
"""

from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.core.constants import TELEGRAM_WEBHOOK_SECRET_MIN_RECOMMENDED_LENGTH
from src.core.exceptions import UsageLimitExceededError
from src.infrastructure.scheduler.currency_sync import sync_currency_rates

if TYPE_CHECKING:
    from telegram import Bot

    from src.domains.agents.registry import AgentRegistry
    from src.infrastructure.mcp.client_manager import MCPClientManager

logger = structlog.get_logger(__name__)


async def init_jev_http_client() -> None:
    """Bind the native decision provider's keep-alive client to the serving loop.

    Every native decision reaches the provider through it (``jev_http``);
    the shutdown sequence closes it. Opening a client makes no request.
    """
    from src.infrastructure.llm.jev_http import open_jev_http_client

    open_jev_http_client()
    logger.info("jev_http_client_opened")


async def init_mcp(registry: AgentRegistry | None) -> MCPClientManager | None:
    """Initialize the MCP Client Manager (evolution F2 — MCP Support).

    Discovers tools from configured MCP servers, adapts them and registers
    them INTO the agent registry (which is why this must run after
    ``init_agent_registry`` and before ``init_semantic_services``).

    Args:
        registry: The agent registry to register MCP tools into; the step is
            skipped when None (or when ``mcp_enabled`` is off).

    Returns:
        The manager consumed by the shutdown gate. On a mid-initialization
        failure this returns the PARTIALLY initialized manager (not None) so
        shutdown still cleans it up — matching the historical lifespan
        behavior. None when disabled, skipped or failed before creation.
    """
    mcp_manager = None
    from src.infrastructure.mcp.access_policy import configure_shared_mcp_access
    from src.infrastructure.mcp.preferences_gateway import configure_shared_mcp_preferences

    configure_shared_mcp_access(None)
    configure_shared_mcp_preferences(None)
    if getattr(settings, "mcp_enabled", False) and registry is not None:
        try:
            from src.domains.user_mcp.shared_access import require_shared_mcp_access
            from src.domains.user_mcp.shared_preference_commands import (
                read_shared_mcp_preferences,
                set_shared_mcp_enabled,
            )
            from src.infrastructure.mcp.client_manager import initialize_mcp_client_manager
            from src.infrastructure.mcp.confirmation import instance_confirmation
            from src.infrastructure.mcp.preferences_gateway import SharedMCPPreferencesGateway
            from src.infrastructure.mcp.registration import build_mcp_adapters, register_mcp_tools

            mcp_manager = await initialize_mcp_client_manager()
            configure_shared_mcp_access(require_shared_mcp_access)
            configure_shared_mcp_preferences(
                SharedMCPPreferencesGateway(read_shared_mcp_preferences, set_shared_mcp_enabled)
            )
            if mcp_manager and mcp_manager.discovered_tools:
                # Adapter creation guards per tool: one unadaptable declaration
                # must not cost every admin MCP capability (parity with the
                # per-user paths).
                adapters = build_mcp_adapters(mcp_manager.discovered_tools)

                # Register in AgentRegistry + tool_registry
                tool_count = register_mcp_tools(
                    registry=registry,
                    discovered_tools=mcp_manager.discovered_tools,
                    adapters=adapters,
                    server_configs=mcp_manager.server_configs,
                    # The administrator's servers follow the instance default
                    # (spec 2026-10-30 D9), read by its one reader.
                    global_hitl_required=instance_confirmation(),
                )

                # Rebuild domain index to include the "mcp" domain
                registry.rebuild_domain_index()

                logger.info(
                    "mcp_initialized",
                    servers=mcp_manager.connected_server_count,
                    tools=tool_count,
                )
        except Exception as exc:
            logger.error("mcp_initialization_failed", error=str(exc), exc_info=True)
    return mcp_manager


async def init_user_mcp_pool() -> None:
    """Initialize the User MCP Pool (evolution F2.1 — MCP Per-User)."""
    from src.infrastructure.mcp.composio_contract import configure_composio_port
    from src.infrastructure.mcp.personal_metadata_gateway import configure_personal_mcp_metadata
    from src.infrastructure.mcp.personal_oauth_contract import (
        MCPApplicationOAuthCallbacks,
        configure_application_mcp_oauth,
    )
    from src.infrastructure.mcp.personal_state_gateway import (
        PersonalMCPStateGateway,
        configure_personal_mcp_state,
    )

    configure_personal_mcp_metadata(None)
    configure_personal_mcp_state(None)
    configure_application_mcp_oauth(None)
    configure_composio_port(None)
    if getattr(settings, "mcp_user_enabled", False):
        from src.domains.agents.application.personal_mcp_oauth_callbacks import (
            check_personal_mcp_oauth_callback,
            fail_personal_mcp_oauth_callback,
            stage_personal_mcp_oauth_callback,
        )
        from src.domains.user_mcp.assistant_confirmation import (
            judge_account_strategy,
            judge_personal_mcp_settings,
        )
        from src.domains.user_mcp.management_projection import read_personal_mcp_metadata
        from src.domains.user_mcp.personal_configuration import configure_personal_mcp_server
        from src.domains.user_mcp.personal_connection import test_personal_mcp_connection
        from src.domains.user_mcp.personal_delete import delete_personal_mcp_server
        from src.domains.user_mcp.personal_description import regenerate_personal_mcp_description
        from src.domains.user_mcp.personal_oauth_authorization import (
            save_personal_mcp_oauth,
            start_personal_mcp_oauth,
        )
        from src.domains.user_mcp.personal_oauth_disconnect import disconnect_personal_mcp_oauth
        from src.domains.user_mcp.personal_settings import update_personal_mcp_settings
        from src.domains.user_mcp.personal_state import (
            observe_personal_mcp_state,
            set_personal_mcp_state,
        )

        configure_personal_mcp_metadata(read_personal_mcp_metadata)
        configure_personal_mcp_state(
            PersonalMCPStateGateway(
                observe_personal_mcp_state,
                set_personal_mcp_state,
                update_personal_mcp_settings,
                delete_personal_mcp_server,
                regenerate_personal_mcp_description,
                test_personal_mcp_connection,
                disconnect_personal_mcp_oauth,
                configure_personal_mcp_server,
                start_personal_mcp_oauth,
                save_personal_mcp_oauth,
                judge_settings=judge_personal_mcp_settings,
                judge_strategy=judge_account_strategy,
            )
        )
        configure_application_mcp_oauth(
            MCPApplicationOAuthCallbacks(
                check_personal_mcp_oauth_callback,
                stage_personal_mcp_oauth_callback,
                fail_personal_mcp_oauth_callback,
            )
        )
        # The assistant's Composio operations (ADR-413); its switch is read at each call.
        if getattr(settings, "composio_enabled", False):
            from src.domains.user_mcp.composio.assistant_port import ComposioAssistantPort

            configure_composio_port(ComposioAssistantPort())
        try:
            from src.domains.user_mcp.use_stamp import stamp_mcp_server_use
            from src.infrastructure.mcp.catalogue_revalidation import (
                schedule_catalogue_revalidation,
            )
            from src.infrastructure.mcp.user_pool import initialize_user_mcp_pool

            pool = await initialize_user_mcp_pool()
            # A catalogue proved stale at use is refreshed in the background (§5.5).
            pool.on_stale_catalogue = schedule_catalogue_revalidation
            # A tool that answered stamps its server's « last used » (owner request 2026-12-18).
            pool.on_tool_answered = stamp_mcp_server_use
            logger.info("user_mcp_pool_initialized")
        except Exception as exc:
            logger.error("user_mcp_pool_initialization_failed", error=str(exc), exc_info=True)


async def init_telegram_bot() -> Bot | None:
    """Initialize the Telegram Bot (evolution F3 — Multi-Channel).

    Returns:
        The bot consumed by the shutdown gate, or None when disabled or failed.
    """
    telegram_bot = None
    if getattr(settings, "channels_enabled", False):
        _warn_on_weak_telegram_webhook_secret()
        try:
            from src.infrastructure.channels.telegram.bot import initialize_telegram_bot

            telegram_bot = await initialize_telegram_bot()
            if telegram_bot:
                logger.info("telegram_bot_initialized")
        except Exception as exc:
            logger.error("telegram_bot_initialization_failed", error=str(exc), exc_info=True)

        # channel_active_bindings is refreshed from the DB by the lifetime-metrics
        # updater loop (runs in every worker -> identical values for the gauge's
        # 'mostrecent' multiprocess mode); no per-worker startup priming needed here.
    return telegram_bot


def _warn_on_weak_telegram_webhook_secret() -> None:
    """Flag a brute-forcible webhook secret at boot, without refusing to boot.

    In webhook mode that secret is the ONLY thing separating Telegram from
    anyone who found the public URL, and ``/channels/telegram/webhook`` is
    reachable without a session. A short one is guessable — the global HTTP
    ceiling bounds the attempt rate per IP, it does not make a 6-character
    secret safe.

    Deliberately a warning and not a startup failure: the config validator
    already refuses an ABSENT or placeholder secret, and turning "too short"
    into downtime would punish an existing deployment for a hardening change it
    never asked for. The value itself is never logged, only its length.
    """
    if not getattr(settings, "telegram_webhook_url", None):
        return  # Long-polling mode: Telegram never calls the endpoint.

    secret = (getattr(settings, "telegram_webhook_secret", None) or "").strip()
    if 0 < len(secret) < TELEGRAM_WEBHOOK_SECRET_MIN_RECOMMENDED_LENGTH:
        logger.warning(
            "telegram_webhook_secret_weak",
            length=len(secret),
            recommended_minimum=TELEGRAM_WEBHOOK_SECRET_MIN_RECOMMENDED_LENGTH,
            remediation="rotate with `openssl rand -hex 32` and re-run set_webhook",
        )


async def sync_currency_rates_at_startup() -> None:
    """Initialize currency rates on startup (critical for token cost tracking)."""
    try:
        logger.info("currency_rates_startup_sync_starting")
        await sync_currency_rates()
        logger.info("currency_rates_startup_sync_completed")
    except (RuntimeError, ConnectionError, TimeoutError, ValueError) as exc:
        # Don't fail startup, but log error prominently
        logger.error(
            "currency_rates_startup_sync_failed",
            error=str(exc),
            exc_info=True,
            remediation="Token cost tracking may fail until rates are synced",
        )


async def index_system_rag_spaces() -> None:
    """Auto-index system RAG spaces (FAQ knowledge base) if enabled.

    Idempotent: skips when the content hash matches and the stored corpus is
    intact. Only one worker indexes — the space row is claimed with
    ``FOR UPDATE SKIP LOCKED`` — so the others log a skip and cost nothing.

    The indexer's failure is caught *inside* the session context on purpose. Left
    to propagate, it exited ``get_db_context``, which logged
    ``database_session_error`` at ERROR with a full traceback: 69 quota rejections
    over 14 days were filed under ``src.infrastructure.database.session``, sending
    anyone triaging them into the database layer for a failure that never involved
    it. One ERROR from the domain plus one WARNING here is the whole story.
    """
    if not getattr(settings, "rag_spaces_system_enabled", False):
        return

    from src.domains.rag_spaces.system_indexer import SystemSpaceIndexer
    from src.infrastructure.database.session import get_db_context as _sys_db_ctx

    try:
        result: dict = {}
        failure: Exception | None = None

        async with _sys_db_ctx() as sys_db:
            try:
                result = await SystemSpaceIndexer(sys_db).index_faq_space()
            except UsageLimitExceededError:
                await sys_db.rollback()
                result = {"status": "skipped", "reason": "usage_limit"}
            except Exception as exc:
                # The previous corpus keeps serving — nothing is deleted before
                # the new vectors exist. Rolling back leaves the session clean so
                # the context manager's commit on exit is a no-op and it never
                # sees an exception.
                await sys_db.rollback()
                failure = exc

        if failure is not None:
            logger.warning(
                "system_rag_startup_failed",
                error=str(failure),
                error_type=type(failure).__name__,
            )
        elif result["status"] == "success":
            logger.info(
                "system_rag_startup_indexed",
                chunks_created=result["chunks_created"],
            )
        elif result["status"] == "skipped":
            logger.info("system_rag_startup_skipped", reason=result.get("reason"))
        else:
            logger.warning("system_rag_startup_error", error=result.get("error"))

    except Exception as exc:
        # The session itself could not be opened or closed. Still non-blocking:
        # the system FAQ is optional and must never hold up a boot.
        logger.warning(
            "system_rag_startup_failed",
            error=str(exc),
            error_type=type(exc).__name__,
        )
