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


def call_block_id(block: object) -> str | None:
    """Return the call id a content block refers to, when it is a call block.

    Args:
        block: One entry of a list-shaped ``AIMessage.content``.

    Returns:
        The block's ``call_id`` (Responses API) or ``id`` (Anthropic), or
        ``None`` when the block is not a call block or carries no identifier.
        A call block WITHOUT an identifier deliberately returns ``None``: it
        cannot be matched against an answer, and guessing would corrupt
        history silently.
    """
    if not isinstance(block, dict) or block.get("type") not in CALL_BLOCK_TYPES:
        return None
    # A Responses block carries BOTH: ``call_id`` names the CALL, ``id`` names
    # the item (``fc_…``). Anthropic's ``tool_use`` has only ``id``, and there
    # it IS the call. So the KEY decides, not truthiness — falling through on a
    # falsy ``call_id`` would hand back an item id that matches no answer and
    # purge a block we merely failed to identify.
    call_id = block.get("call_id") if "call_id" in block else block.get("id")
    return call_id if isinstance(call_id, str) and call_id else None
