"""A Claude request carries both halves of a search the provider runs, or neither (ADR-404).

Deferred tool loading lets Claude search LIA's catalogue inside the provider: a
``server_tool_use`` block, then its result. A reply that calls a LIA tool AND the search
leaves the search pending; the API completes it on the next request when the tools'
results come back alone, and refuses the request otherwise (server-tools page and the
Opus 5.6 migration guide, read 2026-12-21: « Reply to those responses with only
``tool_result`` blocks, or the request returns a 400 error »).

``_refused`` below is that rule, applied to what the REAL client would send: nothing here
is compared with the shape the implementation happens to produce.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from src.domains.agents.nodes.react_recovery import recovery_shown
from src.domains.agents.nodes.react_shown import with_shown
from src.domains.agents.nodes.react_turn_notes import notes_shown
from src.infrastructure.llm.providers.anthropic_hooks import install_claude_hooks
from src.infrastructure.llm.providers.anthropic_server_tools import whole_server_exchanges

pytestmark = pytest.mark.unit

MODEL = "claude-opus-5-6"


def _search(search_id: str = "srvtoolu_1") -> dict[str, Any]:
    return {
        "type": "server_tool_use",
        "id": search_id,
        "name": "tool_search_tool_bm25",
        "input": {"query": "places"},
    }


def _found(search_id: str = "srvtoolu_1") -> dict[str, Any]:
    return {
        "type": "tool_search_tool_result",
        "tool_use_id": search_id,
        "content": {
            "type": "tool_search_tool_search_result",
            "tool_references": [{"type": "tool_reference", "tool_name": "get_places_tool"}],
        },
    }


def _thinking(signature: str) -> dict[str, Any]:
    return {"type": "thinking", "thinking": "", "signature": signature}


def _reply(
    message_id: str, *blocks: dict[str, Any], call: str | None = None, stop: str = "tool_use"
) -> AIMessage:
    """One reply of the loop, calling the LIA tool ``call`` after its blocks."""
    content = list(blocks)
    tool_calls = []
    if call is not None:
        content.append({"type": "tool_use", "id": call, "name": "get_events_tool", "input": {}})
        tool_calls = [{"id": call, "name": "get_events_tool", "args": {}, "type": "tool_call"}]
    return AIMessage(
        id=message_id,
        content=content,
        tool_calls=tool_calls,
        response_metadata={"model_name": MODEL, "stop_reason": stop},
    )


def _result(message_id: str, call: str) -> ToolMessage:
    return ToolMessage(id=message_id, content="[]", tool_call_id=call)


def _mixed_turn() -> list[BaseMessage]:
    """The turn right after a reply that called a LIA tool and the search together."""
    return [
        HumanMessage(id="q", content="Where am I tonight, and where can I eat?"),
        _reply("a1", _thinking("s1"), _search(), call="toolu_1"),
        _result("t1", "toolu_1"),
    ]


def _payload(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    """The messages the real client would send, LIA's request hook installed."""
    llm = ChatAnthropic(model=MODEL, api_key=SecretStr("test"), max_tokens=64)
    install_claude_hooks(llm)
    sent: list[dict[str, Any]] = llm._get_request_payload(messages)["messages"]
    return sent


def _blocks(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message["content"]
    return content if isinstance(content, list) else [{"type": "text", "text": content}]


def _refused(sent: list[dict[str, Any]]) -> list[str]:
    """What the API refuses in a request, by the vendor's rule; empty when it takes it."""
    last_reply = max(i for i, message in enumerate(sent) if message["role"] == "assistant")
    results_alone = all(
        block["type"] == "tool_result"
        for message in sent[last_reply + 1 :]
        for block in _blocks(message)
    )
    faults: list[str] = []
    open_calls: dict[str, int] = {}
    for position, message in enumerate(sent):
        if message["role"] != "assistant":
            continue
        for block in _blocks(message):
            if block["type"] == "server_tool_use":
                open_calls[block["id"]] = position
            elif block["type"].endswith("_tool_result"):
                if open_calls.pop(block["tool_use_id"], None) is None:
                    faults.append(f"result without its call: {block['tool_use_id']}")
    for call_id, position in open_calls.items():
        if position != last_reply or not results_alone:
            faults.append(f"call without its result: {call_id}")
    return faults


def _types(sent: list[dict[str, Any]]) -> list[list[str]]:
    return [[block["type"] for block in _blocks(message)] for message in sent]


def _with_note(messages: list[BaseMessage], anchor_id: str) -> list[BaseMessage]:
    """The call that reads a note the person joined to the turn (ADR-385)."""
    note = {
        "id": "n1",
        "text": "Somewhere quiet, please.",
        "written_at": "2026-12-21T19:30:00+00:00",
        "anchor_id": anchor_id,
        "passes_before": 0,
    }
    return with_shown(messages, notes_shown([note], "UTC"))


def _with_recovery(messages: list[BaseMessage], anchor_id: str) -> list[BaseMessage]:
    """The call after a recovery pass took the draft out of the thread (ADR-310)."""
    record = {"anchor_id": anchor_id, "draft": "You are at the theatre.", "unresolved": ["dinner"]}
    return with_shown(messages, recovery_shown([record]))


class TestTheOracle:
    """The rule itself, on requests nobody repaired."""

    def test_it_refuses_a_search_followed_by_anything_but_results(self) -> None:
        sent = [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": [_search()]},
            {"role": "user", "content": [{"type": "tool_result"}, {"type": "text", "text": "n"}]},
        ]
        assert _refused(sent) == ["call without its result: srvtoolu_1"]

    def test_it_takes_a_search_the_api_will_complete(self) -> None:
        sent = [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": [_search()]},
            {"role": "user", "content": [{"type": "tool_result"}]},
        ]
        assert _refused(sent) == []


class TestTheLoopNeverSendsHalfASearch:
    def test_the_api_is_left_to_complete_a_search_when_results_come_back_alone(self) -> None:
        sent = _payload(_mixed_turn())

        assert _refused(sent) == []
        assert _types(sent)[1] == ["thinking", "server_tool_use", "tool_use"]

    def test_a_note_joined_after_a_mixed_reply_is_a_valid_request(self) -> None:
        sent = _payload(_with_note(_mixed_turn(), "t1"))

        assert _refused(sent) == []
        assert _types(sent)[1:] == [["thinking", "tool_use"], ["tool_result", "text"]]

    def test_the_calls_after_the_note_stay_valid(self) -> None:
        turn = [*_mixed_turn(), _reply("a2", _thinking("s2"), call="toolu_2")]
        turn.append(_result("t2", "toolu_2"))

        sent = _payload(_with_note(turn, "t1"))

        assert _refused(sent) == []

    def test_a_recovery_pass_that_took_the_result_away_is_a_valid_request(self) -> None:
        """The draft opened on the search's result: it left the thread with the draft.

        The directive that follows is no tool result, so the thinking before it reads as
        an earlier turn's, which a binding model is not sent (``anthropic_thinking``).
        """
        sent = _payload(_with_recovery(_mixed_turn(), "t1"))

        assert _refused(sent) == []
        assert _types(sent)[1] == ["tool_use"]

    def test_a_note_joined_after_a_paused_reply_is_a_valid_request(self) -> None:
        turn: list[BaseMessage] = [
            HumanMessage(id="q", content="Where can I eat?"),
            _reply("a1", _search(), stop="pause_turn"),
        ]

        sent = _payload(_with_note(turn, "a1"))

        assert all(message["role"] == "user" for message in sent)

    def test_a_paused_reply_goes_back_as_it_came(self) -> None:
        turn: list[BaseMessage] = [
            HumanMessage(id="q", content="Where can I eat?"),
            _reply("a1", _thinking("s1"), _search(), stop="pause_turn"),
        ]

        sent = _payload(turn)

        assert _refused(sent) == []
        assert _types(sent)[1] == ["thinking", "server_tool_use"]

    def test_a_search_the_next_reply_completed_goes_back_whole(self) -> None:
        turn = [*_mixed_turn(), _reply("a2", _found(), _thinking("s2"), call="toolu_2")]
        turn.append(_result("t2", "toolu_2"))

        sent = _payload(turn)

        assert _refused(sent) == []
        assert _types(sent)[1] == ["thinking", "server_tool_use", "tool_use"]
        assert _types(sent)[3] == ["tool_search_tool_result", "thinking", "tool_use"]

    def test_a_result_whose_search_left_the_window_goes_too(self) -> None:
        """A turn longer than the state's window loses its head, the search first."""
        turn: list[BaseMessage] = [
            HumanMessage(id="q", content="Where am I tonight?"),
            _reply("a2", _found(), _thinking("s2"), call="toolu_2"),
            _result("t2", "toolu_2"),
        ]

        sent = _payload(turn)

        assert _refused(sent) == []
        assert _types(sent)[1] == ["thinking", "tool_use"]


class TestWhatThePairingTouches:
    def test_the_request_reads_the_same_at_every_later_call(self) -> None:
        """A model that binds its thinking reads its loop unchanged (ADR-306): what
        precedes the reply written after the note is the same on the next call."""
        first = _payload(_with_note(_mixed_turn(), "t1"))
        later = [*_mixed_turn(), _reply("a2", _thinking("s2"), call="toolu_2")]
        later.append(_result("t2", "toolu_2"))

        second = _payload(_with_note(later, "t1"))

        assert _types(second)[: len(first)] == _types(first)

    def test_nothing_given_is_changed_and_a_whole_message_passes_through(self) -> None:
        messages = _with_note(_mixed_turn(), "t1")
        before = [message.model_copy(deep=True) for message in messages]

        kept = whole_server_exchanges(messages)

        assert messages == before
        assert kept[1] is not messages[1]
        assert [kept[i] is messages[i] for i in (0, 2, 3)] == [True, True, True]
        assert isinstance(kept[1], AIMessage) and kept[1].tool_calls

    def test_a_request_without_a_search_is_returned_as_it_is(self) -> None:
        messages: list[BaseMessage] = [
            HumanMessage("Hello"),
            AIMessage("Hi."),
            HumanMessage("Thanks"),
        ]

        assert all(
            kept is given
            for kept, given in zip(whole_server_exchanges(messages), messages, strict=True)
        )

    def test_one_search_completed_and_one_pending_are_told_apart(self) -> None:
        turn = [*_mixed_turn(), _reply("a2", _found(), _search("srvtoolu_2"), call="toolu_2")]
        turn.append(_result("t2", "toolu_2"))

        alone = _payload(turn)
        with_a_note = _payload(_with_note(turn, "t2"))

        assert _refused(alone) == [] and _refused(with_a_note) == []
        assert _types(alone)[3] == ["tool_search_tool_result", "server_tool_use", "tool_use"]
        assert _types(with_a_note)[3] == ["tool_search_tool_result", "tool_use"]
        assert _types(with_a_note)[1] == ["thinking", "server_tool_use", "tool_use"]
