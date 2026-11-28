"""BM25 index manager: one index per key, replaced when its corpus changes (ADR-283 amendment)."""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.infrastructure.store.bm25_index import BM25IndexManager

pytestmark = pytest.mark.unit


def _manager(max_users: int = 3) -> BM25IndexManager:
    return BM25IndexManager(settings.model_copy(update={"memory_bm25_cache_max_users": max_users}))


CORPUS = ["the quick brown fox", "jumps over the lazy dog", "a fox in the box"]
IDS = ["c1", "c2", "c3"]


class TestOneIndexPerKey:
    def test_the_same_corpus_is_served_from_the_cache(self) -> None:
        manager = _manager()
        first, _ = manager.get_or_build_index("u1:gen", CORPUS, IDS)
        second, ids = manager.get_or_build_index("u1:gen", list(CORPUS), list(IDS))

        assert second is first
        assert ids == IDS
        assert len(manager._local_cache) == 1

    def test_a_changed_corpus_replaces_the_index_instead_of_adding_one(self) -> None:
        manager = _manager()
        first, _ = manager.get_or_build_index("u1:gen", CORPUS, IDS)
        changed = [*CORPUS, "a new chunk about cats"]
        second, _ = manager.get_or_build_index("u1:gen", changed, [*IDS, "c4"])

        assert second is not first
        assert len(manager._local_cache) == 1, "the stale index must leave with its corpus"

    def test_an_edited_text_under_a_kept_id_is_a_changed_corpus(self) -> None:
        manager = _manager()
        first, _ = manager.get_or_build_index("u1:gen", CORPUS, IDS)
        edited = ["the quick brown cat", *CORPUS[1:]]
        second, _ = manager.get_or_build_index("u1:gen", edited, IDS)

        assert second is not first

    def test_the_same_corpus_in_another_order_is_the_same_corpus(self) -> None:
        manager = _manager()
        first, _ = manager.get_or_build_index("u1:gen", CORPUS, IDS)
        second, _ = manager.get_or_build_index(
            "u1:gen", list(reversed(CORPUS)), list(reversed(IDS))
        )

        assert second is first

    def test_scores_still_come_from_the_served_index(self) -> None:
        manager = _manager()
        bm25, ids = manager.get_or_build_index("u1:gen", CORPUS, IDS)
        from src.infrastructure.store.bm25_index import tokenize_text

        scores = bm25.get_scores(tokenize_text("fox"))

        assert len(scores) == len(ids)
        assert scores[0] > 0 and scores[2] > 0 and scores[1] == 0


class TestTheBound:
    def test_the_least_recently_used_key_leaves_past_the_bound(self) -> None:
        manager = _manager(max_users=2)
        manager.get_or_build_index("a", CORPUS, IDS)
        manager.get_or_build_index("b", CORPUS, IDS)
        manager.get_or_build_index("a", CORPUS, IDS)  # a is recent again
        manager.get_or_build_index("c", CORPUS, IDS)

        assert set(manager._local_cache) == {"bm25:a", "bm25:c"}

    def test_the_bound_is_at_least_one(self) -> None:
        manager = _manager(max_users=0)
        manager.get_or_build_index("a", CORPUS, IDS)
        manager.get_or_build_index("b", CORPUS, IDS)

        assert len(manager._local_cache) == 1


class TestInvalidation:
    def test_the_bare_key_and_every_scoped_key_of_a_user_are_removed(self) -> None:
        manager = _manager(max_users=10)
        manager.get_or_build_index("u1", CORPUS, IDS)
        manager.get_or_build_index("u1:gen1", CORPUS, IDS)
        manager.get_or_build_index("u10", CORPUS, IDS)

        manager.invalidate_user_cache("u1")

        assert set(manager._local_cache) == {"bm25:u10"}


class TestRevisionAuthority:
    def test_exact_revision_and_scope_are_required_and_versions_do_not_accumulate(self) -> None:
        manager = _manager(max_users=2)
        first = manager.get_or_build_index(
            "owner:generation", CORPUS, IDS, corpus_revision="space:1"
        )
        assert manager.get_cached_revision("owner:generation", "space:1") == first
        assert manager.get_cached_revision("stranger:generation", "space:1") is None
        assert manager.get_cached_revision("owner:generation", "another-space:1") is None
        for revision in range(2, 20):
            manager.get_or_build_index(
                "owner:generation", CORPUS, IDS, corpus_revision=f"space:{revision}"
            )
        assert manager.get_cached_revision("owner:generation", "space:1") is None
        assert manager.get_cached_revision("owner:generation", "space:19") is not None
        assert len(manager._local_cache) == 1

    def test_revision_hits_touch_the_same_bounded_lru_as_legacy_readers(self) -> None:
        manager = _manager(max_users=2)
        manager.get_or_build_index("revision-owner", CORPUS, IDS, corpus_revision="space:1")
        manager.get_or_build_index("legacy-owner", CORPUS, IDS)
        assert manager.get_cached_revision("revision-owner", "space:1") is not None
        manager.get_or_build_index("another-owner", CORPUS, IDS, corpus_revision="space:2")
        assert set(manager._local_cache) == {"bm25:revision-owner", "bm25:another-owner"}
        manager.invalidate_user_cache("revision-owner")
        assert manager.get_cached_revision("revision-owner", "space:1") is None


class TestTheHash:
    def test_mismatched_ids_and_documents_are_refused(self) -> None:
        with pytest.raises(ValueError):
            BM25IndexManager._compute_hash(["a", "b"], ["x"])

    def test_the_hash_is_short_and_deterministic(self) -> None:
        assert BM25IndexManager._compute_hash(CORPUS, IDS) == BM25IndexManager._compute_hash(
            CORPUS, IDS
        )
        assert len(BM25IndexManager._compute_hash(CORPUS, IDS)) == 16
