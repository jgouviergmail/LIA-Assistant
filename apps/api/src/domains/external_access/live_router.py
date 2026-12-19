"""The Live door a person's own device opens with its Audio Direct key (spec 2026-12-15 § 5.2).

``POST /assistant/live/sessions`` opens a Live direct session of the key's account; ``/tools``
runs a lookup the voice asked for, ``/turns`` keeps an exchange, ``/extend`` prolongs the
session, ``/credential`` hands a fresh credential to reconnect it, ``/end`` closes its books. Requests and answers are JSON; every refusal on the path, a
dependency's included, leaves as the plain-text door's refusals do (a sentence in the person's
language, its code in ``X-LIA-Error``), so a device reads one error shape. Every answer carries
``X-LIA-Status`` (``ok``, or ``error`` for a refusal) and ``Cache-Control: no-store``.

The routes authenticate by key alone. The operator's two capabilities, external access and Live,
are asked in the key's reading, before any secret is looked up (``authenticate_audio_key``), as
the plain-text door asks its own: a device door carries no route guard of the web's capability
table. The key's rate windows and the spend ceilings are asked at the opening only: a
conversation's lookups and turns would spend a minute's window in seconds; they are bounded by
the session's ownership and lookup budget.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any, Final

from fastapi import APIRouter, Depends, Header, Path, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.core.exceptions import BaseAPIException
from src.core.i18n_external_access import external_access_sentence
from src.domains.external_access.admission import require_external_admission
from src.domains.external_access.authentication import authenticate_audio_key
from src.domains.external_access.device_route import (
    count_device_request,
    language_of,
    remember_language,
    render_invalid,
)
from src.domains.external_access.live_door import (
    end_device_session,
    extend_device_session,
    keep_device_turn,
    renew_device_credential,
    run_device_tool,
    start_device_session,
)
from src.domains.external_access.live_schemas import (
    DeviceLiveCredential,
    DeviceLiveEndRequest,
    DeviceLiveEndResponse,
    DeviceLiveExtendResponse,
    DeviceLiveStartRequest,
    DeviceLiveStartResponse,
    DeviceLiveToolRequest,
    DeviceLiveToolResponse,
    DeviceLiveTurnRequest,
)
from src.domains.external_access.principal import AudioDirectPrincipal
from src.domains.external_access.text_rendering import (
    HEADER_ERROR,
    HEADER_STATUS,
    STATUS_ERROR,
    render_refusal,
)
from src.domains.live.errors import LiveRefusedError
from src.infrastructure.observability.metrics_external_access import STATUS_OK

#: The route label of each endpoint, for the requests counter; a route missing here fails at
#: import, never as an uncounted request.
_ROUTE_LABELS: Final = {
    "live_start": "live_start",
    "live_tool": "live_tool",
    "live_turn": "live_turn",
    "live_extend": "live_extend",
    "live_credential": "live_credential",
    "live_end": "live_end",
}
#: A session id as the Live service makes them (a hex uuid), with room to spare.
_SESSION_ID_MAX_CHARS: Final = 64


def _live_refusal(error: LiveRefusedError, language: str | None) -> PlainTextResponse:
    """A Live service refusal: its own sentence, already in the person's language."""
    detail: dict[str, Any] = error.detail if isinstance(error.detail, dict) else {}
    sentence = str(detail.get("message") or "") or external_access_sentence(STATUS_ERROR, language)
    return PlainTextResponse(
        sentence,
        status_code=error.status_code,
        headers={
            **dict(error.headers or {}),
            "Cache-Control": "no-store",
            HEADER_STATUS: STATUS_ERROR,
            HEADER_ERROR: error.code,
        },
    )


class LiveDoorRoute(APIRoute):
    """A route of the Live door: JSON when it answers, the device door's refusal otherwise."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[None, None, Response]]:
        original = super().get_route_handler()
        route = _ROUTE_LABELS[getattr(self.endpoint, "__name__", "")]

        async def handle(request: Request) -> Response:
            try:
                response = await original(request)
            except LiveRefusedError as error:
                response = _live_refusal(error, language_of(request))
            except BaseAPIException as error:
                response = render_refusal(error, language=language_of(request))
            except RequestValidationError as error:
                response = render_invalid(error, language_of(request))
            else:
                response.headers["Cache-Control"] = "no-store"
                response.headers[HEADER_STATUS] = STATUS_OK
            count_device_request(route, response)
            return response

        return handle


router = APIRouter(prefix="/assistant/live", tags=["External access"], route_class=LiveDoorRoute)


async def audio_principal(
    request: Request, authorization: str | None = Header(default=None)
) -> AudioDirectPrincipal:
    """Who calls, from the Audio Direct key alone; the person's language kept for what follows."""
    principal = await authenticate_audio_key(authorization)
    remember_language(request, principal.language)
    return principal


async def admitted_audio_principal(
    principal: AudioDirectPrincipal = Depends(audio_principal),
) -> AudioDirectPrincipal:
    """The key, once its rate windows and the spend ceilings admitted an opening."""
    await require_external_admission(principal)
    return principal


_SESSION_ID = Path(min_length=1, max_length=_SESSION_ID_MAX_CHARS)


@router.post(
    "/sessions",
    response_model=DeviceLiveStartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Open a Live direct session from a device",
)
async def live_start(
    payload: DeviceLiveStartRequest,
    principal: AudioDirectPrincipal = Depends(admitted_audio_principal),
    db: AsyncSession = Depends(get_db),
) -> DeviceLiveStartResponse:
    """Open a Live direct session of the key's account, on the provider the device speaks.

    Args:
        payload: The provider and the discussion.
        principal: The key, admitted.
        db: Session.

    Returns:
        The session and the credential to join it.
    """
    return await start_device_session(db, principal, payload)


@router.post(
    "/sessions/{session_id}/tools",
    response_model=DeviceLiveToolResponse,
    summary="Run a lookup the voice asked for, on the key's session",
)
async def live_tool(
    payload: DeviceLiveToolRequest,
    session_id: str = _SESSION_ID,
    principal: AudioDirectPrincipal = Depends(audio_principal),
    db: AsyncSession = Depends(get_db),
) -> DeviceLiveToolResponse:
    """Run one read-only lookup; a refusal is a sentence the voice says.

    Args:
        payload: The tool and its arguments.
        session_id: The session.
        principal: The key that opened it.
        db: Session.

    Returns:
        The text, whether it ran, and the lookup's kind.
    """
    return await run_device_tool(db, principal, session_id, payload)


@router.post(
    "/sessions/{session_id}/turns",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Keep an exchange of the key's session",
)
async def live_turn(
    payload: DeviceLiveTurnRequest,
    session_id: str = _SESSION_ID,
    principal: AudioDirectPrincipal = Depends(audio_principal),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Keep one exchange until the end, when the words become the person's own turn.

    Args:
        payload: The two texts.
        session_id: The session.
        principal: The key that opened it.
        db: Session.

    Returns:
        An empty answer.
    """
    await keep_device_turn(db, principal, session_id, payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/sessions/{session_id}/extend",
    response_model=DeviceLiveExtendResponse,
    summary="Prolong the key's session",
)
async def live_extend(
    session_id: str = _SESSION_ID,
    principal: AudioDirectPrincipal = Depends(audio_principal),
    db: AsyncSession = Depends(get_db),
) -> DeviceLiveExtendResponse:
    """Move the cap by one extension.

    Args:
        session_id: The session.
        principal: The key that opened it.
        db: Session.

    Returns:
        The seconds left, and a fresh credential when the wire needs one.
    """
    return await extend_device_session(db, principal, session_id)


@router.post(
    "/sessions/{session_id}/credential",
    response_model=DeviceLiveCredential,
    summary="A fresh credential to reconnect the key's session",
)
async def live_credential(
    session_id: str = _SESSION_ID,
    principal: AudioDirectPrincipal = Depends(audio_principal),
    db: AsyncSession = Depends(get_db),
) -> DeviceLiveCredential:
    """One credential opens one connection: a reconnection asks another.

    Args:
        session_id: The session.
        principal: The key that opened it.
        db: Session.

    Returns:
        The credential, on the session's own setup, its connect window relative.
    """
    return await renew_device_credential(db, principal, session_id)


@router.post(
    "/sessions/{session_id}/end",
    response_model=DeviceLiveEndResponse,
    summary="Close the books of the key's session",
)
async def live_end(
    payload: DeviceLiveEndRequest,
    session_id: str = _SESSION_ID,
    principal: AudioDirectPrincipal = Depends(audio_principal),
    db: AsyncSession = Depends(get_db),
) -> DeviceLiveEndResponse:
    """The card, the decision row and the relay, as for a browser's session.

    Args:
        payload: How the session ended.
        session_id: The session.
        principal: The key that opened it.
        db: Session.

    Returns:
        The words' fate and the time spent awake.
    """
    return await end_device_session(db, principal, session_id, payload)
