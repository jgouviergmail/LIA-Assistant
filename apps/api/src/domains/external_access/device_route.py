"""What the two device doors share on their path: the person's language, the counter, the 422.

The plain-text door (``router.PlainTextRoute``) and the Live door (``live_router.LiveDoorRoute``)
each render every answer of their routes themselves, so the app's JSON handlers never see them.
Both keep the person's language once the key is read, so a refusal that comes after speaks it;
both count every request under a route label and a status; both answer a malformed request with
the same sentence and code.
"""

from __future__ import annotations

from typing import Final

import structlog
from fastapi import Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse

from src.core.i18n_external_access import external_access_sentence
from src.domains.external_access import errors
from src.domains.external_access.text_rendering import HEADER_ERROR, HEADER_STATUS, STATUS_ERROR
from src.domains.external_access.views import TurnStatus
from src.infrastructure.observability.metrics_external_access import (
    external_access_refusals_total,
    external_access_requests_total,
    refusal_code,
)

logger = structlog.get_logger(__name__)

#: Where the person's language is kept for the refusals rendered after the key is read.
_LANGUAGE_STATE: Final = "external_access_language"


def remember_language(request: Request, language: str) -> None:
    """Keep the person's language for whatever this request refuses later.

    Args:
        request: The HTTP request.
        language: The account's language, as the key said.
    """
    setattr(request.state, _LANGUAGE_STATE, language)


def language_of(request: Request) -> str | None:
    """The person's language once the key is read; None before.

    Args:
        request: The HTTP request.

    Returns:
        The language kept by :func:`remember_language`, if any.
    """
    language = getattr(request.state, _LANGUAGE_STATE, None)
    return language if isinstance(language, str) else None


def count_device_request(route: str, response: Response) -> None:
    """Count one request of a device door, and its refusal code when it was refused.

    Args:
        route: The route's label.
        response: The answer as it leaves, its status in ``X-LIA-Status``.
    """
    status_label = response.headers.get(HEADER_STATUS, STATUS_ERROR)
    external_access_requests_total.labels(route=route, status=status_label).inc()
    if status_label in (STATUS_ERROR, TurnStatus.REFUSED.value):
        code = response.headers.get(HEADER_ERROR, STATUS_ERROR)
        external_access_refusals_total.labels(code=refusal_code(code)).inc()


def render_invalid(error: RequestValidationError, language: str | None) -> PlainTextResponse:
    """A malformed request, as a device reads it: one sentence, the fields named in the log only.

    Args:
        error: What the request's validation refused.
        language: The person's language once the key is read; the declared one before.

    Returns:
        The plain-text 422.
    """
    names = sorted({str(issue.get("loc", ("", ""))[-1]) for issue in error.errors()})
    logger.info("external_access_request_invalid", fields=names)
    return PlainTextResponse(
        external_access_sentence(errors.REQUEST_INVALID, language),
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        headers={
            "Cache-Control": "no-store",
            HEADER_STATUS: STATUS_ERROR,
            HEADER_ERROR: errors.REQUEST_INVALID,
        },
    )
