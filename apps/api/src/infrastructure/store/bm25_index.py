"""
BM25 Index Manager for Hybrid Memory Search.

Provides cached BM25 indices per user with LRU eviction.
Follows codebase patterns: singleton, structured logging, metrics.

Usage:
    manager = get_bm25_manager()
    bm25, doc_ids = manager.get_or_build_index(user_id, docs, doc_ids)
    scores = bm25.get_scores(tokenize_text(query))
"""

import hashlib
import re
from collections import OrderedDict
from functools import lru_cache
from threading import RLock
from typing import TYPE_CHECKING

import structlog
from rank_bm25 import BM25Okapi

from src.core.config import get_settings
from src.core.constants import CJK_SCRIPT_RANGES
from src.infrastructure.observability.metrics import (
    bm25_cache_hits_total,
    bm25_cache_misses_total,
    bm25_cache_size,
)

if TYPE_CHECKING:
    from src.core.config import Settings

logger = structlog.get_logger(__name__)

# `\w` matches every space-less script, so a whole Chinese sentence came out as
# ONE token and BM25 degenerated into exact-sentence matching (ADR-242). The
# range list lives in core.constants because the embedding token estimator needs
# exactly the same one.
_CJK_RANGES = CJK_SCRIPT_RANGES

# One alternation per token family, so a single pass keeps their relative order:
#   group 1 = a run of space-less script, split into bigrams below
#   group 2 = a word in a space-separated script, apostrophes kept only INSIDE
#             the word (``l'assistant`` is one token, ``users'`` is ``users``)
_TOKEN_PATTERN = re.compile(
    rf"([{_CJK_RANGES}]+)|([^\W{_CJK_RANGES}]+(?:'[^\W{_CJK_RANGES}]+)*)",
    re.UNICODE,
)

# Character n-gram width for space-less scripts. 2 is the standard choice for
# CJK retrieval: it needs no dictionary or segmenter (no extra dependency, no
# per-language model to ship on the Pi) and it makes any substring of the query
# share tokens with the document. Measured on a zh corpus of 98 chunks with 80
# native queries: BM25-only hit@5 0.062 -> 0.487 (2026-08-22).
_CJK_NGRAM = 2


def tokenize_text(text: str) -> list[str]:
    """
    Tokenize text for BM25 scoring, across all 6 supported languages.

    Space-separated scripts (fr, en, de, es, it) are split on word boundaries,
    accents preserved via the UNICODE flag and intra-word apostrophes kept.
    Space-less scripts (zh, and any Japanese/Korean content a user uploads) are
    split into overlapping character bigrams, because word boundaries do not
    exist there and a whole sentence would otherwise be a single token.

    Single-character tokens are dropped as noise in space-separated scripts; a
    lone CJK character is kept, since one ideograph is already a full morpheme
    and there is no bigram to form.

    Args:
        text: Input text to tokenize

    Returns:
        List of lowercase tokens
    """
    tokens: list[str] = []
    for cjk_run, word in _TOKEN_PATTERN.findall(text.lower()):
        if cjk_run:
            if len(cjk_run) <= _CJK_NGRAM:
                tokens.append(cjk_run)
            else:
                tokens.extend(
                    cjk_run[i : i + _CJK_NGRAM] for i in range(len(cjk_run) - _CJK_NGRAM + 1)
                )
        elif len(word) > 1:
            tokens.append(word)
    return tokens


class BM25IndexManager:
    """
    Manages BM25 indices with per-user caching.

    Cache access is protected across threads; construction holds no cache lock.
    Callers supply a validated SQL revision or use the legacy content digest.

    Usage:
        manager = get_bm25_manager()
        bm25, doc_ids = manager.get_or_build_index(user_id, docs, doc_ids)
        scores = bm25.get_scores(tokenize_text(query))
    """

    def __init__(self, settings: Settings) -> None:
        # ONE index per key, with the hash of the corpus it was built from. The
        # hash used to be part of the key, so every change of a corpus added an
        # index and the stale ones stayed until the bound (ADR-283 amendment
        # 2026-10-12): a changed corpus now REPLACES its index.
        self._local_cache: OrderedDict[str, tuple[str, BM25Okapi, list[str]]] = OrderedDict()
        self._lock = RLock()
        self._max_users = max(1, settings.memory_bm25_cache_max_users)
        logger.info(
            "bm25_manager_initialized",
            max_users=self._max_users,
        )

    def get_or_build_index(
        self,
        user_id: str,
        documents: list[str],
        document_ids: list[str],
        *,
        corpus_revision: str | None = None,
    ) -> tuple[BM25Okapi, list[str]]:
        """
        Get cached BM25 index or build new one.

        Args:
            user_id: Cache key — the user, and whatever the caller adds to
                scope the corpus (a space generation).
            documents: List of document contents
            document_ids: List of document IDs (for result mapping)
            corpus_revision: SQL-validated corpus identity, when the caller owns
                an atomic revision; otherwise the contents are hashed as before.

        Returns:
            Tuple of (BM25Okapi instance, document_ids)
        """
        content_hash = (
            f"revision:{corpus_revision}"
            if corpus_revision is not None
            else self._compute_hash(documents, document_ids)
        )
        cache_key = f"bm25:{user_id}"
        with self._lock:
            cached = self._get_cached(cache_key, content_hash)
            if cached is not None:
                return cached

        # Cache miss (no index, or an index of another corpus) - build and replace
        bm25_cache_misses_total.inc()
        tokenized = [tokenize_text(doc) for doc in documents]
        bm25 = BM25Okapi(tokenized)
        with self._lock:
            replaced = cache_key in self._local_cache
            self._local_cache[cache_key] = (content_hash, bm25, list(document_ids))
            self._local_cache.move_to_end(cache_key)
            # A new revision replaces its predecessor; versions never accumulate.
            while len(self._local_cache) > self._max_users:
                evicted_key, _ = self._local_cache.popitem(last=False)
                logger.debug("bm25_cache_eviction", evicted_key=evicted_key)
            cache_size = len(self._local_cache)
            bm25_cache_size.set(cache_size)

        logger.debug(
            "bm25_index_built",
            user_id=user_id,
            document_count=len(documents),
            cache_size=cache_size,
            replaced=replaced,
        )

        return bm25, document_ids

    def get_cached_revision(
        self, user_id: str, corpus_revision: str
    ) -> tuple[BM25Okapi, list[str]] | None:
        """Reuse only an exact SQL revision, without needing the passage contents."""
        with self._lock:
            return self._get_cached(f"bm25:{user_id}", f"revision:{corpus_revision}")

    def _get_cached(self, key: str, identity: str) -> tuple[BM25Okapi, list[str]] | None:
        """Read and touch an entry while the caller owns the short cache lock."""
        entry = self._local_cache.get(key)
        if entry is None or entry[0] != identity:
            return None
        self._local_cache.move_to_end(key)
        bm25_cache_hits_total.inc()
        return entry[1], entry[2]

    @staticmethod
    def _compute_hash(documents: list[str], document_ids: list[str]) -> str:
        """Hash of the corpus, order-independent, without joining it into one string.

        The join of a sorted corpus used to be built (and sorted by full text)
        on every query. The digest now walks the (id, text) pairs sorted by id,
        so the same corpus in another order hashes alike and an edited text
        under a kept id still changes the hash.
        """
        hasher = hashlib.md5(usedforsecurity=False)
        for doc_id, doc in sorted(zip(document_ids, documents, strict=True), key=lambda p: p[0]):
            hasher.update(doc_id.encode())
            hasher.update(b"\0")
            hasher.update(doc.encode())
            hasher.update(b"\0")
        return hasher.hexdigest()[:16]

    def invalidate_user_cache(self, user_id: str) -> None:
        """Invalidate all BM25 caches for a user (the bare key and every scoped one)."""
        exact, prefix = f"bm25:{user_id}", f"bm25:{user_id}:"
        with self._lock:
            keys_to_remove = [k for k in self._local_cache if k == exact or k.startswith(prefix)]
            for k in keys_to_remove:
                del self._local_cache[k]
            if keys_to_remove:
                bm25_cache_size.set(len(self._local_cache))
        if keys_to_remove:
            logger.info(
                "bm25_cache_invalidated",
                user_id=user_id,
                keys_removed=len(keys_to_remove),
            )


@lru_cache
def get_bm25_manager() -> BM25IndexManager:
    """Get singleton BM25IndexManager instance."""
    return BM25IndexManager(get_settings())
