"""The form the Anthropic adapter gives a list of messages, read through ONE import.

Several suites hold LIA's own message layouts to what Claude's API accepts by running
``langchain_anthropic``'s converter on them. The converter is private to the adapter, and
its signature is the adapter's to change (langchain-anthropic 1.9 made it name the model):
this module is the single place that calls it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_anthropic.chat_models import _format_messages
from langchain_core.messages import BaseMessage


def claude_request(
    messages: Sequence[BaseMessage],
) -> tuple[str | list[dict[str, Any]] | None, list[dict[str, Any]]]:
    """Convert ``messages`` as the Anthropic adapter does before it sends them.

    No model is named, so the converter applies the rule every Claude model shares:
    system messages that do not follow one another are refused (``ValueError``). A
    model whose profile accepts a system message in the middle of a conversation is
    the adapter's own business, read from the model it is given.

    Args:
        messages: The messages a call would send, in order.

    Returns:
        The ``system`` of the request (None when no message is a system one) and
        its ``messages``.

    Raises:
        ValueError: A layout the converter refuses.
    """
    return _format_messages(messages, model=None)
