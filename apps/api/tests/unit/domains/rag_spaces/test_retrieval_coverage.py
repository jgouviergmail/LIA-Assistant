"""A search states what its result covers, where the result is built.

``coverage.py`` counts and words the coverage; this is its wiring in the search: the sizes are
read in the search's own snapshot, the coverage is the SERVED result's (after the limit and
the budget), and neither the passages a budget keeps nor the application's own knowledge base
change.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.constants import RAG_SEMANTIC_POOL_FACTOR
from src.core.token_budget import count_external_tokens
from src.domains.agents.tools.text_window import read_window_budget
from src.domains.rag_spaces.retrieval import retrieve_rag_context
from src.domains.rag_spaces.retrieved_context import RAGContext
from tests.unit.domains.rag_spaces.retrieval_harness import (
    FakeChunk,
    retrieval_settings,
    retrieval_stack,
)

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


def _corpus(count: int) -> list[FakeChunk]:
    return [
        FakeChunk(f"Passage {index} of the corpus.", 0.9 - index / 100) for index in range(count)
    ]


async def test_a_search_says_what_it_shows_of_what_matched_and_of_what_its_space_holds() -> None:
    with (
        retrieval_settings(min_score=0.5, limit=5),
        retrieval_stack(
            _corpus(8),
            space_id=uuid4(),
            space_name="Club",
            document_parts=9,
            space_documents=13,
            space_passages=138,
        ),
    ):
        context = await retrieve_rag_context(uuid4(), "question")

    assert context is not None and context.coverage is not None
    coverage = context.coverage
    assert (coverage.shown, coverage.matched, coverage.more_may_match) == (5, 8, False)
    (space,) = coverage.spaces
    assert (space.name, space.documents_shown, space.documents, space.passages) == (
        "Club",
        5,
        13,
        138,
    )
    lines = context.to_prompt_context().splitlines()
    # Each passage says its place under its source; the block ends on its coverage.
    assert lines[lines.index("Source: doc.txt") + 1] == "Part 1 of 9 of this document"
    assert lines[-1].startswith("Coverage of this result: 5 passages shown out of 8 that matched")
    assert 'of the 13 documents of the space "Club" (138 passages in all)' in lines[-1]
    assert lines[-1].endswith("of a document made of several parts.")


async def test_a_search_that_filled_its_pool_says_at_least() -> None:
    limit = 2
    with (
        retrieval_settings(min_score=0.5, limit=limit),
        retrieval_stack(_corpus(limit * RAG_SEMANTIC_POOL_FACTOR), space_id=uuid4()),
    ):
        context = await retrieve_rag_context(uuid4(), "question")

    assert context is not None and context.coverage is not None
    assert context.coverage.more_may_match is True
    assert "out of at least 6 that matched" in context.to_prompt_context()


async def test_a_search_that_did_not_fill_its_pool_gives_an_exact_count() -> None:
    limit = 2
    with (
        retrieval_settings(min_score=0.5, limit=limit),
        retrieval_stack(_corpus(limit * RAG_SEMANTIC_POOL_FACTOR - 1), space_id=uuid4()),
    ):
        context = await retrieve_rag_context(uuid4(), "question")

    assert context is not None and context.coverage is not None
    assert (context.coverage.matched, context.coverage.more_may_match) == (5, False)


async def test_the_budget_keeps_the_passages_it_kept_before_the_coverage_was_said() -> None:
    # What the block adds (a place per passage, its closing line) is no part of the budget
    # that chooses the passages: a precise question is served the same passages as before.
    corpus = [
        FakeChunk("Un passage assez long pour compter. " * 12, 0.9 - i / 100) for i in range(6)
    ]
    served_before = 2
    with retrieval_settings(min_score=0.5, limit=5), retrieval_stack(corpus, space_id=uuid4()):
        whole = await retrieve_rag_context(uuid4(), "question", max_context_tokens=100_000)
    assert whole is not None
    budget = count_external_tokens(
        RAGContext(chunks=whole.chunks[:served_before]).to_prompt_context()
    )

    with retrieval_settings(min_score=0.5, limit=5), retrieval_stack(corpus, space_id=uuid4()):
        context = await retrieve_rag_context(uuid4(), "question", max_context_tokens=budget)

    assert context is not None and context.coverage is not None
    assert [chunk.content for chunk in context.chunks] == [c.content for c in corpus[:2]]
    assert (context.coverage.shown, context.coverage.matched) == (2, 6)
    assert count_external_tokens(context.to_prompt_context()) > budget


async def test_ten_passages_asked_are_ten_served_under_a_tool_result_s_budget() -> None:
    # The measured defect (2026-12-23, 19 searches): the tool asked ten excerpts and got six
    # to nine, cut in silence by the budget of the block a message is given unasked.
    corpus = [
        FakeChunk("Une ligne de fiche assez longue. " * 28, 0.95 - i / 100) for i in range(12)
    ]
    with retrieval_settings(min_score=0.5, limit=5), retrieval_stack(corpus, space_id=uuid4()):
        cut = await retrieve_rag_context(uuid4(), "question", limit=10)
    with retrieval_settings(min_score=0.5, limit=5), retrieval_stack(corpus, space_id=uuid4()):
        whole = await retrieve_rag_context(
            uuid4(), "question", limit=10, max_context_tokens=read_window_budget()
        )

    assert cut is not None and whole is not None
    assert cut.coverage is not None and whole.coverage is not None
    # Under the block's budget the cut is now SAID; under a tool result's, nothing is cut.
    assert len(cut.chunks) < 10 and cut.coverage.shown == len(cut.chunks)
    assert (len(whole.chunks), whole.coverage.shown, whole.coverage.matched) == (10, 10, 12)


async def test_the_sizes_are_read_once_in_the_search_s_own_session_for_its_account() -> None:
    account = uuid4()
    with (
        retrieval_settings(min_score=0.5, limit=5),
        retrieval_stack(_corpus(3), space_id=uuid4()) as doubles,
    ):
        await retrieve_rag_context(account, "question")

    doubles["sizes"].assert_awaited_once()
    session, owner, candidates = doubles["sizes"].await_args.args
    assert session is doubles["session"]
    assert owner == account
    assert len(list(candidates)) == 3


async def test_sizes_that_could_not_be_read_leave_what_the_search_itself_counted() -> None:
    with (
        retrieval_settings(min_score=0.5, limit=5),
        retrieval_stack(_corpus(8), space_id=uuid4(), sizes_known=False),
    ):
        context = await retrieve_rag_context(uuid4(), "question")

    assert context is not None and context.coverage is not None
    assert (context.coverage.shown, context.coverage.matched) == (5, 8)
    assert (context.coverage.spaces, context.coverage.sample) == ((), True)
    lines = context.to_prompt_context().splitlines()
    assert not any(line.startswith("Part ") for line in lines)
    assert lines[-1].startswith("Coverage of this result: 5 passages shown out of 8")


async def test_the_application_s_own_knowledge_states_no_coverage() -> None:
    with (
        retrieval_settings(min_score=0.5, limit=5),
        retrieval_stack(_corpus(3), space_id=uuid4(), system=True) as doubles,
    ):
        context = await retrieve_rag_context(None, "question", system_only=True)

    assert context is not None and context.coverage is None
    doubles["sizes"].assert_not_awaited()
    assert "Coverage" not in context.to_prompt_context()


async def test_a_search_that_finds_nothing_says_nothing() -> None:
    with (
        retrieval_settings(min_score=0.95, limit=5),
        retrieval_stack(_corpus(3), space_id=uuid4()),
    ):
        context = await retrieve_rag_context(uuid4(), "question")

    assert context is not None and context.chunks == []
    assert context.coverage is not None and context.coverage.partial is False
    assert context.to_prompt_context() == ""


async def test_a_result_cut_to_a_budget_drops_the_coverage_counted_on_what_it_held() -> None:
    # A coverage belongs to the passages it was counted on: kept through a cut, it would
    # say « 5 shown » over two passages.
    with retrieval_settings(min_score=0.5, limit=5), retrieval_stack(_corpus(5), space_id=uuid4()):
        whole = await retrieve_rag_context(uuid4(), "question")
    assert whole is not None and whole.coverage is not None and whole.coverage.shown == 5
    budget = count_external_tokens(RAGContext(chunks=whole.chunks[:2]).to_prompt_context())

    cut = whole.truncate_to_token_budget(budget)

    assert len(cut.chunks) == 2
    assert cut.coverage is None
    assert "Coverage" not in cut.to_prompt_context()
