"""Product telemetry ingestion endpoint (ADR-178 Phase 4).

One public, IP-rate-limited endpoint with OPTIONAL session auth:
authenticated callers may send every client event; anonymous callers are
restricted to the pre-signup funnel subset (arbitration a) and their rows
store counts only (``user_id NULL``, no IP, no fingerprint). Search, Web
Vitals and timing items feed bounded Prometheus families and never touch the
database. A refused answer — a request that succeeded and that the page's own
schema did not accept — is counted for a session only, under the server's own
route template. Invalid-for-context items are dropped silently — telemetry must
never degrade the UX.
"""

from datetime import datetime
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.applications import Starlette

from src.core.client_ip import resolve_client_ip
from src.core.client_metadata import parse_user_agent
from src.core.config import settings
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session, get_optional_session
from src.domains.product.constants import (
    ANONYMOUS_EVENT_TYPES,
    CLIENT_TIMING_METRICS,
    MAX_ANSWER_REFUSALS_PER_BATCH,
    WEB_VITAL_RATIO_METRICS,
    WEB_VITAL_SECONDS_METRICS,
    ProductEventType,
    derive_device_class,
)
from src.domains.product.schemas import ClientEventAck, ClientEventBatch, ClientEventItem
from src.domains.users.models import User

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/product", tags=["product"])

RATE_LIMIT_PRODUCT_EVENTS_PER_MINUTE = 60

#: The item kinds that feed a Prometheus family and never touch the database.
_PROMETHEUS_KINDS = frozenset({"search", "vital", "timing"})


async def _rate_limit_product_events(request: Request) -> None:
    """IP-keyed Redis rate limit (fail-open, pattern of auth dependencies).

    Args:
        request: Incoming request (client IP extraction).
    """
    from src.core.exceptions import raise_rate_limit_exceeded
    from src.infrastructure.rate_limiting.redis_limiter import get_rate_limiter

    try:
        limiter = await get_rate_limiter()
        # ADR-213: keyed on the header the visitor cannot write. The leftmost
        # X-Forwarded-For entry this used to read is the one the visitor
        # supplies (Cloudflare appends the real address after it), so rotating
        # it minted a fresh budget per request.
        client_ip = resolve_client_ip(request)
        allowed = await limiter.acquire(
            key=f"product:events:{client_ip}",
            max_calls=RATE_LIMIT_PRODUCT_EVENTS_PER_MINUTE,
            window_seconds=60,
        )
        if not allowed:
            raise_rate_limit_exceeded(
                limit=RATE_LIMIT_PRODUCT_EVENTS_PER_MINUTE,
                window_seconds=60,
                retry_after=60,
                detail={"error": "rate_limit_exceeded"},
                headers={"Retry-After": "60"},
            )
    except Exception as exc:
        from fastapi import HTTPException

        if isinstance(exc, HTTPException):
            raise
        # Fail-open: a Redis hiccup must not break telemetry ingestion.
        logger.debug("product_events_rate_limit_check_failed", error=str(exc))


def _observe_prometheus_item(item: ClientEventItem, device_class: str) -> bool:
    """Route a search, vital or timing item to its bounded Prometheus family.

    Each kind reads its OWN vocabulary: a timing name sent as a vital, or the
    reverse, is incomplete and dropped.

    Args:
        item: Validated telemetry item.
        device_class: Bounded device class derived from the User-Agent.

    Returns:
        True when the item was complete and observed.
    """
    from src.infrastructure.observability.metrics_product import (
        product_client_timing_seconds,
        product_search_total,
        product_web_vital_ratio,
        product_web_vital_seconds,
    )

    if item.kind == "search":
        if item.surface is None or item.outcome is None:
            return False
        product_search_total.labels(
            surface=item.surface, outcome=item.outcome, device_class=device_class
        ).inc()
        return True
    if item.metric is None or item.value is None:
        return False
    if item.kind == "timing":
        family = product_client_timing_seconds if item.metric in CLIENT_TIMING_METRICS else None
    elif item.metric in WEB_VITAL_SECONDS_METRICS:
        family = product_web_vital_seconds
    else:
        family = product_web_vital_ratio if item.metric in WEB_VITAL_RATIO_METRICS else None
    if family is None:
        return False
    family.labels(metric=item.metric, device_class=device_class).observe(item.value)
    return True


def _file_refusals(items: list[ClientEventItem], app: Starlette, *, authenticated: bool) -> int:
    """Count the refused answers a signed-in page reports, each under the server's own route.

    A refusal names the request whose 2xx answer the page's schema did not accept.
    The path it names is resolved to the template the application serves it under:
    an unknown path, a method the route does not serve or an incomplete report is
    dropped, so no word a page wrote reaches the counter or the log line.

    Args:
        items: The batch's refusal items.
        app: The application, whose routes say what a path is.
        authenticated: Whether a session sent the batch; an anonymous refusal is dropped.

    Returns:
        How many were filed; the others are dropped, those past the batch bound included.
    """
    from src.infrastructure.observability.metrics import served_template_reader
    from src.infrastructure.observability.metrics_product import product_answer_refusals_total

    if not authenticated or not items:
        return 0
    template_of = served_template_reader(app)
    filed = 0
    for item in items[:MAX_ANSWER_REFUSALS_PER_BATCH]:
        if item.method is None or item.path is None or item.code is None:
            continue
        endpoint = template_of(item.method, item.path)
        if endpoint is None:
            continue
        product_answer_refusals_total.inc()
        # The reader of a nested part is said only when the page named one.
        reader = {"part": item.part} if item.part else {}
        logger.warning(
            "web_answer_refused", method=item.method, endpoint=endpoint, code=item.code, **reader
        )
        filed += 1
    return filed


def _permitted_events(items: list[ClientEventItem], authenticated: bool) -> list[ProductEventType]:
    """The funnel events this caller may record.

    Args:
        items: The batch's funnel items.
        authenticated: Whether a session sent the batch.

    Returns:
        Every named event for a session; the pre-signup subset
        (``ANONYMOUS_EVENT_TYPES``) for an anonymous caller.
    """
    events = [ProductEventType(item.event_type) for item in items if item.event_type is not None]
    return [event for event in events if authenticated or event in ANONYMOUS_EVENT_TYPES]


async def _record_events(events: list[ProductEventType], user_id: UUID | None) -> int:
    """Record funnel events in one transaction, then count them.

    Args:
        events: The events to record.
        user_id: The session's account, or None for an anonymous caller.

    Returns:
        How many were recorded.
    """
    from src.domains.product.repository import ProductRepository
    from src.infrastructure.database import get_db_context
    from src.infrastructure.observability.metrics_product import product_client_events_total

    if not events:
        return 0
    async with get_db_context() as db:
        repo = ProductRepository(db)
        for event_type in events:
            await repo.record_event(
                user_id=user_id, event_type=event_type, run_id=None, channel="web"
            )
        await db.commit()
    # Counter increments AFTER the commit (rollup rule): an aborted
    # transaction must not leave phantom event increments in Prometheus.
    for event_type in events:
        product_client_events_total.labels(event_type=event_type.value, channel="web").inc()
    return len(events)


@router.post(
    "/events",
    response_model=ClientEventAck,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest bounded client telemetry (funnel, search, Web Vitals, timings, refused answers)",
)
async def ingest_client_events(
    request: Request,
    batch: ClientEventBatch,
    current_user: User | None = Depends(get_optional_session),
    _rate_limit: None = Depends(_rate_limit_product_events),
) -> ClientEventAck:
    """Accept a telemetry batch; drop unauthorized items silently.

    Anonymous callers may only send the pre-signup funnel subset
    (``ANONYMOUS_EVENT_TYPES``) plus search/vitals/timings; everything else,
    refused answers included, needs a session. Never raises for content reasons
    (schema validation aside).

    Args:
        request: Incoming request (bounded UA reduction, ADR-144).
        batch: Enum-bounded telemetry items.
        current_user: Session user, when authenticated.
        _rate_limit: IP rate-limit guard (fail-open).

    Returns:
        Accepted/dropped counts.
    """
    _, os_family = parse_user_agent(request.headers.get("user-agent"))
    device_class = derive_device_class(os_family)
    user_id = current_user.id if current_user is not None else None
    authenticated = user_id is not None

    # Every item belongs to exactly one family: what a family does not take is dropped.
    refusals = [item for item in batch.events if item.kind == "refusal"]
    measures = [item for item in batch.events if item.kind in _PROMETHEUS_KINDS]
    funnel = [item for item in batch.events if item.kind == "event"]
    accepted = _file_refusals(refusals, request.app, authenticated=authenticated)
    accepted += sum(_observe_prometheus_item(item, device_class) for item in measures)
    accepted += await _record_events(_permitted_events(funnel, authenticated), user_id)
    dropped = len(batch.events) - accepted

    # Counts only at INFO (PII rule) — item contents never logged.
    logger.debug(
        "product_client_events_ingested",
        accepted=accepted,
        dropped=dropped,
        authenticated=authenticated,
    )
    return ClientEventAck(accepted=accepted, dropped=dropped)


class PersonalResultsResponse(BaseModel):
    """What the assistant achieved for this account, over its billing cycle.

    Four figures, each an EXACT aggregate over its own set (ADR-185). Two
    candidates were deliberately left out rather than estimated: "time saved",
    which no source in this system measures, and "documents actually used",
    which no table records durably — an injected chunk is not a used one.
    """

    model_config = ConfigDict(frozen=True)

    cycle_start: datetime = Field(description="Start of the billing cycle these cover.")
    useful_results: int = Field(ge=0, description="Results confirmed useful (E1 or E2).")
    actions: int = Field(ge=0, description="Successful actions among them.")
    automations: int = Field(ge=0, description="Successful routine runs among them.")
    commitments_closed: int = Field(ge=0, description="Commitments closed in the window.")
    #: False when product analytics is off on this instance: the client then
    #: says so instead of showing four zeros, which would read as "you achieved
    #: nothing" rather than "nothing is being measured".
    measured: bool = Field(description="Whether outcome recording is enabled here.")


@router.get(
    "/me/results",
    response_model=PersonalResultsResponse,
    summary="Results achieved for the current user this cycle",
)
async def get_personal_results(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> PersonalResultsResponse:
    """Outcomes and closed commitments over the current billing cycle.

    The dashboard led with messages, tokens, Google requests and cost — useful
    for administration, not as the story of what the assistant is for.
    """
    from src.domains.chat.service import StatisticsService
    from src.domains.open_loops.repository import OpenLoopRepository
    from src.domains.product.repository import ProductRepository

    # The same window the consumption tiles use — the two blocks must never
    # describe different periods on one screen.
    since = StatisticsService.calculate_cycle_start(current_user.created_at)

    measured = bool(getattr(settings, "product_analytics_enabled", False))
    outcomes = (
        await ProductRepository(db).personal_results(user_id=current_user.id, since=since)
        if measured
        else {"useful_results": 0, "actions": 0, "automations": 0}
    )
    closed = await OpenLoopRepository(db).count_closed_since(current_user.id, since)

    return PersonalResultsResponse(
        cycle_start=since,
        useful_results=outcomes["useful_results"],
        actions=outcomes["actions"],
        automations=outcomes["automations"],
        commitments_closed=closed,
        measured=measured,
    )
