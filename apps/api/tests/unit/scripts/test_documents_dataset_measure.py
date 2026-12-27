"""How the dataset bench judges a transcription against what its document holds.

The bench spends real calls; what it concludes rests on one pure reading: of the records
and remarks the corpus KNOWS a document holds, how many the transcription holds, each
value as the document writes it. Fake data only.
"""

from __future__ import annotations

import pytest

from scripts.rag_bench.measure_documents_dataset import _document_row, judge_document
from scripts.rag_bench.whole_documents_corpus import FictionalDocument, corpus
from src.domains.rag_spaces.datasets.control import Check, Remark, Transcript
from src.domains.rag_spaces.datasets.dataset import DocumentData
from src.domains.rag_spaces.datasets.transcription import Source, Transcription

pytestmark = pytest.mark.unit


def _sheet() -> FictionalDocument:
    return next(document for document in corpus() if document.family == "sheet")


def _data(
    document: FictionalDocument,
    records: list[dict[str, str]] | None = None,
    remarks: list[str] | None = None,
) -> DocumentData:
    kept = [dict(record) for record in document.records] if records is None else records
    said = list(document.remarks) if remarks is None else remarks
    return DocumentData(
        document_id=document.key,
        filename=document.filename,
        space=document.space,
        document=dict(document.identity),
        records=tuple(kept),
        remarks=tuple(Remark(about="", text=text) for text in said),
        lines_checked=0,
        lines_held=0,
        furniture=0,
        unresolved=(),
        unwritten=(),
    )


def test_a_transcription_of_everything_the_document_holds_is_judged_whole() -> None:
    document = _sheet()

    judged = judge_document(document, _data(document))

    assert judged.records == len(document.records) > 0
    assert judged.records_held == judged.records
    assert judged.values_held == judged.values > judged.records
    assert judged.remarks_held == judged.remarks == len(document.remarks)


def test_a_record_left_out_is_counted_with_its_values() -> None:
    document = _sheet()
    kept = [dict(record) for record in document.records[1:]]

    judged = judge_document(document, _data(document, records=kept))

    assert judged.records_held == judged.records - 1
    assert judged.values_held < judged.values


def test_a_value_written_otherwise_does_not_hold_its_record() -> None:
    document = _sheet()
    kept = [dict(record) for record in document.records]
    field = next(name for name, value in kept[0].items() if value[:1].isdigit())
    kept[0][field] = kept[0][field] + "9"

    judged = judge_document(document, _data(document, records=kept))

    assert judged.records_held == judged.records - 1
    assert judged.values_held == judged.values - 1
    # Nothing of the document's own words stands for it: it is absent, not kept in part.
    assert judged.values_in_part == 0


def test_a_sentence_kept_in_part_is_told_from_one_that_is_absent() -> None:
    document = _sheet()
    kept = [dict(record) for record in document.records]
    field, whole = max(kept[0].items(), key=lambda item: len(item[1]))
    kept[0][field] = whole[len(whole) // 3 :]

    judged = judge_document(document, _data(document, records=kept))

    # The transcription kept the end of the remark, word for word, and left its opening:
    # the record is not held whole, and the bench says the value is there in part.
    assert judged.records_held == judged.records - 1
    assert (judged.values_held, judged.values_in_part) == (judged.values - 1, 1)


def test_fields_named_and_merged_otherwise_hold_their_record_all_the_same() -> None:
    document = _sheet()
    # Another naming, and two cells merged into one: the values are all there.
    kept = [
        {f"f{at}": value for at, value in enumerate(record.values())} for record in document.records
    ]
    first = list(document.records[0].values())
    kept[0] = {
        "merged": f"{first[0]} — {first[1]}",
        **{f"f{at}": v for at, v in enumerate(first[2:])},
    }

    judged = judge_document(document, _data(document, records=kept))

    assert judged.records_held == judged.records


def test_a_remark_filed_in_a_record_is_held_and_one_cut_short_is_not() -> None:
    document = _sheet()
    whole, *rest = document.remarks
    kept = [{**dict(document.records[0]), "note": whole}, *map(dict, document.records[1:])]

    judged = judge_document(document, _data(document, records=kept, remarks=rest))
    cut = judge_document(document, _data(document, remarks=[whole[: len(whole) // 2], *rest]))

    assert judged.remarks_held == judged.remarks
    assert cut.remarks_held == cut.remarks - 1


def test_a_document_left_untranscribed_holds_nothing() -> None:
    document = _sheet()

    judged = judge_document(document, None)

    assert (judged.records_held, judged.values_held, judged.remarks_held) == (0, 0, 0)
    assert judged.records == len(document.records)


def test_what_the_check_found_is_counted_in_a_row_of_the_bench() -> None:
    document = _sheet()
    transcription = Transcription(
        Source(document.key, document.filename, document.space, document.text),
        transcript=Transcript(document={}, records=[], remarks=[]),
        check=Check(checked=9, missing=(1, 2, 4), furniture=(1,), unwritten=("12,4",)),
        kept=("une ligne", "une autre"),
    )

    row = _document_row(document, transcription)

    counts = {name: row["check"][name] for name in ("furniture", "unresolved", "unwritten")}
    assert counts == {"furniture": 1, "unresolved": 2, "unwritten": 1}
