"""Content-free Focus capacity and native usage-recovery measurements."""

from prometheus_client import Gauge

focus_unclosed_producers = Gauge(
    "focus_unclosed_producers",
    "Durable Focus producers not yet joined or attested stopped",
    multiprocess_mode="livemax",
)
focus_oldest_producer_seconds = Gauge(
    "focus_oldest_producer_seconds",
    "Age of the oldest unclosed Focus producer; never a takeover permission",
    multiprocess_mode="livemax",
)
usage_batches_pending = Gauge(
    "usage_batches_pending",
    "Already-received native accounting batches awaiting ingestion",
    multiprocess_mode="livemax",
)
focus_retention_last_success_timestamp_seconds = Gauge(
    "focus_retention_last_success_timestamp_seconds",
    "Last completed Focus retention and ownership measurement",
    multiprocess_mode="livemax",
)
