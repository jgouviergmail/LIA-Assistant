"""The person's own labels, read at most once an hour per mailbox (owner request 2026-12-12).

The analysis shows a sort the labels (Gmail) or folders (Outlook, iCloud) the person made, for
every run that sorts a mail, and they change rarely. A listing is not one request everywhere:
Gmail lists its labels in one, iCloud its folders in one, Outlook walks its folders level by
level and reads each well-known folder (about ten Graph requests). They are kept per mailbox for
``MAIL_ANALYSIS_LABELS_CACHE_SECONDS`` (family ``mail_analysis:labels``, USER_CACHE, ADR-260,
purged with every per-account cache). A label or folder made, renamed or deleted through LIA
forgets them (``forget_labels``, through the shared ``inbox_moves`` seam); one changed elsewhere
is seen once the hour is out.

A run that read the listing before such an act may write it after: the forgetting leaves a mark
for ``MAIL_ANALYSIS_LABELS_FORGOTTEN_SECONDS`` rather than nothing, and a listing is written only
where nothing is (``NX``), so the stale one is refused and the runs meanwhile read them live.

Never worse than no cache: a Redis that cannot answer, or a value that is no listing of ours, is
a miss — the listing is read live; a listing that failed is never kept.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import structlog

from src.core.constants import (
    MAIL_ANALYSIS_LABELS_CACHE_SECONDS,
    MAIL_ANALYSIS_LABELS_FORGOTTEN_SECONDS,
    REDIS_KEY_MAIL_ANALYSIS_LABELS_PREFIX,
)
from src.domains.mail_analysis.labels import OwnLabel, OwnLabels
from src.domains.mail_analysis.source import MailSource
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

#: What a forgotten listing holds while a run that read the old one may still be writing it.
_FORGOTTEN = "forgotten"


def labels_cache_key(user_id: UUID, source: MailSource) -> str:
    """The key of one mailbox's labels: the account, the provider, the account read, digested.

    The binding can name an address: the key carries a digest of it, never the address.
    """
    binding = hashlib.sha256(source.binding.encode("utf-8")).hexdigest()[:16]
    return f"{REDIS_KEY_MAIL_ANALYSIS_LABELS_PREFIX}{user_id}:{source.provider.value}:{binding}"


def _sealed(labels: OwnLabels) -> str:
    return json.dumps(
        {
            "kind": labels.kind,
            "entries": [[entry.ref, entry.name] for entry in labels.entries],
            "left_out": labels.left_out,
        },
        ensure_ascii=False,
    )


def _opened(raw: str) -> OwnLabels | None:
    """The listing a value keeps, or None when it is no listing of ours."""
    try:
        value: Any = json.loads(raw)
        kind = value["kind"]
        if kind not in ("label", "folder"):
            return None
        entries = tuple(OwnLabel(ref=str(ref), name=str(name)) for ref, name in value["entries"])
        left_out = int(value["left_out"])
    except ValueError, TypeError, KeyError:
        return None
    return OwnLabels(kind=kind, entries=entries, left_out=left_out)


async def _redis() -> Any | None:
    """The Redis client, or None when it cannot be reached (a miss, never a failure)."""
    try:
        return await get_redis_cache()
    except Exception as exc:  # noqa: BLE001 - a cache that cannot answer is a miss
        logger.warning("mail_analysis_labels_cache_unavailable", error_type=type(exc).__name__)
        return None


async def remembered_labels(
    user_id: UUID, source: MailSource, read: Callable[[], Awaitable[OwnLabels]]
) -> OwnLabels:
    """The person's own labels of one mailbox: kept ones, else read live and kept.

    Args:
        user_id: Whose mailbox.
        source: The mailbox.
        read: The live listing (the Tools' reading), awaited on a miss.

    Returns:
        The labels.

    Raises:
        Exception: The live listing's own failure; nothing is kept then.
    """
    key = labels_cache_key(user_id, source)
    redis = await _redis()
    if redis is not None:
        try:
            raw = await redis.get(key)
        except Exception as exc:  # noqa: BLE001 - a read that fails is a miss
            logger.warning("mail_analysis_labels_cache_unread", error_type=type(exc).__name__)
            raw = None
        if raw and (kept := _opened(raw.decode() if isinstance(raw, bytes) else raw)) is not None:
            return kept
    labels = await read()
    if redis is not None:
        try:
            # Only where nothing is: a forgetting since this run's read refuses its stale listing.
            await redis.set(key, _sealed(labels), ex=MAIL_ANALYSIS_LABELS_CACHE_SECONDS, nx=True)
        except Exception as exc:  # noqa: BLE001 - not kept: the next run reads them again
            logger.warning("mail_analysis_labels_cache_unwritten", error_type=type(exc).__name__)
    return labels


async def forget_labels(user_id: UUID, source: MailSource) -> None:
    """Forget the listing kept of one mailbox: LIA made, renamed or deleted a label of theirs.

    Never raises: the act it follows stands, and what is kept is out within the hour anyway.

    Args:
        user_id: Whose mailbox.
        source: The mailbox.
    """
    redis = await _redis()
    if redis is None:
        return
    try:
        await redis.set(
            labels_cache_key(user_id, source), _FORGOTTEN, ex=MAIL_ANALYSIS_LABELS_FORGOTTEN_SECONDS
        )
    except Exception as exc:  # noqa: BLE001 - the act stands; the TTL bounds what is kept
        logger.warning("mail_analysis_labels_not_forgotten", error_type=type(exc).__name__)


__all__ = ["forget_labels", "labels_cache_key", "remembered_labels"]
