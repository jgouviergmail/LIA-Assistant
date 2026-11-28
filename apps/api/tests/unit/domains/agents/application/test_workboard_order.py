"""What an update's confirmation reads of an order, before the source is asked (lot 29c).

The real flow — titles, a stale proposal, the links proven — is SQL-tested in
``tests/integration/test_application_workboard_order.py``. What is checked here
is what must hold BEFORE a query is sent: who is read for, and how much.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import ValidationError
from src.domains.agents.application.workboard_order import OrderChange, read_order_change
from src.domains.workboard.constants import WorkboardError

pytestmark = pytest.mark.unit


def _ticket(owner_id):
    return SimpleNamespace(id=uuid4(), owner_user_id=owner_id)


async def test_an_update_that_leaves_the_order_alone_reads_nothing() -> None:
    owner, db = uuid4(), AsyncMock()

    assert await read_order_change(db, _ticket(owner), owner, None) is None

    db.execute.assert_not_awaited()
    db.scalars.assert_not_awaited()


async def test_a_holder_asks_and_nothing_of_the_owners_board_is_read() -> None:
    """The source refuses a holder's order itself; resolving the tickets first
    would answer differently for an id of the owner's and for one of nobody's."""
    owner, holder, db = uuid4(), uuid4(), AsyncMock()

    assert await read_order_change(db, _ticket(owner), holder, [uuid4()]) is None

    db.execute.assert_not_awaited()
    db.scalars.assert_not_awaited()


async def test_a_list_past_the_bound_is_refused_before_anything_is_read() -> None:
    """The bound is the service's, applied before a long list costs a query."""
    owner, db = uuid4(), AsyncMock()
    too_many = [uuid4() for _ in range(settings.workboard_max_predecessors_per_ticket + 1)]

    with pytest.raises(ValidationError) as refused:
        await read_order_change(db, _ticket(owner), owner, too_many)

    assert WorkboardError.TOO_MANY_PREDECESSORS.value in str(refused.value.detail)
    db.execute.assert_not_awaited()
    db.scalars.assert_not_awaited()


async def test_a_ticket_named_twice_counts_once_toward_the_bound() -> None:
    owner, again = uuid4(), uuid4()
    db = AsyncMock()
    # No link in place, and the one ticket named is one of the owner's.
    db.scalars.return_value = SimpleNamespace(all=lambda: [])
    db.execute.return_value = SimpleNamespace(
        tuples=lambda: SimpleNamespace(all=lambda: [(again, "Write the report")])
    )
    repeated = [again] * (settings.workboard_max_predecessors_per_ticket + 1)

    change = await read_order_change(db, _ticket(owner), owner, repeated)

    assert change == OrderChange(current=[], wanted=[again], before=[], after=["Write the report"])


def test_the_state_pins_the_links_in_place_and_every_title_named() -> None:
    current, wanted = uuid4(), uuid4()
    change = OrderChange(
        current=[current], wanted=[wanted], before=["Write the report"], after=["Review it"]
    )

    assert change.state() == {
        "current": [str(current)],
        "wanted": [str(wanted)],
        "before": ["Write the report"],
        "after": ["Review it"],
    }
