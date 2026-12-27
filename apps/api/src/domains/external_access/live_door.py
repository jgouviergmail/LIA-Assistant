"""The Live door's acts: an Audio Direct key drives a Live direct session of its account.

Owner decision 2026-12-15: no rule of its own. The door resolves the key to its account and the
discussion as the plain-text door does, then calls ``LiveService`` as the browser does: the tools
on the agent, the mandate, the lookup budget, the closing card, the decision row and the relay
run unchanged (spec 2026-12-15 § 5.3). What the door adds: the session always runs DIRECT,
opens on the account's Live choice on a wire the device declared it speaks (design 2026-12-17;
a firmware of before names its provider and is opened on that provider's own wire), remembers
the key that opened it and is driven by that key alone; every duration it answers is relative.

Owner rule 2026-12-22: a device's start takes the account's slot. The Live service reads it off
the key this door names (``external_grant_id``): where a browser's start is refused beside an
awake session, a device's closes it, wherever it runs, and opens its own (``session_start``,
ADR-424 amendment 2026-12-22). A device has no page to offer « end this session » on.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import structlog
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.conversation_selection import ConversationSelection
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.core.user_display import resolve_user_display_name
from src.domains.external_access import errors
from src.domains.external_access.authentication import refuse_key
from src.domains.external_access.discussions import resolve_discussion
from src.domains.external_access.live_schemas import (
    DeviceActivity,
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
from src.domains.live.direct_mandate import browser_lines
from src.domains.live.providers import wire_name
from src.domains.live.schemas import LiveCredentialResponse, LiveEndRequest, LiveTurnRequest
from src.domains.live.service import LiveService
from src.domains.users.models import User

logger = structlog.get_logger(__name__)

#: The line a device hands the voice when the tool door is out of its reach.
_LOOKUP_FAILED = "lookup_failed"


def _seconds_until(instant: datetime, now: datetime) -> int:
    return max(0, int((instant - now).total_seconds()))


def _credential(credential: LiveCredentialResponse, now: datetime) -> DeviceLiveCredential:
    return DeviceLiveCredential(
        connection=credential.connection,
        audio_transport=credential.audio_transport,
        credential=credential.credential,
        connect_within_seconds=_seconds_until(credential.connect_deadline_at, now),
        setup=credential.setup,
    )


async def _account(db: AsyncSession, principal: AudioDirectPrincipal) -> User:
    """The key's account, read on the request's session; gone since the key was read: 401.

    The same three facts as the key's resolution (`repository.resolve`): the row, active, not
    deleted.
    """
    user = await db.get(User, principal.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        refuse_key()
    return user


async def _selection(
    principal: AudioDirectPrincipal, request: DeviceLiveStartRequest
) -> ConversationSelection:
    """Main by omission; a named or identified discussion as the text door resolves it."""
    if not (request.discussion or "").strip():
        return ConversationSelection()
    resolved = await resolve_discussion(
        principal.user_id,
        request.discussion,
        create_if_missing=request.create,
        request_id=uuid4(),
    )
    return ConversationSelection(
        conversation_id=resolved.ref.id, conversation_revision=resolved.ref.revision
    )


async def _driving(
    db: AsyncSession, principal: AudioDirectPrincipal, session_id: str
) -> tuple[LiveService, User]:
    """The service and the account, once the session is proven the key's own."""
    user = await _account(db, principal)
    service = LiveService(db)
    await service.require_key_session(
        user, session_id, principal.grant_id, language=principal.language
    )
    return service, user


async def start_device_session(
    db: AsyncSession, principal: AudioDirectPrincipal, request: DeviceLiveStartRequest
) -> DeviceLiveStartResponse:
    """Open a Live direct session of the key's account on a wire the device speaks.

    Args:
        db: The request's session.
        principal: The key that opens the session.
        request: The wires the device speaks (or its provider, a firmware of before) and the
            discussion.

    Returns:
        The session, the wire and the credential to join it, and the bounds the device honours.

    Raises:
        LiveRefusedError: The Live service's refusals, in their order (a model on none of the
            device's wires: ``device_wire_unsupported``; a reservation revoked while the
            provider was prepared: ``session_not_found``).
        BaseAPIException: The discussion's refusals; 409 ``discussion_changed`` when the
            discussion named was reset or deleted between its resolution and the reservation.
        RuntimeError: A session opened on a wire its provider never declared (guarded, never
            reached: every provider names each transport it serves).
    """
    selection = await _selection(principal, request)
    user = await _account(db, principal)
    try:
        started = await LiveService(db).start(
            user,
            language=principal.language,
            timezone=principal.timezone,
            display_name=resolve_user_display_name(user.full_name, user.email),
            mode="direct",
            selection=selection,
            provider_id=request.provider,
            device_wires=tuple(request.wires) if request.wires is not None else None,
            external_grant_id=principal.grant_id,
        )
    except ResourceConflictError, ResourceNotFoundError:
        # The reservation reads the discussion at the revision the door resolved: a reset since
        # answers a conflict, a deletion a not-found — one sentence for both on this door.
        errors.raise_external_access_refused(errors.DISCUSSION_CHANGED, status.HTTP_409_CONFLICT)
    wire = wire_name(started.provider, started.model, started.audio_transport)
    if wire is None:
        raise RuntimeError("a Live session opened on a wire its provider never declared")
    now = datetime.now(UTC)
    logger.info(
        "external_access_live_session_started",
        user_id=str(principal.user_id),
        key_id=str(principal.grant_id),
        session_id=started.session_id,
        provider=started.provider,
        wire=wire,
    )
    return DeviceLiveStartResponse(
        **_credential(started, now).model_dump(),
        session_id=started.session_id,
        provider=started.provider,
        wire=wire,
        expires_in_seconds=_seconds_until(started.expires_at, now),
        session_max_minutes=started.session_max_minutes,
        extension_minutes=settings.live_extension_minutes,
        extension_prompt_seconds=settings.live_extension_prompt_seconds,
        turn_text_max_chars=started.turn_text_max_chars,
        lookup_failed_line=browser_lines()[_LOOKUP_FAILED],
        rates=started.rates,
        session_budget_eur=started.session_budget_eur,
    )


async def run_device_tool(
    db: AsyncSession,
    principal: AudioDirectPrincipal,
    session_id: str,
    request: DeviceLiveToolRequest,
) -> DeviceLiveToolResponse:
    """Run one lookup the voice asked for, on the key's own session.

    Args:
        db: The request's session.
        principal: The key that opened the session.
        session_id: The session.
        request: The tool and what the voice filled in.

    Returns:
        The text the voice reads back, and the lookup's activity reduced to its kind.
    """
    service, user = await _driving(db, principal, session_id)
    answer = await service.run_tool(
        user,
        session_id,
        request,
        language=principal.language,
        timezone=principal.timezone,
        display_name=resolve_user_display_name(user.full_name, user.email),
    )
    activity = answer.activity
    return DeviceLiveToolResponse(
        text=answer.text,
        ok=answer.ok,
        activity=(
            DeviceActivity(family=activity.family, outcome=activity.outcome)
            if activity is not None
            else None
        ),
    )


async def keep_device_turn(
    db: AsyncSession,
    principal: AudioDirectPrincipal,
    session_id: str,
    request: DeviceLiveTurnRequest,
) -> None:
    """Keep one exchange in the session, timestamped by the server, until its end.

    Args:
        db: The request's session.
        principal: The key that opened the session.
        session_id: The session.
        request: The person's words and the voice's, as the provider transcribed them.
    """
    service, user = await _driving(db, principal, session_id)
    now = datetime.now(UTC)
    await service.archive_turn(
        user,
        session_id,
        LiveTurnRequest(
            user_text=request.user_text,
            assistant_text=request.assistant_text,
            started_at=now,
            ended_at=now,
        ),
        language=principal.language,
    )


async def extend_device_session(
    db: AsyncSession, principal: AudioDirectPrincipal, session_id: str
) -> DeviceLiveExtendResponse:
    """Prolong the key's session by one extension.

    Args:
        db: The request's session.
        principal: The key that opened the session.
        session_id: The session.

    Returns:
        The seconds left before the new cap, and a fresh credential when the wire needs one.
    """
    service, user = await _driving(db, principal, session_id)
    extended = await service.extend(user, session_id, language=principal.language)
    now = datetime.now(UTC)
    return DeviceLiveExtendResponse(
        expires_in_seconds=_seconds_until(extended.expires_at, now),
        credential=(
            _credential(extended.credential, now) if extended.credential is not None else None
        ),
    )


async def renew_device_credential(
    db: AsyncSession, principal: AudioDirectPrincipal, session_id: str
) -> DeviceLiveCredential:
    """A fresh credential to reconnect the key's session, on the session's own setup.

    A wire that resumes on a new connection (Gemini's ``goAway``) asks one credential per
    connection, as the browser does (design 2026-12-17 § 3.4): the session's provider, model
    and setup, never the account's choice of the moment.

    Args:
        db: The request's session.
        principal: The key that opened the session.
        session_id: The session.

    Returns:
        The credential, its connect window relative.
    """
    service, user = await _driving(db, principal, session_id)
    renewed = await service.renew_credential(user, session_id, language=principal.language)
    return _credential(renewed, datetime.now(UTC))


async def end_device_session(
    db: AsyncSession,
    principal: AudioDirectPrincipal,
    session_id: str,
    request: DeviceLiveEndRequest,
) -> DeviceLiveEndResponse:
    """Close the key's session: the card, the decision row and the relay, as for the browser.

    Args:
        db: The request's session.
        principal: The key that opened the session.
        session_id: The session.
        request: How the session ended, as the device saw it.

    Returns:
        The words' fate and the time the session spent awake.
    """
    service, user = await _driving(db, principal, session_id)
    ended = await service.end(
        user,
        session_id,
        LiveEndRequest(
            outcome=request.outcome,
            detail=request.detail,
            provider_conversation_id=request.provider_conversation_id,
        ),
        language=principal.language,
    )
    return DeviceLiveEndResponse(
        relay=ended.relay,
        duration_seconds=ended.duration_seconds,
        vendor_bill=ended.vendor_bill,
    )
