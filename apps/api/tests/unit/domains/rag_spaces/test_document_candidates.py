"""Which documents a reranked search reads for candidates (plan 2026-12-24, lot 1).

A question that names its document is often answered by a passage far from it in the corpus
and near within its document. When a reranking asks, the search reads the passages nearest
to the question in the first documents of the passages it admitted. The read itself is
proved on PostgreSQL (``tests/integration/domains/rag_spaces/test_document_candidates_db.py``);
here, the choice of the documents.
"""

from __future__ import annotations

import pytest

from src.core.constants import RAG_DOCUMENT_CANDIDATE_DOCUMENTS
from src.domains.rag_spaces.document_candidates import best_documents

pytestmark = pytest.mark.unit

KEEP = RAG_DOCUMENT_CANDIDATE_DOCUMENTS


def test_the_first_two_documents_of_the_admitted_passages_are_read() -> None:
    """In the order the search admitted them, nearest first: a document is counted once,
    and a third one is not read (measured: it brought less than it cost)."""
    assert best_documents(["first", "second", "first", "third"], KEEP) == ["first", "second"]


def test_no_admitted_passage_reads_no_document() -> None:
    assert best_documents([], KEEP) == []


def test_a_pool_within_one_document_reads_that_document_alone() -> None:
    assert best_documents(["only", "only", "only"], KEEP) == ["only"]


def test_a_passage_that_names_no_document_takes_no_place() -> None:
    """A passage built by hand carries no document: the next one's document is read."""
    assert best_documents([None, "first", "second"], KEEP) == ["first", "second"]


def test_asking_for_no_document_reads_none() -> None:
    assert best_documents(["first"], 0) == []
