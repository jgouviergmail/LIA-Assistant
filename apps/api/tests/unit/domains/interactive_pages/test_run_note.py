"""What the run of a page tells its writer: facts, counts and names, never a content.

A page found at fault goes back to its writer once. The note it reads after the request
states what the run found, by the faults of the verdict, and nothing of the data: a writer
handed values to copy copies some and leaves the rest (measured 2026-12-23).
"""

from __future__ import annotations

import pytest

from src.domains.interactive_pages.run_check import FieldShown
from src.domains.interactive_pages.run_note import repair_note
from src.domains.interactive_pages.verdict import PageDefect, PageVerdict

pytestmark = pytest.mark.unit


def _verdict(*defects: PageDefect, **facts: object) -> PageVerdict:
    return PageVerdict(ran=True, defects=defects, settled=True, **facts)  # type: ignore[arg-type]


def test_the_note_opens_on_what_was_done_and_closes_on_what_is_asked() -> None:
    note = repair_note(_verdict(PageDefect.BLANK)).splitlines()

    assert note[0].startswith("CHECK OF THE CURRENT PAGE (facts of a run")
    assert "every control pressed" in note[0]
    assert note[1] == "- The page showed nothing when it loaded."
    assert note[-1].startswith("Correct exactly that and change nothing else")


@pytest.mark.parametrize(
    ("defect", "facts", "line"),
    [
        (
            PageDefect.LOAD_FAULT,
            {"faults_at_load": 2},
            "- 2 script failure(s) while the page loaded.",
        ),
        (
            PageDefect.PRESS_FAULT,
            {"faults_pressing": 24, "controls": 4},
            "- 24 script failure(s) while its 4 control(s) were pressed.",
        ),
        (
            PageDefect.STUCK,
            {},
            "- The page stopped answering: it never finished loading, or a control froze it.",
        ),
        (
            PageDefect.LEFT,
            {},
            "- A control made the frame leave the page: nothing is shown after it.",
        ),
        (
            PageDefect.BLOCKED,
            {"blocked": ("connect-src", "img-src")},
            "- The frame refused what the page tried to load or reach (connect-src, img-src).",
        ),
        (
            PageDefect.UNKNOWN_FIELD,
            {"unknown": ("rank", "club")},
            "- Its declaration of what it shows names what the data does not have: rank, club.",
        ),
        (PageDefect.OVERFLOW, {}, "- The page is wider than a phone's screen."),
    ],
)
def test_each_fault_is_told_by_its_facts(
    defect: PageDefect, facts: dict[str, object], line: str
) -> None:
    assert line in repair_note(_verdict(defect, **facts)).splitlines()


def test_every_member_of_the_vocabulary_has_its_line() -> None:
    # A fault the note cannot tell would send a page back to its writer with nothing to fix.
    for defect in PageDefect:
        note = repair_note(_verdict(defect, shows="everything", blocked=("img-src",)))
        assert len(note.splitlines()) >= 3, defect


def test_what_is_missing_is_told_field_by_field_and_by_document() -> None:
    verdict = _verdict(
        PageDefect.MISSING,
        shows="everything",
        fields=(
            FieldShown("discipline", 8, 8),
            FieldShown("score", 32, 8),
            FieldShown("remark.text", 4, 1),
        ),
        documents=4,
        documents_absent=3,
    )

    note = repair_note(verdict).splitlines()

    assert (
        "- It does not show all it is held to show (every field of every record and every "
        "remark of every document, since it declares nothing else): 17 of 44 value(s) are "
        "text in a view a control reaches." in note
    )
    assert "  - score: 8 of 32" in note
    assert "  - remark.text: 1 of 4" in note
    assert not any("discipline" in line for line in note), "a field wholly shown is not told"
    assert "  - 3 of the 4 documents have none of their own values in any view." in note
    assert note[-1].startswith("Keep the data element as it is.")


def test_a_page_held_to_its_declaration_is_told_so() -> None:
    verdict = _verdict(
        PageDefect.MISSING, shows="fields", fields=(FieldShown("score", 32, 8),), documents=4
    )

    note = repair_note(verdict)

    assert "(the fields its declaration names, for the records its conditions keep)" in note
    assert "documents have none" not in note


def test_a_page_built_on_no_data_is_told_nothing_of_data() -> None:
    note = repair_note(_verdict(PageDefect.PRESS_FAULT, faults_pressing=1, controls=2))

    assert "data element" not in note


def test_a_note_names_a_bounded_number_of_fields() -> None:
    fields = tuple(FieldShown(f"field_{index}", 10, 0) for index in range(60))

    note = repair_note(_verdict(PageDefect.MISSING, shows="everything", fields=fields))

    assert sum(1 for line in note.splitlines() if line.startswith("  - field_")) == 20


def test_a_note_names_a_bounded_number_of_unknown_names() -> None:
    unknown = tuple(f"name_{index}" for index in range(60))

    note = repair_note(_verdict(PageDefect.UNKNOWN_FIELD, unknown=unknown))

    assert "name_19" in note
    assert "name_20" not in note
