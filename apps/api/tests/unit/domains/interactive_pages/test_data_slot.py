"""The data element of a page: filled by the host, never typed by the writer.

A page built on a dataset does not hold the data in its code. Its writer writes ONE element
with a placeholder; the host puts the whole data in it, and takes it out again before a
writer reads the page (a revision must never be handed a hundred kilobytes to copy back).
"""

from __future__ import annotations

import json

import pytest

from src.domains.interactive_pages.data_slot import (
    DATA_ELEMENT,
    DATA_ELEMENT_ID,
    DATA_PLACEHOLDER,
    SHOWS_ELEMENT_ID,
    declared,
    encoded,
    with_data,
    without_data,
)

pytestmark = pytest.mark.unit

PAGE = (
    "<!doctype html><html><body><main id='app'></main>"
    f"{DATA_ELEMENT}"
    "<script>(function(){var d=JSON.parse(document.getElementById('lia-data').textContent);})();"
    "</script></body></html>"
)
DATA = [{"file": "a.pdf", "document": {}, "records": [{"score": "16,28"}], "remarks": []}]


def test_the_element_the_writer_is_told_is_a_data_block_no_browser_runs() -> None:
    assert DATA_ELEMENT == (
        f'<script type="application/json" id="{DATA_ELEMENT_ID}">{DATA_PLACEHOLDER}</script>'
    )


def test_an_accent_is_a_letter_of_the_page_never_an_escape() -> None:
    # Six characters for one would weigh on the bound a page's data is held to.
    assert encoded(["Épreuve de dos crawlé"]) == '["Épreuve de dos crawlé"]'


@pytest.mark.parametrize(
    "hostile",
    [
        "</script><script>alert(1)</script>",
        "<!-- <script> a comment that would swallow the rest",
        "</SCRIPT >",
        "a < b & c > d",
        'line\u2028separator and \\ backslash and "quote"',
        r"\1 \g<0> a regex template that must stay text",
    ],
)
def test_encoded_data_cannot_end_its_element_and_reads_back_as_it_was(hostile: str) -> None:
    data = [{"file": hostile, "records": [{"text": hostile}]}]

    text = encoded(data)

    assert "<" not in text
    assert json.loads(text) == data
    # Inside a page, what the page's own script parses is the data, to the character.
    filled = with_data(PAGE, text)
    assert filled is not None
    assert without_data(filled) == (PAGE, text)


def test_the_host_fills_the_element_and_nothing_else_of_the_page() -> None:
    text = encoded(DATA)

    filled = with_data(PAGE, text)

    assert filled == PAGE.replace(DATA_PLACEHOLDER, text)


@pytest.mark.parametrize(
    "element",
    [
        '<script type="application/json" id="lia-data">__LIA_DATA__</script>',
        "<script id='lia-data' type='application/json'>__LIA_DATA__</script>",
        '<SCRIPT TYPE="application/json" ID="lia-data">__LIA_DATA__</SCRIPT>',
        '<script\n  type="application/json"\n  id = "lia-data" >\n__LIA_DATA__\n</script >',
        "<script type=application/json id=lia-data>__LIA_DATA__</script>",
        # A writer that put something else in it: the element is the host's to fill.
        '<script type="application/json" id="lia-data">[]</script>',
        '<script type="application/json" id="lia-data"></script>',
    ],
)
def test_the_element_is_found_however_its_writer_spelled_it(element: str) -> None:
    page = f"<body>{element}<script>run()</script></body>"
    text = encoded(DATA)

    filled = with_data(page, text)

    assert filled is not None
    start = filled.index(">", filled.lower().index("<script")) + 1
    assert filled[start : start + len(text)] == text
    assert filled.endswith("<script>run()</script></body>")
    assert without_data(filled)[1] == text


@pytest.mark.parametrize(
    "page",
    [
        "<body><script>var data = [];</script></body>",
        # Another element's attribute that only ends like the id, and another id.
        '<body><script type="application/json" data-id="lia-data">[]</script></body>',
        '<body><script type="application/json" id="lia-data-2">[]</script></body>',
        "<body><script type=application/json id=lia-data-2>[]</script></body>",
        '<body><div id="lia-data">__LIA_DATA__</div></body>',
        # An element that never closes holds nothing a browser would read.
        '<body><script type="application/json" id="lia-data">__LIA_DATA__',
    ],
)
def test_a_page_without_the_element_is_not_filled(page: str) -> None:
    assert with_data(page, encoded(DATA)) is None
    assert without_data(page) == (page, None)


def test_only_the_first_element_is_filled_as_a_browser_reads_only_the_first() -> None:
    page = f"<body>{DATA_ELEMENT}{DATA_ELEMENT}</body>"
    text = encoded(DATA)

    filled = with_data(page, text)

    assert filled == f"<body>{DATA_ELEMENT.replace(DATA_PLACEHOLDER, text)}{DATA_ELEMENT}</body>"


def test_a_page_whose_element_is_still_empty_carries_no_data() -> None:
    assert without_data(PAGE) == (PAGE, None)


def test_taking_the_data_out_gives_the_writer_the_page_it_wrote() -> None:
    text = encoded(DATA * 400)
    filled = with_data(PAGE, text)
    assert filled is not None

    page, held = without_data(filled)

    assert page == PAGE
    assert held == text
    assert len(page) < len(filled) // 10


def test_a_page_of_many_unclosed_script_tags_is_read_in_bounded_time() -> None:
    # Each opening tag is looked at over a bounded span: a page made of thousands of them
    # costs what its size costs, never its size squared (ADR-326).
    page = "<script id=x " * 20_000

    assert with_data(page, "[]") is None


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("{discipline} {score}", "{discipline} {score}"),
        (
            "\n  {remark.text}\n  {discipline=Nage libre}\n",
            "{remark.text}\n  {discipline=Nage libre}",
        ),
        # What a value holds is text, whatever it looks like: no attribute to escape.
        ('{level=> 10 "confirmé"}', '{level=> 10 "confirmé"}'),
        ("part", "part"),
        ("", ""),
    ],
)
def test_what_a_page_declares_it_shows_is_read_as_written(written: str, read: str) -> None:
    page = PAGE.replace(
        "</body>", f'<script type="text/plain" id="{SHOWS_ELEMENT_ID}">{written}</script></body>'
    )

    assert declared(page) == read


def test_a_page_that_declares_nothing_says_so() -> None:
    assert declared(PAGE) is None


def test_the_data_a_page_carries_is_never_read_as_its_declaration() -> None:
    filled = with_data(PAGE, encoded([{"note": "{score} part"}]))
    assert filled is not None

    assert declared(filled) is None


def test_filling_and_emptying_a_page_leave_its_declaration_as_written() -> None:
    page = PAGE.replace(
        "<main", f'<script type="text/plain" id="{SHOWS_ELEMENT_ID}">{{score}}</script><main'
    )
    text = encoded(DATA)

    filled = with_data(page, text)

    assert filled is not None
    assert declared(filled) == "{score}"
    assert without_data(filled) == (page, text)
