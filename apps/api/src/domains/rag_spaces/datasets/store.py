"""Where a dataset waits for the artefacts made from it.

A dataset is transcribed by one tool and read by another, later in the turn or in a later
one: it is handed over by REFERENCE, never re-typed by a model (measured 2026-12-23: a
model asked to copy thirteen documents' data into a page's request left most of it out).
It is kept in Redis, under its account, for a bounded time (``rag_dataset_ttl_seconds``):
a cache of what the account's own documents say, in the ``rag`` family (a reset keeps it,
the account's deletion removes it, and it expires by itself).

A reference is an identifier this module wrote, never a piece of a key: one that does not
read as such names nothing.
"""

from __future__ import annotations

import json
import re
from typing import Final
from uuid import UUID, uuid4

import structlog
from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import RAG_DATASET_KEY_PREFIX
from src.domains.rag_spaces.datasets.dataset import Dataset
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

_REFERENCE_HEAD: Final = "ds_"
_REFERENCE_DIGITS: Final = 12
_REFERENCE: Final = re.compile(rf"{_REFERENCE_HEAD}[0-9a-f]{{{_REFERENCE_DIGITS}}}")


def new_reference() -> str:
    """A reference for a dataset about to be kept."""
    return f"{_REFERENCE_HEAD}{uuid4().hex[:_REFERENCE_DIGITS]}"


def is_reference(value: str) -> bool:
    """Whether a value reads as a dataset's reference."""
    return _REFERENCE.fullmatch(value) is not None


def _key(user_id: UUID, reference: str) -> str:
    return f"{RAG_DATASET_KEY_PREFIX}:{user_id}:{reference}"


async def keep_dataset(user_id: UUID, dataset: Dataset) -> None:
    """Keep a dataset for its account, for a bounded time.

    Args:
        user_id: The account the documents belong to.
        dataset: The dataset; keeping one again under its reference replaces it and
            starts its time anew.
    """
    redis = await get_redis_cache()
    await redis.set(
        _key(user_id, dataset.reference),
        json.dumps(dataset.payload(), ensure_ascii=False),
        ex=settings.rag_dataset_ttl_seconds,
    )


async def read_dataset(user_id: UUID, reference: str) -> Dataset | None:
    """Read a dataset its account kept.

    Args:
        user_id: The account asking: another's dataset answers as one that does not exist.
        reference: The reference the transcription returned.

    Returns:
        The dataset, or None when the reference names none: never given, expired, or kept
        in a form this version no longer reads.
    """
    if not is_reference(reference):
        return None
    redis = await get_redis_cache()
    kept = await redis.get(_key(user_id, reference))
    if kept is None:
        return None
    try:
        return Dataset.from_payload(json.loads(kept))
    except (ValueError, ValidationError) as unreadable:
        logger.warning("document_dataset_unreadable", error_type=type(unreadable).__name__)
        return None
