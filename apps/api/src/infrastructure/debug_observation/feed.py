"""Bounded diagnostic SSE, never replayed through the business chat broker."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator

import structlog
from redis.exceptions import RedisError

from src.core.constants import DEBUG_OBSERVATION_STREAM_BLOCK_MS
from src.core.debug_observation import is_jev_scope
from src.core.security.utils import decrypt_data
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.debug_observation.presence import Lease, PresenceStore, text_reply

logger = structlog.get_logger(__name__)


def _frame(kind: str, data: object) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _entries(reply: object) -> list[tuple[str, str, int]]:
    """Validate the SDK's untyped XREAD shape without exposing unreadable data."""
    entries: list[tuple[str, str, int]] = []
    if not isinstance(reply, list):
        return entries
    for stream in reply:
        if not isinstance(stream, (list, tuple)) or len(stream) != 2:
            continue
        for entry in stream[1]:
            cursor, fields = entry
            if isinstance(fields, dict) and "body" in fields:
                entries.append(
                    (text_reply(cursor), text_reply(fields["body"]), int(fields.get("ordinal", 0)))
                )
    return entries


def _native_frame(cursor: str, body: str) -> str:
    """Decrypt only the current discussion's native record."""
    try:
        plain = decrypt_data(body)
    except ValueError:
        return _frame("gap", {"dropped": 1})
    return f"id: {cursor}\nevent: jev_call\ndata: {plain}\n\n"


async def events(store: PresenceStore, lease: Lease) -> AsyncGenerator[str]:
    """Own the streaming client and close the lease on transport disconnection."""
    cursor = "0-0"
    dropped = 0
    delivered = 0
    try:
        yield _frame("attached", {"id": lease.id, "partial": True})
        while await store.read(lease.member) is not None:
            raw: object = await store.client.xread(
                {store.feed_key(lease.member): cursor},
                count=32,
                block=DEBUG_OBSERVATION_STREAM_BLOCK_MS,
            )
            current = int(await store.client.hget(store.size_key(lease.member), "dropped") or 0)
            if await store.read(lease.member) is None:
                return
            # Release the bounded XREAD batch in one yield. A paused HTTP reader
            # must recheck the lease before any more content is decrypted or sent.
            frames: list[str] = []
            if current > dropped:
                frames.append(_frame("gap", {"dropped": current - dropped}))
                dropped = current
            for cursor, body, ordinal in _entries(raw):
                if ordinal > delivered + 1:
                    frames.append(_frame("gap", {"dropped": ordinal - delivered - 1}))
                delivered = max(delivered, ordinal)
                if is_jev_scope(lease.scope):
                    frames.append(_native_frame(cursor, body))
                else:
                    frames.append(f"id: {cursor}\nevent: observation\ndata: {body}\n\n")
            yield "".join(frames) if frames else ": keepalive\n\n"
    except (RedisError, OSError, ValueError, TypeError) as exc:
        logger.debug("debug_feed_unavailable", error_type=type(exc).__name__)
        yield _frame("unavailable", {})
    finally:

        async def close() -> None:
            try:
                await store.change(lease, "close")
            except RedisError, OSError:
                logger.debug("debug_feed_close_expiring")
            finally:
                await store.client.aclose()

        await finish_owned_task(asyncio.create_task(close()))
