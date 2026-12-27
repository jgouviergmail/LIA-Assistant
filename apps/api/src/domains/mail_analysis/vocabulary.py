"""The words of the inbox analysis, one enum each, as the API, the rows and the prompts say them.

A mail is answered on two axes — what it is to its reader (:class:`MailNature`) and how much
it presses (:class:`MailPriority`) — and shown in ONE of six categories derived from both
(:class:`MailCategory`, the most pressing first: the order the panel sorts by). Where a row
stands in its analysis is :class:`MailAnalysisStatus`: what is due next, or why nothing is.
"""

from __future__ import annotations

from enum import StrEnum


class MailNature(StrEnum):
    """What a mail is to its reader."""

    ACTION = "action"
    BILLING = "billing"
    INFORMATION = "information"
    NOISE = "noise"


class MailPriority(StrEnum):
    """How much a mail presses, as a model answered it when the mail arrived."""

    URGENT = "urgent"
    IMPORTANT = "important"
    NORMAL = "normal"


class MailCategory(StrEnum):
    """The category a row is shown in, the most pressing first."""

    URGENT = "urgent"
    ACTION = "action"
    IMPORTANT = "important"
    INFORMATION = "information"
    BILLING = "billing"
    NOISE = "noise"


class MailNeed(StrEnum):
    """What a mail calls for from its reader, read from the mail and what it answers."""

    REPLY = "reply"
    EVENT = "event"
    TASK = "task"
    REMINDER = "reminder"


class MailProposal(StrEnum):
    """What a brief proposes to do now: a creation, or a change to ONE listed record.

    A proposal on a record is written ``kind:REF`` by a model (``E1``, ``T2``, ``R1``) and kept
    only on a listed record of its kind (``proposals.keep_proposals``).
    """

    REPLY = "reply"
    EVENT_CREATE = "event_create"
    TASK_CREATE = "task_create"
    REMINDER_CREATE = "reminder_create"
    EVENT_UPDATE = "event_update"
    EVENT_DELETE = "event_delete"
    TASK_UPDATE = "task_update"
    TASK_DELETE = "task_delete"
    REMINDER_UPDATE = "reminder_update"
    REMINDER_DELETE = "reminder_delete"


class SummaryFallback(StrEnum):
    """Why a brief's summary gave way to the sort's (``brief.settle_brief``)."""

    #: It wrote nothing.
    EMPTY = "empty"
    #: It wrote in another language than the reader's.
    LANGUAGE = "language"
    #: It wrote letters mis-encoded that it did not read so.
    GARBLED = "garbled"


class BillDirection(StrEnum):
    """Which way the money a mail states moves, for its reader."""

    DEBIT = "debit"
    CREDIT = "credit"


class BillRecurrence(StrEnum):
    """How often that money moves, when the mail says."""

    ONE_OFF = "one_off"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class BillPayment(StrEnum):
    """How that money moves: ``by_hand`` makes the mail an action whatever it was called."""

    BY_HAND = "by_hand"
    AUTOMATIC = "automatic"
    PAID = "paid"


class MailAnalysisError(StrEnum):
    """Why a row's step did not end, as its row says it (a code, never a message).

    The mailbox's own failures carry the connectors' codes (``connectors.act_refusals``). A
    spending ceiling writes no code: the rows it stops stay due, and « paused » is read from
    the ceiling's own verdict, which says when it lifts (``usage_limits.spend_blocked``).
    """

    #: The model gave no answer the schema reads, or its call failed.
    NO_ANSWER = "no_answer"
    #: The step failed in a way nothing classified: an attempt counted all the same, so a
    #: defect is never paid for again and again.
    UNEXPECTED = "unexpected"


class MailAnalysisStatus(StrEnum):
    """Where a row stands: what is due next, or why nothing is.

    - ``pending``: the sort is due;
    - ``sorted``: the brief is due;
    - ``ready``: nothing is due;
    - ``failed``: the due call failed past its attempts — a retry makes it due again;
    - ``dismissed``: the person removed it; it keeps no words and is never analysed again
      while its mail stays in the inbox;
    - ``set_aside``: one of LIA's own e-mails (``shared/lia_own_mail``: an SMS command
      e-mail, or one LIA sent from its own mailbox): never shown, never read by a model,
      kept wordless so it is not read again.
    """

    PENDING = "pending"
    SORTED = "sorted"
    READY = "ready"
    FAILED = "failed"
    DISMISSED = "dismissed"
    SET_ASIDE = "set_aside"
