"""The browser's view of the board matches the schemas the API serves.

``apps/web/src/types/workboard.ts`` declares itself « a mirror of ``schemas.py``,
field for field », and nothing held it to that: TypeScript types are erased at
runtime, the vitest mocks fabricate their payloads, so a field the API adds —
the contract « Terminé quand… », the order between tickets (lot 29) — could
miss the interface for good with every suite green. Python reads the interface
as SOURCE and compares its fields to the schema, the way
``tests/unit/api/test_frontend_contract_guard.py`` does for a routine.

Both directions are refused: a field served that the interface does not declare
is data the screen cannot show, and a field declared that nothing serves is a
value the screen reads as ``undefined``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import BaseModel

from src.domains.workboard.schemas import (
    BoardPage,
    BoardSummary,
    CommentRow,
    ContractVerdictRow,
    CriterionRow,
    EventRow,
    LaneRow,
    LinkedTicket,
    NeedsMePage,
    TicketDetail,
    TicketLinks,
    TicketRow,
)

pytestmark = pytest.mark.unit

TYPES = Path(__file__).resolve().parents[5] / "web" / "src" / "types" / "workboard.ts"

#: Each served schema and the interface that mirrors it.
MIRRORS: tuple[tuple[type[BaseModel], str], ...] = (
    (TicketRow, "TicketRow"),
    (BoardPage, "BoardPage"),
    (LaneRow, "LaneRow"),
    (TicketDetail, "TicketDetail"),
    (TicketLinks, "TicketLinks"),
    (LinkedTicket, "LinkedTicket"),
    (CriterionRow, "CriterionRow"),
    (ContractVerdictRow, "ContractVerdict"),
    (CommentRow, "CommentRow"),
    (EventRow, "EventRow"),
    (BoardSummary, "BoardSummary"),
    (NeedsMePage, "NeedsMePage"),
)

#: Fields the browser deliberately ignores, by interface. Each entry is a
#: decision, not an oversight.
NOT_RENDERED: dict[str, frozenset[str]] = {
    # The server's own bound of the page's read; the hub re-reads on a signal
    # and never pages by it.
    "NeedsMePage": frozenset({"as_of"}),
}


def _declared_fields(source: str, interface: str) -> set[str]:
    """The field names of one exported TypeScript interface.

    Args:
        source: The file's text.
        interface: The interface name.

    Returns:
        Every property name it declares, optional ones included.

    Raises:
        AssertionError: When the interface is absent — a rename must fail here
            rather than silently checking nothing.
    """
    match = re.search(r"export interface " + interface + r"\s*\{(.*?)\n\}", source, re.S)
    assert match, f"interface {interface} not found in {TYPES.name}"
    return {found.group(1) for found in re.finditer(r"^\s{2}(\w+)\??:", match.group(1), re.M)}


@pytest.fixture(scope="module")
def types_source() -> str:
    assert TYPES.is_file(), f"{TYPES} not found"
    return TYPES.read_text(encoding="utf-8")


@pytest.mark.parametrize(("schema", "interface"), MIRRORS, ids=[name for _, name in MIRRORS])
def test_the_interface_declares_exactly_what_the_api_serves(
    types_source: str, schema: type[BaseModel], interface: str
) -> None:
    served = set(schema.model_fields) - NOT_RENDERED.get(interface, frozenset())
    declared = _declared_fields(types_source, interface)

    assert served - declared == set(), f"{interface}: served, never declared"
    assert declared - served == set(), f"{interface}: declared, never served"


def test_an_ignored_field_is_one_the_api_still_serves() -> None:
    """A stale exemption would hide the next field of the same name."""
    schemas = {name: schema for schema, name in MIRRORS}
    for interface, ignored in NOT_RENDERED.items():
        assert ignored <= set(schemas[interface].model_fields), interface
