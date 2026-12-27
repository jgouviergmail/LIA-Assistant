"""The wake and the executor must agree on what a watch is waiting for.

A `mail_match` watch is read TWICE, by design and unavoidably:

- the push wake sweep reads the raw Gmail delta it already holds
  (``mail_watches.mail_matches``, over ``payload.headers``), to decide whether
  to bring the routine's run forward;
- the executor opens the mailbox (``_eval_mail_match``, through
  ``briefing/awaited_mail``: the inbox, then every folder for the last days),
  to decide whether to notify.

The predicate is ONE (``mail_watches.is_awaited``, ADR-322 amendment
2026-12-27), but what each side hands it is not the same: the wake holds raw
headers, the executor the message as the client normalised it, and what the
executor may read at all is decided by its searches. Two readings of one
question is exactly the drift this codebase names everywhere — so it is pinned
rather than hoped for.

This guard is the oracle: for the same mail and the same query, both answers
are the same, wherever the mail is kept. The real reader runs, over a mailbox
that answers as Gmail does; the wake reads the resource that mailbox serves. If
someone widens one reading (the body, the snippet, a fuzzy match) this file
reddens, and the other reading must follow or the divergence must be written
down.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.core.constants import ROUTINE_MAIL_WATCH_WINDOW_DAYS
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.scheduled_actions.mail_watches import mail_matches
from src.infrastructure.scheduler.condition_evaluators import _eval_mail_match
from tests.helpers.gmail_mailbox import GmailMailbox
from tests.helpers.watched_mailbox import CHECKED_AT, checked_gmail

pytestmark = pytest.mark.unit

#: One mail and one query: ``(label, subject, sender_name, sender_email, query)``.
CASES: list[tuple[str, str, str, str, str]] = [
    ("subject match", "Re: le devis", "Marie", "marie@acme.fr", "devis"),
    ("sender name match", "Bonjour", "Marie Dupont", "m@acme.fr", "Dupont"),
    ("address match", "Bonjour", "Marie", "marie@acme.fr", "acme.fr"),
    ("full address match", "Bonjour", "Marie", "marie@acme.fr", "marie@acme.fr"),
    ("name and address match", "Bonjour", "Marie", "marie@acme.fr", "Marie <marie@acme.fr>"),
    ("case is ignored", "LE DEVIS", "Marie", "m@acme.fr", "devis"),
    ("no match at all", "Newsletter", "Publicité", "news@vendor.com", "devis"),
    ("a word of the query only", "Re: le devis signé", "Marie", "m@acme.fr", "devis signé"),
    ("the query is longer than the subject", "Devis", "Marie", "m@acme.fr", "devis annuel"),
    ("punctuation inside the subject", "[URGENT] devis", "Marie", "m@acme.fr", "urgent"),
    ("an accent in the query", "Réunion annulée", "Marie", "m@acme.fr", "annulée"),
    ("a digit in the query", "Facture 2026-114", "Compta", "c@acme.fr", "2026-114"),
    ("a query that reads as an operator", "Re: in:trash", "Marie", "m@acme.fr", "in:trash"),
    ("a query that is one", "Le devis", "Marie", "m@acme.fr", "is:unread"),
    ("no subject, asked for by its label", "", "Marie", "m@acme.fr", "subject"),
]
#: Where the mail is when the executor reads: a wake is shown it wherever it is kept.
KEPT = {"in the inbox": ("INBOX", "UNREAD"), "filed by a rule": ("UNREAD", "Label_clients")}


def _mailbox(
    subject: str, name: str, email: str, *, labels: tuple[str, ...], days_ago: int = 0
) -> GmailMailbox:
    """A mailbox holding that one mail."""
    mailbox = GmailMailbox(address="robin@example.test")
    headers = [("Subject", subject), ("From", f"{name} <{email}>"), ("To", mailbox.address)]
    arrived = CHECKED_AT - timedelta(days=days_ago, hours=1)
    mailbox.receive("m-1", headers, at=arrived, labels=labels)
    return mailbox


async def _wake_says(client: GoogleGmailClient, query: str) -> bool:
    """The delta's own reading, of the resource the mailbox serves it."""
    return mail_matches(await client.get_message("m-1", format="metadata", use_cache=False), query)


async def _executor_says(query: str) -> bool:
    """The REAL evaluator, over the real reader and the real client."""
    user = SimpleNamespace(id=uuid4(), language="fr", timezone="UTC")
    return (await _eval_mail_match(user, {"type": "mail_match", "query": query})).met


@pytest.mark.parametrize("kept", KEPT)
@pytest.mark.parametrize(
    ("label", "subject", "name", "email", "query"),
    CASES,
    ids=[case[0] for case in CASES],
)
async def test_both_readings_agree(
    label: str, subject: str, name: str, email: str, query: str, kept: str
) -> None:
    """One question, one answer, whichever side asks it."""
    async with checked_gmail(_mailbox(subject, name, email, labels=KEPT[kept])) as client:
        wake = await _wake_says(client, query)
        executor = await _executor_says(query)

    assert wake == executor, (
        f"{label}, {kept}: the wake says {wake} and the executor says {executor} — "
        "a watch would be armed and then refused, or missed and then fired"
    )


class TestTheCorpusIsWorthSomething:
    """A guard whose cases all answer the same thing proves nothing."""

    async def test_it_covers_both_verdicts(self) -> None:
        verdicts = set()
        for _label, subject, name, email, query in CASES:
            mailbox = _mailbox(subject, name, email, labels=KEPT["in the inbox"])
            async with checked_gmail(mailbox) as client:
                verdicts.add(await _wake_says(client, query))

        assert verdicts == {True, False}


class TestWhereTheyCannotAgree:
    """The divergences, stated rather than discovered: in the DATA, never in the predicate."""

    async def test_a_mail_read_since_is_awaited_no_more(self) -> None:
        """The delta reads arrivals, the executor UNREAD mail: read between the wake and the
        executor's tick, a mail settles the armed watch as « not met ». That is the right
        outcome — the person has seen it."""
        async with checked_gmail(
            _mailbox("Re: le devis", "Marie", "m@acme.fr", labels=("INBOX",))
        ) as client:
            assert await _wake_says(client, "devis") is True
            assert await _executor_says("devis") is False

    async def test_a_part_of_a_word_is_not_found_in_filed_mail(self) -> None:
        """Outside the inbox the executor SEARCHES, and Gmail finds whole words. The wake
        reads the arrival itself, so it arms for « factur » and the check says no."""
        async with checked_gmail(
            _mailbox("Vos factures", "Compta", "c@acme.fr", labels=KEPT["filed by a rule"])
        ) as client:
            assert await _wake_says(client, "factur") is True
            assert await _executor_says("factur") is False

    async def test_a_mail_filed_before_the_window_is_not_read(self) -> None:
        """No wake is shown one either: a delta names what just arrived."""
        old = _mailbox(
            "Re: le devis",
            "Marie",
            "m@acme.fr",
            labels=KEPT["filed by a rule"],
            days_ago=ROUTINE_MAIL_WATCH_WINDOW_DAYS,
        )
        async with checked_gmail(old):
            assert await _executor_says("devis") is False
