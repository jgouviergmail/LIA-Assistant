"""The public argument that withdraws reuse of earlier reads in one ReAct turn."""

from typing import Final

READ_REFRESH_DESCRIPTION: Final = (
    "Read again instead of reusing an earlier result in this ReAct turn; "
    "clears the turn read cache. Pipeline already reads directly."
)
