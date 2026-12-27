"""
Browser automation configuration module.

Contains settings for:
- Browser feature toggle (enabled/disabled)
- ReAct loop (max iterations of the browser agent)
- Session management (timeout, max sessions, max navigations)
- Accessibility tree extraction (max tokens, max depth)
- Rate limiting (read/write/expensive tool calls)
- Resource limits (memory, screenshots)
- Security (blocked domains, user agent)

Phase: evolution F7 — Browser Control (Playwright)
Created: 2026-03-18
Reference: docs/technical/BROWSER_CONTROL.md
"""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    BROWSER_ACTION_REQUESTS_WAIT_SECONDS_DEFAULT,
    BROWSER_ACTION_SETTLE_MS_DEFAULT,
    BROWSER_AX_TREE_MAX_TOKENS_DEFAULT,
    BROWSER_COMMITMENT_HOLD_SECONDS_DEFAULT,
    BROWSER_DEFAULT_TIMEOUT_MS,
    BROWSER_IDLE_SHUTDOWN_SECONDS_DEFAULT,
    BROWSER_NETWORKIDLE_WAIT_SECONDS_DEFAULT,
    BROWSER_OFFLINE_MAX_CONCURRENT_RUNS_DEFAULT,
    BROWSER_REACT_MAX_ITERATIONS_DEFAULT,
    BROWSER_RELAUNCH_BACKOFF_SECONDS_DEFAULT,
    BROWSER_SERVER_ENDPOINT_FILE_DEFAULT,
    BROWSER_SESSION_YIELD_AFTER_SECONDS_DEFAULT,
    BROWSER_SITE_SESSION_DAYS_DEFAULT,
    BROWSER_SSRF_CACHE_MAX_HOSTS_DEFAULT,
    BROWSER_SSRF_CACHE_TTL_SECONDS_DEFAULT,
    BROWSER_SSRF_ENFORCE_DEFAULT,
    BROWSER_TAKEOVER_SECONDS_DEFAULT,
    BROWSER_VIEW_CHANGES_MAX_SHARE_DEFAULT,
)


class BrowserSettings(BaseSettings):
    """Browser automation settings for Playwright-based web interaction."""

    browser_enabled: bool = Field(
        default=True,
        description=(
            "Deployment ceiling for the browser agent. Independent of whether "
            "Playwright is installed: this flag lets an operator switch page "
            "browsing off on an instance that could technically do it."
        ),
    )

    # ========================================================================
    # Engine
    # ========================================================================

    browser_chromium_executable: str | None = Field(
        default=None,
        description=(
            "Chromium binary the browser pool launches. The API images set it to "
            "Debian's own chromium package (/usr/bin/chromium): signed, and refreshed "
            "at every image build, so the engine is the stable release Debian ships at "
            "build time rather than the one a Playwright version froze (ADR-059 "
            "amendment 2026-10-02). "
            "Unset — or empty — Playwright starts its bundled build, which only a host "
            "run has (`playwright install chromium`)."
        ),
    )

    # ========================================================================
    # ReAct Loop
    # ========================================================================

    browser_react_max_iterations: int = Field(
        default=BROWSER_REACT_MAX_ITERATIONS_DEFAULT,
        # Below 4 no tool round fits before the closing pass: an acting loop
        # that cannot act (tool_rounds_for in react_runner_budget).
        ge=4,
        le=50,
        description=(
            "LangGraph recursion limit of the browser agent loop, in graph STEPS: "
            "N//2 model calls at most, the last one a closing pass without tools "
            "that reports what was done (react_runner_budget, ADR-083)."
        ),
    )

    # ========================================================================
    # Session Management
    # ========================================================================

    browser_max_concurrent_sessions: int = Field(
        default=1,
        ge=1,
        le=10,
        description=(
            "Maximum logical user browser sessions with Redis coordination; "
            "also bounds each worker locally during a Redis outage."
        ),
    )

    browser_offline_max_concurrent_runs: int = Field(
        default=BROWSER_OFFLINE_MAX_CONCURRENT_RUNS_DEFAULT,
        ge=1,
        le=8,
        description=(
            "How many contexts that reach nothing one worker lends at a time (a page LIA "
            "wrote, run before it is shown). Beside the sessions, never in their place: a "
            "run past this bound waits for a place within its own budget."
        ),
    )

    browser_session_timeout_seconds: int = Field(
        default=300,
        ge=30,
        le=1800,
        description="Idle timeout before a browser session is automatically closed.",
    )

    browser_session_yield_after_seconds: int = Field(
        default=BROWSER_SESSION_YIELD_AFTER_SECONDS_DEFAULT,
        ge=15,
        le=1800,
        description=(
            "A session idle this long yields its place to a new one when the pool is full; "
            "a task in progress holds a lease renewed well within it."
        ),
    )
    browser_idle_shutdown_seconds: int = Field(
        default=BROWSER_IDLE_SHUTDOWN_SECONDS_DEFAULT,
        ge=60,
        le=86400,
        description="A worker's browser stops this long after its last session; relaunched on demand.",
    )
    browser_relaunch_backoff_seconds: int = Field(
        default=BROWSER_RELAUNCH_BACKOFF_SECONDS_DEFAULT,
        ge=5,
        le=600,
        description="At most one relaunch of a dead or failed browser per this delay.",
    )
    browser_commitment_hold_seconds: int = Field(
        default=BROWSER_COMMITMENT_HOLD_SECONDS_DEFAULT,
        ge=60,
        le=86400,
        description=(
            "A session whose act waits for the person's confirmation keeps its page this "
            "long, neither retired nor yielded: the confirmed act is replayed on it."
        ),
    )
    browser_takeover_enabled: bool = Field(
        default=True,
        description=(
            "The person may take the wheel of the browser for a sign-in or a human check "
            "(ADR-403); off, the agent reports that the step needs the person."
        ),
    )
    browser_takeover_seconds: int = Field(
        default=BROWSER_TAKEOVER_SECONDS_DEFAULT,
        ge=60,
        le=3600,
        description=(
            "How long a page waits for the person to take the wheel, and a live view "
            "lasts at most."
        ),
    )
    browser_site_session_days: int = Field(
        default=BROWSER_SITE_SESSION_DAYS_DEFAULT,
        ge=1,
        le=365,
        description="How long a sign-in the person chose to keep for a site is loaded.",
    )
    browser_server_endpoint_file: str = Field(
        default=BROWSER_SERVER_ENDPOINT_FILE_DEFAULT,
        description=(
            "File where the browser service publishes its address (ADR-059 (h)); the API "
            "workers connect to that one Chromium. Empty: each worker launches its own. The "
            "service's own variables are read by the service alone (browser/server.py)."
        ),
    )

    browser_max_navigations_per_session: int = Field(
        default=30,
        ge=5,
        le=100,
        description="Navigations after which a session is recycled, between two tasks.",
    )

    # ========================================================================
    # Timeouts
    # ========================================================================

    browser_page_load_timeout_seconds: int = Field(
        default=10,
        ge=5,
        le=120,
        description="Maximum wait time for page load completion.",
    )

    browser_action_timeout_seconds: int = Field(
        default=10,
        ge=3,
        le=60,
        description=(
            "Bound of every page call: a click, an input, a snapshot, a reading. A page whose "
            "renderer stopped answering fails the step at this bound."
        ),
    )

    browser_action_settle_ms: int = Field(
        default=BROWSER_ACTION_SETTLE_MS_DEFAULT,
        ge=0,
        le=5000,
        description=(
            "After an action, the pause that lets it start its requests or its navigation "
            "before they are awaited; the same pause lets the page render what came back."
        ),
    )

    browser_action_requests_wait_seconds: float = Field(
        default=BROWSER_ACTION_REQUESTS_WAIT_SECONDS_DEFAULT,
        ge=0,
        le=60,
        description=(
            "After an action, how long its requests may take to answer before the page is "
            "read anyway (a long poll the action opened is read at this bound)."
        ),
    )

    browser_view_changes_max_share: float = Field(
        default=BROWSER_VIEW_CHANGES_MAX_SHARE_DEFAULT,
        ge=0,
        le=1,
        description=(
            "After an action, the agent reads only the lines that changed on the page it "
            "already sees; past this share of the new view it reads the view whole. 0 always "
            "shows the whole view."
        ),
    )

    browser_networkidle_wait_seconds: float = Field(
        default=BROWSER_NETWORKIDLE_WAIT_SECONDS_DEFAULT,
        ge=0,
        le=30,
        description=(
            "After a navigation's load, how long to wait for a quiet network before reading "
            "the page; a page that never goes quiet is read at this bound."
        ),
    )

    browser_default_timeout_ms: int = Field(
        default=BROWSER_DEFAULT_TIMEOUT_MS,
        ge=30_000,
        le=600_000,
        description=(
            "Default timeout (milliseconds) embedded in the ``browser_agent`` "
            "manifest by ``catalogue_loader`` and surfaced to the planner. "
            "Catalogue manifests use ms to match the frontend display contract. "
            "Independent from ``browser_tool_timeout_seconds`` which is the "
            "actual ``asyncio.wait_for`` value applied by the parallel executor."
        ),
    )

    # ========================================================================
    # Accessibility Tree
    # ========================================================================

    browser_ax_tree_max_tokens: int = Field(
        default=BROWSER_AX_TREE_MAX_TOKENS_DEFAULT,
        ge=500,
        le=50000,
        description=(
            "Token budget of one page view the browser agent reads. Past it the view is cut "
            "at a line and says how much it hid."
        ),
    )

    # ========================================================================
    # Resource Limits
    # ========================================================================

    browser_progressive_screenshots: bool = Field(
        default=True,
        description=(
            "Enable progressive screenshot streaming via SSE during browser actions. "
            "Side-channel only (not processed by LLM)."
        ),
    )

    browser_screenshot_debounce_seconds: float = Field(
        default=0.1,
        ge=0.0,
        le=10.0,
        description=(
            "Minimum interval in seconds between progressive screenshots for the same user. "
            "Prevents flooding during rapid browser action sequences."
        ),
    )

    # ========================================================================
    # Security
    # ========================================================================

    browser_blocked_domains: str = Field(
        default="",
        description="Additional blocked domains (CSV). Combined with SSRF protection.",
    )

    browser_ssrf_enforce: bool = Field(
        default=BROWSER_SSRF_ENFORCE_DEFAULT,
        description=(
            "SEC-032. When true, the context's network guard refuses every request, "
            "document redirect hop, popup and WebSocket aimed at a non-public "
            "address. When false it only logs what it would have refused "
            "(report-only). Blocked schemes and downloads are refused either way."
        ),
    )

    browser_ssrf_cache_ttl_seconds: int = Field(
        default=BROWSER_SSRF_CACHE_TTL_SECONDS_DEFAULT,
        ge=1,
        le=300,
        description=(
            "How long a per-host SSRF verdict is reused. The check resolves DNS, "
            "and a page pulls dozens to hundreds of sub-resources — without a "
            "cache the guard would add one lookup per request. Kept short so a "
            "verdict follows the name's address changes."
        ),
    )

    browser_ssrf_cache_max_hosts: int = Field(
        default=BROWSER_SSRF_CACHE_MAX_HOSTS_DEFAULT,
        ge=16,
        description="Maximum hosts held in the SSRF verdict cache (bounded memory).",
    )

    browser_user_agent: str = Field(
        default="",
        description=(
            "User-Agent the browser sends. Empty: the one desktop Chrome of the running "
            "engine's version sends, so it agrees with the engine's client hints; a fixed "
            "string goes stale at the next engine update."
        ),
    )

    # ========================================================================
    # Rate Limiting
    # ========================================================================

    browser_rate_limit_read_calls: int = Field(
        default=40,
        ge=5,
        le=100,
        description="Max read tool calls (navigate, snapshot) per window.",
    )

    browser_rate_limit_read_window: int = Field(
        default=60,
        ge=10,
        le=300,
        description="Rate limit window (seconds) for read tools.",
    )

    browser_rate_limit_write_calls: int = Field(
        default=40,
        ge=5,
        le=100,
        description="Max write tool calls (click, fill, press_key) per window.",
    )

    browser_rate_limit_write_window: int = Field(
        default=60,
        ge=10,
        le=300,
        description="Rate limit window (seconds) for write tools.",
    )

    @field_validator("browser_chromium_executable", mode="before")
    @classmethod
    def _blank_executable_is_unset(cls, value: object) -> object:
        """Read an empty value as « not set ».

        Compose hands an empty ``.env`` key to the process as an empty string,
        never as an absent variable; passed on, it would name a binary "".

        Args:
            value: The raw value, from the environment or a keyword.

        Returns:
            The stripped path, or None when nothing is left of it.
        """
        if isinstance(value, str):
            return value.strip() or None
        return value
