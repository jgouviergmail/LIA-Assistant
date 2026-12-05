"""The observer sees the limits actually used, even if settings change during a read."""

from uuid import uuid4

import pytest

from src.domains.rag_spaces.retrieval import retrieve_rag_context
from tests.helpers.debug_observation import observing
from tests.unit.domains.rag_spaces.retrieval_harness import (
    FakeChunk,
    retrieval_settings,
    retrieval_stack,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("visible", [False, True])
@pytest.mark.parametrize("found", [False, True])
async def test_observed_bounds_are_the_search_arguments_not_current_settings(
    visible: bool, found: bool
) -> None:
    with observing() as probe, retrieval_settings(min_score=0.4, limit=3) as settings:
        probe.visible = visible
        with retrieval_stack(
            [FakeChunk("Same fact", 0.9)] if found else [], space_id=uuid4()
        ) as stack:
            returned = stack["chunk_repo"].search_by_similarity.return_value

            async def search(**kwargs: object) -> object:
                settings.rag_spaces_retrieval_min_score = 0.95
                settings.rag_spaces_retrieval_limit = 1
                return returned

            stack["chunk_repo"].search_by_similarity.side_effect = search
            result = await retrieve_rag_context(user_id=uuid4(), query="query", run_id="run")
        assert result is not None
        assert [c.content for c in result.chunks] == (["Same fact"] if found else [])
        if visible:
            facts = next(e.data for e in probe.events if e.phase == "rag_retrieval")
            assert facts["min_score"] == 0.4 and facts["max_results"] == 3
            assert facts["chunks_returned"] == int(found)
        else:
            assert probe.events == []
