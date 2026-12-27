"""The e-mail a turn answers: said on every row the turn archives, and nowhere else."""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.field_names import FIELD_HIDDEN, FIELD_LIA_MAILBOX
from src.domains.agents.api.mailbox_scope import (
    MailboxTurn,
    current_mailbox_turn,
    mailbox_turn_ctx,
)
from src.domains.agents.api.run_origin import RunOrigin, out_of_turn_origin_ctx, with_origin_stamp

pytestmark = pytest.mark.unit


def test_an_email_turns_row_names_its_email_on_a_new_dict_and_stays_visible() -> None:
    turn = MailboxTurn(message_id=uuid4())
    token = mailbox_turn_ctx.set(turn)
    original = {"type": "answer"}
    try:
        seen = current_mailbox_turn()
        stamped = with_origin_stamp(original)
    finally:
        mailbox_turn_ctx.reset(token)

    assert seen == turn
    assert stamped is not original and original == {"type": "answer"}
    # The ledger row of the e-mail: an identifier, never an address nor a word of it.
    assert stamped[FIELD_LIA_MAILBOX] == {"message_id": str(turn.message_id)}
    assert FIELD_HIDDEN not in stamped and stamped["type"] == "answer"


def test_outside_an_email_turn_nothing_is_said() -> None:
    metadata = {"type": "answer"}

    assert current_mailbox_turn() is None
    assert with_origin_stamp(metadata) is metadata


def test_an_out_of_turn_run_does_not_say_an_email_started_it() -> None:
    token = out_of_turn_origin_ctx.set(RunOrigin(kind="workboard", ticket_id="t", run_id="r"))
    try:
        stamped = with_origin_stamp({})
    finally:
        out_of_turn_origin_ctx.reset(token)

    assert FIELD_LIA_MAILBOX not in stamped
