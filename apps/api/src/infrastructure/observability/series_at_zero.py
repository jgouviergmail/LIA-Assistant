"""Export a labelled metric's series at zero before its first event (ADR-119).

``increase()`` and ``rate()`` read the difference between two samples. A labelled
counter has no series until its first event, and that event creates the series WITH
its value: the first sample Prometheus reads already holds it, so the event that
created the series is never counted. Measured in production on 2026-11-25: six
embedding refusals at boot gave ``embedding_call_outcomes_total{outcome="failed"}`` a
first sample of 6, and ``EmbeddingOperationsFailing`` read 0 for the whole hour.

A series that exists at zero is counted from its first event, and keeps existing
across a restart, so an event right after the next boot reads as a rise. Export it
where the label vocabulary lives, in a module the application imports at boot
(``tests/unit/test_alerted_series_exported_at_zero_guard.py`` holds every series a
core alert reads to it), or, when only the producer knows the label value, the
moment the producer knows it.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import product

from prometheus_client import Counter, Histogram


def export_at_zero(metric: Counter | Histogram, **vocabularies: Iterable[str]) -> None:
    """Create every series of the vocabularies' cartesian product, at zero.

    Idempotent: an existing series keeps its value, so a producer may call it each
    time it meets a label value.

    Args:
        metric: The labelled counter, or a histogram whose count an alert divides by.
        **vocabularies: One iterable of values per label name of the metric.
    """
    names = tuple(vocabularies)
    for values in product(*(tuple(vocabulary) for vocabulary in vocabularies.values())):
        metric.labels(**dict(zip(names, values, strict=True)))
