"""Every module that reads the SMS archive DECLARES which direction it reads (2026-11-18).

The archive holds what the person received and what they sent from LIA. The repository's
door (``message_query``) takes the direction as a required keyword; a module that builds its own
``select`` over ``SmsMessage`` — or reads through the door on a fixed direction — is declared
here, so a reader of what ARRIVES can never take a sent message for a received one. The guard
(``tests/unit/domains/sms/test_sms_message_readers_guard.py``) walks every module reading a
column of ``SmsMessage`` and refuses one that is undeclared, one declared that no longer reads,
and one declared ``RECEIVED_ONLY`` whose source carries no exclusion (``received_only()``, or
``direction="received"`` through the door).

- ``RECEIVED_ONLY`` — the module tells what ARRIVED: a count of new SMS, a candidate the
  heartbeat may mention, a reception notice. A sent SMS must not reach it.
- ``CONVERSATION`` — the module shows, erases, exports, indexes or budgets the archive itself,
  or validates an id it handed out: both directions belong to it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Final


class SmsReading(str, Enum):
    """Which direction a module reads."""

    RECEIVED_ONLY = "received_only"
    CONVERSATION = "conversation"


@dataclass(frozen=True, slots=True)
class SmsReader:
    """A declared reader of the SMS archive.

    Attributes:
        reading: The direction it reads.
        reason: Why, in words one can check against the module.
        through_the_door: It reads through the read service on a fixed direction rather than
            selecting columns itself (the guard checks the keyword, not a column access).
    """

    reading: SmsReading
    reason: str
    through_the_door: bool = False


_R = SmsReading.RECEIVED_ONLY
_C = SmsReading.CONVERSATION

SMS_MESSAGE_READERS: Final[Mapping[str, SmsReader]] = MappingProxyType(
    {
        "src.domains.sms.summary": SmsReader(
            _R, "home card, heartbeat, briefing and Radio evidence: what arrived"
        ),
        "src.domains.sms.proactive": SmsReader(
            _R, "a proactive mention is the bookkeeping of a received message"
        ),
        "src.domains.sms.notifications": SmsReader(
            _R, "the reception notice announces a message that arrived"
        ),
        "src.domains.sms.sender_commands": SmsReader(
            _R, "blocking a sender cancels what its received messages queued"
        ),
        "src.domains.notifications.hub_counts": SmsReader(_R, "the alerts hub counts what arrived"),
        "src.domains.sms.discussion_source": SmsReader(
            _R, "a proactive discussion's evidence is what the person received", True
        ),
        "src.domains.agents.sms.read_service": SmsReader(
            _C,
            "the assistant reads the conversation; each item says who wrote it and, sent, "
            "where its hand-off stands",
            True,
        ),
        "src.domains.sms.reads": SmsReader(
            _C, "the read service: every caller names its direction through the door"
        ),
        "src.domains.sms.display_reads": SmsReader(_C, "the SMS page shows the whole conversation"),
        "src.domains.sms.thread_reads": SmsReader(
            _C, "the page's threads: a person's received spellings and what was sent to them"
        ),
        "src.domains.sms.threads": SmsReader(
            _C, "resolves the thread of a message among the selection its caller directed"
        ),
        "src.domains.sms.display_identities": SmsReader(
            _C, "resolves the senders of a selection its caller already directed"
        ),
        "src.domains.sms.display_index": SmsReader(
            _C, "narrows a selection its caller already directed"
        ),
        "src.domains.sms.search_limits": SmsReader(
            _C, "bounds a selection its caller already directed"
        ),
        "src.domains.sms.search_index": SmsReader(
            _C, "rebuilds the search projection of every message"
        ),
        "src.domains.sms.ingestion": SmsReader(
            _C, "the storage budget counts every message, sent ones included"
        ),
        "src.domains.sms.management_commands": SmsReader(_C, "an erasure covers both directions"),
        "src.domains.sms.sending": SmsReader(
            _C,
            "the sending door: its own sent rows, the received SMS an answer answers, "
            "and the storage budget over the whole archive",
        ),
        "src.domains.sms.management_reads": SmsReader(
            _C, "statistics: received counts filtered, the storage budget whole"
        ),
        "src.domains.sms.relation_reader": SmsReader(
            _C, "a relationship's and a contact's exchanges go both ways"
        ),
        "src.domains.agents.sms.live_authority": SmsReader(
            _C, "validates ids the assistant was handed, whichever direction"
        ),
        "src.domains.agents.sms.snapshots": SmsReader(
            _C, "validates ids the assistant was handed, whichever direction"
        ),
    }
)
