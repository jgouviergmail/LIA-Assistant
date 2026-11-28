"""The token stream writes an HTML answer as its archive will keep it.

The response node holds the final answer to the declared vocabulary
(``display/response_structure``). The screen reads the token stream first, for
as long as the model writes: a malformed answer that only the final text
repaired stays broken on screen for the whole of its writing (production,
2026-11-23: every block after an unclosed key-value list laid out as a grid
cell). The stream goes through the same normaliser, after the machine tags, so
the reader never sees a tree the archive will not keep.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from typing import Any

import pytest
from langchain_core.messages import AIMessageChunk

from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.display.response_structure import normalize_response_structure
from src.domains.agents.services.streaming.service import StreamingService
from tests.fixtures.conversation_cases import streaming_target

pytestmark = pytest.mark.unit

#: The production shape: a list opened on a ``div``, ended as the directive names it.
MALFORMED = (
    '<div class="lia-response">\n<h2>Agenda</h2>\n<div class="lia-kv">\n'
    "<dt>Time</dt>\n<dd>Meeting</dd>\n</dl>\n<p>After the list.</p>\n<h2>Tasks</h2>\n</div>"
)
CONFORMANT = MALFORMED.replace('<div class="lia-kv">', '<dl class="lia-kv">')
SELECTION = "<relevant_ids>event_1a2b3c</relevant_ids>"
TONE = '<lia_tone register="factual" intensity="0.3" accent="none"/>'

CHUNK_SIZES = (1, 2, 3, 5, 8, 13, 40, len(MALFORMED))


def _chunked(text: str, size: int) -> list[str]:
    return [text[start : start + size] for start in range(0, len(text), size)]


async def _streamed(
    tokens: list[str], *, final: str | None = None
) -> list[tuple[ChatStreamChunk, str]]:
    """Every chunk the service emits for a response node streaming ``tokens``."""
    service = StreamingService()

    async def graph_stream() -> AsyncGenerator[tuple[str, Any]]:
        yield ("values", {"routing_history": []})
        for token in tokens:
            delta = AIMessageChunk(content=token, id="answer")
            yield ("messages", (delta, {"langgraph_node": "response"}))
        if final is not None:
            yield ("values", {"routing_history": [], "content_final_replacement": final})

    stream = service.stream_sse_chunks(
        graph_stream(), streaming_target(uuid.uuid4()), "run-structure"
    )
    return [chunk async for chunk in stream]


def _token_text(chunks: list[tuple[ChatStreamChunk, str]]) -> str:
    """What a reader of the token stream received."""
    return "".join(fragment for chunk, fragment in chunks if chunk.type == "token")


class TestTheScreenNeverShowsATreeTheArchiveWillNotKeep:
    """However the provider cuts its tokens, the stream is the normalised answer."""

    def test_the_witness_is_malformed(self) -> None:
        assert normalize_response_structure(MALFORMED)[0] == CONFORMANT != MALFORMED

    @pytest.mark.parametrize("size", CHUNK_SIZES)
    async def test_a_malformed_answer_streams_repaired(self, size: int) -> None:
        chunks = await _streamed(_chunked(MALFORMED, size))
        assert _token_text(chunks) == CONFORMANT

    @pytest.mark.parametrize("size", CHUNK_SIZES)
    async def test_the_machine_tags_are_removed_first(self, size: int) -> None:
        """The selection at character 0 and the tone after the answer never reach
        the normaliser: it reads the answer, as the response node's final text does."""
        written = f"{SELECTION}{MALFORMED}\n{TONE}"
        chunks = await _streamed(_chunked(written, size), final=CONFORMANT)
        assert _token_text(chunks).strip() == CONFORMANT

    async def test_an_answer_cut_short_is_closed_before_the_final_replacement(self) -> None:
        """What the stream still held, and the end of what the answer left open,
        streams before the replacement — after it, the API layer would append it
        to the answer it archives."""
        cut = '<div class="lia-response"><div class="lia-callout"><p>Cut he'
        closed = cut + "</div></div>"
        chunks = await _streamed([cut[:30], cut[30:]], final=closed)
        types = [chunk.type for chunk, _ in chunks]
        assert _token_text(chunks) == closed
        last_token = max(index for index, kind in enumerate(types) if kind == "token")
        assert types.index("content_replacement") > last_token

    @pytest.mark.parametrize(
        "answer",
        [
            "A Markdown answer with 3 < 4 and a `<div>` in code.",
            CONFORMANT,
        ],
        ids=["markdown", "conformant-html"],
    )
    async def test_an_answer_that_needs_nothing_streams_as_written(self, answer: str) -> None:
        for size in (1, 7, len(answer)):
            chunks = await _streamed(_chunked(answer, size))
            assert _token_text(chunks) == answer, size
