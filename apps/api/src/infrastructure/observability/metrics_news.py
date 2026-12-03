"""News source health and durable debt, with no account, address or topic labels."""

from prometheus_client import Counter, Gauge, Histogram

news_collection_fetches_total = Counter(
    "news_collection_fetches_total",
    "Completed News HTTP reads by transport outcome.",
    ["outcome"],
)
news_collection_seconds = Histogram(
    "news_collection_seconds",
    "One News source read and settlement, excluding any model work.",
)
news_admission_seconds = Histogram(
    "news_admission_seconds",
    "Whole-plan admission including time waiting for the instance fence.",
)
news_outstanding_calls = Gauge(
    "news_outstanding_calls",
    "Durable News calls not yet reconciled or explicitly released.",
    ["state"],
    multiprocess_mode="mostrecent",
)
news_reserved_eur = Gauge(
    "news_reserved_eur",
    "All outstanding News reservations, including previous UTC days.",
    multiprocess_mode="mostrecent",
)
