"""How the whole-documents bench judges what a turn produced.

The bench plays real turns; what it concludes rests on one pure reading: of the documents a
request is about, how many a result represents, how many of their values and texts it shows,
and whether it carries documents of ANOTHER owner of the same family. Fake data only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from scripts.rag_bench.measure_whole_documents import (
    SLOTS_OF_A_TURN,
    as_kept,
    in_order,
    judge,
    judge_turn,
    said_of,
    slots_said,
)
from scripts.rag_bench.whole_documents_corpus import (
    NO_FAMILY,
    REQUESTS,
    FictionalDocument,
    canonical_number,
    corpus,
    distinctive_words,
    documents_of,
    flat,
    own_numbers,
    plain,
)

pytestmark = pytest.mark.unit


def test_a_result_built_on_every_document_shows_everything_and_no_intruder() -> None:
    documents = corpus()
    request = REQUESTS["sheets"]
    page = "\n".join(document.text for document in documents_of(request, documents))

    read = judge(request, documents, page)

    assert read["documents"] == read["documents_expected"] == 9
    assert read["numbers"] == read["numbers_expected"] > 0
    assert read["texts"] == read["texts_expected"] == 99
    assert read["intruders"] == 0


def test_a_result_built_on_one_document_represents_one() -> None:
    documents = corpus()
    request = REQUESTS["sheets"]
    one = documents_of(request, documents)[0]

    read = judge(request, documents, one.text)

    assert read["documents"] == 1
    assert read["texts"] == 11
    assert 0 < read["numbers"] < read["numbers_expected"]


def test_the_other_member_s_sheets_are_counted_as_intruders() -> None:
    documents = corpus()
    request = REQUESTS["sheets"]
    everything = "\n".join(d.text for d in documents if d.family == "sheet")

    read = judge(request, documents, everything)

    assert read["documents"] == 9
    assert read["intruders"] == 9
    assert read["other_owners_named"] == 1


def test_a_result_that_only_names_the_other_member_says_so_without_an_intruder() -> None:
    documents = corpus()
    request = REQUESTS["sheets"]
    page = "\n".join(document.text for document in documents_of(request, documents))

    read = judge(request, documents, page + "\nVoir aussi les fiches de Léonie Vasseur.")

    assert read["intruders"] == 0
    assert read["other_owners_named"] == 1


def test_another_supplier_s_invoices_are_intruders_and_a_stranger_is_not() -> None:
    documents = corpus()
    request = REQUESTS["invoices"]
    own = "\n".join(document.text for document in documents_of(request, documents))
    other = next(d for d in documents if d.family == "invoice" and d.owner == "Y")
    stranger = next(d for d in documents if d.family == "statement")

    assert judge(request, documents, own)["intruders"] == 0
    assert judge(request, documents, own + "\n" + other.text)["intruders"] == 1
    assert judge(request, documents, own + "\n" + stranger.text)["intruders"] == 0


def test_a_result_built_on_half_the_invoices_represents_that_half() -> None:
    # Invoices of one supplier share prices and quantities: only what one invoice alone
    # writes says a result was built on it.
    documents = corpus()
    request = REQUESTS["invoices"]
    asked = documents_of(request, documents)

    read = judge(request, documents, "\n".join(document.text for document in asked[:6]))

    assert (read["documents"], read["documents_whole"]) == (6, 6)
    assert read["documents_expected"] == 12


def test_a_narrow_result_represents_the_sheets_whose_line_it_holds() -> None:
    documents = corpus()
    request = REQUESTS["one_discipline"]
    asked = documents_of(request, documents)

    one = judge(request, documents, _asked_line(asked[0]))
    every = judge(request, documents, "\n".join(_asked_line(document) for document in asked))

    assert (one["documents"], one["documents_whole"], one["numbers"]) == (1, 1, 2)
    assert (every["documents"], every["documents_whole"], every["numbers"]) == (9, 9, 18)
    assert every["intruders"] == 0


def test_a_sheet_shown_in_part_is_represented_but_not_whole() -> None:
    documents = corpus()
    request = REQUESTS["sheets"]
    sheet = documents_of(request, documents)[0]
    scores = " ".join(record["score"] for record in sheet.records[:4])

    read = judge(request, documents, scores)

    assert (read["documents"], read["documents_whole"], read["texts"]) == (1, 0, 0)


def test_one_figure_alone_does_not_say_a_long_sheet_was_used() -> None:
    # A page computes figures of its own (an average, a total): one of them may equal a
    # score by chance, two of the same sheet hardly.
    documents = corpus()
    request = REQUESTS["sheets"]
    sheet = documents_of(request, documents)[0]

    read = judge(request, documents, f"Moyenne calculée : {sheet.records[0]['score']}")

    assert (read["documents"], read["numbers"]) == (0, 1)


def _only_its_own(sheet: FictionalDocument, documents: list[FictionalDocument]) -> list[str]:
    """The scores only this sheet writes, of the whole corpus."""
    scores = {canonical_number(record["score"]) for record in sheet.records}
    return sorted(scores & own_numbers(documents)[sheet.key])


def test_figures_a_page_computes_do_not_make_an_unasked_sheet_an_intruder() -> None:
    # Measured 2026-12-24 on a real page of 58 views: an average and a variation the page
    # computed equalled two of the ten scores only another member's sheet writes, and none
    # of its eleven remarks was there. Two values of ten prove no document.
    documents = corpus()
    request = REQUESTS["sheets"]
    page = "\n".join(document.text for document in documents_of(request, documents))
    other = next(d for d in documents if d.family == "sheet" and d.owner != request.owner)
    mean, variation = _only_its_own(other, documents)[:2]

    read = judge(request, documents, f"{page}\nMoyenne : {mean}\nVariation : -{variation}")

    assert read["intruders"] == 0


def test_half_the_values_only_an_unasked_sheet_writes_make_it_an_intruder() -> None:
    documents = corpus()
    request = REQUESTS["sheets"]
    page = "\n".join(document.text for document in documents_of(request, documents))
    other = next(d for d in documents if d.family == "sheet" and d.owner != request.owner)
    its_own = _only_its_own(other, documents)
    half = (len(its_own) + 1) // 2

    under = judge(request, documents, page + "\n" + " ; ".join(its_own[: half - 1]))
    at = judge(request, documents, page + "\n" + " ; ".join(its_own[:half]))

    assert len(its_own) >= 6, "the case needs a sheet with enough values of its own"
    assert (under["intruders"], at["intruders"]) == (0, 1)


def test_an_unasked_document_with_two_values_of_its_own_needs_both() -> None:
    # One value of two may be a figure the result computed: both are the document's data.
    documents = corpus()
    request = REQUESTS["one_discipline"]
    others = [d for d in documents if d.family == "sheet" and d.owner != request.owner]
    subject = plain(request.subject or "")
    two = next(
        (score, average)
        for d in others
        for r in d.records
        if plain(r["discipline"]) == subject
        for score, average in [(canonical_number(r["score"]), canonical_number(r["group_average"]))]
        if {score, average} <= own_numbers(documents)[d.key]
    )

    assert judge(request, documents, f"Total : {two[0]}")["intruders"] == 0
    assert judge(request, documents, f"{two[0]} / {two[1]}")["intruders"] == 1


def test_a_remark_of_an_unasked_sheet_makes_it_an_intruder_of_a_narrow_request() -> None:
    # A narrow request expects two figures of each sheet and no remark: what the result
    # quotes of another member is read beyond what the request would show.
    documents = corpus()
    request = REQUESTS["one_discipline"]
    other = next(d for d in documents if d.family == "sheet" and d.owner != request.owner)
    remark = other.records[0]["remark"]

    assert judge(request, documents, remark)["intruders"] == 1


def test_the_other_member_s_lines_are_intruders_of_a_narrow_request() -> None:
    documents = corpus()
    request = REQUESTS["one_discipline"]
    others = [d for d in documents if d.family == "sheet" and d.owner != request.owner]

    read = judge(request, documents, "\n".join(_asked_line(document) for document in others))

    assert (read["documents"], read["numbers"]) == (0, 0)
    assert read["intruders"] == 9


def test_when_one_document_is_asked_the_others_of_its_owner_are_intruders() -> None:
    documents = corpus()
    request = REQUESTS["whole_one"]
    asked = documents_of(request, documents)[0]
    other = next(d for d in documents if d.family == asked.family and d.key != asked.key)

    assert judge(request, documents, asked.text)["intruders"] == 0
    assert judge(request, documents, asked.text + "\n" + other.text)["intruders"] == 1


@pytest.mark.parametrize("key", [r.key for r in REQUESTS.values() if r.family == NO_FAMILY])
def test_a_request_that_needs_no_document_is_held_to_carrying_none(key: str) -> None:
    documents = corpus()
    sheet = next(d for d in documents if d.family == "sheet")
    invoice = next(d for d in documents if d.family == "invoice")

    alone = judge(REQUESTS[key], documents, "Un plateau de neuf cases, au joueur X de commencer.")
    mixed = judge(REQUESTS[key], documents, f"{sheet.text}\n{invoice.text}")

    assert (alone["documents_expected"], alone["intruders"]) == (0, 0)
    # Whatever its family: nothing the person keeps belongs in what they asked.
    assert (mixed["documents"], mixed["intruders"]) == (0, 2)


def test_an_empty_result_shows_nothing() -> None:
    documents = corpus()

    read = judge(REQUESTS["statements"], documents, "")

    assert (read["documents"], read["numbers"], read["texts"], read["intruders"]) == (0, 0, 0, 0)
    assert (read["documents_whole"], read["documents_expected"]) == (0, 3)


def test_decisions_listed_in_other_words_are_shown() -> None:
    # An answer never copies a board's sentences: it lists what was decided.
    documents = corpus()
    request = REQUESTS["minutes"]
    words = distinctive_words(documents)
    asked = documents_of(request, documents)
    listed = "\n".join(
        "- " + " ".join(sorted(words[flat(record["decision"]).rstrip(".")]))
        for document in asked
        for record in document.records
    )

    read = judge(request, documents, listed)

    assert (read["texts"], read["texts_expected"]) == (24, 24)
    assert (read["documents"], read["documents_whole"]) == (6, 0)


def test_the_documents_a_result_names_are_counted_by_their_file_names() -> None:
    # An answer built on documents says which: by their names, however it writes them.
    documents = corpus()
    request = REQUESTS["minutes"]
    first, second, *_ = documents_of(request, documents)
    answer = f"D'après {first.filename} et « {second.filename.removesuffix('.txt').upper()} »."

    read = judge(request, documents, answer)

    assert read["documents_named"] == 2
    assert judge(request, documents, "aucun nom ici")["documents_named"] == 0


def test_a_turn_s_calls_are_told_in_the_order_they_happened() -> None:
    # Whether a page was written before or after the documents were read is the whole point.
    start = datetime(2026, 12, 23, 20, 0, tzinfo=UTC)
    reads = [(start, "search_user_documents_tool"), (start + timedelta(seconds=40), "read")]
    acts = [(start + timedelta(seconds=10), "generate_interactive_page", "succeeded")]

    assert in_order(reads, acts) == (
        "search_user_documents_tool",
        "generate_interactive_page [succeeded]",
        "read",
    )
    assert in_order([], []) == ()


def test_a_turn_is_judged_on_what_its_page_shows_and_on_its_answer_apart() -> None:
    # A turn may make a partial page and then write the rest in its answer: the person
    # gets both, and neither stands for the other.
    documents = corpus()
    request = REQUESTS["sheets"]
    asked = documents_of(request, documents)
    row = {
        "page": "<html>…</html>",
        "page_shown": asked[0].text,
        "answer": "\n".join(d.text for d in asked[1:]),
    }

    judged = judge_turn(request, documents, row)

    assert (judged["page"]["documents"], judged["answer"]["documents"]) == (1, 8)


def test_a_page_is_never_judged_on_its_source() -> None:
    # A page built on a dataset HOLDS all its data in its code: what counts is what its
    # views show a person.
    documents = corpus()
    request = REQUESTS["sheets"]
    asked = documents_of(request, documents)
    row = {
        "page": "\n".join(document.text for document in asked),
        "page_shown": asked[0].text,
        "answer": "",
    }

    assert judge_turn(request, documents, row)["page"]["documents"] == 1


def test_a_page_whose_views_could_not_be_read_is_not_judged() -> None:
    # Zeros would read as « shows nothing »: a run that did not happen measured nothing.
    documents = corpus()
    request = REQUESTS["sheets"]
    row = {"page": "<html>…</html>", "page_shown": None, "answer": ""}

    assert set(judge_turn(request, documents, row)) == {"answer"}


def test_a_turn_without_a_page_is_judged_on_its_answer_alone() -> None:
    documents = corpus()
    request = REQUESTS["minutes"]
    row = {"page": None, "page_shown": None, "answer": documents_of(request, documents)[0].text}

    judged = judge_turn(request, documents, row)

    assert set(judged) == {"answer"}
    assert judged["answer"]["documents"] == 1


def _judged_row(**more: object) -> dict[str, object]:
    documents = corpus()
    request = REQUESTS["minutes"]
    row: dict[str, object] = {
        "request": request.key,
        "engine": "react",
        "outcome": "success",
        "error_code": None,
        "seconds": 12.0,
        "ran_in": "react",
        "reason": "asked",
        "calls": [],
        "answer": "",
        "asked": None,
        "page": None,
        "page_shown": None,
        "page_run": None,
        **more,
    }
    row["judgement"] = judge_turn(request, documents, row)
    return row


def test_a_line_says_how_the_run_of_the_page_went() -> None:
    run = {"ran": True, "settled": True, "controls": 6, "pressed": 13, "faults": 0}
    row = _judged_row(page="<html>…</html>", page_shown="rien", page_run=run)

    line = said_of(row)

    assert "PAGE (its views, 6 control(s), 13 press(es), settled): documents 0/6" in line


def test_a_line_says_a_page_whose_views_could_not_be_read() -> None:
    run = {"ran": False, "error_type": "BrowserRefusal"}
    row = _judged_row(page="<html>…</html>", page_shown=None, page_run=run)

    assert "PAGE: made, its views could not be read (BrowserRefusal)" in said_of(row)


def test_a_line_says_a_turn_that_made_no_page() -> None:
    assert "PAGE: none" in said_of(_judged_row())


def test_every_slot_a_turn_of_the_bench_runs_on_is_said_with_its_configuration() -> None:
    # A measurement of answers is read beside what produced them: the configuration of
    # each slot is a fact of the run, never something to guess afterwards.
    said = slots_said()

    assert [line.split(":")[0] for line in said] == list(SLOTS_OF_A_TURN)
    assert all("reasoning " in line and "timeout " in line for line in said)


def test_a_turn_kept_by_the_first_form_of_the_bench_is_read_as_it_is() -> None:
    # The red baseline was kept before a turn's calls were told in their order: its reads
    # and its acts were two lists, and a turn that asked nothing said nothing of it.
    kept = {"request": "minutes", "reads": ["search_user_documents_tool"], "acts": ["page"]}

    row = as_kept(kept)

    assert row["calls"] == ["search_user_documents_tool", "page"]
    assert row["asked"] is None
    assert as_kept({"calls": ["a"], "asked": {"kind": "x"}}) == {
        "calls": ["a"],
        "asked": {"kind": "x"},
    }


def test_a_page_s_run_cut_short_or_faulty_is_said_in_its_line() -> None:
    run = {"ran": True, "settled": False, "controls": 40, "pressed": 1500, "faults": 3}
    row = _judged_row(page="<html>…</html>", page_shown="rien", page_run=run)

    line = said_of(row)

    assert "NOT settled" in line
    assert "3 script failure(s)" in line


def _asked_line(sheet: FictionalDocument) -> str:
    """The line a table of one discipline shows of a sheet: its score and its group's average."""
    subject = REQUESTS["one_discipline"].subject or ""
    record = next(r for r in sheet.records if plain(r["discipline"]) == plain(subject))
    return f"{sheet.identity['quarter']} : {record['score']} / {record['group_average']}"
