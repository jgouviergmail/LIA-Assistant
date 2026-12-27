"""One record type for a set of documents, and the form each document is transcribed into.

A model decides the type; code makes it safe to build a schema from (names a schema can
carry, each once), builds the answer schema of a transcription from it, and reads an answer
back into what the check holds to the document.
"""

from __future__ import annotations

import pytest

from src.domains.rag_spaces.datasets.control import Remark
from src.domains.rag_spaces.datasets.record_type import (
    FIELDS_MAX,
    FieldSpec,
    RecordType,
    TranscriptAnswer,
    UnusableRecordType,
    merged,
    transcript_of,
    transcript_schema,
    usable,
)
from src.infrastructure.llm.output_schema import OutputSchema

pytestmark = pytest.mark.unit


def _type(document: list[str], record: list[str]) -> RecordType:
    return RecordType(
        record_is="one discipline of one evaluation sheet",
        document_fields=[FieldSpec(name=name, meaning=f"the {name}") for name in document],
        record_fields=[FieldSpec(name=name, meaning=f"the {name}") for name in record],
    )


SHEET_TYPE = _type(["member", "season"], ["discipline", "score", "remark"])


def test_a_type_is_made_safe_to_build_a_schema_from() -> None:
    decided = _type(
        ["Member Name", "saison/année", "member name", "", "class"],
        ["Note du nageur", "2nd_score", "model_name", "copy", "note du nageur", "x" * 90],
    )

    safe = usable(decided)

    # Lowercase ASCII snake_case, each name once, none the language reserves (class), the
    # schema library reserves (its model_ names) or the schema's base already carries
    # (copy), none longer than a key should be; a field without a name is no field.
    assert [field.name for field in safe.document_fields] == [
        "member_name",
        "saison_annee",
        "member_name_2",
        "class_",
    ]
    assert [field.name for field in safe.record_fields] == [
        "note_du_nageur",
        "f_2nd_score",
        "model_name_",
        "copy_",
        "note_du_nageur_2",
        "x" * 40,
    ]
    assert safe.record_is == decided.record_is
    # Their meaning travels untouched: it is what the transcriber reads.
    assert safe.document_fields[0].meaning == "the Member Name"
    assert usable(safe) == safe


def test_a_type_with_no_record_field_cannot_be_used() -> None:
    with pytest.raises(UnusableRecordType):
        usable(_type(["member"], []))
    with pytest.raises(UnusableRecordType):
        usable(_type(["member"], ["", "  "]))


def test_a_type_of_more_fields_than_a_schema_carries_cannot_be_used() -> None:
    many = [f"field_{number}" for number in range(FIELDS_MAX)]

    # As many as a schema carries, document and record fields together, and no more.
    assert len(usable(_type([], many)).record_fields) == FIELDS_MAX
    with pytest.raises(UnusableRecordType):
        usable(_type(["member"], many))


def test_the_transcription_schema_holds_the_type_s_fields_and_nothing_else() -> None:
    schema = transcript_schema(SHEET_TYPE)

    assert issubclass(schema, TranscriptAnswer) and issubclass(schema, OutputSchema)
    sent = schema.model_json_schema()
    document = sent["$defs"][sent["properties"]["document"]["$ref"].rsplit("/", 1)[-1]]
    record = sent["$defs"][sent["properties"]["records"]["items"]["$ref"].rsplit("/", 1)[-1]]
    assert list(document["properties"]) == ["member", "season"]
    assert list(record["properties"]) == ["discipline", "score", "remark"]
    # What the transcriber reads of each field is the meaning the type gave it.
    assert record["properties"]["score"]["description"] == "the score"
    assert set(sent["properties"]) == {"document", "records", "remarks", "furniture"}
    # Sent fixed-shape: every property required, nothing else allowed.
    assert set(record["required"]) == {"discipline", "score", "remark"}
    assert record["additionalProperties"] is False


def test_one_type_builds_one_schema() -> None:
    assert transcript_schema(SHEET_TYPE) is transcript_schema(usable(SHEET_TYPE))


def test_an_answer_is_read_back_into_what_the_check_holds() -> None:
    schema = transcript_schema(SHEET_TYPE)
    answer = schema.model_validate(
        {
            "document": {"member": "Camille Vasseur", "season": "2023-2024"},
            "records": [
                {"discipline": "Nage libre", "score": "16,28", "remark": "Sérieux."},
                # A field the document does not give is left out or empty: it reads "".
                {"discipline": "Brasse"},
            ],
            "remarks": [{"about": "the committee", "text": "Bon trimestre."}],
            # A line number is counted from 0: a negative one names no line.
            "furniture": [1, 8, -3],
        }
    )

    transcript, furniture = transcript_of(answer)

    assert transcript.document == {"member": "Camille Vasseur", "season": "2023-2024"}
    assert transcript.records == [
        {"discipline": "Nage libre", "score": "16,28", "remark": "Sérieux."},
        {"discipline": "Brasse", "score": "", "remark": ""},
    ]
    assert transcript.remarks == [Remark(about="the committee", text="Bon trimestre.")]
    assert furniture == frozenset({1, 8})


def test_a_remark_without_words_and_a_record_without_a_value_are_nothing() -> None:
    schema = transcript_schema(SHEET_TYPE)
    answer = schema.model_validate(
        {
            "document": {},
            "records": [{"discipline": "", "score": " ", "remark": ""}, {"discipline": "Dos"}],
            "remarks": [{"about": "nothing", "text": "  "}],
        }
    )

    transcript, furniture = transcript_of(answer)

    assert transcript.records == [{"discipline": "Dos", "score": "", "remark": ""}]
    assert (transcript.remarks, furniture) == ([], frozenset())


def test_an_answer_is_read_leniently() -> None:
    schema = transcript_schema(SHEET_TYPE)
    # What a model that answers in plain JSON may write: a figure as a number, a missing
    # value as null, and no block for a document that names nothing of itself.
    answer = schema.model_validate(
        {"records": [{"discipline": "Dos", "score": 14.5, "remark": None}], "remarks": None}
    )

    transcript, _ = transcript_of(answer)

    assert transcript.document == {"member": "", "season": ""}
    assert transcript.records == [{"discipline": "Dos", "score": "14.5", "remark": ""}]
    assert transcript.remarks == []
    # It is still SENT fixed-shape: the document block is asked of every answer.
    assert "document" in schema.model_json_schema()["required"]


def test_the_windows_of_a_long_document_make_one_transcription() -> None:
    schema = transcript_schema(SHEET_TYPE)
    first, _ = transcript_of(
        schema.model_validate(
            {
                "document": {"member": "Camille Vasseur", "season": ""},
                "records": [{"discipline": "Nage libre", "score": "16,28"}],
                "remarks": [{"about": "", "text": "Première remarque."}],
            }
        )
    )
    second, _ = transcript_of(
        schema.model_validate(
            {
                "document": {"member": "Someone Else", "season": "2023-2024"},
                "records": [{"discipline": "Dos crawlé", "score": "14,72"}],
                "remarks": [{"about": "", "text": "Seconde remarque."}],
            }
        )
    )

    whole = merged([first, second])

    # What the document is, is said where it is first said; its records and remarks follow
    # one another in the document's order.
    assert whole.document == {"member": "Camille Vasseur", "season": "2023-2024"}
    assert [record["discipline"] for record in whole.records] == ["Nage libre", "Dos crawlé"]
    assert [remark.text for remark in whole.remarks] == ["Première remarque.", "Seconde remarque."]
