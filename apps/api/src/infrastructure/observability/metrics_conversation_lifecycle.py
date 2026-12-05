"""Instance-wide durable discussion cleanup and execution recovery measurements."""

from prometheus_client import Counter, Gauge

from src.core.orphan_work import OrphanWork
from src.infrastructure.observability.series_at_zero import export_at_zero

conversation_cleanup_operations = Gauge(
    "conversation_cleanup_operations",
    "Outstanding retired discussion runtime cleanups by durable state",
    ["state"],
    multiprocess_mode="mostrecent",
)
conversation_cleanup_oldest_timestamp_seconds = Gauge(
    "conversation_cleanup_oldest_timestamp_seconds",
    "Creation time of the oldest outstanding cleanup by state, zero when empty",
    ["state"],
    multiprocess_mode="mostrecent",
)
conversation_executions_recovering = Gauge(
    "conversation_executions_recovering",
    "Occupied chat and Live reservations in the recovering phase",
    multiprocess_mode="mostrecent",
)
conversation_cleanup_snapshot_timestamp_seconds = Gauge(
    "conversation_cleanup_snapshot_timestamp_seconds",
    "Timestamp of the last successful discussion cleanup and recovery observation",
    multiprocess_mode="mostrecent",
)
lia_orphan_work_recovered_total = Counter(
    "lia_orphan_work_recovered_total",
    "Durable work freed because PostgreSQL attested the worker boot holding it was gone",
    ["work"],
)
# Every kind exists at zero from boot, so its first recovery is read (ADR-119).
export_at_zero(lia_orphan_work_recovered_total, work=tuple(OrphanWork))
