"""« How an answer becomes Markdown » has one door, in the core (ADR-291).

``html_to_markdown`` moved here from ``rag_spaces/processing`` so a reader that
only wants the conversion — the export of one discussion — does not have to
import a document-processing domain for it. The knowledge spaces and the kept
answers still reach the SAME function through their historical import.
"""

from __future__ import annotations

import pytest

from src.core.html_markdown import as_markdown, html_to_markdown, is_html_document

pytestmark = pytest.mark.unit


def test_markdown_is_kept_as_written() -> None:
    answer = "**Two** steps:\n\n1. `x < y`\n2. done"

    assert as_markdown(answer) == answer


def test_a_comparison_in_prose_is_not_taken_for_markup() -> None:
    answer = "if x<a and b>c then stop"

    assert as_markdown(answer) == answer


def test_an_html_answer_becomes_markdown() -> None:
    answer = '<div class="lia-response"><h2>Plan</h2><p>Two <strong>steps</strong>.</p></div>'

    markdown = as_markdown(answer)

    assert "## Plan" in markdown
    assert "**steps**" in markdown
    assert "<" not in markdown


def test_an_icon_name_never_reaches_the_text() -> None:
    """An icon is a ligature NAME the font turns into a glyph, never a word of
    the answer: a kept answer read « ## calendar\\_monthAgenda » (2026-11-23)."""
    answer = (
        '<div class="lia-response">'
        '<h2><span class="material-symbols-outlined">calendar_month</span>Agenda</h2>'
        '<p><span class="lia-chip lia-chip--green">'
        '<span class="material-symbols-outlined">schedule</span>Soon</span></p></div>'
    )

    markdown = as_markdown(answer)

    assert "## Agenda" in markdown
    assert "Soon" in markdown
    assert "calendar" not in markdown and "schedule" not in markdown


def test_a_figure_and_its_label_stay_apart() -> None:
    """Two spans of the response vocabulary drawn apart on screen (a tile's figure
    and its label) read « 0.5Felt » once flattened (measured 2026-11-23)."""
    answer = (
        '<div class="lia-response"><div class="lia-stats"><div class="lia-stat">'
        '<span class="lia-stat__value">0.5</span><span class="lia-stat__label">Felt</span>'
        "</div></div></div>"
    )

    assert "0.5 Felt" in as_markdown(answer)


def test_adjacent_spans_of_another_document_are_left_as_written() -> None:
    """Highlighted code glues its spans on purpose: only the vocabulary's are parted."""
    page = '<div><p><span class="k">def</span><span class="p">(</span>x<span>)</span></p></div>'

    assert "def(x)" in html_to_markdown(page)


def test_scripts_and_styles_never_reach_the_text() -> None:
    answer = "<div><style>.x{color:red}</style><script>alert(1)</script><p>Hello</p></div>"

    markdown = as_markdown(answer)

    assert "Hello" in markdown
    assert "alert" not in markdown and "color" not in markdown


#: A Markdown answer that carries an HTML block: valid Markdown as it stands (measured on a
#: development base, 2026-11-12: 5 of 2 184 visible answers).
MARKDOWN_WITH_A_BLOCK = (
    "**Plan** for *Thursday*:\n\n1. book the room\n2. send the agenda\n\n"
    '<div class="note"><p>Bring the <b>minutes</b>.</p></div>\n\nSee you `soon`.'
)


def test_a_markdown_answer_carrying_an_html_block_is_kept_as_written() -> None:
    assert as_markdown(MARKDOWN_WITH_A_BLOCK) == MARKDOWN_WITH_A_BLOCK


@pytest.mark.parametrize(
    "answer",
    ["  <div><p>Two <b>steps</b></p></div>", "\n<p>One</p><p>Two</p>"],
)
def test_an_answer_opening_on_a_tag_is_a_document_and_is_converted(answer: str) -> None:
    assert is_html_document(answer)
    assert "<" not in as_markdown(answer)


@pytest.mark.parametrize("answer", ["<3 thank you", "< 10 € is cheap", MARKDOWN_WITH_A_BLOCK, ""])
def test_what_is_not_a_document_is_never_converted(answer: str) -> None:
    assert not is_html_document(answer)
    assert as_markdown(answer) == answer


def test_the_knowledge_spaces_reach_the_same_door() -> None:
    from src.domains.rag_spaces import processing

    assert processing.html_to_markdown is html_to_markdown
