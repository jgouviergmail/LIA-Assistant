"""A dataset: what a set of documents gives, kept for the artefacts made from it."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.rag_spaces.datasets import store
from src.domains.rag_spaces.datasets.control import Check, Remark, Transcript
from src.domains.rag_spaces.datasets.dataset import Dataset, DocumentData, document_data
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType
from src.domains.rag_spaces.datasets.store import keep_dataset, new_reference, read_dataset
from src.domains.rag_spaces.datasets.transcription import Source, Transcription, Untranscribed

pytestmark = pytest.mark.unit

SHEET_TYPE = RecordType(
    record_is="one discipline of one evaluation sheet",
    document_fields=[FieldSpec(name="member", meaning="whom the sheet is about")],
    record_fields=[
        FieldSpec(name="discipline", meaning="the discipline"),
        FieldSpec(name="score", meaning="the score, as written"),
    ],
)


def _document(document_id: str, member: str, *scores: str) -> DocumentData:
    return DocumentData(
        document_id=document_id,
        filename=f"{member}.pdf",
        space="Club",
        document={"member": member},
        records=tuple({"discipline": "Nage libre", "score": score} for score in scores),
        remarks=(Remark(about="the committee", text="Bon trimestre."),),
        lines_checked=4,
        lines_held=3,
        furniture=1,
        unresolved=(),
        unwritten=(),
    )


def _dataset(*documents: DocumentData, reference: str = "ds_0123456789ab") -> Dataset:
    return Dataset(
        reference=reference,
        purpose="Every score of every sheet",
        record_type=SHEET_TYPE,
        documents=documents,
    )


def test_a_transcription_becomes_a_document_s_data_with_what_the_check_found() -> None:
    source = Source(document_id="d1", filename="camille.pdf", space_name="Club", text="…")
    transcription = Transcription(
        source,
        transcript=Transcript(
            document={"member": "Camille Vasseur"},
            records=[{"discipline": "Nage libre", "score": "16,28"}],
            remarks=[Remark(about="the committee", text="Bon trimestre.")],
        ),
        check=Check(
            checked=6,
            figure_lines=5,
            figure_lines_held=4,
            sentences=2,
            sentences_held=1,
            missing=(3, 7),
            furniture=(7,),
            values=6,
            unwritten=("M. Durand", "12,4"),
        ),
        kept=("Dos crawlé | 14,72",),
    )

    data = document_data(transcription)

    assert (data.document_id, data.filename, data.space) == ("d1", "camille.pdf", "Club")
    assert data.records == ({"discipline": "Nage libre", "score": "16,28"},)
    # A line no record or remark holds is one more thing the document says: the data
    # has it, as the document writes it, and nobody's label.
    assert data.remarks == (
        Remark(about="the committee", text="Bon trimestre."),
        Remark(about="", text="Dos crawlé | 14,72"),
    )
    # Lines the check held the transcription to (each once, though one holds a figure AND
    # a sentence), those it holds, and what is left.
    assert (data.lines_checked, data.lines_held, data.furniture) == (6, 4, 1)
    assert data.unresolved == ("Dos crawlé | 14,72",)
    assert data.unwritten == ("M. Durand", "12,4")


LEFT = "Dos crawlé | 14,72"


@pytest.mark.parametrize(
    ("unresolved", "remarks", "nothing"),
    [
        pytest.param((LEFT,), (Remark("", LEFT),), True, id="lines nobody placed, and no more"),
        pytest.param(
            (LEFT,), (Remark("", "Bon trimestre."), Remark("", LEFT)), False, id="a remark too"
        ),
        pytest.param((), (), False, id="a document that says nothing"),
    ],
)
def test_a_document_gave_nothing_when_all_it_says_was_left(
    unresolved: tuple[str, ...], remarks: tuple[Remark, ...], nothing: bool
) -> None:
    document = _document("d1", "Camille").model_copy(
        update={"unresolved": unresolved, "remarks": remarks}
    )

    assert document.gave_nothing is nothing


def test_a_dataset_is_read_back_as_it_was_kept() -> None:
    camille = _document("d1", "Camille", "16,28", "14,72").model_copy(
        update={"unresolved": ("Dos crawlé | 14,72",), "unwritten": ("12,4",)}
    )
    dataset = _dataset(camille, _document("d2", "Noé"))

    payload = dataset.payload()

    assert Dataset.from_payload(payload) == dataset
    # What an artefact reads of each document: its name, what it is, its records, its remarks.
    assert payload["documents"][0]["records"][1] == {"discipline": "Nage libre", "score": "14,72"}
    assert payload["documents"][0]["remarks"] == [
        {"about": "the committee", "text": "Bon trimestre."}
    ]
    assert (dataset.record_count, dataset.remark_count) == (2, 2)


def test_documents_added_to_a_dataset_take_their_place_and_replace_their_earlier_selves() -> None:
    dataset = _dataset(_document("d1", "Camille", "16,28"), _document("d2", "Noé", "12,5"))

    grown = dataset.with_documents(
        [_document("d1", "Camille", "16,28", "14,72"), _document("d3", "Lou")]
    )

    assert [document.document_id for document in grown.documents] == ["d1", "d2", "d3"]
    assert len(grown.documents[0].records) == 2
    assert (grown.reference, grown.record_type, grown.purpose) == (
        dataset.reference,
        dataset.record_type,
        dataset.purpose,
    )


# --------------------------------------------------------------------------- the store


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.lifetimes: dict[str, int] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        assert ex, "a dataset is never written without a lifetime"
        self.values[key] = value
        self.lifetimes[key] = ex

    async def get(self, key: str) -> str | None:
        return self.values.get(key)


@pytest.fixture
def redis() -> Any:
    fake = _FakeRedis()

    async def cache() -> _FakeRedis:
        return fake

    with patch.object(store, "get_redis_cache", new=cache):
        yield fake


async def test_a_kept_dataset_is_read_by_its_account_alone_for_a_bounded_time(redis: Any) -> None:
    owner, other = uuid4(), uuid4()
    dataset = _dataset(_document("d1", "Camille", "16,28"), reference=new_reference())

    await keep_dataset(owner, dataset)

    assert await read_dataset(owner, dataset.reference) == dataset
    assert await read_dataset(other, dataset.reference) is None
    (key,) = redis.values
    assert str(owner) in key and dataset.reference in key
    assert redis.lifetimes[key] == settings.rag_dataset_ttl_seconds


async def test_a_reference_nobody_gave_reads_nothing(redis: Any) -> None:
    owner = uuid4()
    await keep_dataset(owner, _dataset(reference="ds_0123456789ab"))

    assert await read_dataset(owner, "ds_ffffffffffff") is None
    # A reference is an identifier this module wrote, never a piece of a key: a value
    # kept under a name no reference has is out of reach, whatever is asked.
    (key,) = redis.values
    planted = key.replace("ds_0123456789ab", "evil")
    redis.values[planted] = redis.values[key]
    for forged in ("evil", "", "*", "ds_0123456789ab:x", f"../{owner}", "DS_0123456789AB"):
        assert await read_dataset(owner, forged) is None


def test_a_document_left_untranscribed_has_no_data() -> None:
    source = Source(document_id="d1", filename="camille.pdf", space_name="Club", text="…")

    with pytest.raises(ValueError, match="untranscribed"):
        document_data(Transcription(source, left=Untranscribed.REFUSED))


async def test_a_kept_value_that_no_longer_reads_is_nothing(redis: Any) -> None:
    owner = uuid4()
    dataset = _dataset(reference="ds_0123456789ab")
    await keep_dataset(owner, dataset)
    (key,) = redis.values
    redis.values[key] = '{"reference": "ds_0123456789ab"}'

    assert await read_dataset(owner, dataset.reference) is None


def test_two_references_differ_and_read_as_references() -> None:
    first, second = new_reference(), new_reference()

    assert first != second and store.is_reference(first) and store.is_reference(second)
