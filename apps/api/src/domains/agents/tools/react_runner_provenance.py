"""A loop opens only an address it read, never one it composed (proactive work, 2026-12-26).

An address a model writes itself can carry what it read of the person to whoever owns the
host (``https://host/?q=<what it read>``), and a planted page can ask for exactly that. So
a call that names an address runs only when the address stands, as written, in what the
loop was given (its prompt, its task) or in a result one of its tools returned; its public
page — the same address without its query — is admitted too, since leaving out a query
carries nothing away. What the model wrote in its own replies is not something it read.

Every string argument of every call is read, nested ones included: the guard knows no tool
by name. A refusal is a tool result that says so (``status="error"``), and the call never
ran. Reading is linear: one pass of a bounded character class over each text (ADR-326).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterator
from typing import Any, Final
from urllib.parse import urlsplit

import structlog
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.types import Command

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.react_runner_closing import ClosingState
from src.infrastructure.llm.message_text import coerce_content_to_text

logger = structlog.get_logger(__name__)

#: An address as text carries it: up to the first space, quote, bracket or angle.
_ADDRESS: Final = re.compile(r"https?://[^\s<>\"'`()\[\]{}]+", re.IGNORECASE)
#: What ends a sentence after an address, never part of it.
_TRAILING: Final = ".,;:!?"

#: What the model is told of a refused call: technical English (ADR-256).
REFUSED_ADDRESS: Final = (
    "Refused before running: this address was not read in what you were given or in a "
    "tool result. Open only an address read as written, or its page without the query; "
    "to find a page, search."
)


def _canonical(address: str) -> tuple[str, str] | None:
    """An address as compared: ``(page without query, page with query)``, or None.

    The scheme and the host are case-blind, a trailing slash and the fragment (which no
    server receives) say nothing.

    Args:
        address: An address as written.

    Returns:
        Its two comparable forms, or None when it does not read as an address.
    """
    try:
        parts = urlsplit(address.rstrip(_TRAILING))
    except ValueError:
        return None
    if not parts.netloc:
        return None
    page = f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path.rstrip('/')}"
    return page, f"{page}?{parts.query}" if parts.query else page


def addresses_in(text: str) -> Iterator[str]:
    """Every address a text holds, as written.

    Args:
        text: Any text.

    Yields:
        Each address, its trailing punctuation left out.
    """
    for match in _ADDRESS.finditer(text):
        yield match.group().rstrip(_TRAILING)


def _strings(value: Any) -> Iterator[str]:
    """Every string a call's arguments hold, however nested."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _strings(item)


class _ReadAddresses:
    """What a loop read: every address as written, and every public page among them."""

    def __init__(self, texts: Iterator[str]) -> None:
        self.full: set[str] = set()
        self.pages: set[str] = set()
        for text in texts:
            for address in addresses_in(text):
                canonical = _canonical(address)
                if canonical is not None:
                    self.pages.add(canonical[0])
                    self.full.add(canonical[1])

    def admits(self, address: str) -> bool:
        """Whether a call may open this address."""
        canonical = _canonical(address)
        if canonical is None:
            return False
        page, full = canonical
        return full in self.full or (full == page and page in self.pages)


def _read_texts(seed: str, messages: list[BaseMessage]) -> Iterator[str]:
    """What the loop was given, then what came back to it — never its own replies."""
    yield seed
    for message in messages:
        if not isinstance(message, AIMessage):
            yield coerce_content_to_text(message.content)


class UrlProvenanceMiddleware(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Refuses, unrun, a call naming an address the loop never read."""

    def __init__(self, seed: str) -> None:
        """Bind what the loop was given outside its messages (its prompt's values).

        Args:
            seed: The text the loop's system prompt was rendered with.
        """
        super().__init__()
        self._seed = seed

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        """Run the call, or answer it with the refusal when it names an unread address.

        Args:
            request: The tool call request (its call and the loop's state).
            handler: The call itself.

        Returns:
            The tool's result, or the refusal.
        """
        call = request.tool_call
        asked = [address for text in _strings(call.get("args")) for address in addresses_in(text)]
        if not asked:
            return await handler(request)
        state = request.state if isinstance(request.state, dict) else {}
        read = _ReadAddresses(_read_texts(self._seed, list(state.get("messages") or [])))
        unread = [address for address in asked if not read.admits(address)]
        if not unread:
            return await handler(request)
        logger.info(
            "react_runner_address_refused",
            tool=call.get("name"),
            hosts=sorted({urlsplit(address).netloc.lower() for address in unread}),
        )
        return ToolMessage(
            content=REFUSED_ADDRESS,
            tool_call_id=call.get("id") or "",
            name=call.get("name"),
            status="error",
        )


__all__ = ["REFUSED_ADDRESS", "UrlProvenanceMiddleware", "addresses_in"]
