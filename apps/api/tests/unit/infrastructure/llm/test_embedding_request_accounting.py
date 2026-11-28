"""Each actual provider request owns its quota check, retry and known bill."""

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from google.genai.errors import ServerError
from langchain_google_genai._common import GoogleGenerativeAIError

from src.core.config import settings
from src.core.context import current_tracker
from src.core.exceptions import UsageLimitExceededError
from src.domains.chat.service import TrackingContext
from src.infrastructure.llm import embedding_context, gemini_embeddings
from src.infrastructure.rate_limiting.slot_waiter import SlotOutcome
from tests.helpers.embedding_transport import EmbeddingTransport, embedding_client

pytestmark = pytest.mark.unit


@pytest.fixture
def accounting(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[AsyncMock, AsyncMock]]:
    """Observe the policy and accounting seams; native ledger tests verify their effects."""
    bill, guard = AsyncMock(), AsyncMock()
    token = current_tracker.set(None)
    previous = embedding_context.get_embedding_context()
    embedding_context.restore_embedding_context(None)
    monkeypatch.setattr(embedding_context, "persist_embedding_tokens", bill)
    monkeypatch.setattr(gemini_embeddings, "enforce_usage_limit", guard, raising=False)
    monkeypatch.setattr(
        gemini_embeddings, "wait_for_slot", AsyncMock(return_value=SlotOutcome.ACQUIRED)
    )
    monkeypatch.setattr(settings, "embedding_retry_backoff_factor", 0.0)
    try:
        yield bill, guard
    finally:
        embedding_context.restore_embedding_context(previous)
        current_tracker.reset(token)


def _long_texts() -> list[str]:
    """Below the text-count cap but above the SDK's aggregate token bound."""
    return ["word " * (1000 + index) for index in range(18)]


@pytest.mark.parametrize("outcome", ["permanent", "cancel", "retry"])
async def test_successful_subrequests_are_billed_and_never_replayed(
    accounting: tuple[AsyncMock, AsyncMock], outcome: str
) -> None:
    bill, guard = accounting
    failure: BaseException = (
        asyncio.CancelledError()
        if outcome == "cancel"
        else (
            ServerError(503, {"error": {"message": "synthetic refusal"}})
            if outcome == "retry"
            else ValueError("synthetic permanent refusal")
        )
    )
    transport = EmbeddingTransport(failures={2: failure})
    client = embedding_client(transport)
    texts = _long_texts()
    if outcome == "retry":
        vectors = await client.aembed_documents(texts)
        assert [vector[0] for vector in vectors] == [float(len(text)) for text in texts]
        assert [text for batch in transport.succeeded for text in batch] == texts
        assert transport.requests[1] == transport.requests[2]
        assert transport.requests.count(transport.requests[0]) == 1
    else:
        with pytest.raises(
            asyncio.CancelledError if outcome == "cancel" else GoogleGenerativeAIError
        ):
            await client.aembed_documents(texts)
        assert len(transport.requests) == 2 and len(transport.succeeded) == 1
    assert bill.await_count == len(transport.succeeded)
    assert guard.await_count == len(transport.requests)
    assert all(call.kwargs["started_at"] > 0 for call in bill.await_args_list)


@pytest.mark.parametrize(
    "texts",
    [
        [],
        ["short"],
        ["français", "中文", "italiano", "español", "deutsch"],
        [str(i) for i in range(101)],
        _long_texts(),
    ],
)
async def test_one_tracked_attempt_sends_exactly_one_sdk_request(
    accounting: tuple[AsyncMock, AsyncMock], texts: list[str]
) -> None:
    bill, guard = accounting
    transport = EmbeddingTransport()
    vectors = await embedding_client(transport).aembed_documents(texts)
    assert [text for batch in transport.requests for text in batch] == texts
    assert [vector[0] for vector in vectors] == [float(len(text)) for text in texts]
    assert bill.await_count == guard.await_count == len(transport.requests)


@pytest.mark.parametrize("tracked", [False, True])
async def test_budget_refusal_between_subrequests_is_not_a_provider_retry(
    accounting: tuple[AsyncMock, AsyncMock], tracked: bool
) -> None:
    bill, guard = accounting
    owner = uuid4()
    embedding_context.set_embedding_context(str(uuid4() if tracked else owner), "synthetic-scope")
    tracker = TrackingContext("synthetic-request-boundary", owner, "synthetic-scope", None)
    token = current_tracker.set(tracker if tracked else None)
    guard.side_effect = [None, UsageLimitExceededError("instance_budget")]
    transport = EmbeddingTransport()
    try:
        with pytest.raises(UsageLimitExceededError):
            await embedding_client(transport).aembed_documents(_long_texts())
        assert len(transport.requests) == bill.await_count == 1
        assert guard.await_count == 2
        assert {str(call.args[0]) for call in guard.await_args_list} == {str(owner)}
    finally:
        current_tracker.reset(token)
