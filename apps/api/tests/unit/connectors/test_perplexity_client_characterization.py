"""
Characterization tests for PerplexityClient (public contract).

The client speaks the vendor's Agent API (``POST /v1/agent``) since 2026-12-24: the Sonar
chat-completions API it was written against lost its support on 2026-09-27 (vendor's
migration guide). What is pinned here is what callers and the vendor each rely on:

- the request: an effort level in place of a Sonar model id, the question and the caller's
  context as input messages, the recency filter on the ``web_search`` tool, and none of the
  Sonar-only fields;
- the result handed to callers, unchanged in shape: answer, citations, search results,
  query, model — the sources read from the typed ``output`` items, a ``[n]`` marker of the
  answer naming the n-th citation;
- the error contract: this client RAISES (401 mentions the API key, 429 is retried, a
  persistent network error raises after retries), and a response the vendor did not
  complete is no answer.
"""

import json
from uuid import uuid4

import httpx
import pytest

from src.core.constants import PERPLEXITY_SEARCH_EFFORT_DEFAULT
from src.domains.connectors.clients.perplexity_client import PerplexityClient
from tests.unit.connectors.characterization_harness import transport_patches

API_KEY = "pplx-test-key-1234567890"

#: The two sources of the answer below, listed by the vendor out of their citation order.
SOURCE_A = {
    "id": 1,
    "url": "https://example.com/a",
    "title": "A",
    "snippet": "First source.",
    "date": "2026-09-26",
    "last_updated": "2026-09-27",
    "source": "web",
}
SOURCE_B = {
    "id": 2,
    "url": "https://example.com/b",
    "title": "B",
    "snippet": "Second source.",
    "date": "2026-09-27",
    "last_updated": "2026-09-28",
    "source": "web",
}
AGENT_RESPONSE = {
    "id": "resp_1",
    "object": "response",
    "status": "completed",
    "model": "vendor/the-model-the-effort-ran",
    "output": [
        {"type": "search_results", "queries": ["latest AI news"], "results": [SOURCE_B, SOURCE_A]},
        {
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [
                {"type": "output_text", "text": "AI is progressing[1].", "annotations": []}
            ],
        },
    ],
}


def _answering(body: dict[str, object], captured: list[httpx.Request] | None = None):
    """A transport that answers every request with ``body`` and keeps what it was sent."""

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(200, json=body)

    return transport_patches(handler)


@pytest.fixture(autouse=True)
def _fresh_circuit_breaker():
    """Isolate the process-global circuit-breaker registry between tests."""
    from src.infrastructure.resilience.circuit_breaker import CircuitBreakerRegistry

    CircuitBreakerRegistry.clear()
    yield
    CircuitBreakerRegistry.clear()


@pytest.fixture
def client():
    """Perplexity client with a high rate limit (no throttling in tests)."""
    return PerplexityClient(api_key=API_KEY, user_id=uuid4(), rate_limit_per_second=1000)


class TestSearchRequest:
    async def test_search_posts_an_agent_request(self, client):
        """search() POSTs to /v1/agent: an effort level, an input message, the tool's filter."""
        captured: list[httpx.Request] = []
        p1, p2 = _answering(AGENT_RESPONSE, captured)
        with p1, p2:
            await client.search(
                "latest AI news",
                search_recency_filter="week",
                system_prompt="Current date: 2026-07-07",
            )
            await client.close()

        req = captured[0]
        assert (req.method, req.url.path) == ("POST", "/v1/agent")
        assert req.headers["Authorization"] == f"Bearer {API_KEY}"
        assert json.loads(req.content) == {
            "effort": PERPLEXITY_SEARCH_EFFORT_DEFAULT,
            "input": [
                {"type": "message", "role": "system", "content": "Current date: 2026-07-07"},
                {"type": "message", "role": "user", "content": "latest AI news"},
            ],
            "tools": [{"type": "web_search", "filters": {"search_recency_filter": "week"}}],
        }

    async def test_the_caller_s_context_never_replaces_the_vendor_s_own_instructions(self, client):
        """Measured on the real API (2026-12-24, three requests): sent as the top-level
        ``instructions``, a caller's context REPLACES the effort level's own, and the answer
        comes back with none of its numbered source markers; sent as a system message, it
        keeps them, each naming a source."""
        captured: list[httpx.Request] = []
        p1, p2 = _answering(AGENT_RESPONSE, captured)
        with p1, p2:
            await client.search("q", system_prompt="Current date: 2026-07-07")
            await client.ask("q", system_prompt="Be brief.")
            await client.close()

        for request in captured:
            assert "instructions" not in json.loads(request.content)

    async def test_a_plain_search_sends_the_question_and_nothing_else(self, client):
        """No filter, no system prompt: the effort level's own search runs, unconfigured."""
        captured: list[httpx.Request] = []
        p1, p2 = _answering(AGENT_RESPONSE, captured)
        with p1, p2:
            await client.search("q")
            await client.close()

        assert json.loads(captured[0].content) == {
            "effort": PERPLEXITY_SEARCH_EFFORT_DEFAULT,
            "input": [{"type": "message", "role": "user", "content": "q"}],
        }

    async def test_no_sonar_field_is_sent_any_more(self, client):
        """The Agent API refuses a Sonar model id and reads none of the Sonar-only flags."""
        captured: list[httpx.Request] = []
        p1, p2 = _answering(AGENT_RESPONSE, captured)
        with p1, p2:
            await client.search("q", search_recency_filter="day", system_prompt="s")
            await client.close()

        sent = json.loads(captured[0].content)
        assert not {"model", "messages", "return_citations", "return_related_questions"} & set(sent)
        assert "search_recency_filter" not in sent  # it lives on the tool

    async def test_the_client_runs_the_effort_it_was_given(self):
        captured: list[httpx.Request] = []
        deeper = PerplexityClient(
            api_key=API_KEY, user_id=uuid4(), effort="low", rate_limit_per_second=1000
        )
        p1, p2 = _answering(AGENT_RESPONSE, captured)
        with p1, p2:
            await deeper.search("q")
            await deeper.close()

        assert json.loads(captured[0].content)["effort"] == "low"


class TestSearchResult:
    async def test_search_hands_back_the_answer_and_its_sources(self, client):
        """A ``[n]`` marker of the answer names the n-th citation: sources come back in the
        order of their ids, whatever order the vendor listed them in."""
        p1, p2 = _answering(AGENT_RESPONSE)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result == {
            "answer": "AI is progressing[1].",
            "citations": ["https://example.com/a", "https://example.com/b"],
            "search_results": [SOURCE_A, SOURCE_B],
            "query": "q",
            "model": "vendor/the-model-the-effort-ran",
        }

    async def test_the_sources_of_several_searches_are_read_together(self, client):
        """An answer may search more than once: every ``search_results`` item is read."""
        later = {"id": 3, "url": "https://example.com/c", "title": "C", "source": "web"}
        body = {
            **AGENT_RESPONSE,
            "output": [
                AGENT_RESPONSE["output"][0],
                {"type": "search_results", "queries": ["more"], "results": [later]},
                AGENT_RESPONSE["output"][1],
            ],
        }
        p1, p2 = _answering(body)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result["citations"] == [
            "https://example.com/a",
            "https://example.com/b",
            "https://example.com/c",
        ]
        assert result["search_results"] == [SOURCE_A, SOURCE_B, later]

    async def test_a_source_listed_twice_is_cited_once(self, client):
        again = {"type": "search_results", "queries": ["again"], "results": [SOURCE_A]}
        body = {**AGENT_RESPONSE, "output": [again, *AGENT_RESPONSE["output"]]}
        p1, p2 = _answering(body)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result["citations"] == ["https://example.com/a", "https://example.com/b"]

    async def test_an_entry_that_names_no_page_is_left_out(self, client):
        """An entry that is no object, or holds no address, is nobody's source."""
        listed = {
            "type": "search_results",
            "results": [SOURCE_A, "not an object", {"id": 2, "title": "no address"}],
        }
        body = {**AGENT_RESPONSE, "output": [listed, AGENT_RESPONSE["output"][1]]}
        p1, p2 = _answering(body)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result["search_results"] == [SOURCE_A]
        assert result["citations"] == ["https://example.com/a"]

    @pytest.mark.parametrize(
        ("listed", "written", "expected", "addresses"),
        [
            pytest.param(
                [(1, "a"), (2, None), (3, "c")],
                "One[1]. Two[2]. Three[3][1].",
                "One[1]. Two. Three[2][1].",
                ["a", "c"],
                id="a source left out never shifts the next ones",
            ),
            pytest.param(
                [(5, "e"), (4, "d")],
                "Four[4], five[5].",
                "Four[1], five[2].",
                ["d", "e"],
                id="ids that do not run from 1",
            ),
            pytest.param(
                [(1, "a"), (None, "x")],
                "One[1]. Two[2].",
                "One[1]. Two.",
                ["a", "x"],
                id="a marker never names a source listed without an id",
            ),
            pytest.param(
                [(1, "a"), (2, "b")],
                "One[1], two[2], and a list[0] of [2025] things[9].",
                "One[1], two[2], and a list[0] of [2025] things[9].",
                ["a", "b"],
                id="ids that run from 1 leave the words untouched",
            ),
            pytest.param(
                [(None, "x"), (None, "y")],
                "One[1], two[2].",
                "One[1], two[2].",
                ["x", "y"],
                id="a listing with no id at all keeps its order and the words",
            ),
        ],
    )
    async def test_a_marker_names_the_source_handed_back_at_its_place(
        self, client, listed, written, expected, addresses
    ):
        """The card links ``[n]`` to the n-th address: a wrong page is worse than none."""
        results = [
            {
                **({} if number is None else {"id": number}),
                **({} if page is None else {"url": f"https://example.com/{page}"}),
                "title": "a title",
            }
            for number, page in listed
        ]
        body = {
            **AGENT_RESPONSE,
            "output": [
                {"type": "search_results", "results": results},
                {"type": "message", "content": [{"type": "output_text", "text": written}]},
            ],
        }
        p1, p2 = _answering(body)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result["answer"] == expected
        assert result["citations"] == [f"https://example.com/{page}" for page in addresses]

    async def test_an_answer_written_in_several_parts_is_read_whole(self, client):
        """Every text part of every message, in order; what is no text is no word of it."""
        body = {
            **AGENT_RESPONSE,
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "First. "},
                        {"type": "reasoning", "text": " never read as the answer "},
                        {"type": "output_text", "text": "Second."},
                    ],
                },
                {"type": "message", "content": [{"type": "output_text", "text": " Third."}]},
            ],
        }
        p1, p2 = _answering(body)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result["answer"] == "First. Second. Third."

    async def test_a_caller_that_wants_no_citation_gets_none(self, client):
        """The vendor lists its sources whatever is asked: the caller's choice is kept here."""
        p1, p2 = _answering(AGENT_RESPONSE)
        with p1, p2:
            result = await client.search("q", return_citations=False)
            await client.close()

        assert result["citations"] == []
        assert result["answer"] == "AI is progressing[1]."

    async def test_a_response_with_no_message_is_an_empty_answer(self, client):
        p1, p2 = _answering({"status": "completed", "output": []})
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result == {
            "answer": "",
            "citations": [],
            "search_results": [],
            "query": "q",
            "model": "",
        }

    @pytest.mark.parametrize("status", ["failed", "incomplete", "in_progress", "cancelled"])
    async def test_a_response_the_vendor_did_not_complete_is_no_answer(self, client, status):
        """A 200 that carries an unfinished run is raised, never read as what was found."""
        p1, p2 = _answering({**AGENT_RESPONSE, "status": status})
        with p1, p2:
            with pytest.raises(Exception, match=status):
                await client.search("q")
            await client.close()


class TestAsk:
    async def test_ask_sends_the_question_with_its_context(self, client):
        captured: list[httpx.Request] = []
        p1, p2 = _answering(AGENT_RESPONSE, captured)
        with p1, p2:
            result = await client.ask(
                "meaning of life?", system_prompt="Be brief.", temperature=0.5
            )
            await client.close()

        assert captured[0].url.path == "/v1/agent"
        assert json.loads(captured[0].content) == {
            "effort": PERPLEXITY_SEARCH_EFFORT_DEFAULT,
            "input": [
                {"type": "message", "role": "system", "content": "Be brief."},
                {"type": "message", "role": "user", "content": "meaning of life?"},
            ],
            "temperature": 0.5,
        }
        assert result == {
            "answer": "AI is progressing[1].",
            "citations": ["https://example.com/a", "https://example.com/b"],
            "question": "meaning of life?",
            "model": "vendor/the-model-the-effort-ran",
        }

    async def test_an_empty_answer_keeps_the_shape(self, client):
        p1, p2 = _answering({"status": "completed", "output": []})
        with p1, p2:
            result = await client.ask("q")
            await client.close()

        assert result == {"answer": "", "citations": [], "question": "q", "model": ""}


class TestErrorContract:
    """Perplexity raises on errors (callers catch broadly)."""

    async def test_invalid_api_key_raises_mentioning_api_key(self, client):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": "unauthorized"})

        p1, p2 = transport_patches(handler)
        with p1, p2:
            with pytest.raises(Exception, match="API key"):
                await client.search("q")
            await client.close()

    async def test_rate_limited_then_success_retries(self, client):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(200, json=AGENT_RESPONSE)

        p1, p2 = transport_patches(handler)
        with p1, p2:
            result = await client.search("q")
            await client.close()

        assert result["answer"] == "AI is progressing[1]."
        assert calls["n"] == 2

    async def test_persistent_network_error_raises(self, client):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            raise httpx.ConnectError("boom", request=request)

        p1, p2 = transport_patches(handler)
        with p1, p2:
            with pytest.raises(Exception):
                await client.search("q")
            await client.close()

        assert calls["n"] >= 3

    async def test_server_error_raises(self, client):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="unavailable")

        p1, p2 = transport_patches(handler)
        with p1, p2:
            with pytest.raises(Exception):
                await client.search("q")
            await client.close()


class TestHelpers:
    async def test_close_is_idempotent(self, client):
        await client.close()
        await client.close()
