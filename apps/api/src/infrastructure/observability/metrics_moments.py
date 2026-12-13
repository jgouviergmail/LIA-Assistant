"""Metrics of the anticipated-moments sweep.

Two questions an operator asks about a proactive feature, and neither is
answerable from the application log:

- **is it finding anything?** ``detected`` against ``served`` says whether the
  scoring is too strict, and the skip reasons say which gate is the quiet one —
  « every account is at its daily ceiling » and « nothing qualified » look
  identical from the outside and mean opposite things.
- **is it on time?** A debrief served two hours after the meeting is not the
  feature; the latency histogram is what proves the sweep cadence is right. A
  moment that waited behind a gate (ADR-281 amendment 2026-12-08) is served
  late on purpose, and the ``deferred_*`` outcomes say behind which.

``kind`` is bounded by ``MomentKind`` and ``outcome`` by the settled states plus
``MomentSkipReason`` plus the gates a moment waits through — closed
vocabularies, so the label cardinality cannot drift with the data.

Two units share the counter, and a reader must not add them up: every outcome
counts MOMENTS, except ``deferred_*``, which counts the PASSES that handed one
back — one moment waiting an hour behind a cooldown is a dozen of them, and
then one ``served`` or one ``expired``.

A labelled counter that never fired exposes NO series, so the dashboard panels
reading these must carry ``or vector(0)`` and ``"noValue": "0"`` — otherwise an
operator reads « No data » where a green zero is the truth.
"""

from prometheus_client import Counter, Histogram

proactive_moments_total = Counter(
    "proactive_moments_total",
    "Anticipated moments by kind and outcome; a deferred_* outcome counts passes.",
    ["kind", "outcome"],
    # outcome: detected | served | cancelled | expired
    #          | skipped_not_eligible | skipped_llm_skip | skipped_quota
    #          | skipped_revalidation_failed | skipped_dispatch_failed
    #          | skipped_decision_failed | error
    #          | deferred_global_cooldown | deferred_cross_type_cooldown
    #          | deferred_activity_cooldown | deferred_outside_time_window
    #          | deferred_task_eligibility_failed (a meeting in progress)
)

proactive_moment_latency_seconds = Histogram(
    "proactive_moment_latency_seconds",
    "Seconds between a moment falling due and the notification going out.",
    buckets=(30, 60, 120, 300, 600, 1200, 1800, 3600),
)
