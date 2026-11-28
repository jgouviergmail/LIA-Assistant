"""The value types of the diagnostics query catalogue, shared by its family modules."""

from __future__ import annotations

from dataclasses import dataclass


def failure_rate_promql(*, failures: str, total: str) -> str:
    """Percentage of ``failures`` among ``total``, over the query window.

    One construction for every failure-rate check, because the shape has a trap
    on BOTH sides and the three hand-written copies only ever guarded one.

    A counter that never fired exposes no series, and in PromQL an empty vector
    on either side of a division empties the result. The check then reads
    "no data", which is `unknown`, which caps the whole snapshot at `degraded`
    — measured in production on 2026-08-28 for the numerator. The denominator
    has the same hole, and it opens where an idle self-hosted instance lives:
    nothing has been embedded yet, so nothing can be said about the failure
    rate of embedding. Zero of zero is 0 %, not ignorance.

    Args:
        failures: PromQL selector for the failing events.
        total: PromQL selector for all events.

    Returns:
        A PromQL expression yielding a percentage, always a single series.
    """
    return (
        f"100 * (sum(rate({failures}[{{window_minutes}}m])) or vector(0))"
        f" / clamp_min(sum(rate({total}[{{window_minutes}}m])) or vector(0), 1e-9)"
    )


@dataclass(frozen=True)
class QueryParam:
    """A bounded numeric parameter of a named query (published to callers)."""

    name: str
    min_value: float
    max_value: float
    default: float


@dataclass(frozen=True)
class NamedQuery:
    """One curated PromQL query with declared metrics and bounded params."""

    query_id: str
    title: str
    promql_template: str
    params: tuple[QueryParam, ...]
    unit: str
    lia_metrics: tuple[str, ...]
    external_metrics: tuple[str, ...]


WINDOW = QueryParam(name="window_minutes", min_value=1, max_value=1440, default=15)
