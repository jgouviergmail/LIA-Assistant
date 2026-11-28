"""A long body served in parts under a token budget, never cut mid-sentence (``core.text_paging``).

What must hold: a short body is one part, untouched; parts break at paragraphs; a paragraph
too large breaks at its lines and a line too large travels whole; a part past the end is the
last, one below one the first; an empty body is one empty part; a part followed by others
names the next one to ask for. An excerpt — a text's beginning or its end — holds its budget
to the token, filled from its own edge, cut at paragraphs, then at a word.
"""

from __future__ import annotations

import pytest

from src.core.text_paging import paginate_body, text_head, text_tail
from src.core.token_budget import count_external_tokens

pytestmark = [pytest.mark.unit]


def _paragraph(index: int, words: int = 120) -> str:
    return " ".join(f"word{index}n{i}" for i in range(words)) + "."


class TestPaginateBody:
    def test_a_short_body_is_one_part_and_untouched(self) -> None:
        text, total = paginate_body("Hello.\n\nWorld.", part=1, part_tokens=1_000)
        assert (text, total) == ("Hello.\n\nWorld.", 1)

    def test_parts_break_at_paragraphs_never_mid_sentence(self) -> None:
        paragraphs = [_paragraph(i) for i in range(5)]
        body = "\n\n".join(paragraphs)
        per_paragraph = count_external_tokens(paragraphs[0])
        budget = per_paragraph * 2 + 10  # two paragraphs fit, the third does not

        first, total = paginate_body(body, part=1, part_tokens=budget)

        assert total == 3
        assert first.startswith(paragraphs[0])
        assert paragraphs[1] in first
        assert paragraphs[2] not in first
        assert "[continued: part 1/3" in first and "part=2" in first

    def test_the_last_part_carries_no_continuation(self) -> None:
        paragraphs = [_paragraph(i) for i in range(5)]
        body = "\n\n".join(paragraphs)
        budget = count_external_tokens(paragraphs[0]) * 2 + 10

        last, total = paginate_body(body, part=3, part_tokens=budget)

        assert total == 3
        assert last.startswith(paragraphs[4])
        assert "[continued" not in last

    def test_a_part_past_the_end_is_the_last_part(self) -> None:
        paragraphs = [_paragraph(i) for i in range(5)]
        body = "\n\n".join(paragraphs)
        budget = count_external_tokens(paragraphs[0]) * 2 + 10

        text, total = paginate_body(body, part=99, part_tokens=budget)

        assert total == 3
        assert text.startswith(paragraphs[4])

    def test_a_part_below_one_is_the_first_part(self) -> None:
        body = "\n\n".join(_paragraph(i) for i in range(3))
        text, _ = paginate_body(body, part=0, part_tokens=50)
        assert text.startswith(_paragraph(0)[:20])

    def test_an_oversized_paragraph_breaks_at_lines_then_travels_whole(self) -> None:
        """No paragraph is ever cut mid-sentence: a single paragraph larger than
        the budget breaks at its lines, and a single line larger than the budget
        is served whole — the budget is exceeded, never the sentence."""
        lines = [_paragraph(i, words=60) for i in range(4)]
        body = "\n".join(lines)  # one paragraph, four lines
        budget = count_external_tokens(lines[0]) + 5

        first, total = paginate_body(body, part=1, part_tokens=budget)

        assert total == 4
        assert first.startswith(lines[0])
        assert lines[1] not in first

        huge_line = _paragraph(9, words=400)
        whole, total_single = paginate_body(huge_line, part=1, part_tokens=20)
        assert total_single == 1
        assert whole == huge_line

    def test_an_empty_body_is_one_empty_part(self) -> None:
        assert paginate_body("", part=1, part_tokens=100) == ("", 1)


class TestAnExcerptHoldsItsBudget:
    """A reader that must HOLD a budget (every mail the inbox analysis reads) takes a text's
    beginning or end, never a part: what a paragraph or a line too large carries is cut to the
    token, at a word when the text has words."""

    def test_the_beginning_of_one_giant_line_is_held_to_the_token_at_a_word(self) -> None:
        line = " ".join(f"mot{index}" for index in range(20_000))  # no line break at all

        head = text_head(line, 300)

        assert count_external_tokens(head) <= 300
        assert line.startswith(head) and len(head) > 300
        assert line[len(head)] == " ", "cut after a whole word"

    def test_the_end_of_one_giant_line_is_held_to_the_token_at_a_word(self) -> None:
        line = " ".join(f"mot{index}" for index in range(20_000))

        tail = text_tail(line, 200)

        assert count_external_tokens(tail) <= 200
        assert line.endswith(tail) and tail.startswith("mot")
        assert line[-len(tail) - 1] == " ", "cut before a whole word"

    def test_a_text_without_spaces_is_still_held(self) -> None:
        chinese = "请在十二月十日前支付这张发票" * 3_000

        head, tail = text_head(chinese, 120), text_tail(chinese, 120)

        assert 0 < count_external_tokens(head) <= 120 and chinese.startswith(head)
        assert 0 < count_external_tokens(tail) <= 120 and chinese.endswith(tail)

    def test_the_beginning_keeps_whole_paragraphs_then_the_start_of_the_next(self) -> None:
        first = "Bonjour Camille,"
        second = " ".join(f"détail{index}" for index in range(3_000))
        body = f"{first}\n\n{second}\n\nMerci."

        head = text_head(body, 150)

        assert head.startswith(f"{first}\n\ndétail0 ")
        assert count_external_tokens(head) <= 150 and body.startswith(head)

    def test_the_end_is_filled_from_the_end_not_a_remainder(self) -> None:
        """The last paragraphs fill the budget backwards: a signature alone is never the end
        read when the request just before it fits."""
        paragraphs = [_paragraph(index, words=40) for index in range(30)]
        asked = "Peux-tu me confirmer ta présence avant vendredi ?"
        body = "\n\n".join([*paragraphs, asked, "Claire"])

        tail = text_tail(body, 120)

        assert tail.endswith(f"{asked}\n\nClaire") and body.endswith(tail)
        assert count_external_tokens(tail) <= 120

    def test_a_text_within_the_budget_is_untouched(self) -> None:
        short = "Bonjour,\n\nTout est prêt.\n\nClaire"
        assert text_head(short, 100) == short == text_tail(short, 100)
        assert text_head("", 100) == "" == text_tail("", 100)
