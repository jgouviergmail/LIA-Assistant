"""Pre-stream gates for the chat SSE entry point (extracted from service.py).

Two request-scoped, self-contained steps that run BEFORE graph execution:
the usage-limit pre-check (Layer 1 for scheduled actions) and the best-effort
last-known-location capture. Extracted verbatim so the frozen service module
shrinks (file-size ratchet) without behavior change. Beside them, what a turn
that failed says (:func:`failed_turn_chunk`): a ceiling is refused in the same
words before a turn and during it.
"""

import uuid

import structlog

from src.core.constants import USAGE_LIMIT_EXCEEDED_ERROR_CODE
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.field_names import FIELD_ERROR_TYPE
from src.core.i18n_types import SupportedLanguage
from src.domains.agents.api.error_messages import SSEErrorMessages
from src.domains.agents.api.schemas import BrowserContext, ChatStreamChunk

logger = structlog.get_logger(__name__)


def _ceiling_chunk(error_code: str, reason: str | None, limit: str | None) -> ChatStreamChunk:
    """A spend ceiling's refusal, its content technical: the page words it from the code."""
    return ChatStreamChunk(
        type="error",
        content=reason or "Usage limit exceeded",
        metadata={"error_code": error_code, "limit": limit},
    )


def failed_turn_chunk(failure: Exception, language: SupportedLanguage) -> ChatStreamChunk:
    """What a turn that failed says, wherever it failed.

    Args:
        failure: What ended the turn.
        language: The person's language, for a sentence the backend writes.

    Returns:
        The error chunk: a ceiling reached during the turn is named by its code, as the
        gate names it before one; any other failure is a sentence of the category it
        falls in, never the provider's own words.
    """
    if isinstance(failure, UsageLimitExceededError):
        return _ceiling_chunk(
            failure.error_code or USAGE_LIMIT_EXCEEDED_ERROR_CODE,
            failure.reason,
            failure.limit_name,
        )
    return ChatStreamChunk(
        type="error",
        content=SSEErrorMessages.stream_error(failure, language=language),
        metadata={FIELD_ERROR_TYPE: "stream_error"},
    )


async def usage_limit_error_chunk(user_id: uuid.UUID) -> ChatStreamChunk | None:
    """Return the SSE error chunk when the user exceeds a usage limit.

    Args:
        user_id: The requesting user.

    Returns:
        The error chunk to yield (caller then stops), or None when allowed.
    """
    from src.domains.usage_limits.enforcement import verdict_ceiling_code
    from src.domains.usage_limits.service import UsageLimitService
    from src.infrastructure.observability.metrics_usage_limits import (
        usage_limit_enforcement_total,
    )

    # No `usage_limits_enabled` short-circuit here: the check also enforces
    # the INSTANCE spend ceiling, which is a different protection and stays
    # armed when per-user limits are off. The check itself returns early when
    # neither applies, so the cost of asking is unchanged.
    limit_check = await UsageLimitService.check_user_allowed(user_id)
    if limit_check.allowed:
        return None
    usage_limit_enforcement_total.labels(
        layer="service", limit_type=limit_check.exceeded_limit or "unknown"
    ).inc()
    return _ceiling_chunk(
        verdict_ceiling_code(limit_check), limit_check.blocked_reason, limit_check.exceeded_limit
    )


def capture_location_fire_and_forget(
    user_id: uuid.UUID, browser_context: BrowserContext | None
) -> None:
    """Persist the browser geolocation in the background (opt-in enforced inside).

    Failures are swallowed to never break the chat UX; the task keeps a strong
    reference via safe_fire_and_forget (avoids GC while running).

    Args:
        user_id: The requesting user.
        browser_context: Browser context sent by the frontend, if any.
    """
    if browser_context is None or browser_context.geolocation is None:
        return
    from src.domains.users.user_location_service import (
        update_user_location_fire_and_forget,
    )
    from src.infrastructure.async_utils import safe_fire_and_forget

    safe_fire_and_forget(
        update_user_location_fire_and_forget(
            user_id,
            browser_context.geolocation.lat,
            browser_context.geolocation.lon,
            browser_context.geolocation.accuracy,
        ),
        name="last_known_location_update",
    )
