"""Provider content blocks have one vocabulary: for history repair, answer guards and the history door.

A reply's list-shaped content mixes three kinds of blocks: the calls it proposes
(read by the repair and the guards), what it SAYS, and the reasoning that led
there. Everything else a provider writes into a reply — a server-side tool's use
and result, a hosted search, a block type no one declared yet — is execution
traffic, which belongs to the turn that produced it (ADR-404 amendment).
"""

from typing import Final

# Responses and Anthropic serialize these independently of AIMessage.tool_calls.
CALL_BLOCK_TYPES: Final = frozenset({"function_call", "custom_tool_call", "tool_use"})

#: What a reply says: its words, or its refusal (both vendors' answer parts).
SPOKEN_BLOCK_TYPES: Final = frozenset({"text", "refusal"})

#: The reasoning a reply carries before what it produced (thinking, reasoning items).
REASONING_BLOCK_TYPES: Final = frozenset({"thinking", "redacted_thinking", "reasoning"})


def has_tool_call_block(content: object) -> bool:
    """Whether list-shaped content proposes a call, including one with no usable ID."""
    if not isinstance(content, list):
        return False
    return any(
        isinstance(block, dict)
        and isinstance(block.get("type"), str)
        and block["type"] in CALL_BLOCK_TYPES
        for block in content
    )
