"""
Prometheus metrics for browser automation.

Tracks active sessions, actions, navigation latency, accessibility tree size,
and errors for the browser control feature.

Phase: evolution F7 — Browser Control (Playwright)
"""

from prometheus_client import Counter, Gauge, Histogram

# Active browser sessions across all workers (set by pool)
browser_sessions_active = Gauge(
    "browser_sessions_active",
    "Number of currently active browser sessions",
    multiprocess_mode="livesum",
)

# Browser actions counter (by type and outcome)
browser_actions_total = Counter(
    "browser_actions_total",
    "Total browser actions executed",
    ["action_type", "status"],
)

# Navigation latency (page load time)
browser_navigation_duration_seconds = Histogram(
    "browser_navigation_duration_seconds",
    "Time to load a page in the browser",
    buckets=[0.5, 1, 2, 3, 5, 10, 15, 30],
)

# Accessibility tree size (estimated tokens)
browser_snapshot_tokens = Histogram(
    "browser_snapshot_tokens",
    "Tokens of each page view handed to the browser agent (within BROWSER_AX_TREE_MAX_TOKENS)",
    buckets=[500, 1000, 2000, 5000, 7500, 10000, 15000, 20000, 30000, 50000],
)

# Pool lifecycle (ADR-059 amendment 2026-12-06 (e)); event, a bounded vocabulary:
# session_yielded | session_recycled | lease_lost | browser_disconnected |
# browser_relaunched | browser_idle_shutdown | page_crashed
browser_pool_events_total = Counter(
    "browser_pool_events_total",
    "Browser pool lifecycle events",
    ["event"],
)

# Browser errors by type
browser_errors_total = Counter(
    "browser_errors_total",
    "Total browser errors",
    ["error_type"],
)

# Acts the browser agent did not perform because they carry something of the person (ADR-059
# amendment (k)). stake: contact | account | contact+account (what the act carries);
# outcome: asked (a card waits for the person) | refused_unattended (nobody to ask: said).
browser_acts_held_total = Counter(
    "browser_acts_held_total",
    "Browser acts held because they carry something of the person, by stake and outcome",
    ["stake", "outcome"],
)

# Requests the network guard refused, by what refused them (bounded vocabulary:
# security.GuardBlock). Counts enforced refusals only; report-only decisions log.
browser_requests_blocked_total = Counter(
    "browser_requests_blocked_total",
    "Browser requests refused by the network guard",
    ["reason"],
)
