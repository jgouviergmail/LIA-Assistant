"""A request's handle: what a device asks again with, sealed so that only its key may open it.

The handle names the account, the key, the discussion's generation, the run and the instant it
was issued, encrypted by the server's key (``encrypt_data``). It carries no stream id (admission
mints it) and no secret: without the key it names, it opens nothing. Every way it can fail to
open — unreadable, altered, another purpose or version, another account or key, too old or from
the future — answers the same 404, so a handle says nothing to whoever holds it alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final, NoReturn
from uuid import UUID

from fastapi import status

from src.core.config import settings
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.external_access import errors
from src.domains.external_access.principal import ExternalPrincipal

_PURPOSE: Final = "external_access_handle"
_VERSION: Final = 1
#: A handle issued this far ahead of the server's clock is no handle of this server's.
_FUTURE_SKEW: Final = timedelta(minutes=2)


@dataclass(frozen=True, slots=True)
class RequestHandle:
    """What a request's handle names."""

    user_id: UUID
    grant_id: UUID
    conversation_id: UUID
    revision: int
    run_id: str
    issued_at: datetime


def _now() -> datetime:
    return datetime.now(UTC)


def seal_handle(handle: RequestHandle) -> str:
    """Seal a handle for a device.

    Args:
        handle: What the handle names; its instant must say its zone.

    Returns:
        The opaque token a device asks again with.

    Raises:
        ValueError: The issue instant is naive.
    """
    if handle.issued_at.tzinfo is None:
        raise ValueError("a handle's issue instant must be timezone-aware")
    payload = {
        "p": _PURPOSE,
        "v": _VERSION,
        "u": str(handle.user_id),
        "g": str(handle.grant_id),
        "c": str(handle.conversation_id),
        "r": handle.revision,
        "run": handle.run_id,
        "t": handle.issued_at.astimezone(UTC).isoformat(),
    }
    return encrypt_data(json.dumps(payload, separators=(",", ":")))


def _unknown() -> NoReturn:
    errors.raise_external_access_refused(errors.REQUEST_UNKNOWN, status.HTTP_404_NOT_FOUND)


def _read(token: str) -> RequestHandle:
    payload: Any = json.loads(decrypt_data(token))
    if not isinstance(payload, dict) or payload.get("p") != _PURPOSE:
        raise ValueError("not a request handle")
    if payload.get("v") != _VERSION:
        raise ValueError("another handle version")
    revision, run_id = payload["r"], payload["run"]
    if type(revision) is not int or not isinstance(run_id, str) or not run_id:
        raise ValueError("a malformed handle")
    issued_at = datetime.fromisoformat(payload["t"])
    if issued_at.tzinfo is None:
        raise ValueError("a naive issue instant")
    return RequestHandle(
        user_id=UUID(payload["u"]),
        grant_id=UUID(payload["g"]),
        conversation_id=UUID(payload["c"]),
        revision=revision,
        run_id=run_id,
        issued_at=issued_at,
    )


def open_handle(token: str, principal: ExternalPrincipal) -> RequestHandle:
    """Open a device's handle, for the key that calls with it.

    Args:
        token: What the device sent.
        principal: Who calls.

    Returns:
        What the handle names.

    Raises:
        BaseAPIException: 404 ``external_access_request_unknown`` for any handle this key
            may not open.
    """
    try:
        handle = _read(token)
    except ValueError, KeyError, TypeError:
        _unknown()
    if handle.user_id != principal.user_id or handle.grant_id != principal.grant_id:
        _unknown()
    # Absolute instants: an age is never measured on two wall clocks (ADR-318).
    age = _now() - handle.issued_at
    if age > timedelta(seconds=settings.external_access_handle_ttl_seconds) or age < -_FUTURE_SKEW:
        _unknown()
    return handle
