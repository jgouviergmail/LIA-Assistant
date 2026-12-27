"""A dataset: what a set of documents gives, transcribed into one record type.

It is what an artefact made from WHOLE documents reads instead of excerpts: for each
document, what it is (its document fields), its records, the remarks that belong to none,
and what the check found — the lines it held the transcription to, those it holds, those
the transcriber declared page furniture and those nobody accounted for. These last are
among the remarks, as the document writes them: a line that says something is never lost
because no field was made for it (measured 2026-12-25: the balance after each movement of a
statement, the rate of a tax). A dataset never says more than its documents: one left
untranscribed is not in it.

One form, kept (``store``) and read back: ``payload`` and ``from_payload`` are each
other's inverse over every field.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.domains.rag_spaces.datasets.control import Remark
from src.domains.rag_spaces.datasets.record_type import RecordType
from src.domains.rag_spaces.datasets.transcription import Transcription


class DocumentData(BaseModel):
    """One document of a dataset."""

    model_config = ConfigDict(frozen=True)

    document_id: str = Field(description="The document, as a listing names it.")
    filename: str = Field(description="Its display name.")
    space: str = Field(description="The knowledge space it belongs to.")
    document: dict[str, str] = Field(description="What the document is as a whole.")
    records: tuple[dict[str, str], ...] = Field(description="Its records, in its own order.")
    remarks: tuple[Remark, ...] = Field(
        description="What it says that belongs to no record, then its lines nobody placed: "
        "as written, with no label."
    )
    lines_checked: int = Field(description="Its lines that hold a number or a sentence.")
    lines_held: int = Field(description="Those the transcription holds.")
    furniture: int = Field(description="Missing lines the transcriber declared page furniture.")
    unresolved: tuple[str, ...] = Field(
        description="Missing lines nobody accounted for, each once, as the document writes them."
    )
    unwritten: tuple[str, ...] = Field(
        description="Transcribed values the document does not write."
    )

    @property
    def gave_nothing(self) -> bool:
        """Whether the document says something and nothing of it was transcribed."""
        kept = len(self.unresolved)
        return kept > 0 and not self.records and len(self.remarks) == kept


class Dataset(BaseModel):
    """What a set of documents gives, in one record type."""

    model_config = ConfigDict(frozen=True)

    reference: str = Field(description="The identifier an artefact reads the dataset by.")
    purpose: str = Field(description="What the records were transcribed to serve.")
    record_type: RecordType = Field(description="The one record type of every document.")
    documents: tuple[DocumentData, ...] = Field(default=(), description="The documents.")

    @property
    def record_count(self) -> int:
        """How many records the dataset holds."""
        return sum(len(document.records) for document in self.documents)

    @property
    def remark_count(self) -> int:
        """How many remarks the dataset holds."""
        return sum(len(document.remarks) for document in self.documents)

    def with_documents(self, more: Sequence[DocumentData]) -> Dataset:
        """The dataset with documents added.

        Args:
            more: Documents transcribed into the same record type.

        Returns:
            A dataset where each takes its place: a document already there is replaced by
            its new transcription, a new one follows the others.
        """
        added = {document.document_id: document for document in more}
        kept = [added.pop(document.document_id, document) for document in self.documents]
        return self.model_copy(update={"documents": (*kept, *added.values())})

    def payload(self) -> dict[str, Any]:
        """The dataset as plain JSON values: what is kept, and what an artefact reads."""
        return self.model_dump(mode="json")

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> Dataset:
        """A dataset read back from its payload.

        Args:
            payload: What ``payload`` returned.

        Returns:
            The dataset.

        Raises:
            pydantic.ValidationError: The payload is not a dataset's.
        """
        return cls.model_validate(payload)


def document_data(transcription: Transcription) -> DocumentData:
    """A transcribed document, as a dataset holds it.

    Args:
        transcription: A document that HAS a transcription.

    Returns:
        Its data and what the check found.

    Raises:
        ValueError: The document was left untranscribed: it has no data.
    """
    transcript, check = transcription.transcript, transcription.check
    if transcript is None or check is None:
        raise ValueError("a document left untranscribed has no data")
    source = transcription.source
    return DocumentData(
        document_id=source.document_id,
        filename=source.filename,
        space=source.space_name,
        document=dict(transcript.document),
        records=tuple(dict(record) for record in transcript.records),
        remarks=(
            *transcript.remarks,
            *(Remark(about="", text=line) for line in transcription.kept),
        ),
        lines_checked=check.checked,
        lines_held=check.checked - len(check.missing),
        furniture=len(check.furniture),
        unresolved=transcription.kept,
        unwritten=check.unwritten,
    )
