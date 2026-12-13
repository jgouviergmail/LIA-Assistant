"""The qualification reads whether the person wrote a mail (ADR-412).

The briefing marks each mail it reads (``attach_mail_authorship``); the closed decisions on
it (category, priority, whether a reply is awaited) read the mail through its evidence, which
kept a fixed list of fields and left the mark behind: a note the person mailed to themself
read as a stranger's.
"""

from __future__ import annotations

import pytest

from src.core.mail_authorship import MAIL_AUTHORSHIP_KEY, MailAuthorship
from src.domains.agents.services.qualification.publication import observation

pytestmark = pytest.mark.unit

_MAIL = {
    "id": "m1",
    "from": "Robin <robin@example.test>",
    "to": "robin@example.test",
    "subject": "Call the bank",
    "snippet": "Before Friday",
}


def test_a_mail_the_person_wrote_is_judged_knowing_it() -> None:
    own = {**_MAIL, MAIL_AUTHORSHIP_KEY: MailAuthorship.SENT_BY_OWNER.value}

    judged = observation("mail:m1", own, kind="email")

    assert judged is not None
    assert judged.evidence[MAIL_AUTHORSHIP_KEY] == MailAuthorship.SENT_BY_OWNER.value


def test_a_mail_someone_else_wrote_carries_no_mark() -> None:
    judged = observation("mail:m1", _MAIL, kind="email")

    assert judged is not None
    assert MAIL_AUTHORSHIP_KEY not in judged.evidence
