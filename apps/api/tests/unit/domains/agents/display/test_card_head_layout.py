"""What a card says first, and where (owner requests 2026-11-24).

An e-mail opens on its envelope; beside it, as an event beside its leaf, what
the mail is and where it stands, the subject (the card's title), then when the
mail came; who wrote, from which address and what the mail holds read under it. Its
fold reads the whole excerpt before the content it previews. An event reads
its category, the person's answer and its own status above its title, beside
its date leaf, and its time band holds the schedule alone.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from bs4 import BeautifulSoup, Tag

from src.core.i18n_cards import card_label
from src.core.i18n_classification import classification_label
from src.core.i18n_v3 import V3Messages
from src.core.mail_reply_state import REPLY_STATE_KEY
from src.domains.agents.display.components.base import RenderContext, render_card_top
from src.domains.agents.display.components.email_card import EmailCard
from src.domains.agents.display.components.event_card import EventCard

pytestmark = pytest.mark.unit

LANGUAGES = ["fr", "en", "de", "es", "it", "zh-CN"]

CLASSIFICATION = {
    "kind": "event",
    "category": "professional",
    "evidence_scope": "event",
    "evaluated_at": "2026-11-20T08:00:00Z",
    "valid_until": "2026-11-21T08:00:00Z",
}


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _one(node: BeautifulSoup | Tag, selector: str) -> Tag:
    found = node.select(selector)
    assert len(found) == 1, f"{selector}: {len(found)}"
    return found[0]


def _words(mark: Tag) -> str:
    """A mark's words, without the name of the glyph that leads it."""
    return "".join(
        text
        for text in mark.find_all(string=True)
        if text.parent is None
        or "material-symbols-outlined" not in (text.parent.get("class") or [])
    ).strip()


def _mail(**fields: object) -> dict[str, object]:
    return {
        "id": "m1",
        "subject": "Votre voyage à Lyon est confirmé",
        "from": "Camille Martin <camille@example.test>",
        "date": "2026-11-18T09:30:00Z",
        "snippet": "Retrouvez les informations utiles.",
        "body": "Bonjour,\nVotre réservation est confirmée.",
        **fields,
    }


def _email(data: dict[str, object], language: str = "fr") -> BeautifulSoup:
    return _soup(
        EmailCard().render(
            data, RenderContext(language=language, timezone="Europe/Paris"), with_wrapper=False
        )
    )


class TestAnEmailHead:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_the_subject_then_the_date_stand_beside_the_envelope(self, language: str) -> None:
        card = _email(_mail(), language)
        head = _one(card, ".lia-email__overview > .lia-card-top.lia-email__head")
        assert head.find(class_="lia-illus", recursive=False) is not None
        info = _one(head, ":scope > .lia-card-top__info")
        _marks, title, date = info.find_all(recursive=False)
        assert title["class"] == ["lia-card-top__title", "lia-email__subject"]
        assert title.get_text() == "Votre voyage à Lyon est confirmé"
        assert date["class"] == ["lia-card-top__subtitle"]
        assert date.get_text(strip=True)
        # One title per card: the sender is no longer headed as one.
        assert len(card.select(".lia-card-top__title")) == 1

    def test_the_sender_and_its_address_read_under_the_envelope(self) -> None:
        card = _email(_mail())
        overview = _one(card, ".lia-email__overview")
        children = list(overview.find_all(recursive=False))
        assert "lia-email__head" in children[0]["class"]
        sender_block = children[1]
        assert sender_block["class"] == ["lia-email__from"]
        sender = _one(sender_block, ".lia-email__sender")
        assert sender.name == "a"
        assert sender["href"] == "mailto:camille@example.test"
        assert sender.get_text() == "Camille Martin"
        assert _one(sender_block, ".lia-email__address").get_text() == "camille@example.test"
        # The envelope's markup carries its look in the sheet, never inline.
        assert not overview.select("[style]")

    def test_an_address_said_as_the_name_is_not_said_twice(self) -> None:
        card = _email(_mail(**{"from": "paul@example.test"}))
        sender_block = _one(card, ".lia-email__from")
        assert _one(sender_block, ".lia-email__sender").get_text() == "paul@example.test"
        assert not sender_block.select(".lia-email__address")

    def test_a_sender_with_no_address_is_named_without_a_link(self) -> None:
        card = _email(_mail(**{"from": "Camille Martin"}))
        sender = _one(card, ".lia-email__from .lia-email__sender")
        assert sender.name == "span"
        assert sender.get_text() == "Camille Martin"

    def test_a_mail_with_no_date_draws_no_empty_date_line(self) -> None:
        data = _mail()
        del data["date"]
        card = _email(data)
        assert not card.select(".lia-email__head .lia-card-top__subtitle")

    def test_a_long_subject_is_shown_whole(self) -> None:
        subject = "Programme détaillé du séminaire annuel " * 4 + "FIN"
        card = _email(_mail(subject=subject))
        assert _one(card, ".lia-email__head .lia-email__subject").get_text() == subject


class TestAnEmailsMarks:
    """As an event's: what the mail is and where it stands, above its subject."""

    @staticmethod
    def _marked(language: str = "fr") -> BeautifulSoup:
        now = datetime.now(UTC)
        return _email(
            _mail(
                labelIds=["INBOX", "STARRED", "Voyages/Lyon"],
                attachments=[{"filename": "Billet.pdf", "mimeType": "application/pdf"}],
                threadCount=3,
                classification={
                    "kind": "email",
                    "category": "personal",
                    "evidence_scope": "snippet",
                    "evaluated_at": now.isoformat(),
                    "valid_until": (now + timedelta(minutes=5)).isoformat(),
                },
                **{
                    REPLY_STATE_KEY: {
                        "version": "mail-reply-state-v1",
                        "status": "answered",
                        "observed_at": now.isoformat(),
                        "valid_until": (now + timedelta(minutes=2)).isoformat(),
                    }
                },
            ),
            language,
        )

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_category_labels_and_states_read_above_the_subject(self, language: str) -> None:
        card = self._marked(language)
        info = _one(card, ".lia-email__head > .lia-card-top__info")
        overline, subject, _date = info.find_all(recursive=False)
        assert overline["class"] == ["lia-card-top__overline"]
        assert "lia-email__subject" in subject["class"]
        marks = [
            _words(mark)
            for mark in overline.select(".content-classification-badge, .lia-chip")
            if not mark.find_parent(class_="lia-email__signals")
        ]
        assert marks == [
            classification_label("personal", language),
            "Voyages › Lyon",
            card_label("email_answered", language),
        ]

    def test_what_the_mail_holds_stays_under_the_sender(self) -> None:
        # Each file by its name on the card itself (owner request 2026-12-02), never a count.
        card = self._marked()
        overview = _one(card, ".lia-email__overview")
        files = _one(overview, ":scope > .lia-attachments")
        assert files.find_previous_sibling(class_="lia-email__from") is not None
        assert [name.get_text() for name in files.select(".lia-attachment__name")] == ["Billet.pdf"]
        assert not overview.select(":scope > .lia-chip-row")
        assert not overview.select(":scope > .lia-classification")

    def test_a_mail_said_to_hold_files_none_listed_keeps_one_chip(self) -> None:
        overview = _one(_email(_mail(hasAttachment=True)), ".lia-email__overview")
        row = _one(overview, ":scope > .lia-chip-row")
        assert [chip["class"][1] for chip in row.select(".lia-chip")] == ["lia-chip--attach"]
        assert not overview.select(".lia-attachments")

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_unread_star_urgency_and_the_conversation_lead_the_marks_line(
        self, language: str
    ) -> None:
        # One shape, the conversation chip's, at the head's top right corner;
        # starred and important are ONE star, urgency a red « ! » (owner requests
        # 2026-11-24); the date line says the date alone.
        now = datetime.now(UTC)
        card = _email(
            _mail(
                labelIds=["UNREAD", "IMPORTANT", "STARRED"],
                threadCount=3,
                classification={
                    "kind": "email",
                    "category": "professional",
                    "priority": "urgent",
                    "evidence_scope": "snippet",
                    "evaluated_at": now.isoformat(),
                    "valid_until": (now + timedelta(minutes=5)).isoformat(),
                },
            ),
            language,
        )
        overline = _one(card, ".lia-email__head .lia-card-top__overline")
        signals = _one(overline, ":scope > .lia-email__signals")
        # First in the line: it floats to its top right corner.
        assert overline.find_all(recursive=False)[0] is signals
        unread, star, urgent, conversation = signals.find_all(recursive=False)
        for chip in (unread, star, conversation):
            assert chip["class"][:2] == ["lia-chip", "lia-chip--thread"]
        assert _one(unread, ".material-symbols-outlined").get_text() == "mark_email_unread"
        assert unread["title"] == V3Messages.get_unread(language).capitalize()
        assert _one(star, ".material-symbols-outlined").get_text() == "star"
        assert star["title"] == (
            f"{card_label('email_starred', language)} · {V3Messages.get_important(language)}"
        )
        assert urgent["class"][:2] == ["lia-chip", "lia-chip--red"]
        assert _one(urgent, ".lia-email__signal-mark").get_text() == "!"
        assert urgent["title"] == classification_label("urgent", language)
        assert _words(conversation) == "3"
        # Neither the star nor urgency is said a second time among the marks.
        marks = _one(overline, ":scope > .lia-email__marks").get_text()
        assert classification_label("urgent", language) not in marks
        assert card_label("email_starred", language) not in marks
        assert classification_label("professional", language) in marks
        date = _one(card, ".lia-email__head .lia-card-top__subtitle")
        assert not date.select(".material-symbols-outlined")

    @pytest.mark.parametrize(
        ("labels", "named"),
        [(["STARRED"], "email_starred"), (["IMPORTANT"], "important")],
    )
    def test_starred_or_important_alone_is_one_star_named_so(
        self, labels: list[str], named: str
    ) -> None:
        card = _email(_mail(labelIds=labels))
        (star,) = _one(card, ".lia-email__signals").find_all(recursive=False)
        assert _one(star, ".material-symbols-outlined").get_text() == "star"
        assert star["title"] == (
            card_label("email_starred", "fr")
            if named == "email_starred"
            else V3Messages.get_important("fr")
        )

    def test_a_read_unflagged_single_mail_has_no_signal(self) -> None:
        card = _email(_mail(labelIds=["INBOX"]))
        assert not card.select(".lia-email__signals")

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_a_mail_with_no_mark_reads_normal(self, language: str) -> None:
        # Owner request 2026-11-25: every head has its line of marks, so the
        # envelope stands beside the same three lines on every mail.
        card = _email(_mail(), language)
        info = _one(card, ".lia-email__head > .lia-card-top__info")
        overline, subject, _date = info.find_all(recursive=False)
        assert overline["class"] == ["lia-card-top__overline"]
        assert "lia-email__subject" in subject["class"]
        (mark,) = overline.select(".lia-email__marks > .lia-chip")
        assert mark["class"] == ["lia-chip"]
        assert _words(mark) == card_label("email_normal", language)

    def test_a_marked_mail_is_not_called_normal(self) -> None:
        marks = _one(self._marked(), ".lia-email__marks").get_text()
        assert card_label("email_normal", "fr") not in marks

    def test_an_urgent_mail_with_no_other_mark_is_not_called_normal(self) -> None:
        now = datetime.now(UTC)
        card = _email(
            _mail(
                classification={
                    "kind": "email",
                    "category": "unknown",
                    "priority": "urgent",
                    "evidence_scope": "snippet",
                    "evaluated_at": now.isoformat(),
                    "valid_until": (now + timedelta(minutes=5)).isoformat(),
                },
            )
        )
        assert _one(card, ".lia-email__signals .lia-email__signal-mark").get_text() == "!"
        assert not card.select(".lia-email__marks")

    def test_a_draft_says_draft_and_not_normal(self) -> None:
        card = _email(_mail(labelIds=["DRAFT"], to="paul@example.test"))
        marks = [_words(mark) for mark in card.select(".lia-email__marks > .lia-chip")]
        assert marks == [card_label("mailbox_draft", "fr")]


class TestAnEmailFold:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_the_whole_excerpt_reads_before_the_content(self, language: str) -> None:
        excerpt = "Opening words. " * 20 + "RECEIVED_FACT"
        card = _email(_mail(snippet=excerpt, body="A different complete message."), language)
        labels = [label.get_text() for label in card.select("details .lia-sec .lia-sec__label")]
        excerpt_label = card_label("excerpt", language)
        content_label = V3Messages.get_email_content(language)
        assert labels.index(excerpt_label) < labels.index(content_label)
        fold = str(_one(card, "details"))
        assert fold.index("RECEIVED_FACT") < fold.index("A different complete message.")


def _event(language: str = "fr", **fields: object) -> BeautifulSoup:
    data: dict[str, object] = {
        "id": "e1",
        "summary": "Revue trimestrielle",
        "start": {"dateTime": "2026-11-26T14:00:00+01:00"},
        "end": {"dateTime": "2026-11-26T15:30:00+01:00"},
        **fields,
    }
    return _soup(
        EventCard().render(
            data, RenderContext(language=language, timezone="Europe/Paris"), with_wrapper=False
        )
    )


class TestAnEventHead:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_category_answer_and_status_read_above_the_title(self, language: str) -> None:
        card = _event(
            language,
            status="tentative",
            classification=CLASSIFICATION,
            attendees=[{"email": "me@example.test", "self": True, "responseStatus": "accepted"}],
        )
        info = _one(card, ".lia-event__invitation .lia-card-top__info")
        overline, title = info.find_all(recursive=False)
        assert overline["class"] == ["lia-card-top__overline"]
        assert "lia-card-top__title" in title["class"]
        marks = [
            _words(mark)
            for mark in overline.select(".content-classification-badge, .lia-chip, .lia-badge")
        ]
        assert marks == [
            classification_label("professional", language),
            card_label("rsvp_accepted", language),
            V3Messages.get_tentative(language),
        ]
        # The time band keeps the schedule alone.
        band = _one(card, ".lia-event__schedule")
        assert not band.select(".lia-classification, .lia-badge, .lia-chip--green")

    def test_an_event_with_no_mark_draws_no_empty_line(self) -> None:
        card = _event()
        assert not card.select(".lia-card-top__overline")
        assert _one(card, ".lia-event__invitation .lia-card-top__title")

    def test_a_cancelled_event_says_so_above_its_title(self) -> None:
        card = _event(status="cancelled")
        overline = _one(card, ".lia-card-top__overline")
        assert overline.get_text(strip=True) == V3Messages.get_cancelled("fr")

    def test_a_start_with_no_end_keeps_its_hour(self) -> None:
        card = _event(end=None)
        band = _one(card, ".lia-event__schedule")
        assert "14:00" in band.get_text()
        assert _one(card, ".lia-event__date-sheet")

    def test_a_time_band_with_nothing_to_say_is_not_drawn(self) -> None:
        card = _event(start=None, end=None)
        assert not card.select(".lia-event__schedule")
        assert _one(card, ".lia-card-top__title").get_text() == "Revue trimestrielle"


class TestTheSharedCardHead:
    def test_an_overline_reads_before_the_title(self) -> None:
        head = _soup(
            render_card_top(
                "event",
                "blue",
                '<span class="lia-card-top__title">T</span>',
                overline_html="<b>M</b>",
            )
        )
        info = _one(head, ".lia-card-top__info")
        overline, title = info.find_all(recursive=False)
        assert overline["class"] == ["lia-card-top__overline"]
        assert overline.get_text() == "M"
        assert title.get_text() == "T"

    def test_no_overline_draws_no_line(self) -> None:
        head = _soup(render_card_top("event", "blue", '<span class="lia-card-top__title">T</span>'))
        assert not head.select(".lia-card-top__overline")
