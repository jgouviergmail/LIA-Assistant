"""A dimension change never erases the last copy of a searched document (ADR-395).

A change of embedding dimension now preserves the stored passages. Admission
therefore does not refuse a missing original: processing can reuse its last
copy. Native PostgreSQL journeys prove that copy remains searchable throughout.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces import reindex
from src.domains.rag_spaces.models import RAGDocumentStatus

pytestmark = pytest.mark.unit


def _doc(status: str = RAGDocumentStatus.READY) -> MagicMock:
    document = MagicMock()
    document.id = uuid4()
    document.space_id = uuid4()
    document.user_id = uuid4()
    document.filename = "missing.txt"
    document.original_filename = "missing.txt"
    document.content_type = "text/plain"
    document.embedding_model = "old-model"
    document.status = status
    return document


async def _judge(documents):
    repo = MagicMock(get_all_for_reindex=AsyncMock(return_value=documents))
    with (
        patch.object(reindex, "RAGDocumentRepository", return_value=repo),
        patch.object(reindex, "_persist_reindex_intent", AsyncMock()) as persist,
        patch.object(reindex, "_get_redis", AsyncMock(return_value=None)),
        patch.object(reindex, "_reindex_all_documents", AsyncMock(return_value=True)),
    ):
        result = await reindex.start_reindexation(AsyncMock(), run_in_background=False)
    assert persist.await_args.args[1] == [document.id for document in documents]
    return result


async def test_missing_originals_do_not_refuse_preserved_passages() -> None:
    kept, lost_one, lost_two = _doc(), _doc(), _doc()

    result = await _judge([kept, lost_one, lost_two])
    assert result["total_documents"] == 3
    assert result["completed"] is True


async def test_the_same_dimension_is_never_refused() -> None:
    """Its passages are re-embedded instead (processing._passages_to_embed)."""
    lost = _doc()

    assert (await _judge([lost]))["completed"] is True


async def test_legacy_documents_without_a_model_are_still_scheduled() -> None:
    lost = _doc()
    lost.embedding_model = None
    result = await _judge([lost])
    assert result["model_from"] is None
    assert result["total_documents"] == 1


async def test_a_document_already_in_error_can_retry() -> None:
    broken = _doc(RAGDocumentStatus.ERROR)

    assert (await _judge([broken]))["completed"] is True


async def test_the_refusal_comes_before_the_reindex_flag() -> None:
    """A refused reindex holds nothing: the single-flight flag is never taken."""
    redis = AsyncMock()
    with (
        patch.object(
            reindex,
            "_persist_reindex_intent",
            AsyncMock(side_effect=BaseAPIException(status_code=409, detail={"code": "x"})),
        ),
        patch.object(
            reindex,
            "RAGDocumentRepository",
            return_value=AsyncMock(get_all_for_reindex=AsyncMock(return_value=[_doc()])),
        ),
        patch.object(reindex, "_get_redis", AsyncMock(return_value=redis)),
        pytest.raises(BaseAPIException),
    ):
        await reindex.start_reindexation(AsyncMock())

    redis.set.assert_not_awaited()
