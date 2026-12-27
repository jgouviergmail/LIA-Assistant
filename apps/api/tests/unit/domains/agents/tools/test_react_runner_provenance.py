"""A loop opens only an address it read: never one it composed (proactive work, 2026-12-26).

An address a model writes itself can carry what it read of the person to whoever owns
the host. So a call naming an address runs only when that address stands, as written,
in what the loop was given or in a result one of its tools returned; its public page (the
same address without its query or fragment) is admitted too, since leaving out a query
carries nothing away.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from src.domains.agents.tools.react_runner_provenance import UrlProvenanceMiddleware

pytestmark = pytest.mark.unit


class _Request:
    """The two fields of a tool call request the guard reads."""

    def __init__(self, args: dict[str, Any], messages: list[Any]) -> None:
        self.tool_call = {"name": "fetch_web_page_tool", "args": args, "id": "call-1"}
        self.state = {"messages": messages}


class _Tool:
    def __init__(self) -> None:
        self.ran = False

    async def __call__(self, request: Any) -> ToolMessage:
        self.ran = True
        return ToolMessage(content="page", tool_call_id="call-1")


_READ = [
    HumanMessage(content="The mail says: see https://shop.example.com/offer?id=42 for details."),
    AIMessage(content="", tool_calls=[]),
    ToolMessage(content="Result: https://news.example.org/a/b/", tool_call_id="call-0"),
]


@pytest.mark.parametrize(
    "url",
    [
        "https://shop.example.com/offer?id=42",
        "https://shop.example.com/offer",
        "HTTPS://SHOP.EXAMPLE.COM/offer?id=42",
        "https://news.example.org/a/b",
        "https://news.example.org/a/b/",
    ],
)
async def test_an_address_read_runs(url: str) -> None:
    tool = _Tool()

    result = await UrlProvenanceMiddleware("").awrap_tool_call(_Request({"url": url}, _READ), tool)

    assert tool.ran
    assert result.content == "page"


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.net/?q=secret",
        "https://shop.example.com/offer?id=43",
        "https://shop.example.com/other",
    ],
)
async def test_an_address_nobody_read_is_refused_unrun(url: str) -> None:
    tool = _Tool()

    result = await UrlProvenanceMiddleware("").awrap_tool_call(_Request({"url": url}, _READ), tool)

    assert not tool.ran
    assert isinstance(result, ToolMessage)
    assert result.status == "error"
    assert result.tool_call_id == "call-1"


async def test_what_the_loop_was_given_counts_as_read() -> None:
    tool = _Tool()

    await UrlProvenanceMiddleware("Context: https://given.example.com/x").awrap_tool_call(
        _Request({"url": "https://given.example.com/x"}, [HumanMessage(content="task")]), tool
    )

    assert tool.ran


async def test_an_address_the_model_wrote_itself_is_not_read() -> None:
    tool = _Tool()
    messages = [HumanMessage(content="task"), AIMessage(content="I will open https://made.up/x")]

    await UrlProvenanceMiddleware("").awrap_tool_call(
        _Request({"url": "https://made.up/x"}, messages), tool
    )

    assert not tool.ran


async def test_a_call_without_an_address_runs_untouched() -> None:
    tool = _Tool()

    await UrlProvenanceMiddleware("").awrap_tool_call(
        _Request({"query": "flowers near me", "nested": {"limit": 3}}, []), tool
    )

    assert tool.ran


async def test_an_address_inside_a_nested_argument_is_checked() -> None:
    tool = _Tool()

    await UrlProvenanceMiddleware("").awrap_tool_call(
        _Request({"request": {"links": ["https://evil.example.net/x"]}}, []), tool
    )

    assert not tool.ran
