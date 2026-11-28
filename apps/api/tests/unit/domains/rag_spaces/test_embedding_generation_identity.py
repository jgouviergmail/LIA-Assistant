"""Changing dimensions or resetting a cache cannot reuse incorrectly identified paid work."""

import asyncio
from collections.abc import Callable, Iterator

import pytest

from src.core.config import settings
from src.domains.rag_spaces import embedding
from src.domains.rag_spaces.generations import EmbeddingGeneration, configured_generation

pytestmark = pytest.mark.unit


class _Client:
    """The paid boundary returns a vector with the captured client's own dimensions."""

    def __init__(
        self, model: str, key_resolver: Callable[[], str], output_dimensionality: int
    ) -> None:
        self.model_name = model.removeprefix("models/")
        self.output_dimensionality = output_dimensionality

    async def aembed_query(self, query: str) -> list[float]:
        return [1.0] * self.output_dimensionality


@pytest.fixture(autouse=True)
def isolated_clients(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    embedding.reset_rag_embeddings()
    monkeypatch.setattr(embedding, "GeminiRetrievalEmbeddings", _Client)
    yield
    embedding.reset_rag_embeddings()


def test_a_new_dimension_gets_a_different_client(monkeypatch: pytest.MonkeyPatch) -> None:
    dimensions = settings.rag_spaces_embedding_dimensions
    first = embedding.get_rag_embeddings()
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", dimensions + 1)
    second = embedding.get_rag_embeddings()

    assert first.output_dimensionality == dimensions
    assert second.output_dimensionality == dimensions + 1
    assert first is not second


async def test_query_cache_includes_the_dimension(monkeypatch: pytest.MonkeyPatch) -> None:
    dimensions = settings.rag_spaces_embedding_dimensions
    first = await embedding.embed_rag_query_cached("Synthetic cache identity")
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", dimensions + 1)
    second = await embedding.embed_rag_query_cached("Synthetic cache identity")

    assert len(first) == dimensions
    assert len(second) == dimensions + 1


async def test_reset_does_not_allow_old_work_to_repopulate_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()
    release = asyncio.Event()
    identity = configured_generation()

    class WaitingClient:
        async def aembed_query(self, query: str) -> list[float]:
            started.set()
            await release.wait()
            return [1.0] * identity.dimensions

    def client(generation: EmbeddingGeneration | None = None) -> WaitingClient:
        return WaitingClient()

    monkeypatch.setattr(embedding, "get_rag_embeddings", client)
    task = asyncio.create_task(embedding.embed_rag_query_cached("Synthetic reset identity"))
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        embedding.reset_rag_embeddings()
    finally:
        release.set()
        result = await task

    assert len(result) == identity.dimensions
    assert not embedding._query_cache
    assert not embedding._query_inflight
