"""One provider read of a message for every reader of the same moment (ADR-414).

Opening a message on the Tools' mail screen asks it at once for the message, its HTML and its
ways out: requests of their own, landing on any of the workers, each of which read the message
from the provider (measured on Gmail in production on 2026-12-09: 42 reads for 16 opens). A read
now holds a claim while the provider answers (``shared_flight``, across workers) and publishes
what it read in the mailbox's cache, under its generation; a reader of the same message arriving
meanwhile takes that copy instead of asking again.

A FRESH reader (the message itself, whose read and star state must be the provider's) never
takes a copy answered before it began: only the same moment's, and it reads the provider itself
otherwise. Every read publishes, so the readers that take a copy find one; a copy answered after
a reader began is not « from cache » (``cache_provenance``). The cache is a help, never an
authority: a copy that cannot be kept or read costs the reader nothing but its own read. One
door for every provider whose mailbox keeps a cache generation (Gmail, Outlook).
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import structlog

from src.core.config import settings
from src.core.constants import (
    MAIL_MESSAGE_FLIGHT_POLL_CAP_SECONDS,
    MAIL_MESSAGE_FLIGHT_WAIT_SECONDS,
)
from src.core.field_names import FIELD_CACHED_AT
from src.infrastructure.utils.shared_flight import CLAIM_PREFIX, run_shared_flight

logger = structlog.get_logger(__name__)

#: The mailbox's cache client, as its client answers it.
MailCache = Callable[[], Awaitable[Any]]


def refusals_expected(*, may_be_gone: bool) -> frozenset[int]:
    """The refusals a read of a message takes for an answer (``expected_refusals``).

    Args:
        may_be_gone: Whether its caller named the message from an earlier list, and
            handles « deleted since ».

    Returns:
        The 404 of a message that is no longer there, or nothing.
    """
    return frozenset({int(HTTPStatus.NOT_FOUND)}) if may_be_gone else frozenset()


async def read_once(
    cache: MailCache,
    *,
    prefix: str,
    family: str,
    item: str,
    read: Callable[[], Awaitable[dict[str, Any]]],
    fresh: bool,
) -> dict[str, Any]:
    """A message as its provider answered it, read once for the readers that meet.

    Args:
        cache: The mailbox's cache client accessor.
        prefix: The copies' key prefix (``gmail:message:``, ``outlook:message:``).
        family: The claims' name in the ``shared_flight`` family (``gmail_message``...).
        item: What names the copy after its prefix: the mailbox's scope at its generation,
            then the message and its form.
        read: Reads the provider now.
        fresh: Take only a copy the provider answered after this read began.

    Returns:
        The message, with ``from_cache`` (True for a copy answered before this read began) and
        ``cached_at``, when the provider answered it.
    """
    began = datetime.now(UTC)
    key = f"{prefix}{item}"
    if not fresh and (kept := await _copy(cache, key)) is not None:
        return _served(kept, began)

    async def read_and_publish() -> dict[str, Any]:
        return await _publish(cache, key, await read())

    async def copy_to_take() -> dict[str, Any] | None:
        kept = await _copy(cache, key)
        return kept if kept is not None and (not fresh or _answered(kept) >= began) else None

    flight = await run_shared_flight(
        f"{CLAIM_PREFIX}:{family}:{item}",
        build=read_and_publish,
        read_shared=copy_to_take,
        wait_budget_s=MAIL_MESSAGE_FLIGHT_WAIT_SECONDS,
        owner_liveness=True,
        poll_cap_s=MAIL_MESSAGE_FLIGHT_POLL_CAP_SECONDS,
    )
    return _served(flight.value, began)


async def read_kept(
    cache: MailCache,
    *,
    prefix: str,
    item: str,
    read: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """A message from its copy when one is kept, else as its provider answers it, then kept.

    The cache-aside of a reader that shares nothing: no claim, nothing waited for.

    Args:
        cache: The mailbox's cache client accessor.
        prefix: The copies' key prefix.
        item: What names the copy after its prefix (scope at its generation, message, form).
        read: Reads the provider now.

    Returns:
        The message, with ``from_cache`` (True for a kept copy, which carries ``cached_at``).
    """
    key = f"{prefix}{item}"
    if (kept := await _copy(cache, key)) is not None:
        return {**kept, "from_cache": True}
    message = await read()
    await _publish(cache, key, message)
    return {**message, "from_cache": False}


async def _publish(cache: MailCache, key: str, message: dict[str, Any]) -> dict[str, Any]:
    """Keep what was read, dated, for the readers that take a copy; never fails the read."""
    copy = {**message, FIELD_CACHED_AT: datetime.now(UTC).isoformat()}
    try:
        redis = await cache()
        await redis.set(key, json.dumps(copy), ex=settings.emails_cache_details_ttl_seconds)
    except Exception as error:  # noqa: BLE001 — the read stands; the next reader reads again
        logger.debug("mail_message_copy_not_kept", error_type=type(error).__name__)
    return copy


async def _copy(cache: MailCache, key: str) -> dict[str, Any] | None:
    """The copy kept for this message at the mailbox's generation; None when there is none
    or the cache cannot say (it is a help, never an authority: the reader reads the provider)."""
    try:
        redis = await cache()
        raw = await redis.get(key)
    except Exception as error:  # noqa: BLE001 — no copy is the floor, never a failed read
        logger.debug("mail_message_copy_unreadable", error_type=type(error).__name__)
        return None
    return json.loads(raw) if raw else None


def _answered(copy: dict[str, Any]) -> datetime:
    """When the provider answered the read a copy holds; long ago when it does not say."""
    try:
        stamp = datetime.fromisoformat(str(copy.get(FIELD_CACHED_AT)))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=UTC)


def _served(copy: dict[str, Any], began: datetime) -> dict[str, Any]:
    """A copy as a reader gets it: « from cache » only when answered before it began."""
    return {**copy, "from_cache": _answered(copy) < began}


__all__ = ["MailCache", "read_kept", "read_once"]
