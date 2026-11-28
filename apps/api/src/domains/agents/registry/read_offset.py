"""ONE wording for the offset of a tool that reads a text by windows (owner request 2026-11-26).

Read by the planner's manifest AND by the tool's own schema: the ReAct loop binds the schema and
never sees the manifest (ADR-310). A leaf module, so a manifest imports it without the tool.
"""

from typing import Final

READ_OFFSET_DESCRIPTION: Final = (
    "Where to start reading, in characters: 0 for the start, else the 'next_offset' the previous "
    "read of the same document returned. A long text comes in windows; read on until "
    "'next_offset' is null before saying what the whole document holds."
)

__all__ = ["READ_OFFSET_DESCRIPTION"]
