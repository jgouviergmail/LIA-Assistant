"""The rules no model enforces (``mail_analysis.rules``), each closing a defect read on the bench.

What must hold: one category per pair of axes; urgency settled at every reading on the dates
the answer carries — an action due inside the window presses whatever a model wrote, a date an
information carries promotes nothing, an appointment that changes inside the window presses,
nothing stays urgent past its date or past the window it arrived in; a date is ISO or nothing,
a start is a day and a time or nothing, one that cannot be is refused; an amount is kept only
when the mail writes it, whatever its spelling; how a mail was addressed is computed, never
guessed.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from src.domains.mail_analysis.rules import (
    Addressing,
    addressing,
    days_to_read,
    displayed_category,
    possible_moments,
    pressing,
    read_deadline,
    read_moment,
    read_start,
    reads_as,
    stated_amount,
    trim_words,
)
from src.domains.mail_analysis.vocabulary import MailCategory, MailNature, MailPriority

pytestmark = pytest.mark.unit

ACTION, BILLING, INFO, NOISE = (
    MailNature.ACTION,
    MailNature.BILLING,
    MailNature.INFORMATION,
    MailNature.NOISE,
)
URGENT, IMPORTANT, NORMAL = MailPriority.URGENT, MailPriority.IMPORTANT, MailPriority.NORMAL
MONDAY = date(2026, 11, 23)
OWN = "camille.robert@courriel.example"


@pytest.mark.parametrize(
    ("nature", "priority", "shown"),
    [
        (NOISE, URGENT, MailCategory.NOISE),
        (BILLING, URGENT, MailCategory.BILLING),
        (ACTION, URGENT, MailCategory.URGENT),
        (INFO, URGENT, MailCategory.URGENT),
        (ACTION, IMPORTANT, MailCategory.ACTION),
        (ACTION, NORMAL, MailCategory.ACTION),
        (INFO, IMPORTANT, MailCategory.IMPORTANT),
        (INFO, NORMAL, MailCategory.INFORMATION),
    ],
)
def test_the_shown_category_is_derived_from_the_two_axes(
    nature: MailNature, priority: MailPriority, shown: MailCategory
) -> None:
    assert displayed_category(nature, priority) is shown


def test_every_category_is_reached_by_a_pair_of_the_axes() -> None:
    reached = {displayed_category(n, p) for n in MailNature for p in MailPriority}
    assert reached == set(MailCategory)


def test_a_text_is_held_to_its_bound_at_a_word() -> None:
    held = trim_words("mot " * 200, 220)
    assert len(held) <= 220 and held.endswith("…") and not held.endswith(" …")
    assert trim_words("  deux   espaces ", 40) == "deux espaces"
    # A language written without spaces is cut at the bound, never refused.
    assert len(trim_words("字" * 400, 50)) == 50


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("2026-11-25", date(2026, 11, 25)),
        (" 2026-12-01T12:00 ", date(2026, 12, 1)),
        ("25/11/2026", None),
        ("Wednesday", None),
        ("", None),
    ],
)
def test_a_deadline_is_an_iso_date_or_nothing(written: str, read: date | None) -> None:
    assert read_deadline(written) == read


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("2026-11-25 16:00", datetime(2026, 11, 25, 16, 0)),
        ("2026-11-25T9:05", datetime(2026, 11, 25, 9, 5)),
        ("2026-11-25", None),
        ("2026-11-25 25:00", None),
        ("tomorrow at 10", None),
    ],
)
def test_a_start_is_a_day_and_a_time_or_nothing(written: str, read: datetime | None) -> None:
    assert read_start(written) == read


def test_an_earlier_start_may_be_a_day_alone() -> None:
    assert read_moment("2026-11-25") == date(2026, 11, 25)
    assert read_moment("2026-11-25 10:00") == datetime(2026, 11, 25, 10, 0)
    assert read_moment("last Wednesday") is None


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("34,99", "un montant de 34,99 € TTC"),
        ("34.99", "un montant de 34,99 € TTC"),
        ("€34,99", "un montant de 34,99 € TTC"),
        ("1260", "物业管理费为 1,260.00 元"),
        ("1 240,50 €", "Total : 1.240,50 EUR"),
        ("244", "Der Betrag von 244,00 EUR wurde abgebucht"),
        ("142.5", "The remaining balance of $142.50 is now due."),
    ],
)
def test_an_amount_the_mail_writes_is_kept_whatever_its_spelling(amount: str, text: str) -> None:
    assert stated_amount(amount, text) == amount.strip()


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("35", "un montant de 34,99 € TTC"),
        ("349,90", "un montant de 34,99 € TTC"),
        ("2026", "le 5 décembre 20260 exemplaires"),
        ("quarante euros", "un montant de 40 €"),
        ("", "un montant de 40 €"),
        ("12,14", "pages 12, 14 et 20"),
    ],
)
def test_an_amount_the_mail_does_not_write_is_refused(amount: str, text: str) -> None:
    assert stated_amount(amount, text) == ""


def test_an_action_due_inside_the_window_is_urgent_whatever_a_model_wrote() -> None:
    def press(
        nature: MailNature, priority: MailPriority, deadline: date, today: date
    ) -> MailPriority:
        return pressing(nature, priority, deadline, received=MONDAY, today=today)

    assert press(ACTION, NORMAL, date(2026, 11, 25), MONDAY) is URGENT
    # The window's last day is inside it; the day after is not.
    assert press(ACTION, IMPORTANT, date(2026, 11, 26), MONDAY) is URGENT
    assert press(ACTION, IMPORTANT, date(2026, 11, 27), MONDAY) is IMPORTANT
    # The same mail read days later presses once its date has come close.
    assert press(ACTION, NORMAL, date(2026, 12, 4), date(2026, 12, 1)) is URGENT
    # A date an information announces promotes nothing.
    assert press(INFO, NORMAL, date(2026, 11, 24), MONDAY) is NORMAL
    assert press(INFO, URGENT, date(2026, 11, 24), MONDAY) is URGENT


def test_urgency_does_not_outlive_its_date_nor_its_window() -> None:
    gone = date(2026, 11, 26)
    assert pressing(INFO, URGENT, date(2026, 11, 24), received=MONDAY, today=gone) is NORMAL
    assert pressing(ACTION, URGENT, date(2026, 11, 25), received=MONDAY, today=gone) is NORMAL
    # With no date, what a model called urgent holds for the window after it arrived.
    assert pressing(ACTION, URGENT, None, received=MONDAY, today=gone) is URGENT
    assert pressing(ACTION, URGENT, None, received=MONDAY, today=date(2026, 11, 27)) is NORMAL
    # A far date: nothing urgent past that window; an action presses again as it nears.
    far = date(2026, 12, 10)
    assert pressing(ACTION, URGENT, far, received=MONDAY, today=date(2026, 11, 27)) is NORMAL
    assert pressing(ACTION, URGENT, far, received=MONDAY, today=date(2026, 12, 8)) is URGENT
    # Noise never presses; billing keeps what was said.
    assert pressing(NOISE, URGENT, date(2026, 11, 24), received=MONDAY, today=MONDAY) is NORMAL
    assert pressing(BILLING, IMPORTANT, None, received=MONDAY, today=gone) is IMPORTANT


def test_a_date_past_the_window_is_never_urgent_however_it_is_worded() -> None:
    friday = (date(2026, 11, 27),)
    assert pressing(ACTION, URGENT, date(2026, 11, 27), received=MONDAY, today=MONDAY) is NORMAL
    assert pressing(INFO, URGENT, None, received=MONDAY, today=MONDAY, moments=friday) is NORMAL
    # An appointment moved AWAY from a day inside the window still has that day.
    moved = (date(2026, 12, 1), date(2026, 11, 26))
    assert pressing(INFO, URGENT, None, received=MONDAY, today=MONDAY, moments=moved) is URGENT
    # An action whose appointment falls inside the window presses.
    thursday = (date(2026, 11, 26),)
    assert pressing(ACTION, NORMAL, None, received=MONDAY, today=MONDAY, moments=thursday) is URGENT
    assert pressing(INFO, NORMAL, None, received=MONDAY, today=MONDAY, moments=thursday) is NORMAL


def test_an_appointment_that_changes_inside_the_window_presses() -> None:
    moved = (date(2026, 12, 1), date(2026, 11, 26))
    changed = pressing(
        INFO, IMPORTANT, None, received=MONDAY, today=MONDAY, moments=moved, changed=True
    )
    assert changed is URGENT
    weekend = (date(2026, 11, 28), date(2026, 11, 27))
    outside = pressing(
        INFO, NORMAL, None, received=MONDAY, today=MONDAY, moments=weekend, changed=True
    )
    assert outside is NORMAL


def test_an_appointment_that_cannot_be_is_refused_never_repaired() -> None:
    # Measured 2026-11-24: one answer in three wrote last year's date for a start.
    assert possible_moments(datetime(2025, 11, 25, 16), datetime(2025, 11, 25, 10), MONDAY) == (
        None,
        None,
    )
    # A new start may be today; an earlier one a few days old (a call set again).
    recent = possible_moments(datetime(2026, 11, 23, 17), datetime(2026, 11, 20, 10), MONDAY)
    assert recent == (datetime(2026, 11, 23, 17), datetime(2026, 11, 20, 10))
    assert possible_moments(datetime(2026, 11, 25, 17), date(2026, 11, 2), MONDAY) == (
        datetime(2026, 11, 25, 17),
        None,
    )


def test_the_days_whose_events_are_read_are_the_appointment_s() -> None:
    # Its day, with or without a time, and the day it leaves.
    assert days_to_read(date(2026, 11, 25), datetime(2026, 11, 25, 10)) == (date(2026, 11, 25),)
    assert days_to_read(date(2026, 11, 26), date(2026, 11, 25)) == (
        date(2026, 11, 25),
        date(2026, 11, 26),
    )
    assert days_to_read(None, datetime(2026, 11, 25, 10)) == (date(2026, 11, 25),)
    assert days_to_read(None, None) == ()


def test_how_a_mail_was_addressed_is_computed_never_guessed() -> None:
    assert addressing(f"Camille Robert <{OWN.upper()}>", "", OWN) == Addressing(
        known=True, to_reader=True
    )
    shared = addressing(f"Paul <paul@atelier.example>, {OWN}", "b@x.example", OWN)
    assert (shared.to_reader, shared.others) == (True, 2)
    copied = addressing('"Durand, Paul" <paul@atelier.example>', f"Camille <{OWN}>", OWN)
    assert (copied.to_reader, copied.in_copy, copied.others) == (False, True, 1)
    listed = addressing("equipe@atelier.example, tous@atelier.example", "", OWN)
    assert (listed.to_reader, listed.in_copy, listed.others) == (False, False, 2)
    # What is not known is not said: no recipient header, or no address of the reader's.
    assert addressing("", "", OWN) == Addressing(known=False)
    assert addressing(OWN, "", "") == Addressing(known=False)


@pytest.mark.parametrize(
    ("language", "text", "reads"),
    [
        ("fr", "Claire te demande de confirmer ta présence à la réunion du budget.", True),
        ("fr", "Claire asks you to confirm your attendance at the budget meeting.", False),
        ("en", "Your plumber sent the invoice for the repair of the boiler.", True),
        ("de", "Die Rechnung von der Werkstatt ist bis zum Freitag zu zahlen.", True),
        ("zh-CN", "陈静请你在周四之前交专题稿件。", True),
        ("zh-CN", "Chen Jing asks you to send the article by Thursday.", False),
        ("en", "陈静请你在周四之前交专题稿件。", False),
        # Nothing to vote on: the summary stands.
        ("fr", "OK — 14 h.", None),
    ],
)
def test_whether_a_summary_reads_in_the_reader_s_language(
    language: str, text: str, reads: bool | None
) -> None:
    """A vote of the function words every language table holds, never a proof: a brief told
    in the wrong language gives way to the sort's summary (one family wrote French to an
    English reader, measured 2026-11-23)."""
    assert reads_as(language, text) is reads
