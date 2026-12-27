"""
FastAPI application entrypoint.
Configures middleware, routes, observability and lifecycle events.
"""

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager, suppress

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

# Logging is configured by this import, before any application module below is
# imported: what a module logs at import time would otherwise escape the
# configuration (see the bootstrap's docstring).
from src.infrastructure.observability import logging_bootstrap  # noqa: F401

# isort: split
from src.api.health import health_router
from src.api.v1.routes import api_router

# Imported for its side effect: the boot timestamp the diagnosis evidence pack
# reports as "uptime" (ADR-266) is taken when THIS module loads, not when the
# first incident happens to import it.
from src.core import process_info  # noqa: F401  (boot stamp, see module docstring)
from src.core.bootstrap import log_event_loop_configuration, log_rate_limiting_status
from src.core.config import settings
from src.core.constants import API_VERSION
from src.core.exceptions import BaseAPIException
from src.core.field_names import FIELD_STATUS
from src.core.middleware import setup_middleware
from src.infrastructure.observability.metrics import (
    PrometheusMiddleware,
    metrics_endpoint,
)
from src.infrastructure.observability.tracing import configure_tracing
from src.infrastructure.startup import (
    agents,
    caches,
    draining,
    integrations,
    liveness,
    observability,
    process_heap,
    registries,
    schedulers,
    shutdown,
    storage,
)

logger = structlog.get_logger(__name__)


# SEC-016 — the SlowAPI `Limiter` and its 429 handler used to live here.
# They were never enforced: no `SlowAPIMiddleware`, no `@limiter.limit`
# decorator, so `default_limits` bound nothing while `app.state.limiter`
# made the API look rate-limited. It also defaulted to in-memory counters,
# meaning one budget per uvicorn worker (four in production).
# `RateLimitMiddleware` (core/middleware.py) replaces it: Redis-backed,
# shared across workers, and actually on the request path.


# Scheduler for background tasks
scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """
    Application lifespan context manager.
    Handles startup and shutdown events.

    Every step lives in src/infrastructure/startup/ (one module per
    subsystem, one function per contiguous segment — ADR-123); this function
    remains the SINGLE orchestration point and the only place where ordering
    is decided.
    """
    # ------------------------------------------------------------------
    # STARTUP ORDER DEPENDENCIES (do not reorder without reading this):
    # 0. The drain door first: from here on, whatever stops this worker (a
    #    signal, a request limit) says so before uvicorn waits for the open
    #    connections, and what registers on it later is told (ADR-117).
    # 1. Domain models first — SQLAlchemy mappers must be fully configured
    #    before any query (string-referenced relationships).
    # 2. Metrics server, then fail-fast validations + tool schemas, before
    #    anything touches LLM or tools: die at boot, not at first request.
    #    The durable storage roots are judged there too, before any file is
    #    written into a place the next replacement would erase (ADR-395).
    #    The boot's liveness lock starts right after, before anything can
    #    admit a turn; nothing waits for it (ADR-378 amendment 2026-12-04).
    # 3. Redis before the pricing caches, leader election and the cache
    #    invalidation subscriber and disabled-arcade withdrawal (they need the connection).
    # 4. LLM config + model capabilities caches before any get_llm() call
    #    (agent registry, semantic selector, graph build, currency sync).
    # 5. Checkpointer before AgentRegistry (injected at construction).
    # 6. AgentRegistry before MCP — MCP registers its tools INTO the registry.
    # 7. MCP before the semantic tool selector (embeddings must cover MCP
    #    tools); selector before the graph build that consumes it.
    # 8. ALL scheduler jobs — including browser cleanup, registered with the
    #    agents — before schedulers.init_scheduler(): scheduler.start()
    #    happens inside the leader elector, which also logs the job summary.
    # SHUTDOWN: drain chat producers FIRST (they need checkpointer/DB/Redis
    # still alive — ADR-117); the liveness lock goes just before the DB;
    # Redis closes LAST (the drain and the invalidation subscriber both
    # depend on it).
    # ------------------------------------------------------------------

    # Startup
    registries.import_domain_models()
    registries.init_conversation_cleanup()
    registries.init_focus_lifecycle()
    registries.init_training_lifecycle()
    registries.init_feed_sources()
    registries.init_notification_devices()
    registries.init_news_invalidation()
    registries.init_meeting_deletions()
    registries.init_meeting_reformat()
    registries.init_meeting_regeneration()
    registries.init_meeting_retry()
    registries.init_meeting_email()
    registries.init_meeting_pdf()
    registries.init_meeting_report_updates()
    registries.init_meeting_reports()
    registries.init_meeting_transcripts()
    registries.init_meeting_reads()
    registries.init_meeting_templates()
    registries.init_meeting_preferences()
    registries.init_live_preferences()
    registries.init_live_connector_preferences()
    registries.init_account_exports()
    registries.init_phone_identity()
    registries.init_phone_history()
    registries.init_phone_preferences()
    registries.init_phone_number()

    logger.info(
        "application_startup",
        environment=settings.environment,
        debug=settings.debug,
    )

    # Log event loop configuration (Windows-specific fix for psycopg v3)
    log_event_loop_configuration()
    draining.arm_for_this_worker()

    observability.start_metrics_server()
    registries.run_failfast_validations()
    storage.verify_storage_persistence()
    worker_liveness = liveness.start_worker_liveness()

    # Log rate limiting configuration
    log_rate_limiting_status()

    # QW-5 (ADR-138): journals implementation of the response-feedback port —
    # composition here because conversations must not import journals (F009).
    registries.init_response_feedback_hooks()

    await caches.init_redis()
    await caches.withdraw_disabled_world_games()
    await caches.init_pricing_caches()
    checkpointer = await agents.init_checkpointer()
    await caches.init_config_caches()
    registries.init_content_qualification()

    registry = await agents.init_agent_registry(checkpointer, scheduler)
    await integrations.init_jev_http_client()
    mcp_manager = await integrations.init_mcp(registry)
    await integrations.init_user_mcp_pool()
    telegram_bot = await integrations.init_telegram_bot()
    # A selector the boot could not make ready recovers in the background: the
    # lifespan owns that task and the shutdown stops it (ADR-163 amendment).
    semantic_selector_recovery = await agents.init_semantic_services(registry)
    await agents.init_agent_graph()
    # ADR-298: after Redis (the live-run registry) — renders the egress
    # ruleset every worker's runs need, never blocks the boot.
    await agents.init_sandbox_egress()

    observability.init_langfuse()
    await integrations.sync_currency_rates_at_startup()
    await integrations.index_system_rag_spaces()

    leader_elector = await schedulers.init_scheduler(scheduler)

    lifetime_metrics_task = observability.start_lifetime_metrics()
    cache_invalidation_task = caches.start_cache_invalidation_subscriber()
    worker_memory_task = observability.start_worker_memory_sampler()
    jev_statistics_flusher = observability.start_jev_statistics_flusher()

    # LAST, once every registry, cache, graph and catalogue above is resident:
    # what the boot built is frozen out of the cyclic collector, so a full
    # collection no longer waits for a quarter of the startup heap's worth of
    # new survivors (ADR-283 amendment 2026-10-12).
    process_heap.freeze_startup_heap()

    logger.info("application_ready")

    yield

    # Shutdown
    logger.info("application_shutdown")

    await shutdown.shutdown_application(
        shutdown.StartupHandles(
            leader_elector=leader_elector,
            mcp_manager=mcp_manager,
            telegram_bot=telegram_bot,
            lifetime_metrics_task=lifetime_metrics_task,
            cache_invalidation_task=cache_invalidation_task,
            worker_memory_task=worker_memory_task,
            jev_statistics_flusher=jev_statistics_flusher,
            semantic_selector_recovery=semantic_selector_recovery,
            worker_liveness=worker_liveness,
        )
    )


# Create FastAPI application
app = FastAPI(
    title="LIA API",
    description="AI Companion Platform Backend API",
    # SEC-022: OpenAPI/docs advertise the RELEASE version of the running
    # artifact (env APP_VERSION, e.g. "1.24.0"), not the "/v1" API-contract
    # constant. The contract version stays available on the /api/v1 endpoints.
    version=settings.app_version,
    docs_url="/docs" if not settings.is_production else None,
    redoc_url="/redoc" if not settings.is_production else None,
    openapi_url="/openapi.json" if not settings.is_production else None,
    lifespan=lifespan,
    # FastAPI traces requests by itself since 0.142, and that door stays shut:
    # its server span carries `url.path` (the CONCRETE path) and `url.query`,
    # with none of the redaction `instrument_fastapi` applies (ADR-317). It
    # stands down while the contrib middleware sits in the stack and would wake
    # the day `configure_tracing` below fails after it set the provider. A
    # request's trace has ONE door. The three signals off are what shut it;
    # `auto_configure` off as well means a signal switched back on one day still
    # gets no exporter from a stray FASTAPI_OTEL_AUTO_CONFIGURE.
    telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
)

# Configure tracing BEFORE adding other middlewares
# This must be done before app startup but after app creation
try:
    configure_tracing(app)
except (RuntimeError, ImportError, ValueError) as exc:
    logger.error("tracing_configuration_failed", error=str(exc), exc_info=True)

# Setup middleware
setup_middleware(app)

# Add Prometheus metrics middleware
app.add_middleware(PrometheusMiddleware)


#: How many errors of one refused request are read: a huge body must not blow up the
#: metric's cardinality, nor the log line.
_REFUSED_ERRORS_READ = 10


def _declared_field(location: Sequence[object], error_type: str) -> str:
    """Name a refused field only when the code wrote that name (ADR-317).

    `loc` also carries what a client typed: a key of a dict, an unknown key of a strict
    body, the character where a JSON body stopped parsing. One level under its source
    (`body`, `query`, `path`...) a name comes from a declaration, since every request
    body is a model (`test_every_request_body_holds_declared_names`); an
    `extra_forbidden` key never does, and a number there is a position or an index.

    Args:
        location: The error's `loc`.
        error_type: The error's `type`.

    Returns:
        The field's name, or `<withheld>`.
    """
    if error_type == "extra_forbidden" or len(location) > 2:
        return "<withheld>"
    if not location:
        return "unknown"
    leaf = location[-1]
    return leaf[:40] if isinstance(leaf, str) else "<withheld>"


# Pydantic / FastAPI request validation error metric (dashboard 16).
# Counts 422 validation errors by field + error_type to surface bad-payload patterns.
@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Count and log validation errors, then return FastAPI's default 422 response.

    A 422 is answered before any route handler runs and an ordinary access log stays
    below the production level, so this line is the only trace of a refused request in
    the logs. It says how a field failed, never the value, and how many errors there
    were when it keeps fewer: `path` and `method` are already bound to the request.
    The counter's labels are the line's own names: a label is a series kept for the
    whole retention, so it never holds what a client typed.

    Args:
        request: Incoming request (unused — kept for signature compliance).
        exc: The validation error raised by FastAPI/Pydantic.

    Returns:
        422 JSONResponse with the standard `detail` error structure.
    """
    del request  # unused
    errors = exc.errors()
    refused = [
        (
            _declared_field(err.get("loc", ()), err.get("type", "")),
            err.get("type", "unknown")[:40],
        )
        for err in errors[:_REFUSED_ERRORS_READ]
    ]
    # metrics must never break the handler
    with suppress(Exception):
        from src.infrastructure.observability.metrics_errors import (
            validation_errors_total,
        )

        for field, error_type in refused:
            validation_errors_total.labels(field=field, error_type=error_type).inc()

    logger.warning(
        "request_validation_failed",
        errors=[f"{field}:{error_type}" for field, error_type in refused],
        error_count=len(errors),
    )

    # jsonable_encoder mirrors FastAPI's default handler: exc.errors() may
    # embed raw exception objects (ctx.error from field_validator ValueError),
    # which json.dumps cannot serialize — returning them raw turned every
    # such 422 into a 500.
    return JSONResponse(
        status_code=422,
        content={"detail": jsonable_encoder(exc.errors())},
    )


@app.exception_handler(BaseAPIException)
async def _api_exception_handler(request: Request, exc: BaseAPIException) -> Response:
    """Record a refusal where it is answered, then answer it as FastAPI does.

    Its log line at the level it declares and its counters, once, with the route
    template that answered (ADR-023 amendment 2026-12-13): a refusal caught to decide
    something never reaches here, and is no answer to count.

    Args:
        request: The request being answered.
        exc: The refusal.

    Returns:
        FastAPI's own answer to an ``HTTPException``: its status, detail and headers.
    """
    exc.record_answer(getattr(request.scope.get("route"), "path", None))
    return await http_exception_handler(request, exc)


# Include API routes
app.include_router(api_router, prefix=settings.api_prefix)

# Infrastructure probes: liveness (/health) + readiness (/ready) — src/api/health.py
app.include_router(health_router)

# Metrics endpoint
app.add_api_route("/metrics", metrics_endpoint, methods=["GET"], include_in_schema=False)


# Root endpoint
@app.get("/", include_in_schema=False)
async def root() -> dict[str, str | None]:
    """Root endpoint with API information.

    SEC-022: exposes the RELEASE version of the running artifact
    (``app_version``, env APP_VERSION) distinctly from the stable ``/v1``
    API-contract version (``api_version``). Before this, a single
    ``version`` field returned the "1.0.0" contract constant and read as the
    application version, contradicting the 1.24.0 build manifests.
    """
    return {
        "name": "LIA API",
        "app_version": settings.app_version,
        "api_version": API_VERSION,
        FIELD_STATUS: "operational",
        "environment": settings.environment,
        "docs": "/docs" if not settings.is_production else None,
    }


if __name__ == "__main__":
    import asyncio
    import sys

    import uvicorn

    # Windows + psycopg v3 requires a SelectorEventLoop (Proactor has no
    # add_reader; psycopg raises InterfaceError at connect — probed against the
    # pinned psycopg 3.3.4). Three facts, measured on uvicorn 0.48 (ADR-241
    # follow-up), dictate the shape below:
    #   1. uvicorn runs its server through `asyncio.run(loop_factory=...)`, so
    #      the old WindowsSelectorEventLoopPolicy block here had NO effect —
    #      the policy is ignored whenever a loop_factory is passed.
    #   2. `asyncio_loop_factory(use_subprocess=False)` returns ProactorEventLoop
    #      on win32, so a non-reload `uvicorn.run` on Windows breaks psycopg.
    #   3. Under --reload the app runs in a SUBPROCESS, where the same factory
    #      returns SelectorEventLoop — which is why the everyday
    #      `task dev:api` path never surfaced the breakage.
    if settings.debug or sys.platform != "win32":
        # Reload path (subprocess → SelectorEventLoop on win32) and every
        # non-Windows platform: uvicorn's own factory does the right thing.
        uvicorn.run(
            "src.main:app",
            host=settings.api_host,
            port=settings.api_port,
            reload=settings.debug,
            log_level=settings.log_level.lower(),
            loop="asyncio",
        )
    else:
        # Windows without reload: drive the server through the public
        # Server.serve() API with an explicit selector loop_factory — the
        # modern, non-deprecated equivalent of the former policy block.
        config = uvicorn.Config(
            "src.main:app",
            host=settings.api_host,
            port=settings.api_port,
            log_level=settings.log_level.lower(),
            loop="asyncio",
        )
        asyncio.run(uvicorn.Server(config).serve(), loop_factory=asyncio.SelectorEventLoop)
