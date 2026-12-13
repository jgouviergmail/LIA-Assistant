"""Every e-mail provider produces the SAME vocabulary at its client boundary (ADR-287).

Until 2026-09-15 the "unified format" was the Gmail format: the Graph and IMAP
normalisers FABRICATED a ``payload.headers`` list, a Gmail ``labelIds`` and an
``internalDate`` so that readers written for Gmail would not notice — while
the Graph body stayed raw HTML (converted late, in the agent formatter) and the
IMAP body was flattened by a regex that lost every paragraph and link. A
third provider imitating the first is not a contract: the contract is the
:class:`EmailMessage` vocabulary, and each normaliser is measured against it
on a real-shaped payload. Gmail keeps its native tree until the builder drops
it (ADR-286); the two others fabricate nothing.
"""

from __future__ import annotations

import base64
import time
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from src.domains.connectors.clients import microsoft_outlook_client
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.normalizers.email_message import EmailMessage
from src.domains.connectors.clients.normalizers.email_normalizer import normalize_imap_message
from src.domains.connectors.clients.normalizers.html_text import html_to_text, strip_html_to_line
from src.domains.connectors.clients.normalizers.microsoft_email_normalizer import (
    normalize_graph_message,
)
from src.domains.connectors.clients.normalizers.reply_trimming import MIN_KEPT_CHARS
from src.domains.connectors.clients.outlook_message_reads import MESSAGE_FIELDS

pytestmark = [pytest.mark.unit]

HTML_BODY = (
    "<html><body><style>.x{color:red}</style><h1>Weekly digest</h1>"
    "<p>First paragraph with <b>bold</b> text.</p>"
    '<p>Read the <a href="https://example.com/very/long/tracking/url?utm_source=newsletter&amp;utm_id=1234567890">'
    "full story</a> online.</p><ul><li>One</li><li>Two</li></ul></body></html>"
)


def _gmail_full_html_only() -> dict[str, Any]:
    data = base64.urlsafe_b64encode(HTML_BODY.encode()).decode()
    return {
        "id": "18f0a1b2c3d4e5f6",
        "threadId": "18f0a1b2c3d4e5f0",
        "labelIds": ["UNREAD", "INBOX"],
        "snippet": "Weekly digest First paragraph",
        "internalDate": "1789493085929",
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "From", "value": "Alice <alice@example.com>"},
                {"name": "To", "value": "bob@example.com"},
                {"name": "Subject", "value": "Weekly digest"},
                {"name": "Date", "value": "Tue, 15 Sep 2026 10:24:45 -0700"},
            ],
            "parts": [{"mimeType": "text/html", "body": {"data": data}}],
        },
    }


def _graph_message() -> dict[str, Any]:
    return {
        "id": "AAMk-1",
        "conversationId": "conv-1",
        "subject": "Weekly digest",
        "from": {"emailAddress": {"name": "Alice", "address": "alice@example.com"}},
        "toRecipients": [{"emailAddress": {"name": "Bob", "address": "bob@example.com"}}],
        "ccRecipients": [],
        "receivedDateTime": "2026-09-15T17:24:45Z",
        "isRead": False,
        "hasAttachments": True,
        "attachments": [
            {"id": "att-1", "name": "report.pdf", "contentType": "application/pdf", "size": 12}
        ],
        "body": {"contentType": "html", "content": HTML_BODY},
        "bodyPreview": "Weekly digest First paragraph",
    }


def _imap_message() -> SimpleNamespace:
    att = SimpleNamespace(filename="report.pdf", content_type="application/pdf", payload=b"x" * 12)
    return SimpleNamespace(
        uid="42",
        subject="Weekly digest",
        from_="alice@example.com",
        to=("bob@example.com",),
        cc=(),
        bcc=(),
        date=datetime(2026, 9, 15, 17, 24, 45),
        date_str="Tue, 15 Sep 2026 17:24:45 +0000",
        text="",
        html=HTML_BODY,
        attachments=[att],
        flags=(),
    )


def _assert_clean_text_body(body: str) -> None:
    assert "<" not in body, "the body is text, never markup"
    assert ".x{color:red}" not in body, "style blocks are dropped"
    assert "Weekly digest" in body
    assert "First paragraph with bold text." in body
    assert "\n" in body, "paragraphs survive as line breaks"
    assert "One" in body and "Two" in body
    assert "https://example.com/very/long/tracking/url" in body, "links survive with their url"


class TestTheThreeNormalisersSpeakOneVocabulary:
    def test_graph_names_with_commas_remain_single_addresses_on_a_reply(self) -> None:
        from src.domains.connectors.clients.email_compose import reply_recipients

        message = _graph_message()
        message["from"]["emailAddress"]["name"] = "Example, Alice"
        message["replyTo"] = [
            {"emailAddress": {"name": "Help, Desk", "address": "help@example.com"}}
        ]
        out = normalize_graph_message(message)

        assert out["from"] == '"Example, Alice" <alice@example.com>'
        assert reply_recipients(
            out["from"],
            out["to"],
            out["cc"],
            own_address="bob@example.com",
            reply_all=True,
            reply_to=out["reply_to"],
        ) == ('"Help, Desk" <help@example.com>', "")

    def test_gmail_retains_the_reply_address_at_the_client_boundary(self) -> None:
        message = _gmail_full_html_only()
        message["payload"]["headers"].append(
            {"name": "Reply-To", "value": "Help <help@example.com>"}
        )
        GoogleGmailClient._normalize_message_fields(message, "full")

        assert message["reply_to"] == "Help <help@example.com>"
        assert EmailMessage.model_validate(message).reply_to == "Help <help@example.com>"

    def test_graph_retains_the_reply_address_at_the_client_boundary(self) -> None:
        message = _graph_message()
        message["replyTo"] = [{"emailAddress": {"name": "Help", "address": "help@example.com"}}]
        out = normalize_graph_message(message)

        assert out["reply_to"] == "Help <help@example.com>"
        assert EmailMessage.model_validate(out).reply_to == "Help <help@example.com>"

    def test_imap_retains_the_reply_address_at_the_client_boundary(self) -> None:
        message = _imap_message()
        message.reply_to = ("help@example.com",)
        out = normalize_imap_message(message, "INBOX")

        assert out["reply_to"] == "help@example.com"
        assert EmailMessage.model_validate(out).reply_to == "help@example.com"

    def test_every_provider_names_the_message_id_header_at_the_client_boundary(self) -> None:
        # The way back to a mail that moved (a Graph id changes, an IMAP UID names one folder)
        # is its Message-ID: every provider hands it over, as IMAP did alone until 2026-11-25.
        gmail = _gmail_full_html_only()
        gmail["payload"]["headers"].append({"name": "Message-ID", "value": "<m-1@example.com>"})
        GoogleGmailClient._normalize_message_fields(gmail, "full")
        graph = normalize_graph_message({**_graph_message(), "internetMessageId": "<m-2@ex.com>"})
        imap = _imap_message()
        imap.headers = {"message-id": ("<m-3@example.com>",)}

        assert EmailMessage.model_validate(gmail).rfc_message_id == "<m-1@example.com>"
        assert EmailMessage.model_validate(graph).rfc_message_id == "<m-2@ex.com>"
        assert normalize_imap_message(imap, "INBOX")["rfc_message_id"] == "<m-3@example.com>"
        # Graph is asked for it on every read of a message, and of a listing's rows: what
        # marks a page's mails meets a moved one by it (2026-12-02).
        assert "internetMessageId" in MESSAGE_FIELDS.split(",")
        listed = microsoft_outlook_client._MESSAGE_LIST_SELECT_FIELDS.split(",")
        assert "internetMessageId" in listed

    def test_gmail_html_only_message(self) -> None:
        message = _gmail_full_html_only()
        GoogleGmailClient._normalize_message_fields(message, "full")

        contract = EmailMessage.model_validate(message)
        assert contract.provider == "google"
        assert contract.subject == "Weekly digest"
        assert contract.from_ == "Alice <alice@example.com>"
        assert contract.to == "bob@example.com"
        _assert_clean_text_body(contract.body)

    def test_graph_message(self) -> None:
        out = normalize_graph_message(_graph_message())

        assert "payload" not in out, "Graph fabricates no Gmail tree"
        contract = EmailMessage.model_validate(out)
        assert contract.provider == "microsoft"
        assert contract.from_ == "Alice <alice@example.com>"
        assert contract.to == "Bob <bob@example.com>"
        assert contract.attachments[0].filename == "report.pdf"
        assert "UNREAD" in contract.labelIds
        assert contract.internalDate and contract.internalDate.isdigit()
        _assert_clean_text_body(contract.body)

    def test_imap_message(self) -> None:
        out = normalize_imap_message(_imap_message(), "INBOX")

        assert "payload" not in out, "IMAP fabricates no Gmail tree"
        contract = EmailMessage.model_validate(out)
        assert contract.provider == "apple"
        assert contract.from_ == "alice@example.com"
        assert contract.attachments[0].filename == "report.pdf"
        assert contract.labelIds == ["INBOX", "UNREAD"]
        _assert_clean_text_body(contract.body)

    def test_graph_keeps_an_accented_sender_readable(self) -> None:
        # formataddr RFC 2047-encoded every non-ASCII name: the model, the card
        # and the reference matcher read « =?utf-8?b?…?= » instead of a person.
        message = _graph_message()
        message["from"]["emailAddress"]["name"] = "Jérôme Dupont"
        message["toRecipients"] = [
            {"emailAddress": {"name": "Dupont, Hélène", "address": "helene@example.com"}}
        ]
        out = normalize_graph_message(message)

        assert out["from"] == "Jérôme Dupont <alice@example.com>"
        assert out["to"] == '"Dupont, Hélène" <helene@example.com>'
        assert "=?" not in out["from"] + out["to"]

    def test_imap_keeps_the_names_its_headers_carry(self) -> None:
        from imap_tools.utils import EmailAddress

        message = _imap_message()
        message.from_values = EmailAddress("Jérôme Dupont", "alice@example.com")
        message.to_values = (EmailAddress("Bob", "bob@example.com"),)
        message.cc_values = (EmailAddress("Dupont, Hélène", "helene@example.com"),)
        message.reply_to_values = (EmailAddress("Help", "help@example.com"),)
        out = normalize_imap_message(message, "INBOX")

        assert out["from"] == "Jérôme Dupont <alice@example.com>"
        assert out["to"] == "Bob <bob@example.com>"
        assert out["cc"] == '"Dupont, Hélène" <helene@example.com>'
        assert out["reply_to"] == "Help <help@example.com>"

    def test_imap_without_a_from_header_has_no_sender(self) -> None:
        message = _imap_message()
        message.from_values = None
        message.from_ = ""
        assert normalize_imap_message(message, "INBOX")["from"] == ""

    def test_a_reply_reads_the_named_sender_of_every_provider(self) -> None:
        from imap_tools.utils import EmailAddress

        from src.domains.connectors.clients.email_compose import reply_recipients

        imap = _imap_message()
        imap.from_values = EmailAddress("Jérôme Dupont", "alice@example.com")
        graph = _graph_message()
        graph["from"]["emailAddress"]["name"] = "Jérôme Dupont"
        for out in (normalize_imap_message(imap, "INBOX"), normalize_graph_message(graph)):
            to, _cc = reply_recipients(
                out["from"], out["to"], out["cc"], own_address="bob@example.com", reply_all=False
            )
            assert to == "Jérôme Dupont <alice@example.com>"

    def test_a_text_body_is_never_touched(self) -> None:
        msg = _imap_message()
        msg.text = "Plain text with a < b comparison."
        msg.html = ""  # a text message: no layout to read instead
        out = normalize_imap_message(msg, "INBOX")
        assert out["body"] == "Plain text with a < b comparison."

    def test_every_reader_reads_the_layout_over_a_text_part_that_says_nothing(self) -> None:
        """ADR-287 amendment 2026-11-15: the words the layout shows, the same on every mailbox
        (Graph serves one body, its layout, and always did)."""
        stand_in = "To view this email, open it in a client that shows HTML."
        gmail = _gmail_full_html_only()
        encoded = base64.urlsafe_b64encode(stand_in.encode()).decode()
        gmail["payload"]["parts"].insert(0, {"mimeType": "text/plain", "body": {"data": encoded}})
        GoogleGmailClient._normalize_message_fields(gmail, "full")
        imap = _imap_message()
        imap.text = stand_in

        bodies = {
            gmail["body"],
            normalize_graph_message(_graph_message())["body"],
            normalize_imap_message(imap, "INBOX")["body"],
        }

        assert len(bodies) == 1
        _assert_clean_text_body(bodies.pop())


REPLY_TEXT = (
    "Yes, Thursday at 10 works for me, I will book the room.\n\n"
    "On Tue, 15 Sep 2026 at 09:12, Alice <alice@example.com> wrote:\n"
    "> Could we move the review to Thursday?\n"
    "> Alice\n"
)
REPLY_HTML = (
    "<div>Yes, Thursday at 10 works for me, I will book the room.</div><br>"
    "<div>On Tue, 15 Sep 2026 at 09:12, Alice &lt;alice@example.com&gt; wrote:</div>"
    "<blockquote>Could we move the review to Thursday?<br>Alice</blockquote>"
)
OWN_WORDS = "Yes, Thursday at 10 works for me, I will book the room."


class TestTheQuotedHistoryLeavesAtTheClientBoundary:
    """ADR-287: a reply reaches every reader — the registry, the digest, the
    model — with the person's own words alone; the trimming is one door,
    :func:`clean_reply_body`, under the ``emails_trim_quoted_replies`` switch."""

    def test_gmail_reply(self) -> None:
        message = _gmail_full_html_only()
        data = base64.urlsafe_b64encode(REPLY_TEXT.encode()).decode()
        message["payload"]["parts"] = [{"mimeType": "text/plain", "body": {"data": data}}]
        GoogleGmailClient._normalize_message_fields(message, "full")
        assert message["body"] == OWN_WORDS

    def test_graph_reply(self) -> None:
        graph = _graph_message()
        graph["body"] = {"contentType": "html", "content": REPLY_HTML}
        assert normalize_graph_message(graph)["body"] == OWN_WORDS

    @pytest.mark.parametrize("layout", ["", REPLY_HTML], ids=["text-only", "with-layout"])
    def test_imap_reply(self, layout: str) -> None:
        msg = _imap_message()
        msg.text = REPLY_TEXT
        msg.html = layout
        assert normalize_imap_message(msg, "INBOX")["body"] == OWN_WORDS

    def test_the_switch_keeps_the_body_whole(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.core.config import settings

        monkeypatch.setattr(settings, "emails_trim_quoted_replies", False)
        msg = _imap_message()
        msg.text = REPLY_TEXT
        msg.html = ""
        assert normalize_imap_message(msg, "INBOX")["body"] == REPLY_TEXT

    def test_a_bare_thanks_keeps_the_quote_it_answers(self) -> None:
        msg = _imap_message()
        msg.text = "Thanks!\n\nOn Tue, 15 Sep 2026 at 09:12, Alice wrote:\n> Room booked.\n"
        msg.html = ""
        body = normalize_imap_message(msg, "INBOX")["body"]
        assert "Room booked." in body, "below MIN_KEPT_CHARS the quote is what the reader wants"
        assert len("Thanks!") < MIN_KEPT_CHARS


class TestOneHtmlToText:
    def test_html_to_text_keeps_structure_and_links(self) -> None:
        text = html_to_text(HTML_BODY)
        _assert_clean_text_body(text)
        assert (
            "[link](https://example.com/very/long/tracking/url" in text
        ), "a long link keeps its url behind a technical label (ADR-256)"

    def test_strip_html_to_line_is_for_snippets(self) -> None:
        line = strip_html_to_line("<p>HTML &amp; content</p><p>next</p>", max_length=200)
        assert line == "HTML & content next"
        assert strip_html_to_line("<p>" + "x" * 500 + "</p>", max_length=10) == "x" * 10

    def test_a_preheader_padding_never_reaches_a_snippet(self) -> None:
        # A newsletter pads its preview with characters that draw nothing,
        # spaced out: kept, they read as a long blank stretch in the middle of
        # a one-line excerpt (measured 2026-10-22 over forty Gmail previews:
        # 187 ZERO WIDTH NON-JOINER, 84 COMBINING GRAPHEME JOINER, one BOM).
        padded = "Offre &#847; &zwnj; &#847; &zwnj; \ufeff \u200b la semaine"
        assert strip_html_to_line(padded, max_length=200) == "Offre la semaine"

    def test_a_word_keeps_the_joiner_it_is_written_with(self) -> None:
        # Only a run of padding goes: a Persian word needs its non-joiner.
        word = "می\u200cخواهم"
        assert strip_html_to_line(f"من {word}", max_length=200) == f"من {word}"


class TestTheSnippetIsPlainTextOnEveryProvider:
    """Gmail's preview is HTML-escaped where the two others hand over text."""

    def test_gmail_hands_its_escaped_preview_over_decoded(self) -> None:
        message = _gmail_full_html_only()
        message["snippet"] = "J&#39;ai reçu &lt;le devis&gt; &amp; la facture"

        GoogleGmailClient._normalize_message_fields(message, "full")

        assert message["snippet"] == "J'ai reçu <le devis> & la facture"

    def test_gmail_drops_the_preheader_padding_of_its_preview(self) -> None:
        message = _gmail_full_html_only()
        message["snippet"] = "Nouveautés \u034f \u200c \u034f \u200c \ufeff de la semaine"

        GoogleGmailClient._normalize_message_fields(message, "metadata")

        assert message["snippet"] == "Nouveautés de la semaine"

    def test_a_second_normalisation_never_decodes_the_text_again(self) -> None:
        # The mail says « &amp; » in so many words: decoded once it is the
        # text, decoded twice it is a character the sender never wrote.
        message = _gmail_full_html_only()
        message["snippet"] = "Write &amp;amp; in HTML"

        GoogleGmailClient._normalize_message_fields(message, "full")
        GoogleGmailClient._normalize_message_fields(message, "full")

        assert message["snippet"] == "Write &amp; in HTML"


def test_a_snippet_of_hostile_markup_is_read_in_linear_time() -> None:
    """100 000 unclosed « < » cost 3.75 s on the event loop in an Outlook read."""
    started = time.perf_counter()
    strip_html_to_line("<" * 100_000, max_length=200)

    assert time.perf_counter() - started < 1.0
