"""Every row a lived-in account's holder writes says which session wrote it (spec 2026-12-22).

The archive of a turn the resident started carries a stamp naming its session — an
identifier of the administrator's journal, never a word —, and a person's rows carry none.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.field_names import FIELD_HIDDEN, FIELD_RESIDENT
from src.domains.agents.api.resident_scope import resident_turn_ctx
from src.domains.agents.api.run_origin import with_origin_stamp

pytestmark = pytest.mark.unit


def test_a_residents_rows_are_stamped_with_the_session() -> None:
    session = uuid4()
    token = resident_turn_ctx.set(session)
    try:
        assert with_origin_stamp({})[FIELD_RESIDENT] == {"session_id": str(session)}
    finally:
        resident_turn_ctx.reset(token)


def test_a_persons_rows_carry_no_stamp() -> None:
    assembled = {"run_id": "r-1"}

    stamped = with_origin_stamp(assembled)

    assert FIELD_RESIDENT not in stamped
    # Nothing to say: the caller's own object comes back, as before.
    assert stamped is assembled


def test_the_stamp_is_a_new_dict_and_hides_nothing() -> None:
    assembled = {"run_id": "r-1"}
    token = resident_turn_ctx.set(uuid4())
    try:
        stamped = with_origin_stamp(assembled)
    finally:
        resident_turn_ctx.reset(token)

    # One turn's metadata never leaks into another's.
    assert stamped is not assembled and FIELD_RESIDENT not in assembled
    assert stamped["run_id"] == "r-1"
    # The holder's turns are the account's own chat: its rows stay visible.
    assert FIELD_HIDDEN not in stamped
