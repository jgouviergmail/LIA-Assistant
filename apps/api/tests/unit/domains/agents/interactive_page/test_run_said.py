"""What the result of a page says of its run: the verdict, in every case.

A page is run before it is shown, and whoever asked for it reads what the run
established: no fault, a fault left, a correction made, a part shown on purpose, or a run
that did not happen. Never a silence that would read as « checked and clean ».
"""

from __future__ import annotations

import pytest

from src.domains.agents.interactive_page.run_said import run_facts, run_said
from src.domains.interactive_pages.run_check import FieldShown
from src.domains.interactive_pages.service import ProducedPage
from src.domains.interactive_pages.verdict import NotRun, PageDefect, PageVerdict

pytestmark = pytest.mark.unit


def _page(run: PageVerdict | None, **more: object) -> ProducedPage:
    return ProducedPage(title="Fiches", source="<p>x</p>", stored=None, run=run, **more)  # type: ignore[arg-type]


def _ran(*defects: PageDefect, **facts: object) -> PageVerdict:
    return PageVerdict(ran=True, defects=defects, **{"settled": True, **facts})  # type: ignore[arg-type]


EVERYTHING = {"shows": "everything", "fields": (FieldShown("score", 40, 40),), "documents": 4}


def test_a_page_nobody_ran_just_now_says_nothing_of_a_run() -> None:
    page = _page(None)

    assert run_said(page) == ""
    assert run_facts(page) is None


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        (NotRun.DISABLED, "the check is switched off on this deployment"),
        (NotRun.UNAVAILABLE, "the browser was unavailable"),
    ],
)
def test_a_run_that_did_not_happen_is_said_with_its_reason(reason: NotRun, words: str) -> None:
    page = _page(PageVerdict.not_run(reason))

    said = run_said(page)

    assert "was not run before being shown" in said
    assert words in said
    assert "nothing is known of how it works" in said
    assert run_facts(page) == {"ran": False, "why_not": reason.value}


def test_a_clean_page_says_what_was_pressed_and_that_all_is_shown() -> None:
    said = run_said(_page(_ran(controls=13, pressed=25, **EVERYTHING)))

    assert "run before being shown" in said
    assert "its 13 control(s) pressed: no fault" in said
    assert "every value it is held to show (40)" in said
    assert "every field of every record and every remark of its 4 document(s)" in said


def test_a_page_held_to_its_declaration_says_so() -> None:
    said = run_said(_page(_ran(controls=2, **{**EVERYTHING, "shows": "fields"})))

    assert "the fields its declaration names" in said


def test_a_page_built_on_no_data_says_nothing_of_data() -> None:
    said = run_said(_page(_ran(controls=3)))

    assert "its 3 control(s) pressed: no fault" in said
    assert "value" not in said
    assert "document" not in said


def test_figures_a_page_computes_are_said_with_what_nothing_vouches_for() -> None:
    # No document can be recognised in it: totals, a ranking of means.
    verdict = _ran(
        shows="part", fields=(FieldShown("score", 40, 9),), documents=4, documents_absent=4
    )

    said = run_said(_page(verdict))

    assert "declares that it shows a part" in said
    assert "9 of the 40 value(s) of the data" in said
    assert "nothing vouches that the part is whole" in said
    assert "whole and" not in said


def test_a_part_made_of_whole_documents_is_said_so_and_leaves_no_doubt() -> None:
    # Measured on real turns (2026-12-24 and 25): a page showing three statements whole, out
    # of the fifty documents a plan had transcribed, was announced as « nothing guarantees
    # that it is complete: compare it with the statements before relying on it ».
    verdict = _ran(
        shows="part",
        fields=(FieldShown("score", 400, 90),),
        documents=50,
        documents_whole=(3, 4, 9),
        documents_absent=47,
    )

    said = run_said(_page(verdict))

    assert "declares that it shows a part" in said
    assert "every value of the 3 document(s) it shows is text in its views" in said
    assert "vouches" not in said
    assert "90 of the 400" not in said


def test_documents_shown_in_part_are_counted_and_nothing_vouches_for_them() -> None:
    verdict = _ran(
        shows="part",
        fields=(FieldShown("score", 400, 190),),
        documents=50,
        documents_whole=(3, 4, 9),
        documents_in_part=(7, 8),
        documents_absent=45,
    )

    said = run_said(_page(verdict))

    assert "3 document(s) whole and 2 in part (files_in_part)" in said
    assert "nothing vouches that the part is whole" in said


def test_a_part_whose_run_was_cut_short_is_told_as_one_run_to_its_end() -> None:
    # A page of 277 controls is never pressed to its end. Told « every value of 3 of its 50
    # documents was seen until then, the rest is not known », the answer warned that some
    # values had not been confirmed: every one of them was in the page (2026-12-25).
    part = {
        "shows": "part",
        "fields": (FieldShown("score", 400, 90),),
        "documents": 50,
        "documents_whole": (3, 4, 9),
        "documents_absent": 47,
        "controls": 277,
        "pressed": 585,
    }

    cut = run_said(_page(_ran(**part, settled=False)))

    assert "no fault in the 585 press(es) its budget allowed" in cut
    assert "every value of the 3 document(s) it shows is text in its views" in cut
    assert "not known" not in cut


def test_a_part_of_no_whole_document_still_vouches_for_nothing_when_cut_short() -> None:
    cut = {"shows": "part", "fields": (FieldShown("score", 400, 90),), "documents": 50}

    nothing = run_said(_page(_ran(**cut, settled=False)))
    in_part = run_said(_page(_ran(**cut, documents_in_part=(7, 8), settled=False)))

    assert "90 of the 400 value(s) of the data are text in its views" in nothing
    assert "0 document(s) whole and 2 in part (files_in_part)" in in_part
    for said in (nothing, in_part):
        assert "nothing vouches that the part is whole" in said


def test_a_run_cut_short_says_what_it_saw_and_that_the_rest_is_unknown() -> None:
    # Held to every value, it is told by them, though two of its documents are there whole.
    seen = {"fields": (FieldShown("score", 40, 31),), "documents_whole": (0, 1)}
    verdict = _ran(**{**EVERYTHING, **seen, "pressed": 1500, "settled": False})

    said = run_said(_page(verdict))

    assert "no fault in the 1500 press(es) its budget allowed" in said
    assert "31 of 40 value(s) were seen until then, the rest is not known" in said


def test_a_run_cut_short_on_a_page_built_on_no_data_counts_no_value() -> None:
    said = run_said(_page(_ran(controls=40, pressed=1500, settled=False)))

    assert "no fault in the 1500 press(es) its budget allowed" in said
    assert "what its 40 control(s) do beyond those is not known" in said
    assert "value" not in said


@pytest.mark.parametrize(
    ("defect", "facts", "words"),
    [
        (PageDefect.LOAD_FAULT, {"faults_at_load": 2}, "2 script failure(s) on load"),
        (
            PageDefect.PRESS_FAULT,
            {"faults_pressing": 24},
            "24 script failure(s) when its controls are pressed",
        ),
        (PageDefect.STUCK, {}, "it stops answering"),
        (PageDefect.LEFT, {}, "a control leaves the page"),
        (PageDefect.BLANK, {}, "it shows nothing on load"),
        (
            PageDefect.BLOCKED,
            {"blocked": ("img-src",)},
            "its frame refused what it tried to load (img-src)",
        ),
        (
            PageDefect.UNKNOWN_FIELD,
            {"unknown": ("rank",)},
            "its declaration names what the data does not have (rank)",
        ),
        (PageDefect.OVERFLOW, {}, "it is wider than a phone's screen"),
    ],
)
def test_each_fault_left_in_the_page_shown_is_said(
    defect: PageDefect, facts: dict[str, object], words: str
) -> None:
    said = run_said(_page(_ran(defect, **facts)))

    assert "found the page at fault" in said
    assert words in said
    assert "Tell the person" in said


def test_what_is_missing_is_said_with_the_documents_left_out() -> None:
    verdict = _ran(
        PageDefect.MISSING,
        shows="everything",
        fields=(FieldShown("score", 40, 22),),
        documents=4,
        documents_absent=2,
    )

    said = run_said(_page(verdict))

    assert "it shows 22 of the 40 value(s) it is held to show" in said
    assert "2 of its 4 document(s) have none of their own values shown" in said


def test_documents_are_said_left_out_only_when_some_are() -> None:
    verdict = _ran(
        PageDefect.MISSING, shows="everything", fields=(FieldShown("score", 40, 22),), documents=4
    )

    said = run_said(_page(verdict))

    assert "it shows 22 of the 40 value(s) it is held to show" in said
    assert "document(s) have none" not in said


def test_every_member_of_the_vocabulary_is_said() -> None:
    for defect in PageDefect:
        said = run_said(_page(_ran(defect, blocked=("img-src",), unknown=("rank",))))
        assert "found the page at fault" in said, defect


def test_a_correction_that_was_kept_is_said() -> None:
    first = _ran(PageDefect.PRESS_FAULT, faults_pressing=3)
    page = _page(_ran(controls=4), found_first=first, corrected=True)

    said = run_said(page)

    assert "A first version was found at fault" in said
    assert "3 script failure(s) when its controls are pressed" in said
    assert "corrected once by its writer" in said
    assert "no fault" in said
    assert run_facts(page) == {
        **_ran(controls=4).facts(),
        "corrected": True,
        "first_defects": ["press_fault"],
    }


def test_a_correction_that_gained_nothing_is_said() -> None:
    first = _ran(PageDefect.OVERFLOW)
    page = _page(first, found_first=first, corrected=False)

    said = run_said(page)

    assert "was asked once to correct it and did not do better" in said
    assert "it is wider than a phone's screen" in said
    facts = run_facts(page)
    assert facts is not None
    assert (facts["corrected"], facts["first_defects"]) == (False, ["overflow"])


def test_what_is_said_holds_counts_and_names_and_nothing_of_the_page() -> None:
    # A field's name comes from the data or from the writer's declaration: it is told,
    # bounded; no value of the data ever is.
    verdict = _ran(PageDefect.UNKNOWN_FIELD, unknown=tuple(f"name_{i}" for i in range(40)))

    said = run_said(_page(verdict))

    assert said.count("name_") == 10
