"""One lot of the companion's written remarks, for the authenticated account alone."""

from uuid import uuid4

import structlog
from fastapi import APIRouter, Depends

from src.core.config import settings
from src.core.constants import WORLD_REMARKS_DAY_SECONDS
from src.core.exceptions import (
    BaseAPIException,
    ExternalServiceError,
    raise_feature_disabled,
    raise_invalid_input,
)
from src.core.private_input_route import PrivateApplicationInputRoute
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.models import User
from src.domains.world.configuration import configured_remarks_enabled
from src.domains.world.remarks import RemarkLot, RemarkRequest, lot_refusal, write_remarks
from src.domains.world.translation import failure_reason

logger = structlog.get_logger(__name__)

router = APIRouter(
    prefix="/companion",
    route_class=PrivateApplicationInputRoute,
    dependencies=capability_dependencies(PlatformCapability.WORLD),
)
#: The account's own daily bound on lots, besides the usage limits every model call answers to.
_lot_limit = create_user_rate_limiter(
    "world_remarks",
    max_calls=settings.world_remarks_lots_per_day,
    window_seconds=WORLD_REMARKS_DAY_SECONDS,
    authenticate=get_current_active_session_for_stream,
)


@router.post("/remarks", response_model=RemarkLot, dependencies=[Depends(_lot_limit)])
async def post_remarks(
    payload: RemarkRequest, user: User = Depends(get_current_active_session_for_stream)
) -> RemarkLot:
    """Write the companion's remarks for its next stops, in the account's voice and language.

    The route waits on a model: it authenticates on a session of its own and holds
    none while the lot is written.

    Args:
        payload: The companion's next stops and the scene around them.
        user: The authenticated account, which the lot is billed to.

    Returns:
        The lines the model wrote; a place left out keeps its authored line.

    Raises:
        BusinessLogicError: Written remarks are switched off on this instance.
        ValidationError: The lot asks for more places than the instance allows.
        UsageLimitExceededError: A ceiling of the account or of the instance is reached.
        ExternalServiceError: The model gave no usable answer; the authored lines speak.
    """
    if not configured_remarks_enabled():
        raise_feature_disabled("world_remarks")
    refusal = lot_refusal(payload)
    if refusal:
        raise_invalid_input(refusal, lot_size=settings.world_remarks_lot_size)
    try:
        return await write_remarks(payload, user_id=user.id, request_id=uuid4())
    except BaseAPIException:
        raise
    except Exception as exc:
        # The lot is a courtesy: whatever stopped it, the authored lines speak instead.
        # The answer names what happened (a model's unusable answer is no « connection »
        # error, 2026-12-26), once: the call's own failure line already said it at
        # WARNING, and the page's fallback makes the refusal itself nobody's defect.
        raise ExternalServiceError(
            service_name="world_remarks",
            detail="The remarks could not be written",
            error_type=failure_reason(exc),
            log_level="info",
        ) from exc
