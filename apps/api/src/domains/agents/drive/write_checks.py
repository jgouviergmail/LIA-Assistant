"""What a spreadsheet write may carry, without I/O: its mode, its rows as cells of text, and the
cells they go to.

ONE door, read by the tool that drafts a write (``tools/workspace_docs_tools``) and by the
rule that holds an edited draft to the same refusals (``services/hitl/draft_edit_rules``): a
card never shows a write its own tool would refuse, whether it was drafted or edited.
"""

from __future__ import annotations

from typing import Final

from src.core.constants import SHEETS_WRITE_MAX_ROWS
from src.domains.connectors.sheet_ranges import overflows

#: The rows do not fit in the rectangle the write names. Both providers refuse such a write
#: (Sheets answers it with an error; the OneDrive client never sends it to Graph): it is
#: refused before any card.
RANGE_TOO_SMALL: Final = "range_too_small"
_MODES: Final = ("append", "update")


def _rows(raw_values: object) -> tuple[list[list[str]] | None, str | None]:
    """The rows to write, each cell as text, or the code of why they cannot be written.

    Unrepairable inputs stay real errors the model must resolve; the row cap is a bound the
    manifest publishes, so exceeding it is a claim mismatch, not something to silently
    truncate (data would be lost).
    """
    rows = raw_values if isinstance(raw_values, list) else []
    values = [[str(cell) for cell in row] for row in rows if isinstance(row, list)]
    if not values:
        return None, "values_required"
    if len(values) > SHEETS_WRITE_MAX_ROWS:
        return None, "too_many_rows"
    return values, None


def checked_write(
    mode: str, a1_range: str, raw_values: object
) -> tuple[list[list[str]] | None, str | None]:
    """The rows a write sends, or the code of why it cannot send them.

    Args:
        mode: ``append`` (rows added below the sheet's table) or ``update`` (cells overwritten).
        a1_range: The cells an update overwrites, without the sheet; unused by an append.
        raw_values: What was asked to be written: a list of rows, each a list of cells.

    Returns:
        ``(rows, None)``, or ``(None, error code)``.
    """
    if mode not in _MODES:
        return None, "invalid_mode"
    if mode == "update" and not a1_range:
        return None, "range_required_for_update"
    values, error = _rows(raw_values)
    if values is None:
        return None, error
    if mode == "update" and overflows(a1_range, values):
        return None, RANGE_TOO_SMALL
    return values, None


__all__ = ["RANGE_TOO_SMALL", "checked_write"]
