"""Which tools of a toolkit a Composio server exposes (pure).

By default every tool when they fit under ``mcp_max_tools_per_server``; past it, the
vendor's « important » ones first and, at equal importance, the reads before the acts — in
the vendor's order within each group, cut at the cap; a schema is never trimmed. A person's choice is held to the toolkit and the cap; its digest
(``platforms.selection_digest``) is part of the server's configuration identity.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.core.config import settings
from src.domains.connectors.clients.composio_models import ComposioTool

#: The vendor's tag for its recommended tools (unreliable: a hint, never a filter).
IMPORTANT_TAG = "important"
#: The vendor's tag for a tool that only reads.
READ_ONLY_TAG = "readOnlyHint"


class SelectionRefused(ValueError):
    """A choice of tools the toolkit or the cap does not allow."""


def default_tools(tools: Sequence[ComposioTool]) -> list[str]:
    """The tools a new server exposes.

    Args:
        tools: The toolkit's tools, in the vendor's order.

    Returns:
        Their slugs: all when they fit, else the important ones first and the reads before
        the acts, cut at the cap.
    """
    cap = settings.mcp_max_tools_per_server
    if len(tools) <= cap:
        return [tool.slug for tool in tools]
    # Most toolkits tag nothing « important » (measured, 14 of 23 sampled): where the tag
    # says nothing, what the cut leaves out acts, never what it keeps. `sorted` is stable.
    ranked = sorted(
        tools,
        key=lambda tool: (IMPORTANT_TAG not in tool.tags, READ_ONLY_TAG not in tool.tags),
    )
    return [tool.slug for tool in ranked[:cap]]


def validated_selection(chosen: Sequence[str], tools: Sequence[ComposioTool]) -> list[str]:
    """A person's choice, held to the toolkit and the cap.

    Args:
        chosen: The slugs chosen, in the picker's order.
        tools: The toolkit's tools.

    Returns:
        The choice as given.

    Raises:
        SelectionRefused: Empty, beyond the cap, a duplicate or an unknown tool.
    """
    known = {tool.slug for tool in tools}
    if not chosen or len(chosen) > settings.mcp_max_tools_per_server:
        raise SelectionRefused("size")
    if len(set(chosen)) != len(chosen) or not set(chosen) <= known:
        raise SelectionRefused("tools")
    return list(chosen)
