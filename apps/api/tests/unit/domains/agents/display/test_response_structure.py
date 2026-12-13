"""A model-authored answer reaches the screen as the tree its vocabulary declares.

Measured on production, 2026-11-23: a daily briefing opened two key-value lists
on ``<div class="lia-kv">`` and ended them with ``</dl>``. A browser ignores an
end tag that closes nothing, so neither list ever closed, and ``.lia-kv`` being
a two-column grid, the whole answer after it was laid out as grid cells — five
headings of six and both tables, unreadable at 1280 px and cut at 390 px. Of the
669 HTML answers then stored, nine carried a structural defect of this class.

The normaliser holds the answer to the declared vocabulary
(``response_vocabulary``): every shape below is one of those nine, with its
words replaced. What it never does is the other half of the contract: change a
byte of a conformant answer, or a word of any answer.
"""

from __future__ import annotations

import re
from collections import Counter

import pytest

from src.core.constants import HTML_RESPONSE_TAG_MAX_CHARS
from src.domains.agents.display.response_structure import (
    ResponseStructureNormalizer,
    StructureRepair,
    normalize_response_structure,
    settle_response_structure,
)
from src.domains.agents.prompts import load_prompt
from src.infrastructure.observability.metrics_registry import (
    html_response_structure_answers_total,
    html_response_structure_repairs_total,
)
from tests.support.cpu_growth import measure_growth

pytestmark = pytest.mark.unit

ROOT = '<div class="lia-response">'
_TAG = re.compile(r"<[^<>]*>")


def _answer(*lines: str) -> str:
    """A whole answer: its root, the given lines, the root's end."""
    return "\n".join([ROOT, *lines, "</div>"])


def _words(text: str) -> str:
    """The answer without its tags: what a reader reads."""
    return _TAG.sub("", text)


def _normalized(text: str) -> str:
    return normalize_response_structure(text)[0]


def _streamed(pieces: list[str]) -> str:
    """What a reader of the token stream receives when the answer comes as ``pieces``."""
    normalizer = ResponseStructureNormalizer()
    return "".join(normalizer.feed(piece) for piece in pieces) + normalizer.flush()


def _chunked(text: str, size: int) -> list[str]:
    return [text[start : start + size] for start in range(0, len(text), size)]


#: The production defect of 2026-11-23: a key-value list opened on a ``div`` and
#: ended on the element the directive names, twice, the rest of the answer after it.
KV_ON_DIV_ENDED_AS_DL = _answer(
    "<p>Lead sentence.</p>",
    "<h2>Agenda</h2>",
    '<div class="lia-kv">',
    "<dt>Time</dt>",
    "<dd><strong>Meeting</strong></dd>",
    "</dl>",
    "<p>A paragraph after the list.</p>",
    "<h2>Tasks</h2>",
    '<div class="lia-kv">',
    "<dt>Due</dt>",
    "<dd>Yesterday</dd>",
    "</dl>",
    "<h2>Weather</h2>",
    "<table><thead><tr><th>Day</th></tr></thead><tbody><tr><td>Mon</td></tr></tbody></table>",
)
KV_AS_WRITTEN_BY_THE_DIRECTIVE = KV_ON_DIV_ENDED_AS_DL.replace(
    '<div class="lia-kv">', '<dl class="lia-kv">'
)

#: 2026-11-12: the same slip, ended on the element it was opened on.
KV_ON_DIV_ENDED_AS_DIV = _answer(
    '<div class="lia-kv">', "<dt>Status</dt><dd>Active</dd>", "</div>", "<p>After.</p>"
)
#: 2026-11-13 and 2026-11-19: the steps of a procedure on a ``div``.
STEPS_ON_DIV = _answer(
    '<div class="lia-steps">', "<li>First.</li>", "<li>Second.</li>", "</ol>", "<p>After.</p>"
)
#: 2026-10-13: an answer cut by its output budget inside a callout.
CUT_INSIDE_A_CALLOUT = (
    f'{ROOT}\n<h2>Outcome</h2>\n<div class="lia-callout lia-callout-warning">\n'
    '<p class="lia-callout__title">Careful</p>\n<p>The sentence the budget cut'
)
#: 2026-09-14: an answer cut inside a code block.
CUT_INSIDE_A_CODE_BLOCK = f'{ROOT}\n<pre><code class="language-python">value = compute(\n'
#: 2026-11-04: emphasis opened and never closed.
STRONG_NEVER_CLOSED = _answer("<p><strong>Three points matter.</p>", "<p>The rest is plain.</p>")
#: A list the model never ended at all.
KV_NEVER_ENDED = _answer(
    '<dl class="lia-kv">', "<dt>Region</dt>", "<dd>West</dd>", "<p>After.</p>", "<h2>Next</h2>"
)
CALLOUT_NEVER_ENDED = _answer(
    '<div class="lia-callout lia-callout-info">',
    "<p>A caveat.</p>",
    "<h2>Next section</h2>",
    "<p>Its text.</p>",
)

#: 2026-12-13, a 06:30 routine: each row's title, a line break, then its detail as bare
#: text and links. The rows lay their parts out on named tracks; text written outside
#: a part became anonymous grid items in the first free track — the title's track 0 px
#: wide, the row 1 103 px wide, cut by the list's edge (measured on the real sheet).
ROWS_OF_BARE_TEXT = _answer(
    '<ul class="lia-rows">',
    '<li><strong>Title one</strong><br>Detail with <a href="https://example.test/1">a link</a></li>',
    '<li><strong>Title two</strong><br>Second detail <a href="https://example.test/2">source</a></li>',
    "</ul>",
)
ROWS_OF_PLAIN_ITEMS = _answer(
    '<ul class="lia-rows">',
    "<li>First plain item</li>",
    "<li>Second <em>plain</em> item</li>",
    "</ul>",
)
ROWS_OF_PARAGRAPHS = _answer(
    '<ul class="lia-rows">', "<li><p>A paragraph title</p><p>A detail paragraph</p></li>", "</ul>"
)
#: A timeline entry with no time, or its words and emphasis written straight in it:
#: each run became its own grid item (a sentence laid out word group per line).
TIMELINE_OF_BARE_ENTRIES = _answer(
    '<ol class="lia-timeline">',
    "<li><time>09:00</time>Breakfast with <strong>Ada</strong></li>",
    "<li>No time, <em>still</em> an entry</li>",
    "</ol>",
)

MALFORMED = {
    "kv-on-div-ended-as-dl": KV_ON_DIV_ENDED_AS_DL,
    "kv-on-div-ended-as-div": KV_ON_DIV_ENDED_AS_DIV,
    "steps-on-div": STEPS_ON_DIV,
    "cut-inside-a-callout": CUT_INSIDE_A_CALLOUT,
    "cut-inside-a-code-block": CUT_INSIDE_A_CODE_BLOCK,
    "strong-never-closed": STRONG_NEVER_CLOSED,
    "kv-never-ended": KV_NEVER_ENDED,
    "callout-never-ended": CALLOUT_NEVER_ENDED,
    "rows-wrapped-in-themselves": _answer(
        '<div class="lia-rows">',
        '<ul class="lia-rows">',
        "<li><time>06:43</time> <strong>One</strong></li>",
        "</ul>",
        "</div>",
        "<p>After.</p>",
    ),
    "rows-of-bare-text-and-links": ROWS_OF_BARE_TEXT,
    "rows-of-plain-items": ROWS_OF_PLAIN_ITEMS,
    "rows-of-paragraphs": ROWS_OF_PARAGRAPHS,
    "timeline-of-bare-entries": TIMELINE_OF_BARE_ENTRIES,
}


def _directive_snippets() -> dict[str, str]:
    """Every piece of markup the directive shows the model: its example, its schemas."""
    directive = str(load_prompt("html_response_directive"))
    example = re.search(r"<canonical_example>\n(.*?)\n</canonical_example>", directive, re.S)
    assert example is not None, "the directive lost its canonical example"
    snippets = {"canonical-example": example.group(1)}
    schemas = re.search(
        r"<output_specifications>\n(.*?)\n</output_specifications>", directive, re.S
    )
    assert schemas is not None, "the directive lost its component schemas"
    for number, markup in re.findall(r"^(\d+)\. [^`]*`(<.*>)`", schemas.group(1), re.M):
        snippets[f"schema-{number}"] = f"{ROOT}{markup}</div>"
    return snippets


DIRECTIVE_SNIPPETS = _directive_snippets()

CONFORMANT = {
    **DIRECTIVE_SNIPPETS,
    "markdown-answer": "A plain answer with 3 < 4, a `<div>` in code and **bold**.\n\n- one\n- two",
    "comparison-signs": _answer("<p>Keep a < b and x<y, and 5 > 3.</p>"),
    "omitted-optional-ends": _answer(
        "<ul><li>One<li>Two</ul>", '<dl class="lia-kv"><dt>A<dd>B<dt>C<dd>D</dl>', "<p>Open"
    ),
    "escaped-code": _answer(
        '<pre><code class="language-python">if a &lt; b:\n    run()\n</code></pre>'
    ),
    "comment": _answer("<!-- a note with a <div> in it -->", "<p>Text.</p>"),
    "flow-inside-a-value": _answer(
        '<dl class="lia-kv"><dt>Notes</dt><dd><p>First.</p><ul><li>Item</li></ul></dd></dl>'
    ),
    "heading-inside-a-column": _answer(
        '<div class="lia-columns"><div><h3>A</h3><p>One.</p></div><div><h3>B</h3><p>Two.</p></div></div>'
    ),
    "void-elements": _answer("<p>Line one<br>line two<br/>line three</p>", "<hr>", "<hr />"),
    "text-after-the-root": _answer("<p>Body.</p>") + "\n\nA sentence after the root.",
    "a-composed-page": _answer(
        '<div class="lia-lead">',
        '<p class="lia-lead__kicker">Monday briefing</p>',
        '<p class="lia-lead__title">A quiet day, with <strong>one late task</strong>.</p>',
        "</div>",
        '<h2><span class="material-symbols-outlined">calendar_month</span>Agenda</h2>',
        '<ol class="lia-timeline">',
        "<li><time>18:30</time><p><strong>Lesson</strong></p><p>One guest has not answered.</p></li>",
        "<li><time>20:00</time><p>Dinner</p></li>",
        "</ol>",
        '<h2><span class="material-symbols-outlined">mail</span>Inbox</h2>',
        '<ul class="lia-rows">',
        '<li><time>06:43</time> <strong>Digest</strong> <span class="lia-rows__meta">Ten topics</span>'
        ' <span class="lia-chip">News</span></li>',
        '<li><strong>Receipt</strong> <span class="lia-rows__meta">Two files attached</span></li>',
        "</ul>",
        '<div class="lia-stats">',
        '<div class="lia-stat lia-stat--bad"><span class="lia-stat__value">0.5</span>'
        '<span class="lia-stat__label">Felt</span></div>',
        "</div>",
    ),
    "sections-in-plain-wrappers": _answer(
        "<section><h2>First</h2><p>One.</p></section>",
        "<div><h2>Second</h2><p>Two.</p></div>",
    ),
    "nothing": "",
}


class TestAConformantAnswerIsLeftAsWritten:
    """The other half of the contract: nothing the grammar accepts is touched."""

    @pytest.mark.parametrize("name", sorted(CONFORMANT))
    def test_not_a_byte_changes(self, name: str) -> None:
        text, repairs = normalize_response_structure(CONFORMANT[name])
        assert text == CONFORMANT[name]
        assert not repairs

    def test_the_directive_shows_every_component_it_declares(self) -> None:
        """A snippet per schema line, or this guard reads an empty set and passes."""
        assert len(DIRECTIVE_SNIPPETS) >= 8


class TestAComponentSitsOnItsElement:
    """The class decides: a component written on another element is put on its own."""

    def test_the_list_ended_as_the_directive_names_it_closes_there(self) -> None:
        text, repairs = normalize_response_structure(KV_ON_DIV_ENDED_AS_DL)
        assert text == KV_AS_WRITTEN_BY_THE_DIRECTIVE
        assert repairs == Counter({StructureRepair.REHOMED: 2})

    def test_the_end_tag_follows_the_element(self) -> None:
        text, repairs = normalize_response_structure(KV_ON_DIV_ENDED_AS_DIV)
        assert text == _answer(
            '<dl class="lia-kv">', "<dt>Status</dt><dd>Active</dd>", "</dl>", "<p>After.</p>"
        )
        assert repairs == Counter({StructureRepair.REHOMED: 1, StructureRepair.END_TAG_RESOLVED: 1})

    def test_the_steps_of_a_procedure_are_an_ordered_list(self) -> None:
        assert _normalized(STEPS_ON_DIV) == _answer(
            '<ol class="lia-steps">',
            "<li>First.</li>",
            "<li>Second.</li>",
            "</ol>",
            "<p>After.</p>",
        )

    def test_every_attribute_is_kept_as_written(self) -> None:
        written = _answer(
            "<DIV id='k' class='lia-kv extra' data-x=\"1\"><dt>A</dt><dd>B</dd></DIV>"
        )
        assert _normalized(written) == _answer(
            "<dl id='k' class='lia-kv extra' data-x=\"1\"><dt>A</dt><dd>B</dd></dl>"
        )


class TestTheEnrichedVocabularyIsHeldTheSameWay:
    """A lead, a timeline, a set of rows: declared once, held by the same rules."""

    def test_a_timeline_is_an_ordered_list(self) -> None:
        written = _answer(
            '<div class="lia-timeline">', "<li><time>09:00</time><p>Stand-up</p></li>", "</ol>"
        )
        assert _normalized(written) == _answer(
            '<ol class="lia-timeline">', "<li><time>09:00</time><p>Stand-up</p></li>", "</ol>"
        )

    def test_rows_are_an_unordered_list(self) -> None:
        written = _answer('<div class="lia-rows">', "<li><strong>One</strong></li>", "</div>")
        assert _normalized(written) == _answer(
            '<ul class="lia-rows">', "<li><strong>One</strong></li>", "</ul>"
        )

    def test_rows_never_ended_close_before_the_paragraph(self) -> None:
        written = _answer('<ul class="lia-rows">', "<li><strong>One</strong></li>", "<p>After.</p>")
        text, repairs = normalize_response_structure(written)
        assert text == _answer(
            '<ul class="lia-rows">', "<li><strong>One</strong></li>", "</ul><p>After.</p>"
        )
        assert repairs == Counter({StructureRepair.CLOSED_BEFORE_FOREIGN_BLOCK: 1})

    def test_a_timeline_entry_holds_its_paragraphs(self) -> None:
        """The blocks of an entry are the entry's: only a block beside the entries ends the list."""
        written = _answer(
            '<ol class="lia-timeline">',
            "<li><time>09:00</time><p>One.</p><p>Two.</p></li>",
            "</ol>",
        )
        assert normalize_response_structure(written) == (written, Counter())

    def test_a_component_wrapped_in_itself_is_written_once(self) -> None:
        """Measured on the enriched vocabulary, 2026-11-23 (2 answers of 48): rows
        wrapped in a ``div`` of their own class. Ending the wrapper before the list
        would leave an empty, bordered shell above the real one."""
        written = _answer(
            '<div class="lia-rows">',
            '<ul class="lia-rows">',
            "<li><strong>One</strong></li>",
            "</ul>",
            "</div>",
            "<p>After.</p>",
        )
        text, repairs = normalize_response_structure(written)
        assert text == _answer(
            '<ul class="lia-rows">',
            "",
            "<li><strong>One</strong></li>",
            "",
            "</ul>",
            "<p>After.</p>",
        )
        assert repairs == Counter(
            {
                StructureRepair.REHOMED: 1,
                StructureRepair.DUPLICATE_WRAPPER_DROPPED: 1,
                StructureRepair.END_TAG_RESOLVED: 1,
            }
        )

    def test_a_component_inside_a_filled_one_is_not_a_wrapper(self) -> None:
        """Only an opening that comes FIRST in its twin is the same component
        written twice: after an entry, a second list is a block the first cannot hold."""
        written = _answer(
            '<ul class="lia-rows">',
            "<li><strong>One</strong></li>",
            '<ul class="lia-rows">',
            "<li><strong>Two</strong></li>",
            "</ul>",
        )
        text, repairs = normalize_response_structure(written)
        assert StructureRepair.DUPLICATE_WRAPPER_DROPPED not in repairs
        assert text.count('<ul class="lia-rows">') == 2

    def test_a_lead_never_ended_closes_before_the_first_section(self) -> None:
        written = _answer(
            '<div class="lia-lead">', '<p class="lia-lead__title">The answer.</p>', "<h2>First</h2>"
        )
        assert _normalized(written) == _answer(
            '<div class="lia-lead">',
            '<p class="lia-lead__title">The answer.</p>',
            "</div><h2>First</h2>",
        )


class TestAnItemLaidOutOnTracksHoldsItsWordsInItsParts:
    """Inline content is never refused, and a track layout must draw it: a run of it
    written in an item outside the item's parts is written inside the part declared
    for it (ADR-177 amendment 2026-12-13)."""

    def test_a_row_s_detail_after_its_title_is_its_detail_line(self) -> None:
        assert _normalized(ROWS_OF_BARE_TEXT) == _answer(
            '<ul class="lia-rows">',
            '<li><strong>Title one</strong><span class="lia-rows__meta">Detail with '
            '<a href="https://example.test/1">a link</a></span></li>',
            '<li><strong>Title two</strong><span class="lia-rows__meta">Second detail '
            '<a href="https://example.test/2">source</a></span></li>',
            "</ul>",
        )

    def test_a_row_with_no_title_writes_its_words_on_its_text_line(self) -> None:
        assert _normalized(ROWS_OF_PLAIN_ITEMS) == _answer(
            '<ul class="lia-rows">',
            '<li><span class="lia-rows__text">First plain item</span></li>',
            '<li><span class="lia-rows__text">Second <em>plain</em> item</span></li>',
            "</ul>",
        )

    def test_a_row_s_paragraphs_are_its_text_then_its_detail(self) -> None:
        assert _normalized(ROWS_OF_PARAGRAPHS) == _answer(
            '<ul class="lia-rows">',
            '<li><span class="lia-rows__text">A paragraph title</span>'
            '<span class="lia-rows__meta">A detail paragraph</span></li>',
            "</ul>",
        )

    def test_a_timeline_entry_s_words_are_one_paragraph(self) -> None:
        assert _normalized(TIMELINE_OF_BARE_ENTRIES) == _answer(
            '<ol class="lia-timeline">',
            "<li><time>09:00</time><p>Breakfast with <strong>Ada</strong></p></li>",
            "<li><p>No time, <em>still</em> an entry</p></li>",
            "</ol>",
        )

    def test_the_parts_a_row_writes_are_left_as_written(self) -> None:
        row = _answer(
            '<ul class="lia-rows"><li><time>06:43</time> <strong>Digest</strong> '
            '<span class="lia-rows__meta">Ten topics</span> <span class="lia-chip">News</span>'
            ' <div class="lia-media" data-media="m1"></div></li></ul>'
        )
        assert _normalized(row) == row

    def test_paragraphs_left_open_in_a_row_end_as_paragraphs_do(self) -> None:
        assert _normalized(
            _answer('<ul class="lia-rows"><li><p>Title<p>Detail</li></ul>')
        ) == _answer(
            '<ul class="lia-rows"><li><span class="lia-rows__text">Title</span>'
            '<span class="lia-rows__meta">Detail</span></li></ul>'
        )

    def test_inside_its_words_a_break_and_an_emphasis_are_kept(self) -> None:
        row = _answer(
            '<ul class="lia-rows"><li>One line<br>and <strong>bold</strong> words</li></ul>'
        )
        assert _normalized(row) == _answer(
            '<ul class="lia-rows"><li><span class="lia-rows__text">One line<br>and '
            "<strong>bold</strong> words</span></li></ul>"
        )

    def test_a_part_after_the_words_ends_their_run(self) -> None:
        row = _answer(
            '<ul class="lia-rows"><li>Plain words <span class="lia-chip">Tag</span></li></ul>'
        )
        assert _normalized(row) == _answer(
            '<ul class="lia-rows"><li><span class="lia-rows__text">Plain words </span>'
            '<span class="lia-chip">Tag</span></li></ul>'
        )

    def test_a_paragraph_s_attributes_are_kept_when_it_becomes_a_part(self) -> None:
        row = _answer('<ul class="lia-rows"><li><p class="note" lang="en">Words</p></li></ul>')
        assert _normalized(row) == _answer(
            '<ul class="lia-rows"><li><span class="lia-rows__text note" lang="en">Words</span>'
            "</li></ul>"
        )

    def test_a_list_inside_a_row_is_not_its_words(self) -> None:
        nested = _answer(
            '<ul class="lia-rows"><li><strong>Title</strong><ul><li>Plain</li></ul></li></ul>'
        )
        assert _normalized(nested) == nested


class TestAComponentHoldsOnlyWhatItDeclares:
    """A component left open ends where the first block it cannot hold begins."""

    def test_a_list_never_ended_closes_before_the_paragraph(self) -> None:
        text, repairs = normalize_response_structure(KV_NEVER_ENDED)
        assert text == _answer(
            '<dl class="lia-kv">',
            "<dt>Region</dt>",
            "<dd>West</dd>",
            "</dl><p>After.</p>",
            "<h2>Next</h2>",
        )
        assert repairs == Counter({StructureRepair.CLOSED_BEFORE_FOREIGN_BLOCK: 1})

    def test_tiles_never_ended_close_before_the_paragraph(self) -> None:
        written = _answer(
            '<div class="lia-stats">',
            '<div class="lia-stat"><span class="lia-stat__value">4</span>',
            "<p>After.</p>",
        )
        assert _normalized(written) == _answer(
            '<div class="lia-stats">',
            '<div class="lia-stat"><span class="lia-stat__value">4</span>',
            "</div></div><p>After.</p>",
        )

    def test_a_chip_never_ended_closes_with_its_paragraph(self) -> None:
        written = _answer('<p>Due <span class="lia-chip lia-chip--red">Late</p>', "<p>After.</p>")
        assert _normalized(written) == _answer(
            '<p>Due <span class="lia-chip lia-chip--red">Late</span></p>', "<p>After.</p>"
        )

    def test_a_tile_written_with_other_inline_elements_is_left_alone(self) -> None:
        """Leniency is the point: only a block the layout cannot hold closes a component."""
        written = _answer(
            '<div class="lia-stats"><div class="lia-stat"><strong class="lia-stat__value">4</strong>'
            '<em class="lia-stat__label">Now</em></div></div>'
        )
        assert normalize_response_structure(written) == (written, Counter())


class TestNoComponentHoldsASection:
    """Every component still open when a section starts ends there: the loss stops at one section."""

    def test_a_callout_never_ended_closes_before_the_next_section(self) -> None:
        text, repairs = normalize_response_structure(CALLOUT_NEVER_ENDED)
        assert text == _answer(
            '<div class="lia-callout lia-callout-info">',
            "<p>A caveat.</p>",
            "</div><h2>Next section</h2>",
            "<p>Its text.</p>",
        )
        assert repairs == Counter({StructureRepair.CLOSED_AT_HEADING: 1})

    def test_what_a_component_left_open_inside_it_ends_with_it(self) -> None:
        """A plain wrapper is no component: only what stands inside an open
        component, the component included, ends before the heading."""
        written = _answer(
            "<section>",
            '<div class="lia-callout"><div><p>Caveat.</p>',
            "<h2>Next</h2>",
            "</section>",
        )
        text, repairs = normalize_response_structure(written)
        assert text == _answer(
            "<section>",
            '<div class="lia-callout"><div><p>Caveat.</p>',
            "</div></div><h2>Next</h2>",
            "</section>",
        )
        assert repairs == Counter({StructureRepair.CLOSED_AT_HEADING: 2})

    def test_a_disclosure_never_ended_closes_before_the_next_section(self) -> None:
        written = _answer(
            '<details class="lia-collapsible"><summary>More</summary><p>Detail.</p>',
            "<h2>Next</h2>",
        )
        assert _normalized(written) == _answer(
            '<details class="lia-collapsible"><summary>More</summary><p>Detail.</p>',
            "</details><h2>Next</h2>",
        )


class TestWhatIsLeftOpenIsClosedInWriting:
    """A reader that counts tags and a reader that builds a tree read the same answer."""

    def test_an_answer_cut_inside_a_callout_is_closed(self) -> None:
        text, repairs = normalize_response_structure(CUT_INSIDE_A_CALLOUT)
        assert text == CUT_INSIDE_A_CALLOUT + "</div></div>"
        assert repairs == Counter({StructureRepair.CLOSED_AT_END: 2})

    def test_an_answer_cut_inside_a_code_block_is_closed(self) -> None:
        assert (
            _normalized(CUT_INSIDE_A_CODE_BLOCK) == CUT_INSIDE_A_CODE_BLOCK + "</code></pre></div>"
        )

    def test_a_component_inside_a_code_block_is_a_quotation(self) -> None:
        """Markup a code block shows unescaped is read as the browser reads it, never repaired."""
        written = _answer('<pre><code><div class="lia-kv"><p>x</p></div></code></pre>')
        assert normalize_response_structure(written) == (written, Counter())

    def test_emphasis_never_closed_ends_with_its_paragraph(self) -> None:
        text, repairs = normalize_response_structure(STRONG_NEVER_CLOSED)
        assert text == _answer(
            "<p><strong>Three points matter.</strong></p>", "<p>The rest is plain.</p>"
        )
        assert repairs == Counter({StructureRepair.CLOSED_BY_PARENT_END: 1})

    def test_an_end_tag_that_closes_nothing_is_removed(self) -> None:
        written = _answer("<p>One.</p></span>", "</dl>", "<p>Two.</p>")
        text, repairs = normalize_response_structure(written)
        assert text == _answer("<p>One.</p>", "", "<p>Two.</p>")
        assert repairs == Counter({StructureRepair.STRAY_END_DROPPED: 2})

    def test_a_self_closed_element_that_cannot_be_is_written_as_a_pair(self) -> None:
        """A browser reads ``<span/>`` as an OPEN span; a tag counter reads it closed."""
        written = _answer('<p>Icon <span class="material-symbols-outlined"/> label.</p>')
        text, repairs = normalize_response_structure(written)
        assert text == _answer('<p>Icon <span class="material-symbols-outlined"></span> label.</p>')
        assert repairs == Counter({StructureRepair.SELF_CLOSING_EXPANDED: 1})


class TestNothingButTagsEverChanges:
    """The normaliser moves tags. It never writes, drops or reorders a word."""

    @pytest.mark.parametrize("name", sorted(MALFORMED))
    def test_the_words_are_the_words_written(self, name: str) -> None:
        assert _words(_normalized(MALFORMED[name])) == _words(MALFORMED[name])

    @pytest.mark.parametrize("name", sorted(MALFORMED))
    def test_a_repaired_answer_is_conformant(self, name: str) -> None:
        repaired = _normalized(MALFORMED[name])
        assert repaired != MALFORMED[name]
        assert normalize_response_structure(repaired) == (repaired, Counter())


EVERY_ANSWER = {**CONFORMANT, **MALFORMED}


class TestEverySplitReadsTheSame:
    """Where a provider cuts its deltas is arbitrary: the stream writes the final text."""

    @pytest.mark.parametrize("name", sorted(EVERY_ANSWER))
    def test_every_cut_in_two(self, name: str) -> None:
        answer = EVERY_ANSWER[name]
        expected = _normalized(answer)
        for cut in range(len(answer) + 1):
            assert _streamed([answer[:cut], answer[cut:]]) == expected, cut

    @pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 13, 21, 40])
    def test_every_chunk_size(self, size: int) -> None:
        for name, answer in EVERY_ANSWER.items():
            assert _streamed(_chunked(answer, size)) == _normalized(answer), name

    def test_only_an_unfinished_tag_is_held_back(self) -> None:
        """Text reaches the reader as it arrives: the stream is never slowed by a filter."""
        normalizer = ResponseStructureNormalizer()
        assert normalizer.feed(f"{ROOT}<p>Hello wor") == f"{ROOT}<p>Hello wor"
        assert normalizer.feed('ld</p><dl class="lia') == "ld</p>"
        assert normalizer.feed('-kv"><dt>A') == '<dl class="lia-kv"><dt>A'

    def test_a_less_than_sign_never_holds_the_answer_back_for_long(self) -> None:
        normalizer = ResponseStructureNormalizer()
        normalizer.feed(f"{ROOT}<p>If a <b")
        released = normalizer.feed("x" * HTML_RESPONSE_TAG_MAX_CHARS)
        assert released.startswith("<b"), "an unfinished tag held more than its bound"


#: Each witness with the size at which its large run costs enough to be judged.
HOSTILE = {
    "unfinished-tags": (lambda n: ROOT + "<b " * n, 12000),
    "a-long-unfinished-tag": (lambda n: ROOT + ("<b " + "x" * 500) * n, 150),
    "less-than-signs": (lambda n: ROOT + "a < b <" * n, 4000),
    "deep-nesting": (lambda n: ROOT + "<div><span>" * n, 2000),
    "stray-ends": (lambda n: ROOT + "</dl></div></span>" * n, 4000),
    "stray-ends-under-deep-nesting": (lambda n: ROOT + "<div>" * n + "</dl>" * n, 4000),
    "components-wrapped-in-themselves": (
        lambda n: ROOT + '<div class="lia-rows"><ul class="lia-rows"><li>x</li></ul></div>' * n,
        1500,
    ),
    "unclosed-components": (
        lambda n: ROOT + '<div class="lia-callout"><p>x' * n + "<h2>t</h2>",
        2000,
    ),
    "headings-under-plain-wrappers": (lambda n: ROOT + "<div>" * n + "<h2>t</h2>" * n, 3000),
    "comments": (lambda n: ROOT + "<!-- -" * n, 12000),
}


class TestTheCostGrowsWithTheAnswer:
    """The filter runs on every streamed token: it reads each character a bounded number of times."""

    @pytest.mark.parametrize("witness", sorted(HOSTILE))
    def test_four_times_the_text_costs_no_more_than_eight_times(self, witness: str) -> None:
        make, size = HOSTILE[witness]
        growth = measure_growth(normalize_response_structure, make(size), make(4 * size))
        assert growth.linear, f"{witness}: {growth.describe()} — super-linear"

    @pytest.mark.parametrize("witness", sorted(HOSTILE))
    def test_token_by_token_costs_no_more(self, witness: str) -> None:
        make, size = HOSTILE[witness]

        def stream(text: str) -> None:
            _streamed(_chunked(text, 7))

        growth = measure_growth(stream, make(size), make(4 * size))
        assert growth.linear, f"{witness}: {growth.describe()} — super-linear"


def _counted(counter: object, **labels: str) -> float:
    return counter.labels(**labels)._value.get()  # type: ignore[attr-defined]


class TestTheAnswerIsCounted:
    """A repair nobody sees is a defect nobody learns of: every HTML answer leaves a verdict."""

    def test_a_repaired_answer_is_counted_with_each_repair(self) -> None:
        answers = _counted(html_response_structure_answers_total, verdict="repaired")
        rehomed = _counted(html_response_structure_repairs_total, kind="rehomed")
        settled = settle_response_structure(KV_ON_DIV_ENDED_AS_DL, run_id="run-structure")
        assert settled == KV_AS_WRITTEN_BY_THE_DIRECTIVE
        assert _counted(html_response_structure_answers_total, verdict="repaired") == answers + 1
        assert _counted(html_response_structure_repairs_total, kind="rehomed") == rehomed + 2

    def test_a_conformant_answer_is_counted_as_such(self) -> None:
        answers = _counted(html_response_structure_answers_total, verdict="conformant")
        answer = DIRECTIVE_SNIPPETS["canonical-example"]
        assert settle_response_structure(answer, run_id="run-structure") == answer
        assert _counted(html_response_structure_answers_total, verdict="conformant") == answers + 1

    def test_an_answer_that_is_not_html_is_not_counted(self) -> None:
        before = {
            verdict: _counted(html_response_structure_answers_total, verdict=verdict)
            for verdict in ("conformant", "repaired")
        }
        assert settle_response_structure("Plain **Markdown**.", run_id="run-structure") == (
            "Plain **Markdown**."
        )
        after = {
            verdict: _counted(html_response_structure_answers_total, verdict=verdict)
            for verdict in ("conformant", "repaired")
        }
        assert after == before
