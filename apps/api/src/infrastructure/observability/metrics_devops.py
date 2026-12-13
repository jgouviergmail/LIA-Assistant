"""Prometheus metrics of operations runs — the Claude CLI on a host (ADR-408).

Plotted on the « Operations runs » row of the delegated-work dashboard
(``19-subagents-skills.json``) and read by three core alerts. Labels are bounded
vocabularies (``DevOpsRunKind``, ``DevOpsRunStatus``): never a host, a task or
a command.

What an administrator is owed is an answer. Three figures say whether one is
on its way, and each is SET FROM THE ROWS by the leader's recovery pass
(ADR-185), never moved by increments a restarted worker would lose:

- the runs no verdict closed yet, and the age of the oldest (a run older than
  the longest a host lets one live is a run nobody will close by itself);
- the closed runs whose outcome reached nobody yet.

The pass stamps the end of each completed round: a pass that fails, or stops
running, shows as an AGE that grows — the figures above would otherwise stay
reassuring for as long as nobody refreshed them.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge

devops_runs_closed_total = Counter(
    "lia_devops_runs_closed_total",
    "Operations runs closed, by what they were for and how they ended — counted "
    "where the close is written, whoever writes it: the worker that followed the "
    "run, the recovery pass, or an administrator's decision. Its series are "
    "exported at zero by the module that writes them (domains.devops.service).",
    ["kind", "status"],
)

devops_runs_open = Gauge(
    "lia_devops_runs_open",
    "Operations runs no verdict closed yet, counted from the rows by the recovery pass.",
    multiprocess_mode="mostrecent",
)

devops_oldest_open_run_seconds = Gauge(
    "lia_devops_oldest_open_run_seconds",
    "How long the oldest open operations run has been open, read from the rows by "
    "the recovery pass; 0 when none is open. Past the longest a host lets a run "
    "live, nobody will close it by itself (DevOpsRunStuckOpen).",
    multiprocess_mode="mostrecent",
)

devops_runs_untold = Gauge(
    "lia_devops_runs_untold",
    "Closed operations runs whose outcome reached nobody yet, counted from the rows "
    "by the recovery pass. An in-turn outcome is told as it is closed, so anything "
    "that stays here is an answer owed and not delivered (DevOpsRunOutcomeUntold).",
    multiprocess_mode="mostrecent",
)

devops_recovery_last_pass_timestamp_seconds = Gauge(
    "lia_devops_recovery_last_pass_timestamp_seconds",
    "When the recovery pass last ran to its end. Stamped by a completed pass and by "
    "nothing else — a failed pass keeps the age growing — and exported at zero where "
    "the pass is registered, so a pass that never ran since boot is an age too "
    "(DevOpsRecoveryStalled).",
    multiprocess_mode="mostrecent",
)

__all__ = [
    "devops_oldest_open_run_seconds",
    "devops_recovery_last_pass_timestamp_seconds",
    "devops_runs_closed_total",
    "devops_runs_open",
    "devops_runs_untold",
]
