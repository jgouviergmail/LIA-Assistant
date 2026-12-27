"""Diagnostics queries of the deliveries made in the background, out of any turn.

Push wakes, weather alerts, the phone's ingestion notices and the e-mails of
LIA's own mailbox reach a person with nobody waiting on a screen: each query
states what was queued, served, delivered or refused, so an incident reads the
census before the logs.
"""

from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery

DELIVERY_QUERIES: tuple[NamedQuery, ...] = (
    NamedQuery(
        query_id="push_wakes_queued_and_served",
        title="Push wakes queued vs served (ADR-304)",
        promql_template=(
            "label_replace(sum(increase(push_wakes_enqueued_total[{window_minutes}m])),"
            ' "side", "queued", "", "")'
            " or "
            "label_replace(sum by (outcome) (increase(push_wakes_total[{window_minutes}m])),"
            ' "side", "served", "", "")'
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("push_wakes_enqueued_total", "push_wakes_total"),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="weather_alert_notifications_by_outcome",
        title="Weather alert notifications by kind and outcome",
        promql_template=(
            "sum by (kind, outcome) "
            "(increase(weather_alert_notifications_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("weather_alert_notifications_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="weather_alerts_sweep_by_outcome",
        title="Weather alert sweep: people served by outcome",
        promql_template=(
            "sum by (outcome) (increase(weather_alerts_sweep_people_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("weather_alerts_sweep_people_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="ingestion_delivery_outcomes",
        title="Phone notice outcomes by destination kind",
        promql_template="sum by (destination, outcome) (increase(ingestion_delivery_outcomes_total[{window_minutes}m]))",
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("ingestion_delivery_outcomes_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="ingestion_delivery_freshness",
        title="Age of the last completed phone-notice sweep",
        promql_template="time() - max(ingestion_delivery_sweep_timestamp_seconds)",
        params=(),
        unit="seconds",
        lia_metrics=("ingestion_delivery_sweep_timestamp_seconds",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="lia_mailbox_sweep_ticks",
        title="Sweep of LIA's own mailboxes: ticks by outcome (ADR-427)",
        promql_template=(
            "sum by (outcome) (increase(lia_mailbox_sweep_passes_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("lia_mailbox_sweep_passes_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="lia_mailbox_sweeps_by_outcome",
        title="Sweep of LIA's own mailboxes: mailboxes served by outcome (ADR-427)",
        promql_template="sum by (outcome) (increase(lia_mailbox_sweeps_total[{window_minutes}m]))",
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("lia_mailbox_sweeps_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="lia_mailbox_arrivals_by_verdict",
        title="E-mails that reached LIA's own mailboxes, by verdict and reason (ADR-427)",
        promql_template=(
            "sum by (verdict, reason) (increase(lia_mailbox_arrivals_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("lia_mailbox_arrivals_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="resident_sessions_by_end",
        title="Sessions of the accounts lived in by a model, by how they ended (ADR-430)",
        promql_template="sum by (end) (increase(resident_sessions_total[{window_minutes}m]))",
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("resident_sessions_total",),
        external_metrics=(),
    ),
)
