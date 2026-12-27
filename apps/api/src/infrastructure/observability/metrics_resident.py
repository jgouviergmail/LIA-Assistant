"""Prometheus metrics of the accounts lived in by a model (spec 2026-12-22, « Observability »).

Labels are closed vocabularies — why an account woke, how its session ended, a gesture, the
line that answered it, a ceiling — never a person, an account or a word it wrote.

The sessions:

- ``resident_sessions_total{trigger, end}``: each session this deployment ran to its end, by
  why the account woke (``birth``, ``clock``, ``arrival``, ``mail``, ``manual``) and how it
  ended (``rested``, ``step_cap``, ``no_gesture``, ``quota_blocked``, ``refused``,
  ``truncated``, ``failed``, ``stopped``, ``abandoned``). One whose worker died is not here:
  ``lia_orphan_work_recovered_total{work="resident_session"}`` counts it when it is freed.
- ``resident_session_duration_seconds``: from its start to its end.
- ``resident_wake_latency_seconds``: from the instant a session was due to its start. The
  sweep's interval in the ordinary case; the wait for a free place, or for a ceiling to
  lift, otherwise.
- ``resident_sessions_skipped_total{reason}``: at each tick of the sweep, each account due
  that a ceiling kept asleep, by which: the account's own (``blocked_limit``), an
  administrator's block (``blocked_manual``), its access (``blocked_account``) or the
  instance's day (``blocked_instance_budget``). An account blocked for a day is counted at
  each tick of that day.
- ``resident_failures_in_a_row``: the most sessions one of the accounts that may run has
  failed in a row, read from the rows at each tick. The alert reads THIS, never a window of
  ends: the rest doubles at each failure, up to ``RESIDENT_MAX_REST_SECONDS``, so any window
  empties while the account still fails.

What a session did:

- ``resident_gestures_total{gesture, outcome}``: each gesture, by the line that answered it
  (a key of ``resident_result_lines.txt``): what LIA answered, what waits, what was refused
  and why. ``resting``: asked after the session's rest; ``gesture_failed``: a defect of LIA's.

What a session spends is where every spend is: ``token_usage_logs``, under the account.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

resident_sessions_total = Counter(
    "resident_sessions_total",
    "Sessions of the accounts lived in by a model, by why they woke and how they ended.",
    ["trigger", "end"],
)

# A session is a few model calls, and as many of LIA's turns as it starts: seconds when it
# only rests, up to a turn's bound for each of its steps.
resident_session_duration_seconds = Histogram(
    "resident_session_duration_seconds",
    "Duration of a session of an account lived in by a model, in seconds.",
    buckets=[5, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200],
)

# From a tick of the sweep to days behind a ceiling.
resident_wake_latency_seconds = Histogram(
    "resident_wake_latency_seconds",
    "From the instant a session was due to its start, in seconds.",
    buckets=[15, 30, 60, 90, 120, 300, 900, 3600, 21600, 86400, 604800],
)

resident_sessions_skipped_total = Counter(
    "resident_sessions_skipped_total",
    "Accounts due that a ceiling kept asleep, once per tick of the sweep, by which ceiling.",
    ["reason"],
)

# Set by the scheduler's leader alone, and the leadership moves between workers: the last
# value written is the one that holds.
resident_failures_in_a_row = Gauge(
    "resident_failures_in_a_row",
    "Most sessions failed in a row by one of the accounts lived in by a model that may run.",
    multiprocess_mode="mostrecent",
)

resident_gestures_total = Counter(
    "resident_gestures_total",
    "Gestures of the accounts lived in by a model, by the line that answered them.",
    ["gesture", "outcome"],
)
