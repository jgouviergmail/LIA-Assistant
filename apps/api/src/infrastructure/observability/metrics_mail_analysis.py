"""Prometheus metrics of the inbox analysis (« Tools › Mail », 2026-11-24).

Labels are closed vocabularies, never a person, a sender or a word of a mail.

- ``mail_analysis_runs_total{outcome}``: each person a sweep served, by what the run did —
  ``analysed`` (a mail sorted or briefed), ``read`` (new mail listed, nothing analysed),
  ``idle`` (nothing to do), ``paused`` (a spending ceiling refuses the person), ``mailbox`` (the
  mailbox refused the account: no connector, a reconnection, a throttle), ``switched_off`` (the
  capability closed during the sweep), ``error`` (a defect: read the sweep's logs).
- ``mail_analysis_steps_total{step, outcome}``: each step of a mail — ``sort`` and ``brief``
  ``succeeded`` or ``failed`` (the model gave nothing the schema reads, or its call failed),
  ``read`` ``failed`` or ``gone``, ``defect`` ``failed``. A failed rise with no success is the
  MailAnalysisModelFailing alert: the slot's model answers nothing usable.
- ``mail_analysis_reads_total{outcome}``: each read of a mailbox — ``read`` (new mail listed),
  ``nothing_new``, or the connectors' refusal code (``connectors.act_refusals``).
"""

from __future__ import annotations

from typing import Final

from prometheus_client import Counter

from src.infrastructure.observability.series_at_zero import export_at_zero

#: The two model steps of a mail, and how each ends (``scheduler/mail_analysis_runs.py``).
STEP_SORT: Final[str] = "sort"
STEP_BRIEF: Final[str] = "brief"
STEP_SUCCEEDED: Final[str] = "succeeded"
STEP_FAILED: Final[str] = "failed"

mail_analysis_runs_total = Counter(
    "mail_analysis_runs_total",
    "People an inbox analysis sweep served, by what the run did.",
    ["outcome"],
)

mail_analysis_steps_total = Counter(
    "mail_analysis_steps_total",
    "Steps of the inbox analysis of one mail, by step and outcome.",
    ["step", "outcome"],
)
# MailAnalysisModelFailing compares failures with successes: each series exists before
# its first step, or a first failure reads as none and a first success as silence.
export_at_zero(
    mail_analysis_steps_total,
    step=(STEP_SORT, STEP_BRIEF),
    outcome=(STEP_SUCCEEDED, STEP_FAILED),
)

mail_analysis_reads_total = Counter(
    "mail_analysis_reads_total",
    "Reads of a mailbox by the inbox analysis, by outcome.",
    ["outcome"],
)
