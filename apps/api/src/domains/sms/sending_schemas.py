"""What a send asks and answers, and how the sending fold reads (spec 2026-11-18, § 5.2, § 5.4).

The vocabulary of a hand-off is one ``Literal`` produced by the sending door and read by every
surface (ADR-303): ``queued`` (claimed, not yet attempted), ``sending`` (the e-mail is leaving),
``emailed`` (the mail provider accepted it), ``failed`` (certainly not handed over),
``unknown`` (the answer was lost once it left). None of them says the SMS left the phone.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from src.core.config import settings
from src.core.constants import SMS_SEND_HAND_OFF_BOUND_SECONDS
from src.domains.shared.sms_command_mail import sms_text
from src.domains.telephony.phone_numbers import LineKind

OutgoingState = Literal["queued", "sending", "emailed", "failed", "unknown"]
SmsAuthor = Literal["person", "assistant"]
#: A recipient as typed or picked: a number in any spelling, never longer than a number is.
Recipient = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=64)]

#: The stored spellings, each read back as the member it is (the CHECK constraints hold the
#: same lists): a value nobody wrote is a defect, never a guess.
_STATES: Final[dict[str, OutgoingState]] = {
    "queued": "queued",
    "sending": "sending",
    "emailed": "emailed",
    "failed": "failed",
    "unknown": "unknown",
}
_AUTHORS: Final[dict[str, SmsAuthor]] = {"person": "person", "assistant": "assistant"}
_HAND_OFF_BOUND: Final = timedelta(seconds=SMS_SEND_HAND_OFF_BOUND_SECONDS)


def read_state(stored: str) -> OutgoingState:
    """A stored hand-off state, as the vocabulary member it is.

    Raises:
        ValueError: A spelling the vocabulary does not hold.
    """
    try:
        return _STATES[stored]
    except KeyError:
        raise ValueError("unknown_sms_outgoing_state") from None


def displayed_state(state: OutgoingState, updated_at: datetime, now: datetime) -> OutgoingState:
    """What a hand-off reads as: one nobody settled is told as it stands, never taken over.

    A ``sending`` row past the hand-off bound was never settled and may have left: unknown.
    A ``queued`` row past the bound times the recipients that may run before it was never
    attempted: certainly not handed over, and retryable.
    """
    age = now - updated_at
    if state == "sending" and age > _HAND_OFF_BOUND:
        return "unknown"
    if state == "queued" and age > _HAND_OFF_BOUND * settings.sms_send_max_recipients:
        return "failed"
    return state


def read_author(stored: str) -> SmsAuthor:
    """A stored author, as the vocabulary member it is.

    Raises:
        ValueError: A spelling the vocabulary does not hold.
    """
    try:
        return _AUTHORS[stored]
    except KeyError:
        raise ValueError("unknown_sms_author") from None


class SmsSendRequest(BaseModel):
    """One submission: the same text to each recipient, one e-mail each (owner)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipients: tuple[Recipient, ...] = Field(
        min_length=1,
        max_length=settings.sms_send_max_recipients,
        description="Numbers as typed or picked (E.164 or a national spelling).",
    )
    body: StrictStr = Field(
        min_length=1,
        max_length=settings.sms_send_max_body_chars,
        description="The text, line breaks kept.",
    )
    in_reply_to: UUID | None = Field(
        default=None, description="The received SMS this answers (one recipient then)."
    )
    idempotency_key: UUID = Field(description="The page's (or the card's) key for this submission.")

    @field_validator("body")
    @classmethod
    def readable_text(cls, value: str) -> str:
        return sms_text(value)

    @model_validator(mode="after")
    def one_recipient_per_answer(self) -> SmsSendRequest:
        if self.in_reply_to is not None and len(self.recipients) != 1:
            raise ValueError("an_answer_has_one_recipient")
        if len({recipient.strip() for recipient in self.recipients}) != len(self.recipients):
            raise ValueError("duplicate_recipient")
        return self


class SmsRecipientOutcome(BaseModel):
    """What became of one recipient's hand-off."""

    message_id: UUID = Field(description="The sent SMS in the conversation.")
    line: str = Field(description="The recipient's E.164 line.")
    state: OutgoingState = Field(description="Where its hand-off stands.")
    error_code: str | None = Field(default=None, description="Why it failed, when it did.")


class SmsSendResult(BaseModel):
    """What became of a submission, recipient by recipient, in order."""

    submission_id: UUID
    outcomes: list[SmsRecipientOutcome]


class SmsSendingStatus(BaseModel):
    """The sending fold of Settings › SMS, read live."""

    model_config = ConfigDict(extra="forbid")

    offered: bool = Field(description="The operator's switch and the deployment allow sending.")
    enabled: bool = Field(description="The person activated sending.")
    assistant_reads: bool = Field(
        description=(
            "LIA may read the person's SMS (their SMS assistant consent): « Suggest a "
            "reply » reads the thread it answers (ADR-357)."
        )
    )
    connector: Literal["ready", "none", "no_address"] = Field(
        description="The active mail connector: able to send the commands, or why not."
    )
    provider: Literal["google", "microsoft", "apple"] | None = Field(
        default=None, description="Which provider the active mail connector is."
    )
    address: str | None = Field(
        default=None, description="The address the mail connector states: the commands' sender."
    )
    destination: str | None = Field(
        default=None,
        description="Where the commands go: the address the person proved, else the sender's.",
    )
    destination_custom: bool = Field(
        default=False, description="The person chose that address, and proved it theirs."
    )
    destination_pending: str | None = Field(
        default=None, description="An address being proven, while the code sent to it is valid."
    )
    destination_pending_until: datetime | None = Field(
        default=None, description="When the code sent to that address stops being valid."
    )
    destination_code_length: int = Field(ge=1, description="Digits in the code proving it.")
    destination_changed: bool = Field(
        default=False,
        description="Where commands come from or go differs from what the person confirmed.",
    )
    has_code: bool = Field(default=False, description="A sending code exists.")
    sent_today: int = Field(default=0, ge=0, description="Hand-offs in the last 24 hours.")
    failed_today: int = Field(default=0, ge=0, description="Of which certainly not handed over.")
    uncertain_today: int = Field(default=0, ge=0, description="Of which possibly left.")
    region: str | None = Field(
        default=None, description="Where national spellings are read; None: E.164 only."
    )
    max_recipients: int = Field(ge=1, description="Recipients one submission may hold.")
    max_body_chars: int = Field(ge=1, description="Longest text one SMS may carry.")
    recipient_query_min_chars: int = Field(
        ge=1, description="The shortest name a recipient search asks about."
    )


class SmsSendingCode(BaseModel):
    """The code the iPhone's Shortcut checks; served to the person's session alone."""

    code: str = Field(repr=False, description="The subject every command e-mail carries.")


class SmsDestinationRequest(BaseModel):
    """Another address for the iPhone's commands; it is mailed a code before it serves."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    address: StrictStr = Field(
        min_length=1,
        max_length=320,
        repr=False,
        description="An address whose mail the iPhone receives, or the mailbox's own to go back.",
    )


class SmsDestinationVerification(BaseModel):
    """The code the person received at the address being proven."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: StrictStr = Field(
        min_length=1, max_length=32, repr=False, description="The code, as the person typed it."
    )


class SmsTestRequest(BaseModel):
    """A test SMS to a number the person types."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipient: StrictStr = Field(min_length=1, max_length=64)
    idempotency_key: UUID


class SmsRecipientSuggestion(BaseModel):
    """One line of the list: who, and the E.164 line that goes in the field."""

    name: str = Field(description="The contact's name, or the line when it has none.")
    line: str = Field(description="A line that can receive an SMS, in E.164.")


class SmsTypedLine(BaseModel):
    """What a typed number reads as, so the chip shows it before anything is sent."""

    line: str | None = Field(description="Its E.164 line when it can receive an SMS, else None.")
    kind: LineKind = Field(description="What the number is: mobile, fixed, premium rate…")
    region: str | None = Field(
        default=None, description="Where national spellings are read; None: E.164 only."
    )


class SmsRecipientSuggestions(BaseModel):
    """What the SMS recipient field is offered for one query."""

    query: str = Field(description="The query as received, to tell a late answer apart.")
    suggestions: list[SmsRecipientSuggestion] = Field(
        description="Mobile lines of the person's contacts, names first."
    )
    typed: SmsTypedLine | None = Field(
        default=None, description="The query read as a number, when it is one."
    )
    truncated: bool = Field(
        default=False, description="The address book was longer than what is searched."
    )
