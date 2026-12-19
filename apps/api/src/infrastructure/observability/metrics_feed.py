"""Prometheus metrics of the feed (ADR-422).

Covers:
- Each update the feed runs, by whether the person forced it (its ``_count`` is the number of
  updates: no counter of its own beside it).
- What each source answered at an update (ADR-292): used, empty or unavailable, by kind.
- What the person removes from the feed and puts back.

An update calls no model: there is no token to count here.
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram

feed_update_duration_seconds = Histogram(
    "feed_update_duration_seconds",
    "Time one feed update takes: the providers' reads, the local reads, the registration.",
    ["forced"],
    # forced: true — the person's refresh button; false — the interval elapsed.
    buckets=(0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0),
)

feed_source_status_total = Counter(
    "feed_source_status_total",
    "What each source of the feed answered at an update (ADR-292).",
    ["kind", "status"],
    # kind: a FeedKind value; status: used | empty | unavailable
)

feed_dismissals_total = Counter(
    "feed_dismissals_total",
    "Cards the person removed from the feed, or put back.",
    ["act"],
    # act: dismiss | restore
)
