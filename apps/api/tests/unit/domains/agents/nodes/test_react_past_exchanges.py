"""The ReAct loop reads what was said earlier, exactly as the pipeline's answer does (ADR-417).

What only reaches the response node can reword an answer, never decide one (the memory
profile, 2026-08-28; the knowledge spaces, 2026-09-17). The exchanges a turn recalls
follow the same rule: the block is the pipeline's own (``past_exchanges`` of the
prefetched bundle, wrapped by the same section directive), read WITHOUT consuming the
bundle; when nothing was prefetched the loop asks the pipeline's own builder — never a
second implementation.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.nodes import react_context
from src.domains.agents.services import response_context as rc

pytestmark = [pytest.mark.unit]

SAID = (
    '<external_content source="conversation" type="past_exchanges">\n'
    "[Tue 03 Nov 2026, 18:42] The person: Which room for the workshop?\n"
    "[Tue 03 Nov 2026, 18:43] You: Room B12.\n"
    "</external_content>"
)
_CONFIG: dict[str, Any] = {
    "configurable": {"thread_id": "thread-1"},
    "metadata": {"run_id": "run-p"},
}
_QUESTION = "which room did we book for the workshop?"


def _state(text: str = _QUESTION) -> dict[str, Any]:
    return {"messages": [HumanMessage(content=text)], "user_timezone": "America/New_York"}


@pytest.fixture(autouse=True)
def _clean_registry() -> Any:
    rc.reset_response_context_prefetch()
    yield
    rc.reset_response_context_prefetch()


class TestTheLoopReadsWhatWasSaid:
    async def test_the_prefetched_block_is_read_under_the_pipeline_s_own_directive(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Zero extra read: the bundle the router prefetched is read, not consumed."""

        async def _fake_fetch(*_a: Any, **_k: Any) -> rc.ResponseContextBundle:
            return rc.ResponseContextBundle(past_exchanges=SAID)

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)
        rc.start_response_context_prefetch({}, {}, "run-p")

        block = await react_context.build_past_exchanges_block(_state(), _CONFIG)

        assert block is not None
        assert block.startswith("<PastExchanges>") and SAID in block
        # One instruction per context, the same in both engines: what was said, dated,
        # attributed, never a fact.
        assert "never an established fact" in block
        assert "the most recent stands" in block
        popped = await rc.pop_response_context("run-p")
        assert popped is not None and popped.past_exchanges == SAID

    async def test_a_prefetched_bundle_that_recalled_nothing_means_no_block_and_no_second_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def _fake_fetch(*_a: Any, **_k: Any) -> rc.ResponseContextBundle:
            return rc.ResponseContextBundle(past_exchanges="")

        inline: list[dict[str, Any]] = []

        async def _never(**kwargs: Any) -> str:
            inline.append(kwargs)
            return SAID

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)
        monkeypatch.setattr(react_context, "past_exchanges_for_turn", _never)
        rc.start_response_context_prefetch({}, {}, "run-p")

        assert await react_context.build_past_exchanges_block(_state(), _CONFIG) is None
        assert inline == []

    async def test_without_a_prefetch_the_loop_asks_the_pipeline_s_builder_with_the_turn_s_vector(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        owner, discussion = uuid4(), uuid4()
        context = LiaRuntimeContext(
            user_id=owner,
            thread_id="thread-1",
            conversation_id=str(discussion),
            runtime_id=uuid4(),
            timezone="America/New_York",
        )
        asked: list[dict[str, Any]] = []
        embedded: list[tuple[Any, ...]] = []

        async def _builder(**kwargs: Any) -> str:
            asked.append(kwargs)
            return SAID

        async def _vector(*args: Any) -> list[float]:
            embedded.append(args)
            return [0.1, 0.2]

        monkeypatch.setattr(react_context, "past_exchanges_for_turn", _builder)
        monkeypatch.setattr(react_context, "_embed_quietly", _vector)
        monkeypatch.setattr(react_context, "runtime_context_if_running", lambda: context)
        monkeypatch.setattr(react_context, "runtime_user_id_str", lambda *_a: str(owner))

        block = await react_context.build_past_exchanges_block(_state(), _CONFIG)

        assert block is not None and SAID in block
        assert embedded == [(_QUESTION, str(owner), "thread-1", "run-p")]
        (call,) = asked
        assert call["user_id"] == str(owner)
        assert call["run_id"] == "run-p"
        assert call["vector"] == [0.1, 0.2]
        assert call["discussion"] == str(discussion)
        assert str(call["zone"]) == "America/New_York"

    async def test_a_trivial_message_asks_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        asked: list[dict[str, Any]] = []

        async def _builder(**kwargs: Any) -> str:
            asked.append(kwargs)
            return SAID

        monkeypatch.setattr(react_context, "past_exchanges_for_turn", _builder)
        monkeypatch.setattr(react_context, "runtime_user_id_str", lambda *_a: str(uuid4()))

        assert await react_context.build_past_exchanges_block(_state("ok"), _CONFIG) is None
        assert asked == []

    async def test_a_failure_costs_the_turn_nothing_but_the_block(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def _broken(_run_id: str) -> rc.ResponseContextBundle | None:
            raise RuntimeError("the registry is away")

        monkeypatch.setattr(react_context, "peek_response_context", _broken)

        assert await react_context.build_past_exchanges_block(_state(), _CONFIG) is None


class TestWhereTheLoopReadsIt:
    async def test_it_is_mounted_among_the_turn_s_blocks_after_the_knowledge_spaces(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def _none(*_a: Any, **_k: Any) -> None:
            return None

        async def _documents(*_a: Any, **_k: Any) -> str:
            return "<UserDocuments>docs</UserDocuments>"

        async def _said(*_a: Any, **_k: Any) -> str:
            return "<PastExchanges>said</PastExchanges>"

        for builder in (
            "build_memory_profile_block",
            "build_designated_items_block",
            "build_user_model_block",
            "build_journal_directives_block",
            "build_degradations_block",
            "build_mcp_auth_notices_block",
        ):
            monkeypatch.setattr(react_context, builder, _none)
        monkeypatch.setattr(react_context, "build_knowledge_block", _documents)
        monkeypatch.setattr(react_context, "build_past_exchanges_block", _said)
        monkeypatch.setattr(react_context, "build_skills_catalog_block", lambda: None)

        setup = await react_context.build_setup_blocks(_state(), _CONFIG)

        documents = setup.blocks.index("<UserDocuments>docs</UserDocuments>")
        assert setup.blocks[documents + 1] == "<PastExchanges>said</PastExchanges>"
