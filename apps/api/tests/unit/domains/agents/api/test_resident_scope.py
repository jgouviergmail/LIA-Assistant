"""What a turn knows of the model that may hold its account (spec 2026-12-22, « Honesty »).

A turn reads ONCE, at its start, whether its account is lived in; everything it prepares
then asks one predicate. A session its holder opened is a model's too, even once the
account was switched off under it.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.api.resident_scope import (
    a_model_speaks,
    account_holder_scope,
    resident_turn_ctx,
)

pytestmark = pytest.mark.unit

_READ = "src.domains.agents.api.resident_scope.account_is_lived_in"


@pytest.mark.parametrize("held", [True, False])
async def test_a_turn_reads_its_account_once_and_says_it_until_it_ends(held: bool) -> None:
    account, read = uuid4(), AsyncMock(return_value=held)
    with patch(_READ, read):
        async with account_holder_scope(account):
            assert [a_model_speaks(), a_model_speaks()] == [held, held]

    read.assert_awaited_once_with(account)
    assert a_model_speaks() is False, "the next turn of this worker starts from nothing"


async def test_an_unanswered_question_is_never_a_person() -> None:
    """The turn ends on it: what it sent would otherwise claim nobody but a person wrote it."""
    with patch(_READ, AsyncMock(side_effect=ConnectionError("no database"))):
        with pytest.raises(ConnectionError):
            async with account_holder_scope(uuid4()):
                pytest.fail("a turn ran without knowing who holds its account")

    assert a_model_speaks() is False


async def test_a_turn_that_breaks_leaves_nothing_behind() -> None:
    with patch(_READ, AsyncMock(return_value=True)):
        with pytest.raises(RuntimeError):
            async with account_holder_scope(uuid4()):
                raise RuntimeError("the graph failed")

    assert a_model_speaks() is False


async def test_its_holder_s_session_is_a_model_s_even_once_switched_off() -> None:
    session = resident_turn_ctx.set(uuid4())
    try:
        with patch(_READ, AsyncMock(return_value=False)):
            async with account_holder_scope(uuid4()):
                assert a_model_speaks() is True
    finally:
        resident_turn_ctx.reset(session)
