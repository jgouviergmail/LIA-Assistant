"""Shutdown sequence for the application lifespan (ADR-123).

Extracted from ``src.main.lifespan``: same structlog events, same exception
handling. Order matters:

0. Let no scheduler job START (point 23): one started now would meet the
   dependencies closing under it. Jobs already running go on. The sessions of the
   lived-in accounts are stopped at once: each holds a turn the next step drains.
1. Drain the executions this worker holds — chat producers, out-of-turn runs,
   channel turns (ADR-117) — then stop and join what still runs: they need the
   checkpointer, DB pool and Redis that are torn down below, and uvicorn kills
   the worker once the lifespan returns, so a close not run by then never runs.
2. Generic fire-and-forget background tasks, for the same reason, then the
   World arcade's computer searches that outlived their caller's deadline.
3. Stop the scheduler (leader lock release), cancelling what still runs,
   before any dependency of its jobs closes — the push relay and Langfuse
   used to close first, under jobs still firing. The tool selector's
   background recovery stops with it, for the same reason.
4. Flush/stop emitters (Prometheus multiproc, lifetime metrics, Langfuse)
   before their transports disappear.
5. Close pools and clients; the DB closes near the end and Redis closes
   LAST (the drain and the invalidation subscriber both depend on it). Just
   before the DB, once what the worker leaves open is named, its liveness lock
   is released with its session: PostgreSQL then attests the boot is gone, and
   the next person who needs one of those accounts frees it (ADR-378 amendment
   2026-12-04).
"""

import asyncio
import os
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.domains.focus.runner import drain_focus_producers
from src.domains.training.runner import drain_training_producers
from src.infrastructure.async_utils import cancel_and_join
from src.infrastructure.cache.redis import close_redis
from src.infrastructure.database.session import close_db
from src.infrastructure.debug_observation.control import stop_observers
from src.infrastructure.rate_limiting.tool_window import use_shared_window
from src.infrastructure.startup.liveness import stop_worker_liveness
from src.infrastructure.streaming.run_admission import (
    drain_held_executions,
    report_executions_left_open,
)

if TYPE_CHECKING:
    from telegram import Bot

    from src.domains.llm_config.jev_statistics_sink import JevStatisticsFlusher
    from src.infrastructure.database.worker_liveness import WorkerLiveness
    from src.infrastructure.mcp.client_manager import MCPClientManager
    from src.infrastructure.scheduler.leader_elector import SchedulerLeaderElector

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class StartupHandles:
    """Cross-``yield`` state produced at startup and consumed at shutdown.

    Attributes:
        leader_elector: Always constructed at startup; its ``pause_jobs()``
            opens the sequence and its ``shutdown()`` is awaited unconditionally
            after the drain (stops the scheduler, releases the lock).
        mcp_manager: Truthy gate for MCP cleanup. May be a PARTIALLY
            initialized manager (startup failed mid-way) — cleanup still runs.
        telegram_bot: Truthy gate for the Telegram bot shutdown.
        lifetime_metrics_task: Lifetime metrics updater task to cancel (None
            if it never started).
        cache_invalidation_task: Cache invalidation subscriber task to cancel
            (None if it never started).
        worker_memory_task: Per-worker resident memory sampler to cancel
            (None if it never started).
        semantic_selector_recovery: The background recovery of a tool selector the
            boot could not make ready, to cancel (None when it was ready).
        jev_statistics_flusher: This worker's JEV statistics writer, stopped after
            its last flush (None if it never started).
        worker_liveness: This boot's liveness lock holder, released just before the
            DB closes (None if it never started).
    """

    leader_elector: SchedulerLeaderElector
    mcp_manager: MCPClientManager | None
    telegram_bot: Bot | None
    lifetime_metrics_task: asyncio.Task[None] | None
    cache_invalidation_task: asyncio.Task[None] | None
    worker_memory_task: asyncio.Task[None] | None = None
    jev_statistics_flusher: JevStatisticsFlusher | None = None
    semantic_selector_recovery: asyncio.Task[None] | None = None
    worker_liveness: WorkerLiveness | None = None


async def stop_worker_memory_sampler(task: asyncio.Task[None] | None) -> None:
    """Cancel the worker memory sampler and await its exit on this loop.

    Args:
        task: The sampler started by ``observability.start_worker_memory_sampler``,
            or None when it never started.
    """
    if task is None:
        return
    task.cancel()
    try:
        with suppress(asyncio.CancelledError):
            await task
    except Exception as exc:
        # The sampler is best-effort telemetry: a reading that raised must not
        # abort the rest of the shutdown sequence (Langfuse flush, pools).
        logger.warning("worker_memory_sampler_shutdown_failed", error=str(exc))
        return
    logger.info("worker_memory_sampler_stopped")


async def stop_semantic_selector_recovery(task: asyncio.Task[None] | None) -> None:
    """Stop the tool selector's background recovery and await its end on this loop.

    An attempt in flight is cancelled with it: the selector releases its cache claim
    on the way out (ADR-163), and nothing it would have built is still needed.

    Args:
        task: The recovery ``agents.init_semantic_services`` started, or None.
    """
    if task is None:
        return
    try:
        await cancel_and_join(task)
    except Exception as exc:
        # A recovery that failed while stopping must not abort the rest of the
        # shutdown sequence (pools, Langfuse flush).
        logger.warning(
            "semantic_tool_selector_recovery_shutdown_failed", error_type=type(exc).__name__
        )
        return
    logger.info("semantic_tool_selector_recovery_stopped")


async def stop_jev_statistics_flusher(flusher: JevStatisticsFlusher | None) -> None:
    """Write this worker's last JEV statistics, then await the writer (ADR-374).

    Args:
        flusher: The writer started by ``observability.start_jev_statistics_flusher``,
            or None when it never started.
    """
    if flusher is None:
        return
    try:
        rows = await flusher.stop()
    except Exception as exc:
        # Statistics are best-effort: a writer that failed to stop must not abort the
        # rest of the shutdown sequence (Langfuse flush, pools).
        logger.warning("jev_statistics_flusher_shutdown_failed", error_type=type(exc).__name__)
        return
    logger.info("jev_statistics_flusher_stopped", rows=rows)


async def stop_radio_loops(*, enabled: bool) -> None:
    """Cancel this worker's radio loops, within their bound (ADR-324).

    A deployment without the radio mounted none of its routes, so no loop ran
    here: nothing is imported to find that out.

    Args:
        enabled: Whether the deployment ships the radio (``RADIO_ENABLED``).
    """
    if not enabled:
        return
    from src.domains.radio.wiring import stop_radio_loops as stop_loops

    await stop_loops()


def stop_resident_sessions(*, enabled: bool) -> None:
    """Stop this worker's sessions of lived-in accounts (spec 2026-12-22). Never raises.

    Their close is awaited with the worker's other background tasks. A deployment without
    lived-in accounts started none: nothing is imported to find that out.

    Args:
        enabled: Whether the deployment ships them (``RESIDENT_ENABLED``).
    """
    if not enabled:
        return
    try:
        from src.infrastructure.scheduler.resident_sweep import (
            stop_resident_sessions as stop_sessions,
        )

        stop_sessions()
    except Exception as exc:
        logger.error("resident_sessions_stop_failed", error_type=type(exc).__name__)


async def stop_world_game_compute(*, enabled: bool) -> None:
    """Await the World arcade's computer searches before the loop closes.

    A search whose caller fell back at the deadline keeps its thread until it
    returns; its owner awaits it here, cancelling only what outlives one more
    deadline. A deployment without World mounted no arcade, so nothing ran here:
    nothing is imported to find that out.

    Args:
        enabled: Whether the deployment ships World (``WORLD_ENABLED``).
    """
    if not enabled:
        return
    from src.domains.world.game_compute import drain_game_compute

    await drain_game_compute(timeout=settings.world_arcade_bot_seconds)


async def shutdown_application(handles: StartupHandles) -> None:
    """Run the full shutdown sequence, in the order the module docstring states.

    Args:
        handles: The cross-``yield`` state accumulated by the lifespan startup.
    """
    # Nothing new starts from here (point 23); running jobs finish during the drain.
    handles.leader_elector.pause_jobs()
    # A lived-in account's session would start another turn once the one it is in ends.
    stop_resident_sessions(enabled=settings.resident_enabled)
    await drain_focus_producers()
    await drain_training_producers()

    # === Drain the executions this worker holds (ADR-117) ===
    # Order matters: they need the checkpointer, DB pool and Redis that are torn
    # down below. Without this drain, uvicorn worker recycling
    # (--limit-max-requests) and docker stop kill in-flight runs (proven by
    # the 2026-07 de-risking POC: 1/30 chunks survived without drain, 30/30
    # with it). What still runs at the end is stopped and joined HERE: once the
    # lifespan returns, uvicorn re-raises the signal and nothing runs a close
    # again (amendment 2026-12-04). Keep drain + generic-task timeouts below
    # stop_grace_period.
    try:
        await drain_held_executions(timeout=settings.background_runs_drain_timeout_seconds)
    except Exception as exc:
        logger.error("held_executions_drain_failed", error_type=type(exc).__name__)

    # Generic fire-and-forget tasks (memory/interest extraction, warmups).
    # wait_all_background_tasks existed but was never wired — latent bug fixed
    # here (Systemic Rules: dead code is wired or removed).
    try:
        from src.infrastructure.async_utils import wait_all_background_tasks

        await wait_all_background_tasks(timeout=settings.shutdown_background_tasks_timeout_seconds)
    except Exception as exc:
        logger.error("background_tasks_drain_failed", error=str(exc))

    # World arcade searches outlive a caller that fell back at the deadline (a
    # thread cannot be cancelled): their single owner awaits them, bounded.
    await stop_world_game_compute(enabled=settings.world_enabled)

    # Stop the scheduler and release the leader lock BEFORE anything its jobs
    # need closes: the push relay and Langfuse below used to close first.
    await handles.leader_elector.shutdown()
    await stop_semantic_selector_recovery(handles.semantic_selector_recovery)

    # The personal radio (ADR-324): cancel this worker's session loops while
    # Redis is still up, so each gives its lease back and the listener's next
    # report restarts it on a worker that stays. Bounded, and never raises.
    await stop_radio_loops(enabled=settings.radio_enabled)

    # Close the wake relay's connection to Apple. Held open across notifications
    # on Apple's own recommendation, so it needs an owner at teardown — a no-op
    # on every deployment that does not operate a relay.
    from src.domains.push_relay.dependencies import close_push_relay

    await close_push_relay()

    # The native decision provider's keep-alive client (ADR-325): its owner is
    # the lifespan, its jobs stopped with the scheduler above.
    from src.infrastructure.llm.jev_http import close_jev_http_client

    await close_jev_http_client()

    # JEV's durable statistics (ADR-374): every caller is drained and the client is
    # closed, so this worker's counts are final; written before the pools close.
    await stop_jev_statistics_flusher(handles.jev_statistics_flusher)

    # Prometheus multiprocess: drop this worker's per-process metric files so its
    # contribution leaves the 'live*' gauges on exit. Counters/histograms persist
    # (correct — totals must survive a worker restart). No-op outside multiprocess.
    prometheus_multiproc_dir = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if prometheus_multiproc_dir:
        try:
            from prometheus_client import multiprocess

            multiprocess.mark_process_dead(os.getpid())
            logger.info("prometheus_multiproc_marked_dead", pid=os.getpid())
        except Exception as exc:  # pragma: no cover - best-effort cleanup
            logger.warning("prometheus_multiproc_cleanup_failed", error=str(exc))

    await stop_worker_memory_sampler(handles.worker_memory_task)

    # Stop lifetime metrics updater
    if handles.lifetime_metrics_task:
        try:
            handles.lifetime_metrics_task.cancel()
            with suppress(asyncio.CancelledError):
                await handles.lifetime_metrics_task
            logger.info("lifetime_metrics_updater_stopped")
        except RuntimeError as exc:
            logger.error("lifetime_metrics_updater_shutdown_failed", error=str(exc))

    # Flush and shutdown Langfuse (Phase 6 - LLM Observability)
    try:
        from src.infrastructure.llm.callback_factory import (
            flush_callbacks,
            shutdown_callback_factory,
        )

        flush_callbacks()
        shutdown_callback_factory()
        logger.info("langfuse_shutdown_complete")
    except (RuntimeError, ImportError) as exc:
        logger.error("langfuse_shutdown_failed", error=str(exc))

    # Reset v3.1 Semantic Services (clear cached embeddings)
    # Note: SemanticIntentDetector and SemanticDomainSelector removed in v3.1
    try:
        from src.domains.agents.services.tool_selector import reset_tool_selector

        reset_tool_selector()
        logger.info("v3_semantic_services_reset", services=["SemanticToolSelector"])
    except (RuntimeError, ImportError) as exc:
        logger.error("v3_semantic_services_reset_failed", error=str(exc))

    # Clear agent registry cache
    try:
        from src.domains.agents.registry import reset_global_registry

        reset_global_registry()
        logger.info("agent_registry_cleared")
    except (RuntimeError, ImportError) as exc:
        logger.error("agent_registry_cleanup_failed", error=str(exc))

    # Close MCP connections (evolution F2)
    from src.infrastructure.mcp.access_policy import configure_shared_mcp_access
    from src.infrastructure.mcp.preferences_gateway import configure_shared_mcp_preferences

    configure_shared_mcp_access(None)
    configure_shared_mcp_preferences(None)
    if handles.mcp_manager:
        try:
            from src.infrastructure.mcp.client_manager import cleanup_mcp_client_manager

            await cleanup_mcp_client_manager()
            logger.info("mcp_connections_closed")
        except (RuntimeError, ImportError) as exc:
            logger.error("mcp_shutdown_failed", error=str(exc))

    # Close user MCP pool connections (evolution F2.1)
    from src.infrastructure.mcp.composio_contract import configure_composio_port
    from src.infrastructure.mcp.personal_metadata_gateway import configure_personal_mcp_metadata
    from src.infrastructure.mcp.personal_oauth_contract import configure_application_mcp_oauth
    from src.infrastructure.mcp.personal_state_gateway import configure_personal_mcp_state

    configure_personal_mcp_metadata(None)
    configure_personal_mcp_state(None)
    configure_application_mcp_oauth(None)
    configure_composio_port(None)
    if getattr(settings, "mcp_user_enabled", False):
        try:
            from src.infrastructure.mcp.user_pool import cleanup_user_mcp_pool

            await cleanup_user_mcp_pool()
            logger.info("user_mcp_pool_closed")
        except (RuntimeError, ImportError) as exc:
            logger.error("user_mcp_pool_shutdown_failed", error=str(exc))

    # Close browser pool (evolution F7)
    # Browser not installed — nothing to close
    with suppress(RuntimeError, ImportError):
        from src.infrastructure.browser.pool import close_browser_pool

        await close_browser_pool()
        logger.info("browser_pool_closed")

    # Shutdown Telegram Bot (evolution F3)
    if handles.telegram_bot:
        try:
            from src.infrastructure.channels.telegram.bot import shutdown_telegram_bot

            await shutdown_telegram_bot()
            logger.info("telegram_bot_shutdown")
        except (RuntimeError, ImportError) as exc:
            logger.error("telegram_bot_shutdown_failed", error=str(exc))

    # Close checkpointer connection
    try:
        from src.domains.conversations.checkpointer import cleanup_checkpointer

        await cleanup_checkpointer()
        logger.info("checkpointer_closed")
    except (RuntimeError, ImportError, ConnectionError) as exc:
        logger.error("checkpointer_shutdown_failed", error=str(exc))

    # Close tool context store connection
    from src.infrastructure.channels.assistant_gateway import configure_channel_gateway

    configure_channel_gateway(None)
    from src.infrastructure.resident.assistant_gateway import configure_resident_gateway

    configure_resident_gateway(None)
    from src.infrastructure.notification_devices import configure_notification_devices

    configure_notification_devices(None)
    from src.infrastructure.live_preferences import configure_live_preferences

    configure_live_preferences(None)
    from src.infrastructure.meeting_preferences import configure_meeting_preferences

    configure_meeting_preferences(None)
    from src.infrastructure.meeting_reads import configure_meeting_reads

    configure_meeting_reads(None)
    from src.infrastructure.meeting_templates import configure_meeting_templates

    configure_meeting_templates(None)
    from src.infrastructure.meeting_transcripts import configure_meeting_transcripts

    configure_meeting_transcripts(None)
    from src.infrastructure.meeting_reports import configure_meeting_reports

    configure_meeting_reports(None)
    from src.infrastructure.meeting_report_updates import configure_meeting_report_updates

    configure_meeting_report_updates(None)
    from src.infrastructure.meeting_pdf import configure_meeting_pdf

    configure_meeting_pdf(None)
    from src.infrastructure.meeting_email import configure_meeting_email

    configure_meeting_email(None)
    from src.infrastructure.meeting_deletions import configure_meeting_deletions

    configure_meeting_deletions(None)
    from src.infrastructure.meeting_reformat import configure_meeting_reformat

    configure_meeting_reformat(None)
    from src.infrastructure.meeting_regeneration import configure_meeting_regeneration

    configure_meeting_regeneration(None)
    from src.infrastructure.meeting_retry import configure_meeting_retry

    configure_meeting_retry(None)
    from src.infrastructure.live_connector_preferences import configure_live_connector_preferences

    configure_live_connector_preferences(None)
    from src.infrastructure.account_exports import configure_account_exports

    configure_account_exports(None)
    from src.infrastructure.phone_identity import configure_phone_identity

    configure_phone_identity(None)
    from src.infrastructure.phone_history import configure_phone_history

    configure_phone_history(None)
    from src.infrastructure.phone_preferences import configure_phone_preferences

    configure_phone_preferences(None)
    from src.infrastructure.phone_number_preferences import configure_phone_number_preferences

    configure_phone_number_preferences(None)
    try:
        from src.domains.agents.context import cleanup_tool_context_store

        await cleanup_tool_context_store()
        logger.info("tool_context_store_closed")
    except (RuntimeError, ImportError, ConnectionError) as exc:
        logger.error("tool_context_store_shutdown_failed", error=str(exc))

    # Close geocoding HTTP client (connection pooling cleanup)
    try:
        from src.domains.connectors.clients.google_geocoding_helpers import (
            close_geocoding_client,
        )

        await close_geocoding_client()
        logger.info("geocoding_client_closed")
    except (RuntimeError, ImportError) as exc:
        logger.error("geocoding_client_shutdown_failed", error=str(exc))

    # Close GeoIP reader
    try:
        from src.infrastructure.observability.geoip import geoip_resolver

        geoip_resolver.close()
        logger.info("geoip_reader_closed")
    except Exception as exc:
        logger.error("geoip_reader_close_failed", error=str(exc))

    # What this worker leaves occupied, read from SQL once every close had its
    # chance: the recovery runbook's list (ADR-378), named before the pools go.
    try:
        await report_executions_left_open()
    except Exception as exc:
        logger.error("held_executions_report_failed", error_type=type(exc).__name__)

    # The boot's liveness lock goes with its session, once what it leaves open is
    # named: from here on PostgreSQL attests this boot is gone (ADR-378 amendment).
    await stop_worker_liveness(handles.worker_liveness)

    # Close database connections
    await close_db()
    logger.info("database_closed")

    # Stop cross-worker cache invalidation subscriber (ADR-063)
    await stop_observers()
    if handles.cache_invalidation_task:
        try:
            handles.cache_invalidation_task.cancel()
            # Expected: task was just cancelled above
            with suppress(asyncio.CancelledError):
                await handles.cache_invalidation_task
            logger.info("cache_invalidation_subscriber_stopped")
        except RuntimeError as exc:
            logger.error("cache_invalidation_subscriber_shutdown_failed", error=str(exc))

    # The tools' shared window leaves with its Redis client (ADR-017 amendment
    # 2026-12-13): a tool called after this counts in its worker's own window,
    # never reopening a client nobody closes.
    use_shared_window(None)
    # Close Redis connections
    await close_redis()
    logger.info("redis_closed")
