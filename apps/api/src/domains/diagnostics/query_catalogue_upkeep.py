"""Diagnostics queries of the upkeep nobody waits for (ADR-119).

The last usable backup, Redis writing to disk, the jobs of the scheduler, the tool
modules a worker could not import, the gauges read from the database, the rules
Prometheus evaluates, and how long a chat turn takes to show its first word: each
goes wrong in silence, so an incident on one of them reads its figure before the logs.
"""

from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery

UPKEEP_QUERIES: tuple[NamedQuery, ...] = (
    NamedQuery(
        query_id="backup_last_success_age",
        title="Age of the last successful PostgreSQL dump",
        promql_template="time() - max(lia_backup_last_success_timestamp_seconds)",
        params=(),
        unit="seconds",
        lia_metrics=(),
        external_metrics=("lia_backup_last_success_timestamp_seconds",),
    ),
    NamedQuery(
        query_id="backup_last_size",
        title="Size of the smallest dump the last backup wrote",
        promql_template="min(lia_backup_last_size_bytes) / 1048576",
        params=(),
        unit="megabytes",
        lia_metrics=(),
        external_metrics=("lia_backup_last_size_bytes",),
    ),
    NamedQuery(
        query_id="redis_last_snapshot_ok",
        title="Redis last snapshot to disk succeeded (1) or failed (0)",
        promql_template="min(redis_rdb_last_bgsave_status)",
        params=(),
        unit="bool",
        lia_metrics=(),
        external_metrics=("redis_rdb_last_bgsave_status",),
    ),
    NamedQuery(
        query_id="redis_last_append_ok",
        title="Redis last append-only write succeeded (1) or failed (0)",
        promql_template="min(redis_aof_last_write_status)",
        params=(),
        unit="bool",
        lia_metrics=(),
        external_metrics=("redis_aof_last_write_status",),
    ),
    NamedQuery(
        query_id="background_job_runs",
        title="Background job runs by job",
        promql_template=(
            "sum by (job_name) "
            "(increase(background_job_duration_seconds_count[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("background_job_duration_seconds_count",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="tool_module_import_failures",
        title="Tool modules the running workers could not import",
        promql_template="sum by (module) (tool_module_import_failures_total)",
        params=(),
        unit="count",
        lia_metrics=("tool_module_import_failures_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="lifetime_metrics_age",
        title="Time since the gauges read from the database were refreshed",
        promql_template="time() - max(lifetime_metrics_last_update_timestamp)",
        params=(),
        unit="seconds",
        lia_metrics=("lifetime_metrics_last_update_timestamp",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="prometheus_rule_failures",
        title="Prometheus rule evaluations that raised an error",
        promql_template=(
            "sum(increase(prometheus_rule_evaluation_failures_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=(),
        external_metrics=("prometheus_rule_evaluation_failures_total",),
    ),
    NamedQuery(
        query_id="prometheus_notifications_dropped",
        title="Alerts Prometheus gave up on sending to Alertmanager",
        promql_template=(
            "sum(increase(prometheus_notifications_dropped_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=(),
        external_metrics=("prometheus_notifications_dropped_total",),
    ),
    NamedQuery(
        query_id="chat_first_answer_p95",
        title="Chat first answer p95, from the request (a person waiting)",
        promql_template=(
            "histogram_quantile(0.95, sum by (le) "
            "(increase(chat_journey_first_token_seconds_bucket[{window_minutes}m])))"
        ),
        params=(_WINDOW,),
        unit="seconds",
        lia_metrics=("chat_journey_first_token_seconds_bucket",),
        external_metrics=(),
    ),
)
