"""
Prometheus metrics configuration for FastAPI.
"""

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import structlog
from fastapi.routing import iter_route_contexts
from prometheus_client import Counter, Gauge, Histogram, generate_latest
from starlette._utils import get_route_path
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import WebSocketRoute
from starlette.types import ASGIApp, Scope

from src.core.constants import (
    SCHEDULER_JOB_ATTACHMENT_CLEANUP,
    SCHEDULER_JOB_CHECKPOINT_PRUNE,
    SCHEDULER_JOB_CONVERSATION_CLEANUP,
    SCHEDULER_JOB_DEVOPS_RUN_RECOVERY,
    SCHEDULER_JOB_ID_DIAGNOSTICS_SELF_CHECK,
    SCHEDULER_JOB_INTEREST_CLEANUP,
    SCHEDULER_JOB_LIA_MAILBOX_SWEEP,
    SCHEDULER_JOB_MEMORY_CLEANUP,
    SCHEDULER_JOB_MEMORY_CONSOLIDATION,
    SCHEDULER_JOB_OAUTH_HEALTH,
    SCHEDULER_JOB_PRODUCT_ROLLUP,
    SCHEDULER_JOB_REMINDER_NOTIFICATION,
    SCHEDULER_JOB_RESIDENT_SWEEP,
    SCHEDULER_JOB_SCHEDULED_ACTION_EXECUTOR,
    SCHEDULER_JOB_TOKEN_REFRESH,
    SCHEDULER_JOB_UNVERIFIED_CLEANUP,
)
from src.core.field_names import FIELD_NODE_NAME
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

# HTTP metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
)

http_requests_in_progress = Gauge(
    "http_requests_in_progress",
    "Number of HTTP requests in progress",
    ["method", "endpoint"],
    multiprocess_mode="livesum",
)

# Authentication metrics
auth_attempts_total = Counter(
    "auth_attempts_total",
    "Total authentication attempts",
    ["method", "status"],
)

# NOTE: Database metrics moved to metrics_database.py
# db_connections_active renamed to db_connection_pool_checkedout (more accurate naming)
# See metrics_database.py for comprehensive database performance metrics

# LangGraph/Agents metrics
# NOTE: graph_executions_total and graph_execution_duration_seconds removed
# These legacy metrics were replaced by comprehensive SSE streaming metrics in metrics_agents.py:
# - sse_streaming_duration_seconds (replaces graph_execution_duration_seconds)
# - agent_node_executions_total (tracks per-node execution)
# - sse_tokens_generated_total (tracks streaming progress)

router_confidence_score = Histogram(
    "router_confidence_score",
    "Router confidence score distribution",
    ["intention"],
    buckets=[0.0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
)

# NOTE: llm_tokens_used_total was replaced by llm_tokens_consumed_total
# in metrics_agents.py (modern token tracking implementation)

# NOTE: sse_connections_active and sse_heartbeats_sent_total removed (never instrumented)
# SSE connection monitoring done via http_requests_in_progress gauge
# Heartbeat feature not implemented (SSE streams are short-lived, complete responses)

graph_exceptions_total = Counter(
    "graph_exceptions_total",
    "Total exceptions in graph execution",
    [FIELD_NODE_NAME, "exception_type"],
)

# ============================================================================
# CACHE METRICS
# ============================================================================

cache_hit_total = Counter(
    "cache_hit_total",
    "Total cache hits",
    ["cache_type"],  # contacts_list, contacts_search, contacts_details, pricing, etc.
)

cache_miss_total = Counter(
    "cache_miss_total",
    "Total cache misses",
    ["cache_type"],
)


# NOTE: cache_size_bytes and cache_evictions_total removed (never instrumented)
# Redis cache size monitoring should be done via Redis INFO command externally
# TTL-based evictions are automatic in Redis and don't need app-level tracking

# ============================================================================
# WEB RISK URL SCREENING (lot D, 2026-08)
# ============================================================================

web_risk_checks_total = Counter(
    "web_risk_checks_total",
    "Web Risk URL screening outcomes",
    ["outcome"],  # clean, flagged, error, cache_hit
)

# Note: All legacy button-based tool approval metrics removed - replaced by conversational HITL in metrics_agents.py
# - tool_approval_pending_total (removed)
# - tool_approval_response_time_seconds (removed)
# - tool_approval_timeout_total (removed)
# - tool_approval_decision_total (removed)
# - tool_execution_duration_seconds (removed - redundant with agent_tool_duration_seconds in metrics_agents.py)

# ============================================================================
# CONNECTOR HEALTH METRICS
# ============================================================================

connector_api_requests_total = Counter(
    "connector_api_requests_total",
    "Total external API requests to connector services",
    ["connector_type", "operation", "status"],  # status: success, error, timeout
)

connector_api_duration_seconds = Histogram(
    "connector_api_duration_seconds",
    "External connector API request duration",
    ["connector_type", "operation"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0],
)

connector_api_errors_total = Counter(
    "connector_api_errors_total",
    "Total connector API errors",
    ["connector_type", "error_type"],  # error_type: rate_limit, auth_error, network_error, etc.
)

# The one refresh door (audit AC-029): what each attempt ended with, and how the
# callers that did not run it obtained its result.
oauth_refresh_outcomes_total = Counter(
    "oauth_refresh_outcomes_total",
    "OAuth token refresh attempts by what they ended with",
    # kind: connector, grant, hue_remote; outcome: refreshed, fresh_already,
    # write_lost, write_contended, revoked, revocation_superseded,
    # revocation_contended, failed, inactive
    ["kind", "outcome"],
)

oauth_refresh_flights_total = Counter(
    "oauth_refresh_flights_total",
    "OAuth token refreshes by how a caller obtained the result",
    # how: claimed (ran it), waited (another worker ran it), unclaimed (no claim
    # store: ran it), joined (another caller of this worker ran it)
    ["kind", "how"],
)

connector_api_key_verification_total = Counter(
    "connector_api_key_verification_total",
    "API-key connector functional verifications before activation (audit F034)",
    # result: verified | rejected | timeout | format_only (no functional verifier)
    ["connector_type", "result"],
)

connector_error_notices_total = Counter(
    "connector_error_notices_total",
    "Actionable connector error notices emitted to the chat stream (Lot 3 P3)",
    ["connector_type", "action"],  # action: reconnect | rate_limit
)

# NOTE: Generic repository metrics removed (never instrumented, too high cardinality risk)
# Use domain-specific metrics instead (e.g., conversation_repository_queries_total in conversations)
# Database-level monitoring should use external tools (pg_stat_statements, pganalyze)
#
# Removed metrics:
# - repository_operation_duration_seconds (never instrumented)
# - repository_bulk_operation_total (never instrumented)
# - repository_soft_delete_total (never instrumented)

# ============================================================================
# HTTP RATE LIMITING METRICS
# ============================================================================

http_rate_limit_hits_total = Counter(
    "http_rate_limit_hits_total",
    "Total HTTP requests blocked by rate limiting (429 responses)",
    ["endpoint", "endpoint_type"],  # endpoint_type: auth_login, auth_register, sse, default
)

# SEC-031. `reason` distinguishes a request refused on its declared
# Content-Length (cheap, nothing buffered) from one cut mid-stream because the
# real byte count crossed the ceiling — the latter meaning a client understated
# its length or used chunked encoding. The label is the ROUTE TEMPLATE, never
# the raw path: a per-URL label on an attacker-chosen path is unbounded
# cardinality, which is how a metric takes down the very Prometheus meant to
# watch it.
# SEC-016. The global limiter fails OPEN when Redis is unavailable — on a
# single-instance deployment, failing closed turns a cache outage into a total
# outage. This counter is what keeps that trade-off honest: it measures how long
# the API ran unprotected, so the degraded window is visible instead of silent.
http_rate_limit_degraded_total = Counter(
    "http_rate_limit_degraded_total",
    "Requests admitted without a rate-limit check because the limiter was unavailable",
)

http_request_body_rejected_total = Counter(
    "http_request_body_rejected_total",
    "Total HTTP requests rejected for exceeding the global body size limit",
    ["reason"],  # reason: declared_length, streamed_bytes
)

# ============================================================================
# BUSINESS METRICS (User Activity & Engagement)
# ============================================================================

user_registrations_total = Counter(
    "user_registrations_total",
    "Total user registrations (new account creations)",
    ["provider", "status"],
)
# RegistrationBurst reads a burst from its first account (ADR-119).
export_at_zero(
    user_registrations_total, provider=("password", "google"), status=("success", "error")
)

user_logins_total = Counter(
    "user_logins_total",
    "Total user login attempts and successes",
    ["provider", "status"],  # provider: password, google | status: success, error
)

user_active_daily_gauge = Gauge(
    "user_active_daily_gauge",
    "Number of daily active users (DAU) - users with activity in last 24h",
    multiprocess_mode="mostrecent",
)

user_active_weekly_gauge = Gauge(
    "user_active_weekly_gauge",
    "Number of weekly active users (WAU) - users with activity in last 7 days",
    multiprocess_mode="mostrecent",
)

# GeoIP metrics (low cardinality — country only, ~200 unique values max)
http_requests_by_country_total = Counter(
    "http_requests_by_country_total",
    "Total HTTP requests by country (ISO 3166-1 alpha-2)",
    ["country"],
)

conversation_length_messages = Histogram(
    "conversation_length_messages",
    "Number of messages in completed conversations (distribution)",
    buckets=[1, 2, 3, 5, 10, 15, 20, 30, 50, 100],
)

# ============================================================================
# EXPLOITATION METRICS (Infrastructure Health)
# ============================================================================

# NOTE: Database connection pool metrics moved to metrics_database.py
# All db_connection_pool_* metrics are now in metrics_database.py for better organization:
# - db_connection_pool_size (Gauge)
# - db_connection_pool_checkedout (Gauge) - renamed from db_connections_active
# - db_connection_pool_overflow (Gauge)
# - db_connection_pool_waiting_total (Gauge)
# - db_connection_pool_exhausted_total (Counter)


background_job_duration_seconds = Histogram(
    "background_job_duration_seconds",
    "Background job execution duration (scheduled tasks, workers)",
    ["job_name"],  # job_name: currency_sync, cleanup_sessions, etc.
    buckets=[0.1, 0.5, 1.0, 5.0, 10.0, 30.0, 60.0, 300.0],
)

background_job_errors_total = Counter(
    "background_job_errors_total",
    "Total background job errors",
    ["job_name"],
)

# The jobs that file both metrics above, by the name they file them under (the currency
# job's differs from its scheduler id). BackgroundJobFailing divides one by the other over
# increase(), which never counts the event a series is born with: both exist at zero from
# boot, or a daily job's first failure after a restart would read as nothing. A job
# absent from here files no error at all: held to the source by
# tests/unit/infrastructure/scheduler/test_background_job_series_guard.py.
BACKGROUND_JOBS_FILING_ERRORS: tuple[str, ...] = (
    "currency_sync",
    "proactive_heartbeat",
    "proactive_interest",
    SCHEDULER_JOB_ATTACHMENT_CLEANUP,
    SCHEDULER_JOB_CHECKPOINT_PRUNE,
    SCHEDULER_JOB_CONVERSATION_CLEANUP,
    SCHEDULER_JOB_DEVOPS_RUN_RECOVERY,
    SCHEDULER_JOB_ID_DIAGNOSTICS_SELF_CHECK,
    SCHEDULER_JOB_INTEREST_CLEANUP,
    SCHEDULER_JOB_LIA_MAILBOX_SWEEP,
    SCHEDULER_JOB_MEMORY_CLEANUP,
    SCHEDULER_JOB_MEMORY_CONSOLIDATION,
    SCHEDULER_JOB_OAUTH_HEALTH,
    SCHEDULER_JOB_PRODUCT_ROLLUP,
    SCHEDULER_JOB_REMINDER_NOTIFICATION,
    SCHEDULER_JOB_RESIDENT_SWEEP,
    SCHEDULER_JOB_SCHEDULED_ACTION_EXECUTOR,
    SCHEDULER_JOB_TOKEN_REFRESH,
    SCHEDULER_JOB_UNVERIFIED_CLEANUP,
)
export_at_zero(background_job_errors_total, job_name=BACKGROUND_JOBS_FILING_ERRORS)
export_at_zero(background_job_duration_seconds, job_name=BACKGROUND_JOBS_FILING_ERRORS)

# Cardinality and privacy guard (F27, 2026-07; lot 9 review, 2026-10): an
# endpoint label is a served route TEMPLATE or "unmatched", never a path. Path
# params used to flow raw into the label (one series per UUID, never freed
# from the registry — amplified by the ADR-089 multiprocess mmap files), and
# the in-progress gauge, labelled before routing, kept collapsing only the
# segments that looked like identifiers: a person's name under
# `/relations/{name}` stayed in a label for the worker's life, and every bot
# scan opened a series of its own.


@dataclass(frozen=True)
class _ServedRoute:
    """One served route as the router matches it: path, methods, template.

    Attributes:
        path_regex: The route's FULL-path expression, every prefix included —
            the one FastAPI matches requests with.
        methods: The methods it serves; ``None`` serves any.
        template: Its served template.
    """

    path_regex: re.Pattern[str]
    methods: frozenset[str] | None
    template: str


@dataclass(frozen=True)
class _ServedRoutes:
    """What the application serves, read once from its route tree.

    Attributes:
        matchers: Every served route, in the order requests are matched in
            (the walk's order, measured both ways in lot 9a).
        templates: ``id(route) -> served template`` for every route object
            served under a single template.
    """

    matchers: tuple[_ServedRoute, ...]
    templates: dict[int, str]


def _served_routes(app: Starlette) -> _ServedRoutes:
    """Read every served template, every prefix included.

    FastAPI 0.137+ keeps an included router as one node of ``routes`` and hands
    the request scope the ORIGINAL route, whose ``path`` misses the prefix of
    every router that includes it — measured on 0.141.1:
    ``/rag-spaces/{space_id}/documents`` where 0.136.3 labelled
    ``/api/v1/rag-spaces/{space_id}/documents``. A route object served under
    two templates is left out of ``templates``: the public scope cannot say
    which one matched, so its own path stands rather than a guess.

    Args:
        app: The application, its routes a tree since FastAPI 0.137.

    Returns:
        The served routes, for labelling before and after routing.
    """
    matchers: list[_ServedRoute] = []
    templates: dict[int, str] = {}
    ambiguous: set[int] = set()
    for context in iter_route_contexts(app.routes):
        # A WebSocket route serves no HTTP request, and this middleware sees
        # only those: routing answers its path « unmatched ». The walk returned
        # an included one with an EMPTY path until FastAPI 0.143.1, so it was
        # skipped here by that accident; with its full path and no methods it
        # read as a route serving ANY method (21 labels apart on 0.163.2).
        if not context.path or isinstance(context.original_route, WebSocketRoute):
            continue
        path_regex = getattr(context, "path_regex", None)
        if isinstance(path_regex, re.Pattern):
            methods = context.methods
            matchers.append(
                _ServedRoute(path_regex, frozenset(methods) if methods else None, context.path)
            )
        key = id(context.original_route)
        if templates.setdefault(key, context.path) != context.path:
            ambiguous.add(key)
    for key in ambiguous:
        del templates[key]
    return _ServedRoutes(matchers=tuple(matchers), templates=templates)


def _template_before_routing(served: _ServedRoutes, scope: Scope) -> str:
    """The template routing WILL serve this request under.

    The router's own rule on the router's own expressions: the first route
    whose path matches and which serves the method wins, else the first whose
    path matches (a wrong method, refused with 405 under that route), else
    ``unmatched``. Asking each route's ``matches`` gave the same answers at
    120 to 243 µs a request over the 493 templates; this costs 9 to 38 µs.

    Args:
        served: The application's served routes.
        scope: The request's ASGI scope.

    Returns:
        The served template, or ``unmatched``.
    """
    route_path = get_route_path(scope)
    method = scope.get("method")
    partial: str | None = None
    for route in served.matchers:
        if not route.path_regex.match(route_path):
            continue
        if route.methods is None or method in route.methods:
            return route.template
        if partial is None:
            partial = route.template
    return partial or "unmatched"


def _socket_routes(app: Starlette) -> tuple[_ServedRoute, ...]:
    """Every WebSocket route, served under its handshake's method: a GET.

    The middleware never sees a socket (``_served_routes`` leaves them out), but a page
    reports a frame it could not read under the socket that sent it (ADR-411).
    """
    sockets: list[_ServedRoute] = []
    for context in iter_route_contexts(app.routes):
        if not context.path or not isinstance(context.original_route, WebSocketRoute):
            continue
        path_regex = getattr(context, "path_regex", None)
        if isinstance(path_regex, re.Pattern):
            sockets.append(_ServedRoute(path_regex, frozenset({"GET"}), context.path))
    return tuple(sockets)


def served_template_reader(app: Starlette) -> Callable[[str, str], str | None]:
    """Read the application's routes once, to file paths a CLIENT reports.

    The middleware labels what routing is about to serve, wrong method and unknown
    path included. A reported path is another matter: only a route that matches it
    AND serves the method answers, so that what reaches a counter or a log line is
    the server's own template, never a word a client wrote. A WebSocket route
    answers a GET, the request that opens it.

    Args:
        app: The application.

    Returns:
        A reader answering the template ``method path`` is served under (the
        query left out), or ``None`` when the application serves no such request.
    """
    matchers = _served_routes(app).matchers + _socket_routes(app)

    def template_of(method: str, path: str) -> str | None:
        route_path = path.partition("?")[0]
        for route in matchers:
            if route.path_regex.match(route_path) and (
                route.methods is None or method in route.methods
            ):
                return route.template
        return None

    return template_of


#: What the monitoring asks on its own clock, never a person's request: the
#: scrape, and the readiness probe behind ApiNotReady. Counted, a failing probe
#: would read as people's 5xx (HighErrorRate, the SLO budget) and a healthy one
#: would lift a quiet night above the traffic floor that keeps those silent. The
#: prober measures it better: ``probe_success`` and ``probe_duration_seconds``.
_MONITORING_PATHS = frozenset({"/metrics", "/ready"})


class PrometheusMiddleware(BaseHTTPMiddleware):
    """Middleware to collect Prometheus metrics for HTTP requests."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        # Per APPLICATION, never per request: read from the routes on the
        # first request, when every router has been included.
        self._served: _ServedRoutes | None = None

    def _served_routes_of(self, request: Request) -> _ServedRoutes:
        if self._served is None:
            self._served = _served_routes(request.app)
        return self._served

    def _endpoint_label(self, request: Request) -> str:
        """The served route template, or ``unmatched`` when routing found none."""
        route = request.scope.get("route")
        if route is None:
            return "unmatched"
        templates = self._served_routes_of(request).templates
        return templates.get(id(route)) or getattr(route, "path", None) or "unmatched"

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in _MONITORING_PATHS:
            return await call_next(request)

        method = request.method
        # Before routing: the template routing will serve the request under.
        # inc/dec MUST use the same label value (hence one variable).
        in_progress_endpoint = _template_before_routing(
            self._served_routes_of(request), request.scope
        )

        # Track request in progress
        http_requests_in_progress.labels(method=method, endpoint=in_progress_endpoint).inc()

        start_time = time.perf_counter()
        try:
            response = await call_next(request)

            # AFTER routing the matched route template is available — the
            # exact, cardinality-bounded label. Unmatched paths (404s, bot
            # scans) collapse into a single series.
            endpoint = self._endpoint_label(request)

            # Record request
            http_requests_total.labels(
                method=method,
                endpoint=endpoint,
                status=response.status_code,
            ).inc()

            # NOTE: update_db_pool_metrics() used to run here on EVERY request
            # (despite its "periodically" comment) — it now runs in the
            # lifetime-metrics background updater (30s interval).

            return response

        finally:
            # Duration observed on success AND exception paths (parity with
            # the historical `with histogram.time():` context manager). The
            # route is read here: it is set once routing happened, even when
            # the endpoint later raised.
            duration = time.perf_counter() - start_time
            final_endpoint = self._endpoint_label(request)
            http_request_duration_seconds.labels(
                method=method,
                endpoint=final_endpoint,
            ).observe(duration)

            # Decrement in-progress counter
            http_requests_in_progress.labels(method=method, endpoint=in_progress_endpoint).dec()


def metrics_endpoint() -> Response:
    """
    Prometheus metrics endpoint.

    Returns:
        Response with metrics in Prometheus format
    """
    metrics_data = generate_latest()
    return Response(
        content=metrics_data,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


# ============================================================================
# PROMPT-INJECTION SURVEILLANCE (registry content trust)
# ============================================================================
# Lives here rather than in metrics_agents.py: this is a cross-cutting content
# boundary (both execution modes, every connector), and metrics_agents.py is at
# its frozen size cap — a logical file never grows.

prompt_injection_patterns_total = Counter(
    "prompt_injection_patterns_total",
    "Injection-shaped patterns detected in third-party content on its way to "
    "the LLM. Detection only: the content is never rewritten, it is marked. A "
    "sustained non-zero rate on one surface means a source is being used to "
    "steer the assistant",
    # surface: pipeline | react — family: see content_wrapper._INJECTION_PATTERNS
    ["surface", "family"],
)
