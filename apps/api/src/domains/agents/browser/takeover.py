"""The person's takeover of a browser page: its request, its ticket, its card (ADR-403).

When the browser agent meets a sign-in or a human check, it hands the page to the person
(``browser_request_takeover_tool``) and its task pauses. The request is a short record in
Redis — whose page, which site, why, until when. Its card is the question the turn pauses on
(``tools/browser_handover``, ADR-059 amendment (k)): it opens the live view; its ticket is ONE
connection, issued to the request's owner, within a minute. When the person gives the page
back, the record says so and the SAME task goes on — a commitment it meets afterwards is held
and carded as any other.

Only the live view that ends « done » gives a page back (``mark_given_back``): it is what the
SERVER saw the person do, and the one thing the task's resumption rests on (``given_back``).
A word typed or spoken beside the card attests nothing.

The card names the site, never the page's address: a path can carry a token.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import (
    BROWSER_TAKEOVER_TICKET_SECONDS,
    REDIS_KEY_BROWSER_TAKEOVER_PREFIX,
    REDIS_KEY_BROWSER_TAKEOVER_TICKET_PREFIX,
)
from src.infrastructure.browser.post_net import site_of
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

#: The record's field that says the person gave the page back (the live view ended « done »).
_GIVEN_BACK = "given_back"

#: Why the person must take the wheel: a sign-in, or a human check (a CAPTCHA).
TakeoverReason = Literal["sign_in", "human_check"]
TAKEOVER_REASONS: tuple[TakeoverReason, ...] = ("sign_in", "human_check")


class TakeoverCard(BaseModel):
    """What the card shows of a waiting page: the site, never its address.

    The content of the ``BROWSER_TAKEOVER`` draft the turn pauses on; answers archived
    before the takeover became a pause carry it under ``browser_takeovers``.

    The page reads each card with a strict object (`apps/web/src/lib/browser-takeover.ts`),
    held to this model by `test_web_strict_objects_guard.py` (ADR-411).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    takeover_id: str = Field(description="The waiting request the card opens.")
    site: str = Field(description="The site the page belongs to.")
    reason: TakeoverReason = Field(description="Why the person must take the wheel.")
    expires_at: str = Field(description="Until when the page waits, as an ISO 8601 instant.")


@dataclass(frozen=True)
class TakeoverRequest:
    """A page waiting for its person's hands."""

    takeover_id: str
    user_id: str
    runtime_id: str
    site: str
    reason: TakeoverReason
    expires_at: str

    def to_card(self) -> dict[str, str]:
        """What the card shows: never the address, only the site."""
        card = TakeoverCard(
            takeover_id=self.takeover_id,
            site=self.site,
            reason=self.reason,
            expires_at=self.expires_at,
        )
        return card.model_dump(mode="json")

    def seconds_left(self) -> float:
        """How long the page still waits for the person (0: no longer)."""
        left = datetime.fromisoformat(self.expires_at) - datetime.now(UTC)
        return max(0.0, left.total_seconds())


def _key(takeover_id: str) -> str:
    return f"{REDIS_KEY_BROWSER_TAKEOVER_PREFIX}{takeover_id}"


async def open_request(
    *, user_id: str, runtime_id: str, url: str, reason: TakeoverReason
) -> TakeoverRequest:
    """Record that a page waits for its person, for ``BROWSER_TAKEOVER_SECONDS``.

    Args:
        user_id: The account the page belongs to.
        runtime_id: The discussion's runtime, which names the browser session.
        url: The page the agent stopped on (only its site is kept).
        reason: Why the person must act.

    Returns:
        The request.
    """
    seconds = settings.browser_takeover_seconds
    request = TakeoverRequest(
        takeover_id=secrets.token_urlsafe(16),
        user_id=user_id,
        runtime_id=runtime_id,
        site=site_of(url),
        reason=reason,
        expires_at=(datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(),
    )
    redis = await get_redis_cache()
    await redis.set(_key(request.takeover_id), json.dumps(asdict(request)), ex=seconds)
    return request


async def request_of(takeover_id: str) -> TakeoverRequest | None:
    """The request ``takeover_id`` names, while it waits; None once it ended or expired."""
    redis = await get_redis_cache()
    raw = await redis.get(_key(takeover_id))
    return _parsed(raw) if raw else None


async def mark_given_back(request: TakeoverRequest) -> None:
    """The live view ended « done »: the page waits no more, and its record says who ended it.

    The record becomes the ATTESTATION the card's answer rests on (:func:`given_back`): no
    ticket opens the page again (:func:`request_of` reads it as ended), and it is kept until
    that answer is settled — for what was left of the request's time, a minute at least, so
    that the answer the hand-back triggers never finds it expired.

    Args:
        request: The request whose live view the person ended themself.
    """
    redis = await get_redis_cache()
    await redis.set(
        _key(request.takeover_id),
        json.dumps({**asdict(request), _GIVEN_BACK: True}),
        ex=max(BROWSER_TAKEOVER_TICKET_SECONDS, int(request.seconds_left())),
    )


async def given_back(takeover_id: str, *, by: str | None = None) -> bool:
    """Whether the server saw the person give this page back.

    Fail-closed: a page still waiting, an ended or unknown request, an unreadable record or
    a store that cannot answer are all « not given back » — a model is never told the person
    acted on the strength of a word or of an error.

    Args:
        takeover_id: The request the card names.
        by: The account that must be the one that gave it back, for a reader an account
            ASKS (the ticket route says « given back » to the page's owner alone). The
            card's answer needs none: its request id comes from the task's own draft.
    """
    if not takeover_id:
        return False
    try:
        redis = await get_redis_cache()
        raw = await redis.get(_key(takeover_id))
        record = json.loads(raw) if raw else None
    except (RedisError, OSError, ValueError) as error:
        logger.warning("browser_takeover_attestation_unreadable", error_type=type(error).__name__)
        return False
    if not isinstance(record, dict) or record.get(_GIVEN_BACK) is not True:
        return False
    return by is None or record.get("user_id") == by


async def close_request(takeover_id: str) -> None:
    """The person let go (or the page is gone): the request ends.

    Best effort, so that no caller fails for it: a record the store cannot end now ends
    by its own deadline (``open_request`` gave it one), and what the person answered, or
    did with their own hands, stands whatever the store says.
    """
    try:
        redis = await get_redis_cache()
        await redis.delete(_key(takeover_id))
    except (RedisError, OSError) as error:
        logger.warning("browser_takeover_request_not_ended", error_type=type(error).__name__)


async def issue_ticket(request: TakeoverRequest) -> str:
    """A ticket for ONE live-view connection to ``request``, valid a minute."""
    ticket = secrets.token_urlsafe(24)
    redis = await get_redis_cache()
    await redis.set(
        f"{REDIS_KEY_BROWSER_TAKEOVER_TICKET_PREFIX}{ticket}",
        request.takeover_id,
        ex=BROWSER_TAKEOVER_TICKET_SECONDS,
    )
    return ticket


async def redeem_ticket(ticket: str) -> TakeoverRequest | None:
    """The request a ticket opens, the ticket spent; None for an unknown or used one."""
    redis = await get_redis_cache()
    takeover_id = await redis.getdel(f"{REDIS_KEY_BROWSER_TAKEOVER_TICKET_PREFIX}{ticket}")
    if not takeover_id:
        return None
    text = takeover_id.decode() if isinstance(takeover_id, bytes) else str(takeover_id)
    return await request_of(text)


def _parsed(raw: str | bytes) -> TakeoverRequest | None:
    try:
        data: dict[str, Any] = json.loads(raw)
        reason = data["reason"]
        if reason not in TAKEOVER_REASONS or data.get(_GIVEN_BACK):
            return None  # out of the vocabulary, or given back: it waits no more
        return TakeoverRequest(
            takeover_id=str(data["takeover_id"]),
            user_id=str(data["user_id"]),
            runtime_id=str(data["runtime_id"]),
            site=str(data["site"]),
            reason=reason,
            expires_at=str(data["expires_at"]),
        )
    except ValueError, TypeError, KeyError:
        return None


__all__ = [
    "TAKEOVER_REASONS",
    "TakeoverCard",
    "TakeoverReason",
    "TakeoverRequest",
    "close_request",
    "given_back",
    "issue_ticket",
    "mark_given_back",
    "open_request",
    "redeem_ticket",
    "request_of",
]
