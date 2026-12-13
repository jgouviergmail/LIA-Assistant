"""The authenticator codes a site asks after a password (ADR-419, A3).

A site that turned a second factor on shows, at enrolment, a key for an authenticator app:
base32, often grouped (« JBSW Y3DP … »), beside its QR code. The person may keep it in the
vault with the login; the server computes the code at the moment it types it, and nowhere
else (RFC 6238: SHA-1, 30-second steps, 6 digits — what such a key means unless its site says
otherwise). The key is read here, sealed by ``vault/crypto`` like the password, never shown
back.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import re
import time
from collections.abc import Awaitable, Callable

import pyotp

from src.core.constants import (
    VAULT_AUTHENTICATOR_DIGITS,
    VAULT_AUTHENTICATOR_FRESH_SECONDS,
    VAULT_AUTHENTICATOR_INTERVAL_SECONDS,
    VAULT_AUTHENTICATOR_KEY_MAX_LENGTH,
    VAULT_AUTHENTICATOR_KEY_MIN_BYTES,
)

#: What a site groups its key by, and what is no part of it.
_SEPARATORS = re.compile(r"[\s-]+")
#: A base32 key, upper-cased, its padding last.
_BASE32 = re.compile(r"[A-Z2-7]+=*")


def normalize_authenticator_key(raw: str) -> str | None:
    """The key a site showed, as kept: its groups joined, upper-cased, unpadded.

    Args:
        raw: The key as the person typed or pasted it.

    Returns:
        The bare base32 key, or None when it is none: another alphabet, a length base32
        cannot end on, too short to be a key (``VAULT_AUTHENTICATOR_KEY_MIN_BYTES``), too long.
    """
    key = _SEPARATORS.sub("", raw).upper()
    if not key or len(key) > VAULT_AUTHENTICATOR_KEY_MAX_LENGTH or not _BASE32.fullmatch(key):
        return None
    bare = key.rstrip("=")
    try:
        secret = base64.b32decode(bare + "=" * (-len(bare) % 8))
    except binascii.Error, ValueError:
        return None
    return bare if len(secret) >= VAULT_AUTHENTICATOR_KEY_MIN_BYTES else None


def code_at(key: str, at: float) -> str:
    """The code a key gives at an instant (RFC 6238).

    Args:
        key: A key as ``normalize_authenticator_key`` keeps it.
        at: The instant, in seconds since the epoch.

    Returns:
        The code, its digits as a string (a leading zero kept).
    """
    totp = pyotp.TOTP(
        key, digits=VAULT_AUTHENTICATOR_DIGITS, interval=VAULT_AUTHENTICATOR_INTERVAL_SECONDS
    )
    return totp.at(int(at))


async def fresh_code(
    key: str,
    *,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> str:
    """The code to type now: one with time left, else the next one, awaited.

    A code typed in its last seconds can reach the site in the next step and be refused; it
    is not typed with fewer than ``VAULT_AUTHENTICATOR_FRESH_SECONDS`` left.

    Args:
        key: A key as kept.
        clock: The time now, in seconds since the epoch.
        sleep: How the wait for the next step is made.

    Returns:
        The code.
    """
    now = clock()
    left = VAULT_AUTHENTICATOR_INTERVAL_SECONDS - now % VAULT_AUTHENTICATOR_INTERVAL_SECONDS
    if left < VAULT_AUTHENTICATOR_FRESH_SECONDS:
        await sleep(left)
        now = clock()
    return code_at(key, now)


__all__ = ["code_at", "fresh_code", "normalize_authenticator_key"]
