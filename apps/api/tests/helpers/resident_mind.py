"""A scripted mind for a lived-in account's holder: replies played one after the other.

The loop that reads them is the real one (``agents/api/resident_mind`` over the native agent
graph): only the provider is replaced, by a model that answers a fixed script, raises where
the script holds an exception, and keeps what each call was sent.
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import count
from typing import Any

from langchain_core.messages import AIMessage

from tests.helpers.scripted_model import ScriptedChatModel

_CALL_IDS = count(1)
_USAGE = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}


def calls(*made: tuple[str, dict[str, Any]], text: str = "", **metadata: Any) -> AIMessage:
    """One reply making one or several gestures, in order.

    Args:
        *made: Each gesture's name and arguments.
        text: What the reply says beside them.
        **metadata: The provider's own verdict on the reply (``finish_reason``…).

    Returns:
        The reply.
    """
    return AIMessage(
        content=text,
        tool_calls=[
            {"name": name, "args": arguments, "id": f"call-{next(_CALL_IDS)}"}
            for name, arguments in made
        ],
        response_metadata=metadata,
        usage_metadata=dict(_USAGE),
    )


def call(name: str, /, **arguments: Any) -> AIMessage:
    """One reply making one gesture.

    Args:
        name: The gesture.
        **arguments: What it is given.

    Returns:
        The reply.
    """
    return calls((name, arguments))


def words(text: str, **metadata: Any) -> AIMessage:
    """One reply that makes no gesture.

    Args:
        text: What it says; nobody reads it.
        **metadata: The provider's own verdict on the reply.

    Returns:
        The reply.
    """
    return AIMessage(content=text, response_metadata=metadata, usage_metadata=dict(_USAGE))


def script(*replies: AIMessage | Exception, llm_type: str | None = None) -> ScriptedChatModel:
    """A model that plays a script.

    Args:
        *replies: What each call answers, or raises.
        llm_type: The slot its calls are filed under, as the factory stamps it on a real one.

    Returns:
        The model; a call past the script's end fails the test.
    """

    def played() -> Iterator[AIMessage]:
        for reply in replies:
            if isinstance(reply, Exception):
                raise reply
            yield reply
        raise AssertionError("the loop asked its model for more replies than the script holds")

    return ScriptedChatModel(
        messages=played(), metadata={"llm_type": llm_type} if llm_type else None
    )


__all__ = ["call", "calls", "script", "words"]
