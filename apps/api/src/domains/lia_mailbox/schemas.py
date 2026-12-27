"""The wire shapes of LIA's own mailbox (spec 2026-12-23)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

#: ``absent``: nothing to reconnect, the settings offer to connect. ``active``: swept and
#: written from. ``error``: its authorization no longer works, the same Google account is
#: to be authorised again.
MailboxState = Literal["absent", "active", "error"]

#: Whether the person's own Gmail could be read when the mailbox was connected: ``clear``
#: — it does not treat LIA's address as theirs; ``unknown`` — it could not be read.
IdentityCheck = Literal["clear", "unknown"]


class LiaMailboxCounts(BaseModel):
    """What arrived in the mailbox, counted exactly from LIA's own record (ADR-185)."""

    received: int = Field(ge=0, description="Every e-mail that arrived and was recorded.")
    answered: int = Field(
        ge=0,
        description="E-mails of the person's LIA replied to: with an answer, or a question.",
    )
    set_aside: int = Field(
        ge=0,
        description="E-mails that were not the person's to answer: moved to the mailbox's trash.",
    )
    unproven: int = Field(
        ge=0,
        description=(
            "Among those set aside, the e-mails that named the person's address without "
            "proving they wrote them: what explains a message that got no answer."
        ),
    )


class LiaMailboxView(BaseModel):
    """What the settings show of the mailbox the person connected for LIA."""

    state: MailboxState = Field(description="Whether a mailbox is connected and usable.")
    address: str | None = Field(
        description="The mailbox's own address, the one the person writes to; none when absent."
    )
    identity_check: IdentityCheck | None = Field(
        description=(
            "Whether the person's own Gmail was read at the connection and does not treat "
            "LIA's address as one of theirs; `unknown` when it could not be read."
        )
    )
    counts: LiaMailboxCounts | None = Field(
        default=None,
        description="What arrived in the mailbox since it was connected; none when absent.",
    )
