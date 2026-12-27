"""Startup step: background job registration and scheduler leader election.

Registers every APScheduler job (feature-flag gated where applicable) and
starts the scheduler behind Redis leader election. ALL jobs must be
registered before ``leader_elector.start()`` — ``scheduler.start()`` happens
inside the elector, and the elected-jobs summary reads the job list. The
browser cleanup job is the one exception registered elsewhere (with the
browser agent, in ``startup.agents``) but still before this step runs.

Extracted verbatim from ``src.main.lifespan`` (ADR-123): same structlog
events (``scheduler_elected_jobs_summary`` included), same single try/except
around registration + start, same feature-flag guards, same SCHEDULER_JOB_*
constants.
"""

import os
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.core.constants import (
    ACCOUNT_EXPORT_EXECUTOR_INTERVAL_SECONDS,
    CURRENCY_SYNC_HOUR,
    CURRENCY_SYNC_MINUTE,
    SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS,
    SCHEDULER_JOB_ACCOUNT_EXPORT,
    SCHEDULER_JOB_ATTACHMENT_CLEANUP,
    SCHEDULER_JOB_CURRENCY_SYNC,
    SCHEDULER_JOB_DEMO_ACCOUNT_PURGE,
    SCHEDULER_JOB_DEMO_DAILY_REPORT,
    SCHEDULER_JOB_HEARTBEAT_NOTIFICATION,
    SCHEDULER_JOB_INTEREST_CLEANUP,
    SCHEDULER_JOB_INTEREST_NOTIFICATION,
    SCHEDULER_JOB_INTEREST_SUBJECT_FULL,
    SCHEDULER_JOB_INTEREST_SUBJECT_STALE,
    SCHEDULER_JOB_JOURNAL_CONSOLIDATION,
    SCHEDULER_JOB_LEADER_LOCK_RENEWAL,
    SCHEDULER_JOB_MEMORY_CLEANUP,
    SCHEDULER_JOB_MEMORY_CONSOLIDATION,
    SCHEDULER_JOB_MOMENT_SWEEP,
    SCHEDULER_JOB_OAUTH_HEALTH,
    SCHEDULER_JOB_PRODUCT_ROLLUP,
    SCHEDULER_JOB_RAG_JOB_REAPER,
    SCHEDULER_JOB_REMINDER_NOTIFICATION,
    SCHEDULER_JOB_SCHEDULED_ACTION_EXECUTOR,
    SCHEDULER_JOB_TELEGRAM_COMMANDS,
    SCHEDULER_JOB_TELEGRAM_WEBHOOK,
    SCHEDULER_JOB_TOKEN_REFRESH,
    SCHEDULER_JOB_UNVERIFIED_CLEANUP,
    SCHEDULER_JOB_USER_MCP_EVICTION,
    UNVERIFIED_ACCOUNT_CLEANUP_HOUR,
)
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.scheduler.currency_sync import sync_currency_rates
from src.infrastructure.scheduler.interest_cleanup import cleanup_interests
from src.infrastructure.scheduler.interest_notification import (
    process_interest_notifications,
)
from src.infrastructure.scheduler.leader_elector import SchedulerLeaderElector
from src.infrastructure.scheduler.memory_cleanup import cleanup_memories
from src.infrastructure.scheduler.memory_consolidation import consolidate_memories
from src.infrastructure.scheduler.oauth_health import check_oauth_health_all_users
from src.infrastructure.scheduler.reminder_notification import process_pending_reminders
from src.infrastructure.scheduler.scheduled_action_budget import ticks_in_flight
from src.infrastructure.scheduler.scheduled_action_executor import process_scheduled_actions
from src.infrastructure.scheduler.token_refresh import refresh_expiring_tokens
from src.infrastructure.scheduler.unverified_account_cleanup import (
    cleanup_unverified_accounts,
)
from src.infrastructure.startup.draining import on_draining
from src.infrastructure.startup.scheduler_agenda import register_agenda_publication
from src.infrastructure.startup.scheduler_conversations import (
    register_checkpoint_prune,
    register_conversation_cleanup,
)
from src.infrastructure.startup.scheduler_devops import register_devops_recovery
from src.infrastructure.startup.scheduler_discussions import register_discussion_jobs
from src.infrastructure.startup.scheduler_focus import register_focus_cleanup
from src.infrastructure.startup.scheduler_ingestion import register_ingestion_jobs
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for
from src.infrastructure.startup.scheduler_ledger import register_ledger_jobs
from src.infrastructure.startup.scheduler_lia_mailbox import register_lia_mailbox_jobs
from src.infrastructure.startup.scheduler_mail_analysis import register_mail_analysis_jobs
from src.infrastructure.startup.scheduler_media import register_media_jobs
from src.infrastructure.startup.scheduler_meetings import register_meetings_jobs
from src.infrastructure.startup.scheduler_news import register_news_jobs
from src.infrastructure.startup.scheduler_peers import register_peer_maintenance
from src.infrastructure.startup.scheduler_push import register_push_jobs
from src.infrastructure.startup.scheduler_radio import register_radio_jobs
from src.infrastructure.startup.scheduler_resident import register_resident_jobs
from src.infrastructure.startup.scheduler_telephony import register_telephony_jobs
from src.infrastructure.startup.scheduler_training import register_training_cleanup
from src.infrastructure.startup.scheduler_usage_batches import register_usage_batch_recovery
from src.infrastructure.startup.scheduler_weather_alerts import register_weather_alerts_jobs

if TYPE_CHECKING:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

logger = structlog.get_logger(__name__)


def register_telegram_setup(scheduler: AsyncIOScheduler) -> None:
    """Register the leader's one-shot Telegram setup: the webhook and the command menu.

    Both are bot-GLOBAL (ADR-304), so the leader alone sets them — a one-shot job
    every newly elected leader runs once, however late its election (no misfire
    window). Every worker setting the webhook at boot was a « Conflict:
    terminated by other setWebhook » at every deploy. The menu is set in
    polling mode too (lot 33); an instance with no bot schedules neither.

    Args:
        scheduler: The APScheduler instance.
    """
    if not (settings.channels_enabled and settings.telegram_bot_token):
        return
    from src.infrastructure.channels.telegram.bot import (
        ensure_telegram_commands,
        ensure_telegram_webhook,
    )

    if settings.telegram_webhook_url:
        scheduler.add_job(
            ensure_telegram_webhook,
            trigger="date",
            id=SCHEDULER_JOB_TELEGRAM_WEBHOOK,
            name="Set the Telegram webhook (leader only)",
            replace_existing=True,
            misfire_grace_time=None,
        )
    scheduler.add_job(
        ensure_telegram_commands,
        trigger="date",
        id=SCHEDULER_JOB_TELEGRAM_COMMANDS,
        name="Set the Telegram command menu (leader only)",
        replace_existing=True,
        misfire_grace_time=None,
    )


async def init_scheduler(scheduler: AsyncIOScheduler) -> SchedulerLeaderElector:
    """Register all background jobs and start the scheduler behind leader election.

    Args:
        scheduler: The module-level APScheduler instance from ``src.main``
            (the browser cleanup job was already registered on it).

    Returns:
        The leader elector. Always constructed (even when registration or
        start failed — matching the historical lifespan behavior); its
        ``shutdown()`` must be awaited at application shutdown.
    """
    # ===================================================================
    # SCHEDULER LEADER ELECTION
    # ===================================================================
    redis_for_leader = None
    try:
        redis_for_leader = await get_redis_cache()
    except Exception as exc:
        logger.warning("scheduler_leader_redis_unavailable", error=str(exc))

    async def _on_scheduler_elected() -> None:
        """Log scheduled jobs when this worker becomes leader."""
        jobs = [j.id for j in scheduler.get_jobs() if j.id != SCHEDULER_JOB_LEADER_LOCK_RENEWAL]
        logger.info("scheduler_elected_jobs_summary", jobs=jobs, pid=os.getpid())

    leader_elector = SchedulerLeaderElector(
        redis_for_leader,
        scheduler,
        on_elected=_on_scheduler_elected,
    )
    # A worker that starts to stop takes no job any more, and no lease: told the moment the
    # stop is decided, not after uvicorn has waited for the open connections (ADR-117).
    on_draining(leader_elector.pause_jobs)

    # Start APScheduler for background tasks
    try:
        register_telegram_setup(scheduler)

        # Schedule daily currency sync at configured time (default: 3:00 AM UTC)
        scheduler.add_job(
            sync_currency_rates,
            trigger="cron",
            hour=CURRENCY_SYNC_HOUR,
            minute=CURRENCY_SYNC_MINUTE,
            id=SCHEDULER_JOB_CURRENCY_SYNC,
            name="Sync USD→EUR rates from API to DB",
            replace_existing=True,
        )

        # Schedule daily memory cleanup (Phase 6 - Long-Term Memory Purge)
        # Runs at configured hour (default: 4:00 AM UTC)
        # NOTE: Memory features are always enabled
        scheduler.add_job(
            cleanup_memories,
            trigger="cron",
            hour=settings.memory_cleanup_hour,
            minute=settings.memory_cleanup_minute,
            id=SCHEDULER_JOB_MEMORY_CLEANUP,
            name="Cleanup old unused memories (hybrid retention algorithm)",
            replace_existing=True,
        )
        logger.info(
            "memory_cleanup_job_scheduled",
            hour=settings.memory_cleanup_hour,
            minute=settings.memory_cleanup_minute,
        )

        # Schedule daily memory consolidation (merge near-duplicates)
        # Runs at configured hour (default: 5:00 AM UTC, right after cleanup)
        # so the table is pruned before consolidation. Gated by feature flag.
        if settings.memory_consolidation_enabled:
            scheduler.add_job(
                consolidate_memories,
                trigger="cron",
                hour=settings.memory_consolidation_hour,
                minute=0,
                id=SCHEDULER_JOB_MEMORY_CONSOLIDATION,
                name="Consolidate near-duplicate memories",
                replace_existing=True,
            )
            logger.info(
                "memory_consolidation_job_scheduled",
                hour=settings.memory_consolidation_hour,
                similarity_threshold=settings.memory_consolidation_similarity_threshold,
            )

        # Schedule daily interest cleanup (dormant marking + deletion)
        # Runs at 3:00 AM UTC (before memory cleanup at 4 AM)
        # NOTE: Interest features are always enabled
        scheduler.add_job(
            cleanup_interests,
            trigger="cron",
            hour=3,  # 3 AM UTC
            minute=0,
            id=SCHEDULER_JOB_INTEREST_CLEANUP,
            name="Cleanup dormant and old interests",
            replace_existing=True,
        )
        logger.info("interest_cleanup_job_scheduled", hour=3, minute=0)

        # Subject clustering (ADR-131): stale scan + nightly full re-cluster.
        # Subjects feed the subject-rarity notification selection, so both
        # jobs are gated by the notification scheduler flag.
        if settings.interest_notifications_enabled:
            from src.infrastructure.scheduler.interest_subject_clustering import (
                run_subject_clustering_full,
                run_subject_clustering_stale,
            )

            scheduler.add_job(
                run_subject_clustering_stale,
                trigger="interval",
                minutes=settings.interest_subject_recluster_interval_minutes,
                jitter=jitter_seconds_for(
                    minutes=settings.interest_subject_recluster_interval_minutes
                ),
                id=SCHEDULER_JOB_INTEREST_SUBJECT_STALE,
                name="Cluster interests with missing subject labels",
                replace_existing=True,
                max_instances=1,  # Prevent concurrent runs
                misfire_grace_time=60,
            )
            scheduler.add_job(
                run_subject_clustering_full,
                trigger="cron",
                hour=settings.interest_subject_recluster_full_hour,
                minute=15,  # After the 03:00 cleanup+merge pass
                id=SCHEDULER_JOB_INTEREST_SUBJECT_FULL,
                name="Nightly full interest subject re-clustering",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=300,
            )
            logger.info(
                "interest_subject_clustering_jobs_scheduled",
                stale_interval_minutes=settings.interest_subject_recluster_interval_minutes,
                full_hour=settings.interest_subject_recluster_full_hour,
            )

        # Schedule reminder notification job (every minute)
        # Checks for pending reminders and sends notifications
        if settings.fcm_enabled:
            scheduler.add_job(
                process_pending_reminders,
                trigger="interval",
                minutes=1,
                jitter=jitter_seconds_for(minutes=1),
                id=SCHEDULER_JOB_REMINDER_NOTIFICATION,
                name="Process pending reminder notifications",
                replace_existing=True,
                max_instances=1,  # Prevent concurrent runs
                misfire_grace_time=30,  # Allow 30s delay before considering job missed
            )
            logger.info("reminder_notification_job_scheduled", interval_minutes=1)

        # Schedule scheduled action executor (every 60s)
        # Checks for due scheduled actions and executes them through the agent pipeline
        # NO jitter, deliberately (ADR-254): this tick is what makes a user's
        # scheduled action happen at the time they asked for, and spreading it
        # would spend a user-visible promise to smooth a provider's load. It is
        # the one interval job exempt from the jitter guard, which carries the
        # same reason in writing.
        # Ticks overlap: a tick waits for its own batch, never for another's, and
        # every tick shares the worker's one bound of concurrency (ADR-265
        # amendment 2026-12-26): as many as a live run spans, retries included, plus one.
        scheduler.add_job(
            process_scheduled_actions,
            trigger="interval",
            seconds=SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS,
            id=SCHEDULER_JOB_SCHEDULED_ACTION_EXECUTOR,
            name="Process scheduled actions",
            replace_existing=True,
            max_instances=ticks_in_flight(),
            misfire_grace_time=30,
        )

        # Account export executor (security program D3) — build + sweep tick.
        if getattr(settings, "account_export_enabled", False):
            from src.domains.account_export.executor import process_account_exports

            scheduler.add_job(
                process_account_exports,
                trigger="interval",
                seconds=ACCOUNT_EXPORT_EXECUTOR_INTERVAL_SECONDS,
                jitter=jitter_seconds_for(seconds=ACCOUNT_EXPORT_EXECUTOR_INTERVAL_SECONDS),
                id=SCHEDULER_JOB_ACCOUNT_EXPORT,
                name="Build account export archives + retention sweep",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=30,
            )
            logger.info(
                "account_export_executor_job_scheduled",
                interval_seconds=ACCOUNT_EXPORT_EXECUTOR_INTERVAL_SECONDS,
            )

        # Product analytics rollup (ADR-178) — cost backfill, E2 upgrades,
        # retention purge, DB-backed gauge refresh. Leader-elected like every
        # job here; guarded by the product feature flag. next_run_time pins the
        # FIRST run shortly after boot: an interval-only job starves when the
        # API restarts more often than the interval (measured in prod — every
        # gauge stayed empty across 4 boots).
        if getattr(settings, "product_analytics_enabled", False):
            from src.core.constants import PRODUCT_ROLLUP_INITIAL_DELAY_MINUTES
            from src.infrastructure.scheduler.product_rollup import run_product_rollup

            scheduler.add_job(
                run_product_rollup,
                trigger="interval",
                minutes=settings.product_rollup_interval_minutes,
                jitter=jitter_seconds_for(minutes=settings.product_rollup_interval_minutes),
                next_run_time=datetime.now(UTC)
                + timedelta(minutes=PRODUCT_ROLLUP_INITIAL_DELAY_MINUTES),
                id=SCHEDULER_JOB_PRODUCT_ROLLUP,
                name="Product analytics rollup (ADR-178)",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=300,
            )
            logger.info(
                "product_rollup_job_scheduled",
                interval_minutes=settings.product_rollup_interval_minutes,
            )

        # Self-diagnostics self-check tick (spec 2026-08-27, pillar 2):
        # golden signals + in-process probes → persisted snapshot. Leader-
        # elected like every job here. next_run_time pins the FIRST run
        # shortly after boot (product_rollup doctrine: an interval-only job
        # starves when the API restarts more often than the interval).
        if getattr(settings, "diagnostics_enabled", False):
            from src.core.constants import SCHEDULER_JOB_ID_DIAGNOSTICS_SELF_CHECK
            from src.infrastructure.scheduler.diagnostics_self_check import (
                run_diagnostics_self_check,
            )

            scheduler.add_job(
                run_diagnostics_self_check,
                trigger="interval",
                seconds=settings.diagnostics_self_check_interval_seconds,
                jitter=jitter_seconds_for(seconds=settings.diagnostics_self_check_interval_seconds),
                next_run_time=datetime.now(UTC) + timedelta(minutes=2),
                id=SCHEDULER_JOB_ID_DIAGNOSTICS_SELF_CHECK,
                name="Self-diagnostics health check tick",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=120,
            )
            logger.info(
                "diagnostics_self_check_job_scheduled",
                interval_seconds=settings.diagnostics_self_check_interval_seconds,
            )

        # Peers relayed-message delivery sweep (peers program, Lot 4): the
        # durable delivery guarantee — the post-confirmation kick only
        # shortens the happy-path latency. Also recovers crash-stranded
        # claims and expires stale pending requests (one job owns every
        # peers time-based transition).
        register_peer_maintenance(scheduler)
        # Operations runs (ADR-408): what brings an answer back after its follower is gone.
        register_devops_recovery(scheduler)
        logger.info(
            "peers_delivery_sweep_job_scheduled",
            interval_seconds=settings.peers_delivery_sweep_seconds,
        )
        # Workboard run sweep (ADR-276, lot 2): the ONE job that owns every
        # time-based transition of a ticket — it reaps the claims a dead worker
        # left, drops the hidden transcripts past retention, and runs at most
        # one ticket assigned to LIA.
        if getattr(settings, "workboard_enabled", False):
            from src.core.constants import SCHEDULER_JOB_WORKBOARD_RUN_SWEEP
            from src.infrastructure.scheduler.workboard_runner import (
                sweep_workboard_runs,
            )

            scheduler.add_job(
                sweep_workboard_runs,
                trigger="interval",
                seconds=settings.workboard_run_sweep_seconds,
                jitter=jitter_seconds_for(seconds=settings.workboard_run_sweep_seconds),
                id=SCHEDULER_JOB_WORKBOARD_RUN_SWEEP,
                name="Workboard run sweep",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=60,
            )
            logger.info(
                "workboard_run_sweep_job_scheduled",
                interval_seconds=settings.workboard_run_sweep_seconds,
            )
        logger.info(
            "scheduled_action_executor_job_scheduled",
            interval_seconds=SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS,
        )

        # ADR-083 Phase 2 cleanup: SubAgentExecutor + its stale-recovery
        # scheduler job were removed. The ephemeral planner-delegation path
        # runs on ReactSubAgentRunner (no ORM records, no stale rows to
        # recover). The persistent /sub-agents REST API was deleted too.

        # Schedule proactive interest notifications (configurable interval, default 15 min):
        # a dated story from the person's own search sources, or a note from what the model
        # knows (ADR-407). Always scheduled: each person switches it in their settings
        # (`interests_enabled`); INTEREST_NOTIFICATIONS_ENABLED gates only the subject
        # clustering above.
        scheduler.add_job(
            process_interest_notifications,
            trigger="interval",
            minutes=settings.interest_notification_interval_minutes,
            jitter=jitter_seconds_for(minutes=settings.interest_notification_interval_minutes),
            id=SCHEDULER_JOB_INTEREST_NOTIFICATION,
            name="Proactive interest notifications",
            replace_existing=True,
            max_instances=1,  # Prevent concurrent runs
            misfire_grace_time=60,  # Allow 1 min delay before considering job missed
        )
        logger.info(
            "interest_notification_job_scheduled",
            interval_minutes=settings.interest_notification_interval_minutes,
        )

        # Schedule unverified account cleanup (daily at 5 AM UTC)
        # Deletes non-OAuth accounts that haven't verified email after 1 day
        scheduler.add_job(
            cleanup_unverified_accounts,
            trigger="cron",
            hour=UNVERIFIED_ACCOUNT_CLEANUP_HOUR,
            minute=0,
            id=SCHEDULER_JOB_UNVERIFIED_CLEANUP,
            name="Cleanup unverified accounts older than 1 day",
            replace_existing=True,
        )
        logger.info(
            "unverified_account_cleanup_job_scheduled",
            hour=UNVERIFIED_ACCOUNT_CLEANUP_HOUR,
        )

        # Schedule proactive OAuth token refresh (configurable interval)
        # Refreshes tokens expiring within configurable margin to prevent disconnections
        # NOTE: Proactive refresh is always enabled for production reliability
        scheduler.add_job(
            refresh_expiring_tokens,
            trigger="interval",
            minutes=settings.oauth_proactive_refresh_interval_minutes,
            jitter=jitter_seconds_for(minutes=settings.oauth_proactive_refresh_interval_minutes),
            id=SCHEDULER_JOB_TOKEN_REFRESH,
            name="Proactive OAuth token refresh",
            replace_existing=True,
            max_instances=1,  # Prevent concurrent runs
            misfire_grace_time=60,  # Allow 1 min delay before considering job missed
        )
        logger.info(
            "token_refresh_job_scheduled",
            interval_minutes=settings.oauth_proactive_refresh_interval_minutes,
            margin_seconds=settings.oauth_proactive_refresh_margin_seconds,
        )

        # Schedule OAuth health check (push notifications for broken connectors)
        # Only notifies on status=ERROR (refresh failed, needs manual re-auth)
        # NOTE: Only enabled if oauth_health_check_enabled is True
        if settings.oauth_health_check_enabled:
            scheduler.add_job(
                check_oauth_health_all_users,
                trigger="interval",
                minutes=settings.oauth_health_check_interval_minutes,
                jitter=jitter_seconds_for(minutes=settings.oauth_health_check_interval_minutes),
                id=SCHEDULER_JOB_OAUTH_HEALTH,
                name="OAuth health check notifications",
                replace_existing=True,
                max_instances=1,  # Prevent concurrent runs
                misfire_grace_time=60,  # Allow 1 min delay before considering job missed
            )
            logger.info(
                "oauth_health_check_job_scheduled",
                interval_minutes=settings.oauth_health_check_interval_minutes,
            )

        # Schedule user MCP pool eviction (evolution F2.1)
        if getattr(settings, "mcp_user_enabled", False):

            async def _evict_user_mcp_idle() -> None:
                from src.infrastructure.mcp.user_pool import get_user_mcp_pool

                pool = get_user_mcp_pool()
                if pool:
                    await pool.evict_idle()

            eviction_interval = getattr(settings, "mcp_user_pool_eviction_interval", 60)
            scheduler.add_job(
                _evict_user_mcp_idle,
                trigger="interval",
                seconds=eviction_interval,
                jitter=jitter_seconds_for(seconds=eviction_interval),
                id=SCHEDULER_JOB_USER_MCP_EVICTION,
                name="User MCP pool idle eviction",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=30,
            )
            logger.info(
                "user_mcp_eviction_job_scheduled",
                interval_seconds=eviction_interval,
            )

        # Schedule proactive heartbeat notifications (evolution F5 — Heartbeat Autonome)
        # Only registered if feature flag enabled (pattern: channels_enabled)
        if getattr(settings, "heartbeat_enabled", False):
            from src.infrastructure.scheduler.heartbeat_notification import (
                process_heartbeat_notifications,
            )

            scheduler.add_job(
                process_heartbeat_notifications,
                trigger="interval",
                minutes=settings.heartbeat_notification_interval_minutes,
                jitter=jitter_seconds_for(minutes=settings.heartbeat_notification_interval_minutes),
                id=SCHEDULER_JOB_HEARTBEAT_NOTIFICATION,
                name="Proactive heartbeat notifications",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=60,
            )
            logger.info(
                "heartbeat_notification_job_scheduled",
                interval_minutes=settings.heartbeat_notification_interval_minutes,
            )

        # Schedule the anticipated-moments sweep (ADR-281). Registered under the
        # heartbeat flag as well as its own: a moment is SERVED by the heartbeat
        # task, so a deployment with the heartbeat off has nothing to serve it
        # with. The capability itself is re-read at every tick, so an operator
        # switching it off is obeyed without a restart.
        if getattr(settings, "heartbeat_enabled", False) and getattr(
            settings, "moments_enabled", False
        ):
            from src.infrastructure.scheduler.moment_sweep import run_moment_sweep

            scheduler.add_job(
                run_moment_sweep,
                trigger="interval",
                minutes=settings.moments_sweep_interval_minutes,
                jitter=jitter_seconds_for(minutes=settings.moments_sweep_interval_minutes),
                id=SCHEDULER_JOB_MOMENT_SWEEP,
                name="Anticipated moments sweep",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=60,
            )
            logger.info(
                "moment_sweep_job_scheduled",
                interval_minutes=settings.moments_sweep_interval_minutes,
            )

        # Schedule journal consolidation (Personal Journals — Carnets de Bord)
        # Runs every N hours (configurable) to review and maintain journal entries
        if getattr(settings, "journals_enabled", False):
            from src.infrastructure.scheduler.journal_consolidation import (
                process_journal_consolidation,
            )

            scheduler.add_job(
                process_journal_consolidation,
                trigger="interval",
                hours=settings.journal_consolidation_interval_hours,
                jitter=jitter_seconds_for(hours=settings.journal_consolidation_interval_hours),
                id=SCHEDULER_JOB_JOURNAL_CONSOLIDATION,
                name="Journal consolidation",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=300,
            )
            logger.info(
                "journal_consolidation_job_scheduled",
                interval_hours=settings.journal_consolidation_interval_hours,
            )

        # Telephony reapers (spec P4.3): registration lives in
        # scheduler_telephony.py (this file is frozen at its size cap); the
        # flag and the ORDER stay here.
        if getattr(settings, "telephony_enabled", False):
            register_telephony_jobs(scheduler)

        # Meetings (ADR-258): registration lives in scheduler_meetings.py (this
        # file is frozen at its size cap); the flag and the ORDER stay here.
        if getattr(settings, "meetings_enabled", False):
            register_meetings_jobs(scheduler)

        # RAG durable-job recovery (audit F001): requeue upload/processing jobs a
        # crash stranded (stuck PROCESSING / orphaned PENDING). An immediate first
        # run at boot (on the elected leader) satisfies "recovery worker at
        # startup", then it runs periodically.
        # The same tick also backfills the kept-answers projections (2026-09-16
        # design, part A) — one job, one lock; the composition module keeps
        # the reaper first and each half independently best-effort.
        # Retired private bytes remain cleanable when new RAG work is disabled.
        from src.infrastructure.scheduler.rag_maintenance import (
            rag_maintenance_tick,
        )

        scheduler.add_job(
            rag_maintenance_tick,
            trigger="interval",
            seconds=settings.rag_job_reaper_interval_seconds,
            jitter=jitter_seconds_for(seconds=settings.rag_job_reaper_interval_seconds),
            id=SCHEDULER_JOB_RAG_JOB_REAPER,
            name="RAG durable-job recovery and kept-answers backfill",
            replace_existing=True,
            max_instances=1,
            misfire_grace_time=60,
            next_run_time=datetime.now(UTC),
        )
        logger.info(
            "rag_job_reaper_scheduled",
            interval_seconds=settings.rag_job_reaper_interval_seconds,
        )

        # Schedule attachment cleanup (evolution F4 — File Attachments).
        # Bounded TTL retirement and retryable file effects. NOT
        # gated on the uploads ceiling (ADR-279, amended 2026-09-12): four
        # producers write this table — uploads, generated images, generated
        # documents, browser screenshots — and an instance with uploads off
        # and generation on would otherwise never expire what it produced.
        from src.infrastructure.scheduler.attachment_cleanup import (
            cleanup_expired_attachments,
        )

        scheduler.add_job(
            cleanup_expired_attachments,
            trigger="interval",
            seconds=settings.attachments_cleanup_interval_seconds,
            jitter=jitter_seconds_for(seconds=settings.attachments_cleanup_interval_seconds),
            id=SCHEDULER_JOB_ATTACHMENT_CLEANUP,
            name="Cleanup expired attachments",
            replace_existing=True,
            max_instances=1,
            misfire_grace_time=60,
        )
        logger.info(
            "attachment_cleanup_job_scheduled",
            interval_seconds=settings.attachments_cleanup_interval_seconds,
        )

        register_conversation_cleanup(scheduler)
        register_checkpoint_prune(scheduler)
        register_focus_cleanup(scheduler)
        register_training_cleanup(scheduler)
        register_usage_batch_recovery(scheduler)
        register_news_jobs(scheduler)

        # Schedule nightly habit-profile recompute (ADR-214). One aggregate
        # query + one upsert per enabled user; per-user sessions and error
        # boundaries live inside the job.
        if getattr(settings, "habits_enabled", False):
            from src.core.constants import SCHEDULER_JOB_ID_HABIT_PROFILE
            from src.infrastructure.scheduler.habit_profile_job import (
                run_habit_profile_job,
            )

            scheduler.add_job(
                run_habit_profile_job,
                trigger="cron",
                hour=settings.habits_profile_job_hour_utc,
                minute=10,
                id=SCHEDULER_JOB_ID_HABIT_PROFILE,
                name="Recompute learned habit profiles",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=3600,
            )
            logger.info(
                "habit_profile_job_scheduled",
                hour_utc=settings.habits_profile_job_hour_utc,
            )

        # Daily operator report — public demonstrator only, and registered
        # BEFORE the purge below because it must RUN before it: the database
        # lives in tmpfs and the purge drops what the report describes. The
        # ordering is enforced by the settings, not by this position; see
        # tests/unit/infrastructure/scheduler/test_demo_daily_report.py.
        if settings.demo_mode_enabled and settings.demo_daily_report_recipient:
            from src.infrastructure.scheduler.demo_daily_report import (
                run_demo_daily_report,
            )

            scheduler.add_job(
                run_demo_daily_report,
                trigger="cron",
                hour=settings.demo_daily_report_hour,
                minute=settings.demo_daily_report_minute,
                id=SCHEDULER_JOB_DEMO_DAILY_REPORT,
                name="Mail the demonstrator's daily report (before the purge)",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=600,
            )
            logger.info(
                "demo_daily_report_scheduled",
                hour=settings.demo_daily_report_hour,
                minute=settings.demo_daily_report_minute,
            )

        # Nightly visitor-account wipe — public demonstrator only. The job
        # itself re-checks the flag: a schedule left behind by a config change
        # must not be able to empty a private instance.
        if settings.demo_mode_enabled:
            from src.infrastructure.scheduler.demo_account_purge import (
                purge_demo_accounts,
            )

            scheduler.add_job(
                purge_demo_accounts,
                trigger="cron",
                hour=settings.demo_account_purge_hour,
                minute=settings.demo_account_purge_minute,
                id=SCHEDULER_JOB_DEMO_ACCOUNT_PURGE,
                name="Wipe demonstrator visitor accounts (nightly reset)",
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=3600,
            )
            logger.info(
                "demo_account_purge_scheduled",
                hour_utc=settings.demo_account_purge_hour,
                minute=settings.demo_account_purge_minute,
            )

        # Push and durable ingestion sweeps.
        register_push_jobs(scheduler)
        register_ingestion_jobs(scheduler)
        register_discussion_jobs(scheduler)

        # The ledger notary (ADR-263 lot 5).
        register_ledger_jobs(scheduler)

        # The personal radio's newsroom pass and media sweep (ADR-324), in
        # scheduler_radio.py for the same reason.
        register_radio_jobs(scheduler)

        # The weather alerts' sweep (2026-11-20), in scheduler_weather_alerts.py
        # for the same reason.
        register_weather_alerts_jobs(scheduler)

        # The inbox analysis' sweep (2026-11-24), in scheduler_mail_analysis.py.
        register_mail_analysis_jobs(scheduler)

        # The sweep of LIA's own mailbox (2026-12-23), in scheduler_lia_mailbox.py.
        register_lia_mailbox_jobs(scheduler)

        # The lived-in accounts' sweep (2026-12-24), in scheduler_resident.py.
        register_resident_jobs(scheduler)

        # The Media section's TV guide sweep (2026-11-26), in scheduler_media.py.
        register_media_jobs(scheduler)

        # The jobs' agenda the administration reads, published by the leader alone.
        register_agenda_publication(scheduler)

        # Acquire leadership and start scheduler (or start background re-election).
        # All jobs are registered above — scheduler.start() is called inside the elector.
        await leader_elector.start()
    except (RuntimeError, ValueError) as exc:
        logger.error("scheduler_initialization_failed", error=str(exc), exc_info=True)

    return leader_elector
