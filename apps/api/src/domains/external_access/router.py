"""The plain-text REST door a person's own device calls (spec §9, D9).

``POST /assistant/messages`` sends a message, ``GET /assistant/requests/{request}`` observes it
(a long poll), ``DELETE /assistant/requests/{request}`` stops it. Text goes in and plain text comes
out, the status in ``X-LIA-*`` headers; JSON and forms are refused (415). The routes authenticate
by key alone — no session, no cookie — and every refusal on their path, a dependency's included,
is rendered as text by :class:`PlainTextRoute`, so the app's JSON contract stays untouched.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Coroutine
from typing import Final, Literal

import structlog
from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse
from fastapi.routing import APIRoute

from src.core.config import settings
from src.core.constants import CHAT_MESSAGE_MAX_LENGTH, EXTERNAL_ACCESS_IDEMPOTENCY_KEY_MAX_CHARS
from src.core.exceptions import BaseAPIException
from src.core.i18n_external_access import external_access_sentence
from src.domains.external_access import errors
from src.domains.external_access.authentication import authenticate_key
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.text_rendering import (
    HEADER_ERROR,
    HEADER_STATUS,
    STATUS_ERROR,
    render_refusal,
    render_view,
)
from src.domains.external_access.turns import ExternalTurnService, Location, SubmitCommand
from src.domains.external_access.views import TurnStatus
from src.domains.ingestion.parser import IngestionBodyError, read_bounded_body
from src.infrastructure.observability.metrics_external_access import (
    external_access_refusals_total,
    external_access_requests_total,
    refusal_code,
)

logger = structlog.get_logger(__name__)

#: Where the person's language is kept for the refusals rendered after the key is read.
_LANGUAGE_STATE: Final = "external_access_language"
#: The query parameters each route reads; any other is refused, named.
_SUBMIT_PARAMETERS: Final = frozenset(
    {"discussion", "create", "wait", "mode", "lat", "lon", "accuracy"}
)
_OBSERVE_PARAMETERS: Final = frozenset({"wait"})
#: An Idempotency-Key is printable ASCII.
_IDEMPOTENCY_KEY = re.compile(rf"^[\x21-\x7e]{{1,{EXTERNAL_ACCESS_IDEMPOTENCY_KEY_MAX_CHARS}}}$")
#: Bodies that are not a message.
_REFUSED_TYPES: Final = (
    "application/json",
    "application/x-www-form-urlencoded",
    "multipart/form-data",
)


class PlainTextRoute(APIRoute):
    """A route of the device door: every refusal on its path leaves as plain text, counted."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[None, None, Response]]:
        original = super().get_route_handler()
        route = _ROUTE_LABELS.get(getattr(self.endpoint, "__name__", ""), "submit")

        async def handle(request: Request) -> Response:
            try:
                response = await original(request)
            except BaseAPIException as error:
                response = render_refusal(error, language=_language(request))
            except RequestValidationError as error:
                response = _invalid(error, _language(request))
            _count(route, response)
            return response

        return handle


#: The route label of each endpoint, for the requests counter.
_ROUTE_LABELS: Final = {
    "submit_message": "submit",
    "observe_request": "observe",
    "observe_latest_request": "observe",
    "stop_request": "cancel",
}


def _language(request: Request) -> str | None:
    language = getattr(request.state, _LANGUAGE_STATE, None)
    return language if isinstance(language, str) else None


def _count(route: str, response: Response) -> None:
    status_label = response.headers.get(HEADER_STATUS, STATUS_ERROR)
    external_access_requests_total.labels(route=route, status=status_label).inc()
    if status_label in (STATUS_ERROR, TurnStatus.REFUSED.value):
        code = response.headers.get(HEADER_ERROR, STATUS_ERROR)
        external_access_refusals_total.labels(code=refusal_code(code)).inc()


def _invalid(error: RequestValidationError, language: str | None) -> PlainTextResponse:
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


router = APIRouter(prefix="/assistant", tags=["External access"], route_class=PlainTextRoute)


async def external_principal(
    request: Request, authorization: str | None = Header(default=None)
) -> ExternalPrincipal:
    """Who calls, from the key alone; the person's language kept for what follows."""
    principal = await authenticate_key(authorization)
    setattr(request.state, _LANGUAGE_STATE, principal.language)
    return principal


def _refuse_unknown_parameters(request: Request, allowed: frozenset[str]) -> None:
    unknown = sorted(set(request.query_params) - allowed)
    if unknown:
        errors.raise_external_access_refused(errors.UNKNOWN_PARAMETER, name=unknown[0])


def _idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    if not _IDEMPOTENCY_KEY.match(value):
        errors.raise_external_access_refused(errors.REQUEST_INVALID)
    return value


def _location(lat: float | None, lon: float | None, accuracy: float | None) -> Location | None:
    if lat is None and lon is None and accuracy is None:
        return None
    if lat is None or lon is None:
        errors.raise_external_access_refused(errors.REQUEST_INVALID)
    return Location(lat=lat, lon=lon, accuracy=accuracy)


async def _message(request: Request) -> str:
    media = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if media.startswith(_REFUSED_TYPES) or media.endswith("+json"):
        errors.raise_external_access_refused(
            errors.PLAIN_TEXT_REQUIRED, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
        )
    try:
        raw = await read_bounded_body(
            request.stream(), max_bytes=settings.external_access_max_body_bytes
        )
    except IngestionBodyError:
        errors.raise_external_access_refused(
            errors.BODY_TOO_LARGE, status.HTTP_413_CONTENT_TOO_LARGE
        )
    try:
        text = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        errors.raise_external_access_refused(errors.REQUEST_INVALID)
    if not text:
        errors.raise_external_access_refused(errors.REQUEST_INVALID)
    if len(text) > CHAT_MESSAGE_MAX_LENGTH:
        errors.raise_external_access_refused(
            errors.BODY_TOO_LARGE, status.HTTP_413_CONTENT_TOO_LARGE
        )
    return text


@router.post("/messages", summary="Send a message from a device")
async def submit_message(
    request: Request,
    principal: ExternalPrincipal = Depends(external_principal),
    discussion: str | None = Query(default=None, max_length=500),
    create: bool = Query(default=False),
    wait: int | None = Query(default=None),
    mode: Literal["auto", "pipeline", "react"] | None = Query(default=None),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    accuracy: float | None = Query(default=None, ge=0),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Response:
    """Run the request body as the person's own message; answer, or say where it stands.

    Args:
        request: The HTTP request, its body the message.
        principal: Who sends.
        discussion: Main when absent, else an id or a name.
        create: Make a missing annex by that name.
        wait: How long to wait for the answer, clamped to the maximum.
        mode: The engine; the person's chat mode when absent.
        lat: Where the device is (with ``lon``).
        lon: Where the device is (with ``lat``).
        accuracy: How precise the position is, in metres.
        idempotency_key: Makes a retry observe the first request.

    Returns:
        Plain text; the status in ``X-LIA-Status``.
    """
    _refuse_unknown_parameters(request, _SUBMIT_PARAMETERS)
    command = SubmitCommand(
        text=await _message(request),
        discussion=discussion,
        create_discussion_if_missing=create,
        wait_seconds=wait,
        execution_mode=mode,
        location=_location(lat, lon, accuracy),
        idempotency_key=_idempotency_key(idempotency_key),
    )
    return render_view(await ExternalTurnService().submit(principal, command))


@router.get("/requests/latest", summary="Ask where this key's latest request stands")
async def observe_latest_request(
    request: Request,
    principal: ExternalPrincipal = Depends(external_principal),
    wait: int | None = Query(default=None),
) -> Response:
    """Say where the latest request of this key stands, waiting while it runs.

    For a device that cannot read the response headers (an iPhone Shortcut): it never learns
    the handle, so it asks about its key's latest request instead.

    Args:
        request: The HTTP request.
        principal: Who asks.
        wait: How long to wait for a change, clamped to the maximum.

    Returns:
        Plain text; the status in ``X-LIA-Status``.
    """
    _refuse_unknown_parameters(request, _OBSERVE_PARAMETERS)
    view = await ExternalTurnService().observe_latest(principal, wait_seconds=wait)
    return render_view(view)


@router.get("/requests/{request_handle}", summary="Ask where a request stands")
async def observe_request(
    request: Request,
    request_handle: str,
    principal: ExternalPrincipal = Depends(external_principal),
    wait: int | None = Query(default=None),
) -> Response:
    """Say where a request stands, waiting while it runs.

    Args:
        request: The HTTP request.
        request_handle: The handle the device was given.
        principal: Who asks.
        wait: How long to wait for a change, clamped to the maximum.

    Returns:
        Plain text; the status in ``X-LIA-Status``.
    """
    _refuse_unknown_parameters(request, _OBSERVE_PARAMETERS)
    view = await ExternalTurnService().observe(principal, request_handle, wait_seconds=wait)
    return render_view(view)


@router.delete("/requests/{request_handle}", summary="Stop a request")
async def stop_request(
    request: Request,
    request_handle: str,
    principal: ExternalPrincipal = Depends(external_principal),
) -> Response:
    """Stop a request's run, as the chat's Stop does.

    Args:
        request: The HTTP request.
        request_handle: The handle the device was given.
        principal: Who asks.

    Returns:
        202 while the stop is on its way, 200 once the request has settled.
    """
    _refuse_unknown_parameters(request, frozenset())
    response = render_view(await ExternalTurnService().cancel(principal, request_handle))
    if response.headers.get(HEADER_STATUS) == TurnStatus.RUNNING.value:
        response.status_code = status.HTTP_202_ACCEPTED
    return response
