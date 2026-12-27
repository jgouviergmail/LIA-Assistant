"""The model the ReAct call node asks, answered by a function of the test's own.

``react_call_model_node`` builds its model at every call (``get_llm``), binds the turn's
tools and asks ONE request through ``ainvoke``. A test names what the model is handed and
what it answers; no tool is bound, so the node asks the model it was given.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, BaseMessage

type ModelCall = Callable[[list[BaseMessage], Any], Awaitable[AIMessage]]


def answer_model_calls(
    monkeypatch: pytest.MonkeyPatch, react_nodes: ModuleType, call: ModelCall
) -> None:
    """Send every model call of the node to ``call(messages, config)``.

    Args:
        monkeypatch: The test's own patcher: the node is restored when the test ends.
        react_nodes: The ``react_nodes`` module the test drives.
        call: What stands for the model: given the messages and the config of the request,
            it returns the reply, or raises what the provider would raise.
    """
    llm = MagicMock()

    async def ainvoke(messages: list[BaseMessage], config: Any = None, **_: Any) -> AIMessage:
        return await call(messages, config)

    llm.ainvoke = ainvoke
    monkeypatch.setattr(react_nodes, "get_llm", lambda *_a, **_k: llm)
    monkeypatch.setattr(react_nodes, "_rebuild_wrapped_tools", lambda *_a, **_k: [])
