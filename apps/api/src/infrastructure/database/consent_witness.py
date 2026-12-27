"""A stored row as an exact consent witnesses it.

A confirmation names exactly what it acts on: its preview hashes the rows the act will
touch, and the act refuses when that hash changed meanwhile (ADR-263, « changes require
new consent »). A column derived from the row's own content -- a passage's words for the
lexical road (ADR-242 amendment 2026-12-21) -- is written by the maintenance with no act
of the person and changes nothing the person consented to: it is declared on the column
(``info={DERIVED_FROM_ROW: True}``) and left out of the witness here, so a consent given
before the maintenance wrote it still names exactly what is deleted or moved.
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy import ColumnElement, TableClause, Text, cast, func, literal

# ``Column.info`` key declaring a column that the row's own content derives.
DERIVED_FROM_ROW: Final = "derived_from_row"


def witnessed_row(table: TableClause) -> ColumnElement[Any]:
    """Return a row of ``table`` as JSONB, without the columns its content derives.

    Args:
        table: The mapped table whose rows a consent witnesses.

    Returns:
        ``to_jsonb(row)`` minus every column declared derived, for a SELECT list.
    """
    row: ColumnElement[Any] = func.to_jsonb(table.table_valued())
    for column in table.columns:
        if column.info.get(DERIVED_FROM_ROW):
            row = row.op("-")(cast(literal(column.name), Text))
    return row
