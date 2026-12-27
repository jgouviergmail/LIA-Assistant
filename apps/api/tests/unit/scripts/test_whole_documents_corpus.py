"""The whole-documents bench's fictional corpus and its oracles.

The bench (``scripts/rag_bench/whole_documents_*``) proves what LIA does with a request about
EVERYTHING a set of documents holds. It is only worth what its truth is: documents built the
same at every run, records written exactly as each document writes them, two people's sheets
that no file name tells apart, and oracles that compare values rather than characters. Fake
data only; nothing paid, nothing on disk.
"""

from __future__ import annotations

import pytest

from scripts.rag_bench.whole_documents_corpus import (
    REQUESTS,
    TEXT_MIN_CHARS,
    Expected,
    canonical_number,
    corpus,
    distinctive_words,
    documents_of,
    expected_by_document,
    expected_of,
    flat,
    judge_records,
    numbers_of,
    own_numbers,
    plain,
    shown_in,
)

pytestmark = pytest.mark.unit


def test_the_corpus_is_the_same_at_every_build() -> None:
    first = [(document.key, document.filename, document.text) for document in corpus()]
    second = [(document.key, document.filename, document.text) for document in corpus()]

    assert first == second
    assert len({key for key, _name, _text in first}) == len(first)


def test_every_truth_value_is_written_in_its_document() -> None:
    for document in corpus():
        for record in document.records:
            for field, value in record.items():
                assert value == "" or value in document.text, (document.key, field)
        for remark in document.remarks:
            assert remark in document.text, document.key


def test_no_file_name_tells_the_two_members_apart() -> None:
    sheets = [document for document in corpus() if document.family == "sheet"]
    names = {owner: {d.filename for d in sheets if d.owner == owner} for owner in ("A", "B")}

    assert len(names["A"]) == len(names["B"]) == 9
    # A second download of the same name: what a browser saves, and all the names say.
    assert {name.replace(" (1)", "") for name in names["B"]} == names["A"]
    for document in sheets:
        member = document.identity["member"]
        assert member in document.text
        assert all(word.lower() not in document.filename.lower() for word in member.split())


def test_a_request_is_about_one_owner_of_one_family() -> None:
    documents = corpus()

    sheets = documents_of(REQUESTS["sheets"], documents)
    invoices = documents_of(REQUESTS["invoices"], documents)

    assert len(sheets) == 9 and {d.owner for d in sheets} == {"A"}
    assert len(invoices) == 12 and {d.owner for d in invoices} == {"X"}
    assert [d.key for d in documents_of(REQUESTS["whole_one"], documents)] == ["minutes-3"]


def test_a_narrow_request_expects_its_subject_and_its_fields_alone() -> None:
    documents = corpus()
    request = REQUESTS["one_discipline"]
    assert request.subject is not None

    expected = expected_of(request, documents)

    asked = {
        canonical_number(record[field])
        for document in documents_of(request, documents)
        for record in document.records
        # One season writes its disciplines in capitals: the subject is matched by its letters.
        if plain(record["discipline"]) == plain(request.subject)
        for field in ("score", "group_average")
    }
    assert expected.numbers == asked
    # Nine sheets, two figures each, and no two sheets write the same figure.
    assert len(expected.numbers) == 18
    assert expected.texts == ()


def test_every_document_a_request_is_about_can_be_told_from_every_other() -> None:
    # A result is said to be built on a document from what that document alone writes:
    # one of its long texts, or a number no other document of the corpus holds.
    documents = corpus()
    own = own_numbers(documents)

    for request in REQUESTS.values():
        asked = documents_of(request, documents)
        parts = expected_by_document(request, documents)
        for document, part in zip(asked, parts, strict=True):
            assert part.texts or part.numbers & own[document.key], (request.key, document.key)


def test_every_document_of_a_request_has_its_own_expectation() -> None:
    documents = corpus()

    parts = expected_by_document(REQUESTS["sheets"], documents)

    assert len(parts) == 9
    # Ten remarks and the committee's: every one is long enough to be looked for.
    assert all(len(part.texts) == 11 and part.numbers for part in parts)
    assert len(expected_of(REQUESTS["sheets"], documents).texts) == 99


def test_a_number_is_compared_by_its_value_not_its_characters() -> None:
    expected = Expected(numbers=frozenset({"14.5", "4523.17"}), texts=())

    assert shown_in("Moyenne : 14,50", expected).numbers == 1
    assert shown_in("14.5 puis 4 523,17 €", expected).numbers == 2
    assert shown_in("4\u202f523,17", expected).numbers == 1
    assert shown_in("14,51 et 4523,1", expected).numbers == 0


def test_numbers_written_side_by_side_are_read_one_by_one() -> None:
    # A page keeps its data in a script: « [16.28,12.92,3.5] » is three numbers, not one.
    assert numbers_of("data:[16.28,12.92,3.5]") == {"16.28", "12.92", "3.5"}
    assert numbers_of("séries 14,5;12;13,25") == {"14.5", "12", "13.25"}
    assert numbers_of("le 23.12.2026") == {"23", "12", "2026"}


def test_a_number_grouped_by_thousands_is_read_whatever_the_convention() -> None:
    assert "4523.17" in numbers_of("Total : 4.523,17 €")
    assert "4523.17" in numbers_of("Total: 4,523.17")
    assert "4523.17" in numbers_of("Total : 4\u202f523,17 €")
    assert "1250" in numbers_of("1,250 units") and "1250" in numbers_of("1.250 unités")
    # The same characters also write a decimal: both readings are kept.
    assert "1.25" in numbers_of("1,250")


def test_a_long_text_is_shown_whole_whatever_the_spacing_and_its_last_point() -> None:
    remark = "Trimestre sérieux en brasse : la technique de bras progresse, continuez ainsi."
    one = Expected(numbers=frozenset(), texts=(flat(remark).rstrip("."),))

    assert shown_in(remark.replace(" : ", " :\n   "), one).texts == 1
    assert shown_in(remark.rstrip("."), one).texts == 1
    assert shown_in(remark[:60], one).texts == 0


def test_a_text_said_in_other_words_is_shown_by_the_words_only_it_writes() -> None:
    # An answer lists decisions in its own words (« Renouvellement de l'adhésion… »): the
    # sentence is gone, the words no other text of the corpus writes are there.
    documents = corpus()
    decision = documents_of(REQUESTS["minutes"], documents)[0].records[0]["decision"]
    key = flat(decision).rstrip(".")
    words = distinctive_words(documents)[key]
    one = Expected(numbers=frozenset(), texts=(key,))

    assert len(words) >= 2
    restated = "Décision : " + ", ".join(sorted(words)) + " (échéance fixée)."
    assert shown_in(restated, one, words=distinctive_words(documents)).texts == 1
    assert shown_in(sorted(words)[0], one, words=distinctive_words(documents)).texts == 0
    # Without the corpus's words, only the sentence itself counts.
    assert shown_in(restated, one).texts == 0


def test_every_decision_of_the_minutes_can_be_recognised_when_restated() -> None:
    documents = corpus()
    words = distinctive_words(documents)

    for document in documents_of(REQUESTS["minutes"], documents):
        for record in document.records:
            key = flat(record["decision"]).rstrip(".")
            assert len(words[key]) >= 2, key


def test_a_text_made_of_shared_words_is_shown_only_whole() -> None:
    # A sheet's remark is one combination of phrases every sheet uses: no word is its own.
    documents = corpus()
    remark = documents_of(REQUESTS["sheets"], documents)[0].records[0]["remark"]
    key = flat(remark).rstrip(".")
    one = Expected(numbers=frozenset(), texts=(key,))
    every_word = " ".join(sorted(set(flat(remark).split())))

    assert shown_in(every_word, one, words=distinctive_words(documents)).texts == 0
    assert shown_in(remark, one, words=distinctive_words(documents)).texts == 1


def test_every_long_text_of_the_corpus_belongs_to_one_document() -> None:
    # A text tells its document from every other one only if no two documents write it.
    seen: dict[str, str] = {}
    for document in corpus():
        texts = [str(value) for record in document.records for value in record.values()]
        for text in [*texts, *document.remarks]:
            if len(flat(text)) < TEXT_MIN_CHARS:
                continue
            assert seen.setdefault(flat(text), document.key) == document.key, flat(text)

    assert len(seen) >= 200


def test_records_are_judged_whole_in_part_or_missing() -> None:
    truth = [
        {"discipline": "Dos crawlé", "score": "14,50", "remark": "Bon trimestre."},
        {"discipline": "Brasse", "score": "11,25", "remark": "Peut mieux faire."},
        {"discipline": "Papillon", "score": "16,00", "remark": "Excellent."},
    ]
    extracted = [
        {"event": "DOS CRAWLE", "mark": "14,50", "comment": "Bon trimestre"},
        {"event": "Brasse", "mark": "11,25", "comment": ""},
        {"event": "Sauvetage", "mark": "9,00", "comment": "Inventé."},
    ]

    judgement = judge_records(truth, extracted)

    assert (judgement.whole, judgement.partial, judgement.unmatched) == (1, 1, 1)
    assert judgement.total == 3
