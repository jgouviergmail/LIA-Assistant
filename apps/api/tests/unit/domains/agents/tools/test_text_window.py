"""A document is read by stated windows, never cut in silence (owner request 2026-11-26).

``read_document_tool`` cut every document at 20 000 characters and said « truncated »; the model
read the flag as « the file stops here » and summarised a PV as ending mid-resolution. A window
says where it starts, where it ends, how long the whole text is and where the next one starts.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.domains.agents.tools import text_window
from src.domains.agents.tools.text_window import (
    TextWindow,
    read_window_budget,
    window_fields,
    window_message,
    window_of,
)
from src.domains.agents.utils.token_utils import count_tokens

pytestmark = pytest.mark.unit

_PARAGRAPH = "Résolution 11-3 : le calendrier des appels de fonds travaux est adopté à l'unanimité."


def _document(paragraphs: int) -> str:
    return "\n".join(f"{index}. {_PARAGRAPH}" for index in range(paragraphs))


def test_a_text_that_fits_comes_whole() -> None:
    text = _document(5)
    window = window_of(text, 0, 10_000)
    assert window == TextWindow(
        content=text, offset=0, end=len(text), total_chars=len(text), next_offset=None
    )


def test_a_long_text_is_cut_at_a_line_and_says_where_the_rest_starts() -> None:
    text = _document(400)
    window = window_of(text, 0, 500)
    assert window.next_offset == window.end < window.total_chars == len(text)
    assert text[window.end - 1] == "\n" or text[window.end] == "\n"
    assert count_tokens(window.content) <= 500
    following = window_of(text, window.end, 500)
    assert following.offset == window.end
    assert text[: following.end].endswith(following.content)


def test_reading_on_from_each_next_offset_rebuilds_the_whole_text() -> None:
    text = _document(300)
    parts: list[str] = []
    offset: int | None = 0
    while offset is not None:
        window = window_of(text, offset, 300)
        parts.append(window.content)
        offset = window.next_offset
    assert "".join(parts) == text


def test_a_text_with_no_line_break_is_cut_at_a_blank_never_in_a_word() -> None:
    text = " ".join(["appel"] * 5_000)
    window = window_of(text, 0, 200)
    assert window.content.endswith(" ") or text[window.end] == " "


def test_an_offset_past_the_end_reads_nothing_and_says_the_end_was_reached() -> None:
    text = _document(3)
    window = window_of(text, len(text) + 50, 1_000)
    assert window == TextWindow(
        content="", offset=len(text), end=len(text), total_chars=len(text), next_offset=None
    )


def test_a_negative_offset_reads_from_the_start() -> None:
    assert window_of("abc", -4, 100).offset == 0


def test_the_fields_and_the_sentence_say_the_cut() -> None:
    window = TextWindow(content="x", offset=0, end=20_000, total_chars=26_105, next_offset=20_000)
    assert window_fields(window) == {
        "offset": 0,
        "end": 20_000,
        "total_chars": 26_105,
        "next_offset": 20_000,
    }
    sentence = window_message("PV AG 2017", window)
    assert "0-20000 of 26105" in sentence and "offset=20000" in sentence
    whole = TextWindow(content="x", offset=0, end=10, total_chars=10, next_offset=None)
    assert "offset=" not in window_message("PV", whole)


def test_the_budget_is_the_smaller_slot_s_less_its_envelope() -> None:
    budgets = {"react_agent": 25_000, "response": 12_000}
    with patch.object(text_window, "slot_tool_result_budget", side_effect=budgets.__getitem__):
        assert read_window_budget() == 12_000 - text_window.TEXT_WINDOW_ENVELOPE_TOKENS
    with patch.object(text_window, "slot_tool_result_budget", return_value=100):
        assert read_window_budget() == text_window.TEXT_WINDOW_MIN_TOKENS
