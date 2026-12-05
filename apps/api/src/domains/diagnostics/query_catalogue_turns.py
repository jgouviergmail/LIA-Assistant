"""Diagnostics queries of a conversation turn: how it ended, and whether its state held.

A turn that raises is filed ``failed`` in the decision register (ADR-263); a
turn whose state cannot be saved or read fails through its checkpoint, and the
two fences that refuse a write with no authority are counted beside the store's
own failures. Read together, they say whether the graph or its PostgreSQL state
broke — ``ChatTurnsFailing`` and ``CheckpointOperationsFailing`` read them. The
runs outside the graph are filed in the same register, by the surface that ran
them — ``OutOfTurnRunsFailing`` reads that one.
"""

from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery

TURN_QUERIES: tuple[NamedQuery, ...] = (
    NamedQuery(
        query_id="turn_outcomes_by_mode",
        title="Conversation turns by outcome and mode (ADR-263)",
        promql_template=(
            "sum by (outcome, execution_mode) (increase(lia_decisions_total"
            '{execution_mode=~"pipeline|react|auto"}[{window_minutes}m]))'
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("lia_decisions_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="out_of_turn_runs_by_surface",
        title="Runs outside the conversation graph by surface and outcome (ADR-263)",
        promql_template=(
            "sum by (surface, outcome) (increase(lia_out_of_turn_runs_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("lia_out_of_turn_runs_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="checkpoint_errors_by_type",
        title="Checkpoint failures by operation and type, fences included",
        promql_template=(
            "sum by (operation, error_type) (increase("
            "checkpoint_errors_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("checkpoint_errors_total",),
        external_metrics=(),
    ),
)
