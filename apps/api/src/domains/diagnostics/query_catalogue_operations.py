"""Diagnostics queries of the operations runs — the Claude CLI on a host (ADR-408).

An administrator who asked for an inspection or an action is owed an answer.
These queries read what the scheduler's pass counts from the journal's rows —
the runs still open, the outcomes that reached nobody, the age of the pass's
last completed round — and how the runs closed: an incident on one of the
three operations alerts reads them before the logs.
"""

from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery

OPERATIONS_QUERIES: tuple[NamedQuery, ...] = (
    NamedQuery(
        query_id="devops_runs_untold",
        title="Operations runs closed whose outcome reached nobody (ADR-408)",
        promql_template="max(lia_devops_runs_untold)",
        params=(),
        unit="count",
        lia_metrics=("lia_devops_runs_untold",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="devops_oldest_open_run_age",
        title="Age of the oldest open operations run (ADR-408)",
        promql_template="max(lia_devops_oldest_open_run_seconds)",
        params=(),
        unit="seconds",
        lia_metrics=("lia_devops_oldest_open_run_seconds",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="devops_recovery_pass_age",
        title="Time since the operations recovery pass last completed a round (ADR-408)",
        promql_template=("time() - max(lia_devops_recovery_last_pass_timestamp_seconds > 0)"),
        params=(),
        unit="seconds",
        lia_metrics=("lia_devops_recovery_last_pass_timestamp_seconds",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="devops_runs_closed",
        title="Operations runs closed by kind and state (ADR-408)",
        promql_template=(
            "sum by (kind, status) (increase(lia_devops_runs_closed_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("lia_devops_runs_closed_total",),
        external_metrics=(),
    ),
)
