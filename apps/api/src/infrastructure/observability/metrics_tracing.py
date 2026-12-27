"""What the API hands to the trace store, and what it could not (ADR-333 amendment 2026-12-26).

The OTLP exporter logs every batch it could not hand to an unreachable trace store; those
lines are withheld (``logging.UnreachableTraceStoreFilter``), since Tempo down is the scrape
target's alert (``ObservabilityScrapeTargetMissing``). What that alert cannot see is a trace
store that answers its scrape and is out of the API's reach: the spans the exporter gives up
on are counted here, from the exporter's own result, and ``TracesNotDelivered`` reads them.
"""

from __future__ import annotations

from typing import Final

from prometheus_client import Counter

from src.infrastructure.observability.series_at_zero import export_at_zero

#: How a batch handed to the exporter ended: ``exported``, or ``dropped`` once the
#: exporter's retries ran out (``SpanExportResult.FAILURE``).
TRACE_EXPORT_OUTCOMES: Final[tuple[str, ...]] = ("exported", "dropped")

trace_spans_export_total = Counter(
    "trace_spans_export_total",
    "Spans the API handed to the trace store, by outcome (dropped: the retries ran out)",
    ["outcome"],
)
# TracesNotDelivered reads the dropped series through increase(): it exists from boot.
export_at_zero(trace_spans_export_total, outcome=TRACE_EXPORT_OUTCOMES)

__all__ = ["TRACE_EXPORT_OUTCOMES", "trace_spans_export_total"]
