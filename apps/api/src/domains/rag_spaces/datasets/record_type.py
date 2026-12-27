"""One record type for a set of documents, and the form each document is transcribed into.

A request tells what KIND of thing a record is (a line of an invoice, a score of a sheet); a
model decides, once for the set, the ONE record type every document is transcribed into: the
fields a record comes with, and the fields that say what a document is as a whole. The type
holds everything the documents give, whether or not the request names it: whoever consumes
the dataset keeps what it needs (measured 2026-12-23: a transcription narrowed to the request
lost 15 to 19 lines of values out of 285, and the check could no longer tell « not asked »
from « forgotten »).

Code then owns the rest. A decided type is made safe to build a schema from (``usable``),
the answer schema of a transcription is built from it (``transcript_schema``), and an answer
is read back into what the check holds to the document (``transcript_of``).
"""

from __future__ import annotations

import keyword
import re
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import Final

from pydantic import Field, create_model, field_validator, model_validator

from src.domains.rag_spaces.datasets.control import Remark, Transcript
from src.domains.shared.text_normalization import normalize_search_text
from src.infrastructure.llm.output_schema import OutputSchema

#: What is no letter or digit of a field's name becomes one underscore.
_NOT_A_NAME: Final = re.compile(r"[^a-z0-9]+")
#: The longest name a field keeps: a schema's keys stay readable.
_NAME_MAX_CHARS: Final = 40
#: How many schemas built from decided types a worker keeps (one per set of documents).
_SCHEMAS_KEPT: Final = 64
#: The most fields a record type names, document and record fields together. The types
#: measured name 6 to 20; a type past this is a model's mistake, and a provider that
#: compiles a schema refuses one that large: it is refused here, before any document is
#: transcribed into it.
FIELDS_MAX: Final = 60


class UnusableRecordType(ValueError):
    """A decided type no document can be transcribed into: no record field, or too many."""


class FieldSpec(OutputSchema):
    """One field of a record type."""

    name: str = Field(description="The field's name: English, snake_case.")
    meaning: str = Field(default="", description="What the field holds, in a few words.")


class RecordType(OutputSchema):
    """The one record type the documents of a set are transcribed into."""

    record_is: str = Field(description="What one record stands for, in one sentence.")
    document_fields: list[FieldSpec] = Field(
        default_factory=list,
        description=(
            "What says what ONE document is as a whole: whom or what it is about, when it "
            "stands in time, and the figures or texts that belong to the document itself."
        ),
    )
    record_fields: list[FieldSpec] = Field(
        description="The fields every record comes with: one kind of information each."
    )


class RemarkAnswer(OutputSchema):
    """A sentence or a figure of the document that belongs to no record."""

    about: str = Field(default="", description="What it is about, in a few words of yours.")
    text: str = Field(default="", description="The document's own words, whole.")


class TranscriptAnswer(OutputSchema):
    """What every transcription answers, beside the fields its record type gives it."""

    remarks: list[RemarkAnswer] = Field(
        default_factory=list,
        description=(
            "Every other figure, remark or sentence of the document that carries "
            "information and belongs to no record."
        ),
    )
    furniture: list[int] = Field(
        default_factory=list,
        description=(
            "The numbers of the listed lines that are page furniture and carry no "
            "information of the document. Empty unless lines were listed."
        ),
    )


def _safe_name(raw: str, taken: set[str]) -> str:
    """A name a schema can carry, once: lowercase ASCII snake_case, or "" for none."""
    name = _NOT_A_NAME.sub("_", normalize_search_text(raw)).strip("_")[:_NAME_MAX_CHARS]
    name = name.rstrip("_")
    if not name:
        return ""
    if name[0].isdigit():
        name = f"f_{name}"
    # A name the language or the schema's own base reserves would shadow it.
    if keyword.iskeyword(name) or name.startswith("model_") or hasattr(OutputSchema, name):
        name = f"{name}_"
    unique, count = name, 1
    while unique in taken:
        count += 1
        unique = f"{name}_{count}"
    taken.add(unique)
    return unique


def _safe_fields(fields: Iterable[FieldSpec]) -> list[FieldSpec]:
    taken: set[str] = set()
    return [
        FieldSpec(name=name, meaning=field.meaning.strip())
        for field in fields
        if (name := _safe_name(field.name, taken))
    ]


def usable(decided: RecordType) -> RecordType:
    """A decided type, safe to build a schema from.

    Args:
        decided: The type as the model answered it.

    Returns:
        The same type with names a schema can carry, each once; a field with no name is
        left out.

    Raises:
        UnusableRecordType: When no record field is left, or when the type names more
            fields than a schema carries.
    """
    record_fields = _safe_fields(decided.record_fields)
    document_fields = _safe_fields(decided.document_fields)
    if not record_fields:
        raise UnusableRecordType("the record type names no record field")
    if len(record_fields) + len(document_fields) > FIELDS_MAX:
        raise UnusableRecordType("the record type names more fields than a schema carries")
    return RecordType(
        record_is=decided.record_is.strip(),
        document_fields=document_fields,
        record_fields=record_fields,
    )


class _TextFields(OutputSchema):
    """Fields read as text, however a model wrote them.

    Sent fixed-shape, read leniently: a provider that compiles the schema answers every
    field as text; one that answers in plain JSON may write a figure as a number or a
    missing value as null, and a transcription is not thrown away for that.
    """

    @field_validator("*", mode="before")
    @classmethod
    def _as_text(cls, value: object) -> object:
        """A number is its digits, nothing is the empty text."""
        if value is None:
            return ""
        return str(value) if isinstance(value, int | float) else value


class _Transcribed[Document: OutputSchema, Record: OutputSchema](TranscriptAnswer):
    """A transcription in the fields of ONE record type, given at run time."""

    document: Document = Field(description="What the document is as a whole.")
    records: list[Record] = Field(
        default_factory=list,
        description="Every record the document holds, each with every field it gives.",
    )

    @model_validator(mode="before")
    @classmethod
    def _with_its_blocks(cls, answer: object) -> object:
        """An answer that leaves a block out, or null, still has it: empty."""
        if not isinstance(answer, dict):
            return answer
        given = {name: value for name, value in answer.items() if value is not None}
        return {"document": {}, **given}


def _fields_model(name: str, fields: Sequence[tuple[str, str]]) -> type[OutputSchema]:
    """A model of text fields, each described by its meaning; "" when the document gives none.

    The reserved keywords are spelled out so that the field mapping stays out of their
    overload positions, without widening the factory or its fields.
    """
    definitions = {
        field: (str, Field(default="", description=meaning)) for field, meaning in fields
    }
    return create_model(
        name,
        __base__=_TextFields,
        __config__=None,
        __doc__=None,
        __module__=__name__,
        __validators__=None,
        __namespace__=None,
        __cls_kwargs__=None,
        __qualname__=None,
        **definitions,
    )


@lru_cache(maxsize=_SCHEMAS_KEPT)
def _built(
    document_fields: tuple[tuple[str, str], ...], record_fields: tuple[tuple[str, str], ...]
) -> type[TranscriptAnswer]:
    document = _fields_model("TranscribedDocument", document_fields)
    record = _fields_model("TranscribedRecord", record_fields)
    shaped = _Transcribed.__class_getitem__((document, record))
    if not (isinstance(shaped, type) and issubclass(shaped, TranscriptAnswer)):
        raise TypeError("the transcription schema could not be built from its record type")
    # A plain name: a provider names the answer after its schema, and refuses brackets.
    return create_model(
        "DocumentTranscript",
        __base__=shaped,
        __config__=None,
        __doc__=None,
        __module__=__name__,
        __validators__=None,
        __namespace__=None,
        __cls_kwargs__=None,
        __qualname__=None,
    )


def transcript_schema(record_type: RecordType) -> type[TranscriptAnswer]:
    """The answer schema of a transcription into this record type.

    Args:
        record_type: The set's record type.

    Returns:
        A schema holding the type's document fields, its records, the remarks and the
        furniture: one class per type, built once per worker.
    """
    safe = usable(record_type)
    return _built(
        tuple((field.name, field.meaning) for field in safe.document_fields),
        tuple((field.name, field.meaning) for field in safe.record_fields),
    )


def _texts(model: object) -> dict[str, str]:
    """A built model's fields as text, in the type's order."""
    if not isinstance(model, OutputSchema):
        return {}
    return {name: str(value or "").strip() for name, value in model.model_dump().items()}


def transcript_of(answer: TranscriptAnswer) -> tuple[Transcript, frozenset[int]]:
    """A transcription's answer, as the check holds it to the document.

    Args:
        answer: An instance of a schema ``transcript_schema`` built.

    Returns:
        The transcript (a record with no value and a remark with no word are nothing), and
        the lines the transcriber declared page furniture.
    """
    records = [_texts(record) for record in getattr(answer, "records", [])]
    transcript = Transcript(
        document=_texts(getattr(answer, "document", None)),
        records=[record for record in records if any(record.values())],
        remarks=[
            Remark(about=remark.about.strip(), text=remark.text.strip())
            for remark in answer.remarks
            if remark.text.strip()
        ],
    )
    return transcript, frozenset(line for line in answer.furniture if line >= 0)


def merged(pieces: Sequence[Transcript]) -> Transcript:
    """The transcriptions of a long document's windows, as one.

    Args:
        pieces: One transcript per window, in the document's order.

    Returns:
        One transcript: what the document is, is said where it is first said; its records
        and remarks follow one another.
    """
    document: dict[str, str] = {}
    for piece in pieces:
        for name, value in piece.document.items():
            if value and not document.get(name):
                document[name] = value
            document.setdefault(name, "")
    return Transcript(
        document=document,
        records=[record for piece in pieces for record in piece.records],
        remarks=[remark for piece in pieces for remark in piece.remarks],
    )
