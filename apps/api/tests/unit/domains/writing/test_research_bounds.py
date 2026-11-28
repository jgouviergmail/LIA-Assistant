"""A lookup is bounded in time and in what the model reads of each result."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.core.constants import WRITING_RESEARCH_EXCERPT_CHARS, WRITING_RESEARCH_TIMEOUT_SECONDS
from src.domains.tool_assists.door import AssistRun
from src.domains.writing import research
from src.domains.writing.assist_schemas import AssistCommand
from src.domains.writing.research import collect_writing_sources

pytestmark = pytest.mark.unit


async def _enabled(_capability: object) -> bool:
    return True


def _command(**fields: object) -> AssistCommand:
    return AssistCommand(command_id=uuid4(), expected_revision=1, operation="verify", **fields)


async def test_each_result_and_the_lookup_itself_stop_at_the_research_excerpt_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    long_text = "x" * (WRITING_RESEARCH_EXCERPT_CHARS * 2)
    asked: list[str] = []

    async def spaces(_owner: object, query: str, **_kwargs: object) -> SimpleNamespace:
        asked.append(query)
        chunk = SimpleNamespace(space_name="Space", original_filename="file.md", content=long_text)
        return SimpleNamespace(chunks=[chunk])

    async def web(_run: object, _query: str) -> SimpleNamespace:
        source = SimpleNamespace(title="Page", url="https://example.org/page", excerpt=long_text)
        return SimpleNamespace(sources=[source], provider="searxng")

    monkeypatch.setattr(research, "is_capability_enabled", _enabled)
    monkeypatch.setattr(research, "retrieve_rag_context", spaces)
    monkeypatch.setattr(research, "search_explicit_query", web)

    result = await collect_writing_sources(
        uuid4(),
        "writer-test",
        "fr",
        _command(use_web=True, research_query="public transport"),
        passage=long_text,
    )

    assert [item.source.key for item in result.evidence] == ["web1", "space1"]
    assert [len(item.excerpt) for item in result.evidence] == [WRITING_RESEARCH_EXCERPT_CHARS] * 2
    # With no instruction, the passage is the query, cut at the same bound.
    assert [len(query) for query in asked] == [WRITING_RESEARCH_EXCERPT_CHARS]


async def test_a_lookup_that_outlasts_its_bound_is_said_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The shipped bound is a wait of seconds: the test shortens the constant the module reads.
    assert WRITING_RESEARCH_TIMEOUT_SECONDS > 0
    monkeypatch.setattr(research, "WRITING_RESEARCH_TIMEOUT_SECONDS", 0.01)

    async def stalled(*_args: object, **_kwargs: object) -> None:
        await asyncio.Event().wait()

    async def stalled_search(run: AssistRun, _query: str) -> None:
        # As the Tools' door does: it names the provider it reads, then waits on it.
        async with run.reading("searxng"):
            await asyncio.Event().wait()

    monkeypatch.setattr(research, "is_capability_enabled", _enabled)
    monkeypatch.setattr(research, "retrieve_rag_context", stalled)
    monkeypatch.setattr(research, "search_explicit_query", stalled_search)

    result = await collect_writing_sources(
        uuid4(),
        "writer-test",
        "fr",
        _command(instructions="Public transport", use_web=True, research_query="public transport"),
    )

    assert (result.status.web, result.status.knowledge) == ("unavailable", "unavailable")
    # Each read that was opened and did not answer is filed as failed, the web's under the
    # provider that was asked (a search that never reached one files nothing: test_research).
    assert result.evidence == () and result.failed == ("searxng", "knowledge")
    assert result.opened == result.failed
