"""Evidence recipes of the upkeep nobody waits for (ADR-119, ADR-266).

A backup that ages, Redis refusing its writes, a job failing in a row, a tool module
absent since the boot: each goes wrong in silence, and the first person to notice is
usually the one who needed it. The queries they name live in
``query_catalogue_upkeep``.
"""

from src.domains.diagnostics.evidence_types import EvidenceRecipe, LogRecipe
from src.domains.diagnostics.logql import DiagService

UPKEEP_RECIPES: tuple[EvidenceRecipe, ...] = (
    # The readiness probe fails: which dependency its checks could not reach, else
    # the process itself (no line at all, and the requests that stop).
    EvidenceRecipe(
        "ApiNotReady",
        prom_queries=("dependency_up", "http_request_rate", "db_bounds_reached"),
        logs=LogRecipe(
            events=(
                "health_check_database_failed",
                "health_check_redis_failed",
                "database_bound_reached",
            )
        ),
    ),
    # Redis refuses every write once a save fails: which of the two failed, whether
    # the disk is full, and Redis's own lines (not structlog: all are read).
    EvidenceRecipe(
        "RedisPersistenceFailing",
        prom_queries=("redis_last_snapshot_ok", "redis_last_append_ok", "disk_usage_percent"),
        logs=LogRecipe(service=DiagService.REDIS, levels=()),
    ),
    # No dump since the expected time, or one that holds nothing: the last date and
    # size the sidecar wrote, the room left, and every line of the sidecar.
    EvidenceRecipe(
        "BackupStale",
        prom_queries=("backup_last_success_age", "backup_last_size", "disk_usage_percent"),
        logs=LogRecipe(service=DiagService.POSTGRES_BACKUP, levels=()),
        window_minutes=1440,
    ),
    # Prometheus speaks of itself: which of the two counts moved, and its own lines
    # (logfmt, no level label: all are read) name the rule or the refused file.
    EvidenceRecipe(
        "PrometheusDegraded",
        prom_queries=(
            "prometheus_rule_failures",
            "prometheus_notifications_dropped",
            "dependency_up",
        ),
        logs=LogRecipe(service=DiagService.PROMETHEUS, levels=()),
    ),
    EvidenceRecipe(
        "LifetimeMetricsStale",
        prom_queries=("lifetime_metrics_age", "db_bounds_reached"),
        logs=LogRecipe(events=("lifetime_metrics_update_failed",)),
    ),
    # One job keeps failing: errors against runs name it, and each job files one
    # failure line carrying its error type. A daily job may have failed this night.
    EvidenceRecipe(
        "BackgroundJobFailing",
        prom_queries=("background_job_errors", "background_job_runs", "dependency_up"),
        logs=LogRecipe(
            events=(
                "attachment_cleanup_failed",
                "checkpoint_prune_failed",
                "checkpoint_prune_sweep_failed",
                "conversation_cleanup_sweep_failed",
                "currency_sync_failed",
                "currency_sync_failed_api_unavailable",
                "devops_run_recovery_failed",
                "diagnostics_self_check_failed",
                "interest_cleanup_failed",
                "memory_cleanup_failed",
                "memory_consolidation_failed",
                "oauth_health_check_failed",
                "proactive_batch_failed",
                "product_rollup_failed",
                "reminder_notification_failed",
                "resident_arrivals_not_read",
                "scheduled_action_executor_failed",
                "token_refresh_failed",
                "unverified_account_cleanup_failed",
            )
        ),
        window_minutes=1440,
    ),
    # A tool module failed to import when the workers started: which one, and the
    # error type its line carries. The boot may be hours old: a day is read.
    EvidenceRecipe(
        "ToolFamilyMissing",
        prom_queries=("tool_module_import_failures", "origin_container_uptime"),
        logs=LogRecipe(events=("tool_module_import_failed", "conditional_tool_import_failed")),
        window_minutes=1440,
    ),
)
