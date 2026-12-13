"""One door for an answer read without cards: Telegram's Markdown and a device's plain text."""

import pytest

from src.domains.agents.display.answer_text import (
    answer_markdown,
    answer_plain_text,
    strip_html_cards,
)

pytestmark = pytest.mark.unit

_CARDS = '<div class="lia-response-wrapper"><div class="lia-card">Paris 12 °C</div></div>'


def test_the_cards_under_a_markdown_answer_are_left_out_and_its_prose_kept() -> None:
    content = f"Demain : **réunion** à 9 h.\n\n{_CARDS}"

    assert answer_markdown(content) == "Demain : **réunion** à 9 h."
    assert answer_plain_text(content) == "Demain : réunion à 9 h."


def test_an_html_document_is_read_as_its_prose_and_its_cards_left_out() -> None:
    content = f'<div class="lia-response"><p>Il fera <strong>beau</strong>.</p></div>{_CARDS}'

    text = answer_plain_text(content)

    assert "beau" in text and "Paris 12" not in text
    assert "<" not in text and "*" not in text


def test_plain_text_carries_no_mark_and_keeps_its_lines_and_addresses() -> None:
    text = answer_plain_text("# Titre\n\n- **A** [le lien](https://x.example/a)\n- B")

    assert "#" not in text and "*" not in text and "](" not in text
    assert "le lien (https://x.example/a)" in text
    assert text.count("\n") >= 2


def test_cards_alone_read_as_nothing() -> None:
    assert answer_plain_text(_CARDS) == ""
    assert answer_plain_text("") == ""


def test_the_telegram_formatter_reads_the_one_implementation() -> None:
    from src.infrastructure.channels.telegram import formatter

    assert formatter.answer_markdown is answer_markdown
    assert formatter.strip_html_cards is strip_html_cards
