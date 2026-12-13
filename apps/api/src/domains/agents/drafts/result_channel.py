"""Where the result of an executed draft is read, declared per draft type.

A draft's result card states the act: its outcome and the fields the person
approved. That is the whole result when the act IS the result — an e-mail
sent, an event deleted. It is not when the execution RETURNS something to
read: measured on a production instance, a confirmed operations task ran,
returned its report, and the card listed the server and the task — nothing
read the report, and the next turn's model answered that not a byte had come
back.

So every :class:`~src.domains.agents.drafts.models.DraftType` declares one
channel, and the boot refuses a type that declares none (ADR-085 pattern):

- ``CARD`` — everything to read is drawn by the card's declared fields: the
  act's own, or fields read from the execution data (a sandbox run's output);
- ``BODY`` — the execution returns an answer, under ``body_key``: it is shown
  whole under the card and read by the model under a stated budget;
- ``STEP_REPORT`` — a replayed tool call: the plan's resume reports what it
  returned (ADR-368 §10), the card says only that it ran;
- ``CALL_RESUMED`` — one question of a call that has more to do: an act LIA
  performs once confirmed, or something the person does themself (they take a
  browser page, ADR-403). Once it is done, the call that asked is invoked
  again and reports where it led (ADR-059 amendment (k)); the card says only
  that it was done.

The declaration is a decision a new draft type cannot skip; what it does not
do is read an executor's mind — an executor that returns an answer under a
``CARD`` declaration is still a defect, which its own test must show.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.domains.agents.drafts.models import DraftType

__all__ = [
    "RESULT_READINGS",
    "ResultChannel",
    "ResultReading",
    "assert_result_reading_completeness",
    "assert_result_readings",
    "reported_by_its_step",
    "result_body",
    "resumes_its_call",
]


class ResultChannel(StrEnum):
    """Where what an execution returned is read."""

    CARD = "card"
    BODY = "body"
    STEP_REPORT = "step_report"
    CALL_RESUMED = "call_resumed"


@dataclass(frozen=True, slots=True)
class ResultReading:
    """One draft type's declaration.

    Attributes:
        channel: Where the result is read.
        body_key: For a ``BODY`` alone, the key of the execution data that
            holds the answer.
    """

    channel: ResultChannel
    body_key: str | None = None


_CARD: Final = ResultReading(ResultChannel.CARD)

#: One entry per DraftType; :func:`assert_result_reading_completeness` holds it complete.
RESULT_READINGS: Final[Mapping[DraftType, ResultReading]] = {
    DraftType.EMAIL: _CARD,
    DraftType.EMAIL_REPLY: _CARD,
    DraftType.EMAIL_FORWARD: _CARD,
    DraftType.EMAIL_DELETE: _CARD,
    DraftType.EVENT: _CARD,
    DraftType.EVENT_UPDATE: _CARD,
    DraftType.EVENT_DELETE: _CARD,
    DraftType.EVENT_ANSWER: _CARD,
    DraftType.CONTACT: _CARD,
    DraftType.CONTACT_UPDATE: _CARD,
    DraftType.CONTACT_DELETE: _CARD,
    DraftType.TASK: _CARD,
    DraftType.TASK_UPDATE: _CARD,
    DraftType.TASK_DELETE: _CARD,
    DraftType.FILE_SHARE: _CARD,
    DraftType.FILE_DELETE: _CARD,
    DraftType.LABEL_DELETE: _CARD,
    DraftType.REMINDER_DELETE: _CARD,
    DraftType.PHONE_CALL: _CARD,
    DraftType.SCHEDULED_ACTION: _CARD,
    # The report IS the answer: the server and the task are only its heading.
    DraftType.DEVOPS_TASK: ResultReading(ResultChannel.BODY, body_key="output"),
    DraftType.PEER_MESSAGE: _CARD,
    DraftType.VACATION_RESPONDER: _CARD,
    DraftType.EMAIL_FILTER: _CARD,
    DraftType.EMAIL_FILTER_DELETE: _CARD,
    DraftType.TOOL_CALL: ResultReading(ResultChannel.STEP_REPORT),
    # What the approved script printed is a field of its card (``stdout``).
    DraftType.SANDBOX_EGRESS: _CARD,
    DraftType.SPREADSHEET_WRITE: _CARD,
    DraftType.DOCUMENT_APPEND: _CARD,
    DraftType.DOCUMENT_REPLACE: _CARD,
    DraftType.TICKET_DELETE: _CARD,
    DraftType.APPLICATION_ACTION: _CARD,
    DraftType.MAILBOX_DRAFT_SEND: _CARD,
    # The page it led to is read by the journey that asked it, which goes on.
    DraftType.BROWSER_COMMITMENT: ResultReading(ResultChannel.CALL_RESUMED),
    # The page the person gave back is read by the journey that handed it, which goes on.
    DraftType.BROWSER_TAKEOVER: ResultReading(ResultChannel.CALL_RESUMED),
    # The sign-in LIA made is read by the journey that asked it, which goes on (ADR-419).
    DraftType.BROWSER_SIGN_IN: ResultReading(ResultChannel.CALL_RESUMED),
    DraftType.SMS: _CARD,
}


def assert_result_readings(readings: Mapping[DraftType, ResultReading]) -> None:
    """Refuse a table that leaves a draft type undeclared, or declares it incoherently.

    Args:
        readings: The declarations to hold complete.

    Raises:
        AssertionError: Naming every draft type with no declaration, every
            ``BODY`` that names no key, and every other channel that names one.
    """
    undeclared = sorted(kind.value for kind in DraftType if kind not in readings)
    incoherent = sorted(
        kind.value
        for kind, reading in readings.items()
        if (reading.channel is ResultChannel.BODY) != bool((reading.body_key or "").strip())
    )
    if undeclared or incoherent:
        raise AssertionError(
            "Draft result readings are incomplete — undeclared: "
            f"{', '.join(undeclared) or 'none'}; a body without its key, or a key without a "
            f"body: {', '.join(incoherent) or 'none'}. See "
            "src/domains/agents/drafts/result_channel.py."
        )


def assert_result_reading_completeness() -> None:
    """Hold :data:`RESULT_READINGS` complete; called at boot and by a unit test."""
    assert_result_readings(RESULT_READINGS)


def result_body(draft_type: str, data: Mapping[str, object]) -> str | None:
    """The answer an execution returned to be read, or None.

    Args:
        draft_type: The executed draft's type, as a result record names it —
            a mixed batch's ``batch`` or an unknown type has no body.
        data: The execution result's data.

    Returns:
        The declared key's text, stripped; None for a type that declares no
        body, and for a value that is not text or says nothing.
    """
    try:
        reading = RESULT_READINGS.get(DraftType(draft_type))
    except ValueError:
        return None
    if reading is None or reading.body_key is None:
        return None
    value = data.get(reading.body_key)
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _channel_of(draft_type: str) -> ResultChannel | None:
    """The channel a result record's type declares; None for a batch or an unknown type."""
    try:
        return RESULT_READINGS[DraftType(draft_type)].channel
    except ValueError, KeyError:
        return None


def resumes_its_call(draft_type: str) -> bool:
    """Whether an act of this type is one step of a call that goes on once it ran.

    Args:
        draft_type: The draft's type, as a pending draft or a result record names it.
    """
    return _channel_of(draft_type) is ResultChannel.CALL_RESUMED


def reported_by_its_step(draft_type: str) -> bool:
    """Whether what an act of this type returned is told by the step that asked it.

    A replayed tool call's result IS its step's; a resumed call reports where its act
    led. Any other act is told whole by its card.

    Args:
        draft_type: The draft's type, as a pending draft or a result record names it.
    """
    return _channel_of(draft_type) in (ResultChannel.STEP_REPORT, ResultChannel.CALL_RESUMED)
