"""
Perplexity API client.

Provides access to Perplexity AI for web search and question answering with sources,
through the vendor's Agent API (``POST /v1/agent``).

The client was written against the Sonar chat-completions API. The vendor ended its
support on 2026-09-27 — synchronous requests are still served, reformulated towards the
Agent API model by model — and the migration guide was read on 2026-12-24 (ADR-108,
amendment of that day):

- an EFFORT LEVEL replaces the Sonar model id, which the Agent API refuses;
- the question is an input message, and so is a caller's system prompt (the top-level
  ``instructions`` would replace the effort level's own, and with them the answer's
  numbered source markers — measured); the recency filter is a ``filters`` entry of the
  ``web_search`` tool;
- the answer comes back as typed ``output`` items: ``message`` items carry its text,
  ``search_results`` items its sources. A ``[n]`` marker of the text names the result
  whose ``id`` is ``n``;
- there is no field for related questions any more: none is asked, none is handed back.

API Reference:
- https://docs.perplexity.ai/docs/agent-api/migrate-from-sonar/overview

Authentication:
- API Key based (Bearer token)
- Get key from: https://www.perplexity.ai/settings/api

Built on BaseAPIKeyClient (F4 migration): Redis-backed rate limiting with
local fallback, circuit breaker, retry with backoff, connection pooling.
The public contract is unchanged: methods RAISE on errors (callers catch
broadly) and the search/ask result shapes are preserved.
"""

import re
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import PERPLEXITY_SEARCH_EFFORT_DEFAULT
from src.core.exceptions import ExternalServiceError
from src.domains.connectors.clients.base_api_key_client import BaseAPIKeyClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials

logger = structlog.get_logger(__name__)

# Note: Cache TTL centralized in src.core.constants.PERPLEXITY_SEARCH_CACHE_TTL

#: The Agent API's route (``v1/responses`` is the same endpoint).
_AGENT_ROUTE: Final = "v1/agent"
#: The status of a run whose answer may be read.
_COMPLETED: Final = "completed"
#: A numbered source marker of an answer (« … rose in 2025[3]. »).
_MARKER: Final = re.compile(r"\[(\d{1,4})\]")


@dataclass(frozen=True, slots=True)
class _Answer:
    """What a completed run says.

    Attributes:
        text: The answer, every text part of every message in order.
        sources: The pages the run's searches listed, in the order of their ids, each once.
        model: The model the vendor says it ran; empty when it does not say.
    """

    text: str
    sources: list[dict[str, Any]]
    model: str

    @property
    def urls(self) -> list[str]:
        """The sources' addresses: the n-th is the one a ``[n]`` marker names."""
        return [str(source["url"]) for source in self.sources]


def _items(response: dict[str, Any]) -> list[dict[str, Any]]:
    """The typed items of a response's ``output``; what is no object is no item."""
    output = response.get("output")
    return [item for item in output if isinstance(item, dict)] if isinstance(output, list) else []


def _text_of(items: list[dict[str, Any]]) -> str:
    """The answer's words: the text parts of the ``message`` items, nothing else."""
    return "".join(
        str(part.get("text") or "")
        for item in items
        if item.get("type") == "message"
        for part in item.get("content") or []
        if isinstance(part, dict) and part.get("type") == "output_text"
    )


def _place(source: dict[str, Any]) -> tuple[int, int]:
    """Where a source stands: by its id; one that states none keeps its place, after."""
    listed = source.get("id")
    return (0, listed) if isinstance(listed, int) else (1, 0)


def _sources_of(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The pages every search of the run listed, in the order of their ids, each once.

    A run may search more than once and list a page again: a source is one result id —
    or one address, for an entry that states no id. An entry that is no object or names
    no page is nobody's source.
    """
    listed = [
        entry
        for item in items
        if item.get("type") == "search_results"
        for entry in item.get("results") or []
        if isinstance(entry, dict) and entry.get("url")
    ]
    kept: dict[object, dict[str, Any]] = {}
    for entry in sorted(listed, key=_place):
        named = entry.get("id")
        kept.setdefault(named if isinstance(named, int) else str(entry["url"]), entry)
    return list(kept.values())


def _renumbered(text: str, sources: list[dict[str, Any]]) -> str:
    """The answer's words, each ``[n]`` marker naming the n-th source handed back.

    A marker names a result's ``id``, and a reader links it to the source at that PLACE.
    The two are the same while the ids run from 1, as every response measured lists them:
    the words are then left untouched. Once a result is left out in between, or the ids run
    otherwise, a marker takes the place of its source, and one whose source is not handed
    back goes: at its number it would name another page.
    """
    places = {
        source["id"]: place
        for place, source in enumerate(sources, 1)
        if isinstance(source.get("id"), int)
    }
    if not places or list(places) == list(range(1, len(sources) + 1)):
        return text
    return _MARKER.sub(
        lambda marker: f"[{places[named]}]" if (named := int(marker[1])) in places else "", text
    )


def _answer_of(response: dict[str, Any]) -> _Answer:
    """Read a response as an answer.

    Raises:
        ExternalServiceError: The vendor did not complete the run. A failed, cut or
            still running one is never read as what was found.
    """
    status = response.get("status")
    if status is not None and status != _COMPLETED:
        raise ExternalServiceError(
            service_name=ConnectorType.PERPLEXITY.value,
            detail=f"Perplexity did not complete the request (status: {status})",
        )
    items = _items(response)
    sources = _sources_of(items)
    words = _renumbered(_text_of(items), sources)
    return _Answer(words, sources, str(response.get("model") or ""))


class PerplexityClient(BaseAPIKeyClient):
    """
    Client for Perplexity API.

    Provides access to:
    - Web search with AI synthesis
    - Question answering with citations
    - Real-time information retrieval

    Example:
        >>> client = PerplexityClient(api_key="pplx-...")
        >>> result = await client.search("What is the latest news about AI?")
        >>> print(result["answer"])
    """

    connector_type = ConnectorType.PERPLEXITY
    api_base_url = "https://api.perplexity.ai"

    # Bearer token auth (base defaults: Authorization / Bearer / header)

    def __init__(
        self,
        api_key: str,
        user_id: UUID | None = None,
        effort: str = PERPLEXITY_SEARCH_EFFORT_DEFAULT,
        rate_limit_per_second: float | None = None,
    ) -> None:
        """
        Initialize Perplexity client.

        Args:
            api_key: Perplexity API key (starts with pplx-)
            user_id: Optional user ID for logging and rate-limit scoping
            effort: The depth a request runs at, an effort level of the Agent API
                (``PERPLEXITY_EFFORT_LEVELS``)
            rate_limit_per_second: Max requests per second (None = use settings)
        """
        effective_rate_limit = (
            rate_limit_per_second
            if rate_limit_per_second is not None
            else settings.client_rate_limit_perplexity_per_second
        )
        super().__init__(
            user_id=user_id,
            credentials=APIKeyCredentials(api_key=api_key),
            rate_limit_per_second=effective_rate_limit,
        )
        self.api_key = api_key
        self.effort = effort

    def _get_http_timeout(self) -> float:
        """Perplexity has a dedicated (LLM-latency) timeout setting."""
        return float(settings.http_timeout_perplexity)

    def _request(self, words: str, system_prompt: str | None) -> dict[str, Any]:
        """The body every request shares: the depth, the person's words, their context.

        The caller's context goes in as a system MESSAGE, never as the top-level
        ``instructions``: those replace the effort level's own, and the answer then loses
        the numbered markers that tie its claims to its sources (measured on the real API
        on 2026-12-24 — none with ``instructions``, present with a system message).
        """
        items = [{"type": "message", "role": "user", "content": words}]
        if system_prompt:
            items.insert(0, {"type": "message", "role": "system", "content": system_prompt})
        return {"effort": self.effort, "input": items}

    # =========================================================================
    # SEARCH OPERATIONS
    # =========================================================================

    async def search(
        self,
        query: str,
        search_recency_filter: str | None = None,
        return_citations: bool = True,
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        """
        Perform a web search with AI synthesis.

        Args:
            query: Search query or question
            search_recency_filter: Filter results by recency
                - "day": Last 24 hours
                - "week": Last 7 days
                - "month": Last 30 days
                - "year": Last 365 days
                - None: No filter (default)
            return_citations: Hand the sources' addresses back (default: True). The vendor
                lists its sources whatever is asked: a caller that wants none gets none.
            system_prompt: Optional system prompt for context (e.g. datetime)

        Returns:
            Dict with:
                - answer: Synthesized answer text
                - citations: The sources' addresses, the n-th being the one a ``[n]``
                  marker of the answer names (empty when ``return_citations`` is False)
                - search_results: The pages the search listed (title, url, date as the
                  API gives them), in the same order
                - query: The query, as given
                - model: The model the vendor says it ran

        Raises:
            ExternalServiceError: The vendor answered with a run it did not complete.

        Example:
            >>> result = await client.search("Latest developments in AI safety")
            >>> print(result["answer"])
            >>> print(result["citations"])
        """
        payload = self._request(query, system_prompt)
        if search_recency_filter:
            # Search controls live on the tool; an effort level searches the web by itself.
            payload["tools"] = [
                {"type": "web_search", "filters": {"search_recency_filter": search_recency_filter}}
            ]

        answer = _answer_of(await self._make_request("POST", _AGENT_ROUTE, json_data=payload))
        citations = answer.urls if return_citations else []

        logger.info(
            "perplexity_search_completed",
            user_id=str(self.user_id) if self.user_id else None,
            query_length=len(query),
            answer_length=len(answer.text),
            citations_count=len(citations),
        )

        return {
            "answer": answer.text,
            "citations": citations,
            "search_results": answer.sources,
            "query": query,
            "model": answer.model,
        }

    async def ask(
        self,
        question: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """
        Ask a question with optional system context.

        Similar to search but allows custom system prompts for
        specialized use cases.

        Args:
            question: Question to answer
            system_prompt: Optional system prompt for context
            temperature: Response randomness (0.0-1.0, default: 0.2). Sent as asked; whether
                it has an effect depends on the model the effort level runs.

        Returns:
            Dict with answer, citations, question and model

        Raises:
            ExternalServiceError: The vendor answered with a run it did not complete.

        Example:
            >>> result = await client.ask(
            ...     "What are the best practices for Python async?",
            ...     system_prompt="You are an expert Python developer."
            ... )
        """
        payload = self._request(question, system_prompt)
        payload["temperature"] = temperature

        answer = _answer_of(await self._make_request("POST", _AGENT_ROUTE, json_data=payload))

        logger.info(
            "perplexity_ask_completed",
            user_id=str(self.user_id) if self.user_id else None,
            question_length=len(question),
        )

        return {
            "answer": answer.text,
            "citations": answer.urls,
            "question": question,
            "model": answer.model,
        }
