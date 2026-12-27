"""LIA does not read back, in the person's mailbox, what it exchanged with them by e-mail.

An e-mail LIA sends from its own mailbox — an answer, a question, a notification — lands
in the person's mailbox, which LIA also reads for them; what the person wrote to that
mailbox sits in their Sent folder. Both are LIA's traffic: a message whose one sender is
the account's mailbox for LIA, and a message the person sent to that mailbox alone. A
message that also reaches somebody else stays the person's mail. One door sets that
traffic aside with LIA's SMS command e-mails, so a lister filters once and counts once.
"""

from __future__ import annotations

from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import pytest

from src.domains.shared import lia_own_mail
from src.domains.shared.lia_own_mail import (
    install_lia_address_reader,
    is_lia_traffic,
    lia_address_reader_is_installed,
    lia_addresses_of,
    without_lia_traffic,
)
from src.domains.shared.sms_command_mail import mint_code
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit

LIA_ADDRESS = "lia.assistant@example.org"
LIA = frozenset({LIA_ADDRESS})
OWNER = uuid4()


def _command() -> dict:
    """One of LIA's SMS command e-mails: its subject is a sending code, from one to one."""
    return _mail("paul@example.net", to="paul@example.net", subject=mint_code())


def _mail(sender: object, to: object = "paul@example.net", subject: str = "Courses") -> dict:
    return {"from": sender, "to": to, "subject": subject}


def _sent(to: object, *, cc: object = None, bcc: object = None) -> dict:
    """A message the person's mailbox files as sent by them."""
    message = {**_mail("Paul <paul@example.net>", to=to), "labelIds": ["SENT"]}
    if cc is not None:
        message["cc"] = cc
    if bcc is not None:
        message["bcc"] = bcc
    return message


# --- what LIA sent from its own mailbox ---------------------------------------------------


@pytest.mark.parametrize(
    "sender",
    [
        LIA_ADDRESS,
        "LIA <lia.assistant@example.org>",
        '"LIA" <LIA.Assistant@Example.ORG>',
    ],
)
def test_a_message_whose_one_sender_is_lia_s_mailbox_is_its_traffic(sender: str) -> None:
    assert is_lia_traffic(_mail(sender), LIA)


def test_a_gmail_address_is_recognised_under_its_other_spellings() -> None:
    # One Gmail mailbox, whatever its dots, its tag or its domain's old name.
    lia = frozenset({"lia.assistant@gmail.com"})

    assert is_lia_traffic(_mail("LIA <liaassistant+notes@googlemail.com>"), lia)


def test_a_message_with_two_senders_is_not_lia_s() -> None:
    both = _mail("lia.assistant@example.org, mallory@example.net")

    assert not is_lia_traffic(both, LIA)


@pytest.mark.parametrize("sender", [None, "", "   ", [LIA_ADDRESS], "not an address"])
def test_a_sender_that_cannot_be_read_is_never_lia(sender: object) -> None:
    assert not is_lia_traffic(_mail(sender), LIA)


# --- what the person wrote to LIA's mailbox -----------------------------------------------


@pytest.mark.parametrize("to", [LIA_ADDRESS, "LIA <LIA.Assistant@example.org>"])
def test_what_the_person_sent_to_lia_s_mailbox_alone_is_its_traffic(to: str) -> None:
    assert is_lia_traffic(_sent(to), LIA)


@pytest.mark.parametrize(
    "recipients",
    [
        {"to": "lia.assistant@example.org, zoe@example.net"},
        {"to": LIA_ADDRESS, "cc": "Zoé <zoe@example.net>"},
        {"to": LIA_ADDRESS, "bcc": "zoe@example.net"},
    ],
)
def test_a_message_that_also_reaches_somebody_else_stays_the_person_s_mail(
    recipients: dict[str, str],
) -> None:
    message = _sent(recipients["to"], cc=recipients.get("cc"), bcc=recipients.get("bcc"))

    assert not is_lia_traffic(message, LIA)


def test_lia_s_mailbox_in_copy_of_itself_is_still_lia_alone() -> None:
    assert is_lia_traffic(_sent(LIA_ADDRESS, cc="LIA <lia.assistant@example.org>"), LIA)


def test_a_message_the_mailbox_does_not_file_as_sent_is_not_the_person_s_word_to_lia() -> None:
    # Addressed to LIA's mailbox alone and found in the inbox: somebody else's mail the
    # person received in blind copy, or a draft never sent. Neither is LIA's traffic.
    received = {**_mail("Zoé <zoe@example.net>", to=LIA_ADDRESS), "labelIds": ["INBOX"]}
    draft = {**_mail("paul@example.net", to=LIA_ADDRESS), "labelIds": ["DRAFT"]}
    unlabelled = _mail("paul@example.net", to=LIA_ADDRESS)

    assert not any(is_lia_traffic(message, LIA) for message in (received, draft, unlabelled))


@pytest.mark.parametrize("to", [None, "", "   ", "not an address", [LIA_ADDRESS]])
def test_a_sent_message_whose_recipients_cannot_be_read_stays_the_person_s(to: object) -> None:
    assert not is_lia_traffic(_sent(to), LIA)


@pytest.mark.parametrize(
    ("to", "cc"),
    [
        (LIA_ADDRESS, "not an address"),
        ("not an address", LIA_ADDRESS),
        ([LIA_ADDRESS], LIA_ADDRESS),
        (LIA_ADDRESS, 42),
    ],
)
def test_one_unreadable_recipient_field_is_enough_to_keep_the_message(
    to: object, cc: object
) -> None:
    # Nobody can say it reached LIA alone: it stays readable.
    assert not is_lia_traffic(_sent(to, cc=cc), LIA)


# --- an account with no mailbox for LIA ---------------------------------------------------


def test_an_account_with_no_mailbox_for_lia_has_no_traffic_but_its_sms_commands() -> None:
    nobody = frozenset[str]()

    assert not is_lia_traffic(_mail(LIA_ADDRESS), nobody)
    assert not is_lia_traffic(_sent(LIA_ADDRESS), nobody)
    assert is_lia_traffic(_command(), nobody)


# --- the one door a lister filters through -----------------------------------------------


def test_every_kind_of_lia_s_traffic_is_set_aside_and_counted_once() -> None:
    answer = _mail("LIA <lia.assistant@example.org>", subject="Re: Courses")
    asked = _sent(LIA_ADDRESS)
    command = _command()
    friend = _mail("Zoé <zoe@example.net>")
    shared = _sent("lia.assistant@example.org, zoe@example.net")

    kept, set_aside = without_lia_traffic([friend, answer, shared, asked, command], LIA)

    # The person's mail in its order; LIA's answer, the question it answers and LIA's
    # command are left out.
    assert kept == [friend, shared]
    assert set_aside == 3


def test_without_a_mailbox_for_lia_only_its_sms_commands_are_set_aside() -> None:
    from_lia_s_address = _mail(LIA_ADDRESS)

    kept, set_aside = without_lia_traffic([from_lia_s_address, _command()], frozenset())

    assert (kept, set_aside) == ([from_lia_s_address], 1)


def test_the_door_reads_any_iterable_once() -> None:
    messages = iter([_mail(LIA_ADDRESS), _mail("zoe@example.net")])

    kept, set_aside = without_lia_traffic(messages, LIA)

    assert (len(kept), set_aside) == (1, 1)


# --- whose address LIA's is: a port its owner installs ---------------------------------------
# Every unit test starts from the mute seam and gets it back (``tests/unit/conftest.py``).


async def test_the_addresses_are_read_through_the_installed_reader() -> None:
    asked: list[UUID] = []

    async def reader(user_id: UUID) -> frozenset[str]:
        asked.append(user_id)
        return LIA

    install_lia_address_reader(reader)

    assert await lia_addresses_of(OWNER) == LIA
    assert asked == [OWNER] and lia_address_reader_is_installed()


async def test_with_no_reader_installed_nobody_has_a_mailbox_for_lia() -> None:
    # Nothing is set aside on a guess; the boot refuses to serve with a mute seam.
    assert not lia_address_reader_is_installed()
    assert await lia_addresses_of(OWNER) == frozenset()


class _Reached(Exception):
    """The boot got to the step: stopped there, the rest of it is other tests' matter."""


class TestTheBoot:
    def test_the_boot_calls_the_step(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.infrastructure.startup import registries

        # A step nobody calls installs nothing: the real boot is run up to it.
        monkeypatch.setattr(registries, "_install_lia_mailbox_ports", Mock(side_effect=_Reached))

        with pytest.raises(_Reached):
            registries.run_failfast_validations()

    def test_the_step_installs_the_mailbox_s_own_reader(self) -> None:
        from src.domains.lia_mailbox.accounts import read_lia_addresses
        from src.infrastructure.startup.registries import _install_lia_mailbox_ports

        _install_lia_mailbox_ports()

        assert lia_address_reader_is_installed()
        assert lia_own_mail._reader is read_lia_addresses

    def test_it_refuses_to_boot_on_a_seam_nobody_claimed(self) -> None:
        from src.infrastructure.startup.registries import _install_lia_mailbox_ports

        # The mailbox's domain installs its own reader and proves it (the step calls it).
        with (
            patch("src.domains.lia_mailbox.accounts.install_lia_address_reader"),
            pytest.raises(StartupCompletenessError, match="mailbox"),
        ):
            _install_lia_mailbox_ports()
