"""Diagnostics queries of what the instance can run out of.

PostgreSQL connections against the cluster's limit, the bounds the application
engine reached, the verdicts of the usage limits and the memory each container
holds: an incident on any of them reads who holds what, and against which
ceiling, before the logs.
"""

from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery

CAPACITY_QUERIES: tuple[NamedQuery, ...] = (
    NamedQuery(
        query_id="db_bounds_reached",
        title="PostgreSQL bounds reached by bound (AC-028)",
        promql_template="sum by (bound) (increase(db_bound_reached_total[{window_minutes}m]))",
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("db_bound_reached_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="postgres_connections_by_database",
        title="PostgreSQL connections open, by database",
        promql_template="sum by (datname) (pg_stat_database_numbackends)",
        params=(),
        unit="count",
        lia_metrics=(),
        external_metrics=("pg_stat_database_numbackends",),
    ),
    NamedQuery(
        query_id="postgres_max_connections",
        title="PostgreSQL max_connections (the cluster's limit)",
        promql_template="max(pg_settings_max_connections)",
        params=(),
        unit="count",
        lia_metrics=(),
        external_metrics=("pg_settings_max_connections",),
    ),
    NamedQuery(
        query_id="usage_limit_checks_by_result",
        title="Usage limit verdicts by result (ADR-272)",
        promql_template="sum by (result) (increase(usage_limit_check_total[{window_minutes}m]))",
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("usage_limit_check_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="container_memory_by_container",
        title="Memory each container holds (working set), largest first",
        promql_template=(
            'topk(10, sum by (name) (container_memory_working_set_bytes{name=~"lia.*"}))'
            " / 1048576"
        ),
        params=(),
        unit="megabytes",
        lia_metrics=(),
        external_metrics=("container_memory_working_set_bytes",),
    ),
)
