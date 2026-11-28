"""What a call-back tool is made of, whichever vendor holds it (lot 7, ADR-393).

A leaf: the vendor seam (``vendor.py``), each vendor's binding and the agents
half all read it, and it imports none of them.

- the **header** a vendor tool presents its derived token in;
- the **variable** the dial path injects and every tool body binds, so a
  call-back names the call it belongs to;
- the **parameter** a tool exposes to the voice agent, declared once by the
  agents half and written by each vendor on its own wire.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

#: The header a vendor tool presents the derived token in.
LIVE_TOOL_HEADER: Final = "X-LIA-Tool-Secret"
#: The dynamic variable the dial path injects and the tool body binds.
CALL_ID_VARIABLE: Final = "call_id"
#: What the vendor schema says of one item of an array parameter (technical
#: English, read by the vendor's model — ADR-256).
ARRAY_ITEM_DESCRIPTION: Final = "One value."


@dataclass(frozen=True)
class LiveToolParameter:
    """One parameter a live tool exposes to the voice agent.

    Attributes:
        name: The parameter as the tool's own signature names it.
        type: A JSON schema type (``string``, ``integer``, ``number``,
            ``boolean`` or ``array``).
        description: What the model reads.
        required: Whether the vendor must send it.
        enum: A closed set of values, or None.
        items_type: The scalar type of an ``array``'s items, else None.
            Measured 2026-09-16: the vendor refuses an array whose items
            carry no description, so the body always writes one.
    """

    name: str
    type: str
    description: str
    required: bool
    enum: tuple[str, ...] | None = None
    items_type: str | None = None


__all__ = ["ARRAY_ITEM_DESCRIPTION", "CALL_ID_VARIABLE", "LIVE_TOOL_HEADER", "LiveToolParameter"]
