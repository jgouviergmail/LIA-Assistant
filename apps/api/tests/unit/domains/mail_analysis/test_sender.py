"""Who sent the mail, and what is known of them (``mail_analysis.sender``).

What must hold: the sender is known by their ADDRESS in the address book, never by the name a
stranger may write; a known name from an unknown address is said as such and never read as that
person — their commitments and meetings would make an impersonation look familiar; the reader
writing to themselves is no sender to brief on; what is known of a contact is the relationship
overview, read under a scope that never pays the mail searches nor reads the private SMS; and a
source that could not be read says so, never « nothing on record ».
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.constants import MAIL_ANALYSIS_SENDER_ITEMS_MAX
from src.domains.connectors.clients.contact_directory import ContactDirectory
from src.domains.mail_analysis import sender as sender_module
from src.domains.mail_analysis.sender import (
    MailSender,
    address_book,
    identify,
    read_sender,
)
from src.domains.relations.overview.evidence import OverviewEvidenceUnavailable
from src.domains.relations.overview_scope import OverviewSection

pytestmark = pytest.mark.unit

OWN = "camille.robert@courriel.example"


def _person(name: str, *addresses: str) -> dict[str, Any]:
    return {
        "names": [{"displayName": name}] if name else [],
        "emailAddresses": [{"value": address} for address in addresses],
    }


BOOK = address_book(
    ContactDirectory(
        persons=[
            _person("Claire Martin", "claire.martin@atelier-nord.example"),
            _person("Paul Durand", "paul@atelier.example", "p.durand@perso.example"),
            _person("", "nameless@example.org"),
        ],
        truncated=False,
        from_cache=True,
    )
)


class TestWhoTheSenderIs:
    def test_an_address_on_record_names_its_contact_whatever_the_header_says(self) -> None:
        assert identify(
            "Newsletter Atelier <Claire.Martin@Atelier-Nord.example>", BOOK, OWN
        ) == MailSender("contact", "Claire Martin")
        assert identify("p.durand@perso.example", BOOK, OWN) == MailSender("contact", "Paul Durand")

    def test_a_known_name_from_an_address_not_on_record_is_only_a_name(self) -> None:
        for header in (
            "Claire Martin <claire.martin@lookalike.example>",
            '"claire  MARTÍN" <security@lookalike.example>',
        ):
            assert identify(header, BOOK, OWN) == MailSender("name_only", "Claire Martin")

    def test_the_reader_and_a_stranger(self) -> None:
        assert identify(f"Camille <{OWN.upper()}>", BOOK, OWN) == MailSender("reader")
        assert identify("Fibre Plus <billing@fibre.example>", BOOK, OWN) == MailSender("unknown")
        assert identify("nameless@example.org", BOOK, OWN) == MailSender("unknown")
        assert identify("", BOOK, OWN) == MailSender("unknown")


def _evidence(blocks: dict[str, Any], *, is_peer: bool = False) -> MagicMock:
    evidence = MagicMock(blocks=blocks, unavailable=["memories"])
    evidence.detail.is_peer = is_peer
    return evidence


class TestWhatIsKnownOfThem:
    async def test_a_contact_is_read_through_the_overview_under_the_brief_s_scope(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        person = uuid4()
        overview = AsyncMock(return_value=_evidence({"open_commitments": [{"subject": "x"}]}))
        monkeypatch.setattr(sender_module, "build_overview_evidence", overview)
        monkeypatch.setattr(
            sender_module, "overview_payload", lambda evidence: {"person": "Claire Martin"}
        )

        known = await read_sender(person, MailSender("contact", "Claire Martin"), "used")

        assert (known.status, known.payload, known.unavailable) == (
            "used",
            {"person": "Claire Martin"},
            ("memories",),
        )
        user_id, name, scope = overview.await_args.args
        assert (user_id, name) == (person, "Claire Martin")
        # Never the mail searches (up to nine provider calls), never the private SMS.
        assert not scope.includes(OverviewSection.EMAILS)
        assert not scope.includes(OverviewSection.SMS)
        assert scope.includes(OverviewSection.OPEN_LOOPS) and scope.includes(OverviewSection.EVENTS)
        assert scope.max_items == MAIL_ANALYSIS_SENDER_ITEMS_MAX

    async def test_a_contact_with_nothing_on_record_is_empty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        nothing = _evidence({"open_commitments": [], "open_commitments_total": 0, "events": []})
        monkeypatch.setattr(
            sender_module, "build_overview_evidence", AsyncMock(return_value=nothing)
        )
        known = await read_sender(uuid4(), MailSender("contact", "Claire Martin"), "used")
        assert (known.status, known.payload) == ("empty", None)

    @pytest.mark.parametrize(
        "failure",
        [OverviewEvidenceUnavailable("Claire Martin"), TimeoutError()],
        ids=["relationship unreadable", "timeout"],
    )
    async def test_an_overview_that_could_not_be_read_says_so(
        self, monkeypatch: pytest.MonkeyPatch, failure: Exception
    ) -> None:
        monkeypatch.setattr(
            sender_module, "build_overview_evidence", AsyncMock(side_effect=failure)
        )
        known = await read_sender(uuid4(), MailSender("contact", "Claire Martin"), "used")
        assert (known.status, known.payload) == ("unavailable", None)

    async def test_a_name_alone_a_stranger_or_an_unread_book_never_reads_anyone(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        overview = AsyncMock()
        monkeypatch.setattr(sender_module, "build_overview_evidence", overview)
        cases = [
            (MailSender("name_only", "Claire Martin"), "used", "used"),
            (MailSender("unknown"), "used", "empty"),
            (MailSender("reader"), "used", "empty"),
            (MailSender("unknown"), "disabled", "disabled"),
            (MailSender("unknown"), "unavailable", "unavailable"),
        ]
        for sender, book_status, status in cases:
            known = await read_sender(uuid4(), sender, book_status)
            assert (known.status, known.payload) == (status, None), sender
        overview.assert_not_awaited()
