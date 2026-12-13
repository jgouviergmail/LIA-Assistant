"""The Gemini chat client LIA builds: tools are declared, never run by the SDK.

google-genai turns on Automatic Function Calling (AFC) unless a request says
otherwise: handed Python callables, the SDK would run them itself, up to ten
remote calls per request. LIA never hands it one — LangChain sends function
DECLARATIONS and LangGraph runs every tool, through the gate that records it
(ADR-263) — so AFC can do nothing here but speak: one INFO line on every call
(« AFC is enabled with max remote calls: 10. »), and a WARNING per process that
direct use of AFC in ``generate_content`` is not recommended (production
2026-10-03, every briefing synthesis). Saying so on every request is what
silences both: the SDK then calls the model directly.

A tool reaches Gemini in the schema every provider reads, made PORTABLE: an
ordered pair is published as ``prefixItems`` (JSON Schema 2020-12), which the
function-declaration subset does not read — the stock conversion sends an ARRAY
with no ``items`` and the API refuses the whole request (« items: missing
field », measured 2026-12-07 on LIA's reminder and routine tools: every ReAct
turn binding one of them failed, and every turn binding the whole catalogue).

This module exists because ``adapter.py`` sits at its size cap.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_google_genai import ChatGoogleGenerativeAI

__all__ = ["ChatGeminiNoAfc", "portable_schema"]


def portable_schema(node: Any) -> Any:
    """A JSON schema Gemini's function declarations read: every tuple as a plain array.

    ``prefixItems`` becomes ``items``: the one item schema the positions share,
    else ``anyOf`` the distinct ones. The bounds the tuple carries
    (``minItems``/``maxItems``) stay, so the length is still published; a
    position's own meaning stays in the field's description.

    Args:
        node: A JSON schema, or any part of one.

    Returns:
        A copy with no ``prefixItems`` left at any depth.
    """
    if isinstance(node, list):
        return [portable_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    portable = {key: portable_schema(value) for key, value in node.items() if key != "prefixItems"}
    positions = node.get("prefixItems")
    if isinstance(positions, list) and positions and "items" not in node:
        members = [portable_schema(position) for position in positions]
        distinct = [member for index, member in enumerate(members) if member not in members[:index]]
        portable["items"] = distinct[0] if len(distinct) == 1 else {"anyOf": distinct}
    return portable


class ChatGeminiNoAfc(ChatGoogleGenerativeAI):
    """``ChatGoogleGenerativeAI`` whose requests switch the SDK's AFC off."""

    def _prepare_request(self, messages: list[BaseMessage], **kwargs: Any) -> dict[str, Any]:
        # The one funnel of _generate, _agenerate, _stream and _astream: the
        # setting lands in the request's GenerateContentConfig.
        kwargs.setdefault("automatic_function_calling", {"disable": True})
        return super()._prepare_request(messages, **kwargs)

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool | Any],
        tool_config: Any = None,
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """Bind tools in their published schema, each tuple made portable.

        The stock client converts every tool with ``convert_to_openai_tool`` and
        falls back to its own conversion for ALL of them when one cannot be
        converted (a Google built-in tool): the same choice is kept, so only the
        schemas it would send change.

        Args:
            tools: The tools to declare.
            tool_config: Gemini's tool configuration, passed through.
            tool_choice: Which tool to require, passed through.
            **kwargs: Passed through to the binding.

        Returns:
            The bound runnable.
        """
        try:
            published = [convert_to_openai_tool(item) for item in tools]
        except Exception:  # noqa: BLE001 - the stock client's own fallback decides
            return super().bind_tools(tools, tool_config, tool_choice=tool_choice, **kwargs)
        portable: list[Any] = []
        for spec in published:
            function = spec.get("function") if spec.get("type") == "function" else None
            if isinstance(function, dict) and "parameters" in function:
                spec = {
                    **spec,
                    "function": {**function, "parameters": portable_schema(function["parameters"])},
                }
            portable.append(spec)
        return super().bind_tools(portable, tool_config, tool_choice=tool_choice, **kwargs)
