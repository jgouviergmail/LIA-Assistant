"""Both halves of a tool Claude's provider runs itself, or neither (ADR-404).

Deferred tool loading gives Claude one tool the PROVIDER runs: the search of LIA's
catalogue (``tool_deferral``). Its call and its result are two blocks of assistant
content, and the API refuses, with a 400, a request that carries one without the other.

One reply may call a LIA tool and the search together. The search is then left pending:
the API runs it on the next request and opens the next reply on its result, provided what
follows the reply is the tools' results and nothing else (server-tools page, read
2026-12-21; the vendor says Opus 5.6 mixes the two more often than Opus 5.5). Two things
the loop does on purpose take that result away for the rest of the turn:

* a note the person joins to the turn is shown right after the tools' results (ADR-385);
* a recovery pass takes the draft out of the thread (ADR-310), and with it the result the
  draft opened on.

And a turn longer than the state's window loses its head: the search, never its result.

Such a request carries neither half: the model searches again if it still needs to. The
decision reads the request alone, so it is the same at every later call of the turn, and
what precedes the loop's thinking does not move from one call to the next (ADR-306).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

logger = structlog.get_logger(__name__)

#: The blocks by which a reply calls a tool the provider runs. Every other block of a
#: reply that names a ``tool_use_id`` is the result of one of them.
_CALL_TYPES = frozenset({"server_tool_use", "mcp_tool_use"})


def whole_server_exchanges(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    """The request's messages without the half of an exchange the API would refuse.

    Args:
        messages: The request's messages, as LangChain holds them.

    Returns:
        A new list, each untouched message itself. A message that loses a block is a
        copy; one left with no content stays, empty: the client drops it, as the API
        refuses an empty assistant message.
    """
    whole = _completed(messages)
    open_reply = _reply_the_api_completes(messages)
    kept: list[BaseMessage] = []
    dropped = 0
    for position, message in enumerate(messages):
        halves = [
            block
            for block in _server_blocks(message)
            if _exchange_id(block) not in whole
            and not (position == open_reply and block.get("type") in _CALL_TYPES)
        ]
        dropped += len(halves)
        kept.append(_without(message, halves) if halves else message)
    if dropped:
        logger.info("claude_unpaired_server_blocks_dropped", block_count=dropped)
    return kept


def _completed(messages: Sequence[BaseMessage]) -> set[str]:
    """The exchanges the request holds whole: a call, then its result after it."""
    called: set[str] = set()
    completed: set[str] = set()
    for message in messages:
        for block in _server_blocks(message):
            exchange = _exchange_id(block)
            if block.get("type") in _CALL_TYPES:
                called.add(exchange)
            elif exchange in called:
                completed.add(exchange)
    return completed


def _reply_the_api_completes(messages: Sequence[BaseMessage]) -> int | None:
    """Where the last reply stands when nothing but tool results follows it, else None."""
    for position in range(len(messages) - 1, -1, -1):
        if isinstance(messages[position], AIMessage):
            return position
        if not _holds_results_alone(messages[position]):
            return None
    return None


def _holds_results_alone(message: BaseMessage) -> bool:
    if isinstance(message, ToolMessage):
        return True
    return (
        isinstance(message, HumanMessage)
        and isinstance(message.content, list)
        and all(
            isinstance(block, dict) and block.get("type") == "tool_result"
            for block in message.content
        )
    )


def _server_blocks(message: BaseMessage) -> Iterator[Mapping[str, Any]]:
    """A reply's blocks that call a tool the provider runs, or carry its result."""
    if not isinstance(message, AIMessage) or not isinstance(message.content, list):
        return
    for block in message.content:
        if isinstance(block, dict) and (block.get("type") in _CALL_TYPES or "tool_use_id" in block):
            yield block


def _exchange_id(block: Mapping[str, Any]) -> str:
    return str(block.get("id") if block.get("type") in _CALL_TYPES else block.get("tool_use_id"))


def _without(message: BaseMessage, halves: Sequence[Mapping[str, Any]]) -> BaseMessage:
    left = [block for block in message.content if not any(block is half for half in halves)]
    return message.model_copy(update={"content": left})


__all__ = ["whole_server_exchanges"]
