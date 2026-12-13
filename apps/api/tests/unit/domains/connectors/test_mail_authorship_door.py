"""The one door that tells which listed mail the person wrote (ADR-412)."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.mail_authorship import MAIL_AUTHORSHIP_KEY
from src.domains.connectors.mail_authorship import attach_mail_authorship
from src.infrastructure.owner_identity import OwnerIdentity

pytestmark = pytest.mark.unit

_IDENTITY = OwnerIdentity.build(
    full_name="Robin Fictional",
    login_email="robin@example.test",
    account_addresses=("robin.work@example.test",),
    phone_number=None,
    phone_verified=False,
)


def test_each_message_says_whether_the_person_wrote_it() -> None:
    messages: list[dict[str, Any]] = [
        {"id": "received", "labelIds": ["INBOX"], "from": "Sam <sam@example.net>"},
        {"id": "sent", "labelIds": ["SENT"], "from": "Robin <robin@example.test>"},
        {"id": "copy", "labelIds": ["INBOX"], "from": "Robin <ROBIN.WORK@example.test>"},
        {"id": "draft", "labelIds": ["DRAFT"], "from": "robin@example.test"},
    ]

    attach_mail_authorship(messages, _IDENTITY)

    assert [message.get(MAIL_AUTHORSHIP_KEY) for message in messages] == [
        None,
        "sent_by_owner",
        "sent_by_owner",
        "owner_draft",
    ]


def test_a_stale_annotation_never_outlives_what_the_message_says_now() -> None:
    message: dict[str, Any] = {
        "labelIds": ["INBOX"],
        "from": "Sam <sam@example.net>",
        MAIL_AUTHORSHIP_KEY: "sent_by_owner",
    }

    attach_mail_authorship([message], _IDENTITY)

    assert MAIL_AUTHORSHIP_KEY not in message


def test_with_nothing_known_only_the_mailbox_speaks() -> None:
    messages: list[dict[str, Any]] = [
        {"labelIds": ["INBOX"], "from": "robin@example.test"},
        {"labelIds": ["SENT"], "from": "robin@example.test"},
    ]

    attach_mail_authorship(messages, OwnerIdentity.empty())

    assert [message.get(MAIL_AUTHORSHIP_KEY) for message in messages] == [None, "sent_by_owner"]
