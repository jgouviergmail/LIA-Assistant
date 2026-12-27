"""A dataset read by its reference, for the artefact built on it.

``extract_documents_data_tool`` keeps what a set of documents gives under a reference; a
page or a generated document is built on it by that reference, so no model copies the
figures of whole documents by hand. One door for both artefact tools:

- the reference is read for the ACCOUNT of the call, or it is nothing (a dataset is kept
  for a limited time, and another account's is no dataset). It is a word between tools: no
  sentence said of an artefact holds it, or an answer repeats it to a person it means
  nothing to (measured 2026-12-25);
- what the artefact's result says it was built on comes from the dataset's own counts,
  with what its check left, never from what a writer says it used; an artefact that shows
  some of the documents is told by those, whose gaps alone are its own;
- what the check left is QUOTED, a little of it: a count alone cannot be judged. Told of
  « three lines » of forty invoices, a turn read twelve whole documents again to find which,
  in vain, and its answer owned to not knowing (measured 2026-12-25);
- the weight of the data is ONE figure, the bytes a page carries of it: a dataset's result
  publishes it, a page's bound reads it.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from src.core.config import settings
from src.core.text_clip import clip_on_word, one_line
from src.domains.agents.documents.dataset_manifest import EXTRACT_TOOL_NAME
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.interactive_pages.data_slot import encoded
from src.domains.rag_spaces.datasets.dataset import Dataset, DocumentData
from src.domains.rag_spaces.datasets.material import artefact_data, described, told_whole
from src.domains.rag_spaces.datasets.record_type import RecordType
from src.domains.rag_spaces.datasets.store import read_dataset

#: What an artefact's result asks of the model that reads it (technical English, ADR-256).
_NAME_THE_DOCUMENTS: Final = " Tell the person which documents it is built on."
#: When what a check left is told. A plan takes along every document a listing ranked: on
#: a real turn (2026-12-24) a page holding every value asked for was announced as
#: incomplete, for 159 lines nearly all in documents nobody had asked about. Quoted, a line
#: is judged by what it says: the rate of a tax is no gap in a list of amounts.
OF_THE_ASKED: Final = "Tell the person when it touches what they asked for, and only then."
#: The most characters quoted of one line or value the check left.
QUOTED_CHARS: Final = 200
#: How many are quoted of one document at most, and about how many in all: enough to see
#: what they are, with one of each document that has any.
_QUOTED_PER_DOCUMENT: Final = 3
_QUOTED_IN_ALL: Final = 12
#: Which documents an artefact that shows only some of its data is told by: for a page, those
#: its run found in its views.
_FOUND_IN_IT: Final = "the ones found in it"


def writer_told(record_type: RecordType | None, data: Sequence[Mapping[str, Any]]) -> str:
    """What the writer of an artefact is told of the data it is built on.

    Args:
        record_type: What a record is; None for data read back from an artefact.
        data: What the artefact reads.

    Returns:
        The form of the data, with all of a small dataset or a sample of a large one:
        ONE notion of small, the tool result's and the writer's (``told_whole``).
    """
    whole = told_whole(data, limit_chars=settings.rag_dataset_inline_chars)
    return described(record_type, data, whole=whole)


def carried_bytes(data: Sequence[Mapping[str, Any]]) -> int:
    """What the data weighs where a page carries it.

    Args:
        data: What an artefact reads of a dataset (``artefact_data``).

    Returns:
        The UTF-8 bytes of the text a page's data element holds.
    """
    return len(encoded(data).encode("utf-8"))


def _quoted(
    documents: Sequence[DocumentData],
    what: str,
    texts: Callable[[DocumentData], Sequence[str]],
) -> list[dict[str, Any]]:
    """What some documents have of one kind: its count and its first texts, under each file.

    The documents are cut at what one listing holds, and each of them is quoted.
    """
    named = documents[: settings.rag_spaces_document_page_max]
    each = max(1, min(_QUOTED_PER_DOCUMENT, _QUOTED_IN_ALL // max(1, len(named))))
    return [
        {
            "file": document.filename,
            what: len(texts(document)),
            "quoted": [
                clip_on_word(one_line(text), QUOTED_CHARS) for text in texts(document)[:each]
            ],
        }
        for document in named
    ]


def left_by_the_check(documents: Sequence[DocumentData]) -> dict[str, Any]:
    """What the check of a dataset left of some of its documents, counted and quoted.

    ONE form for the result that makes a dataset and for an artefact built on it.

    Args:
        documents: The documents, as the dataset keeps them.

    Returns:
        The lines their transcription left (the data keeps them, as written) and the values
        they do not write: the exact counts, then the documents by their names, each with
        its own count and its first texts. The names are cut at what one listing holds, the
        counts beside them never are.
    """
    lacking = [document for document in documents if document.unresolved]
    unsure = [document for document in documents if document.unwritten]
    return {
        "unresolved_lines": sum(len(document.unresolved) for document in lacking),
        "unresolved_documents": len(lacking),
        "unresolved_in": _quoted(lacking, "lines", lambda document: document.unresolved),
        "unwritten_values": sum(len(document.unwritten) for document in unsure),
        "unwritten_documents": len(unsure),
        "unwritten_in": _quoted(unsure, "values", lambda document: document.unwritten),
    }


def told_by_document(left: Mapping[str, Any]) -> str:
    """Where what the check left of a whole SET is told: under each document's name.

    A set holds documents the request is not about, and a total names none of them: an
    answer gives it to those it speaks of. Told of « 4 line(s) of 2 of them », an answer
    about three statements said the four lines were the statements': two invoices had
    left them (a real turn, 2026-12-25).

    Args:
        left: What ``left_by_the_check`` returned, alone or among other facts.

    Returns:
        The lists that say something and what each holds, never a count; empty when the
        check left nothing.
    """
    told = []
    if left["unresolved_lines"]:
        told.append(
            "unresolved_in (lines not transcribed whole: the data keeps them among the "
            "remarks, as the document writes them)"
        )
    if left["unwritten_values"]:
        told.append("unwritten_in (values the document does not write as transcribed)")
    if not told:
        return ""
    return (
        "What the check left is told under the name of each document it is about: "
        f"{' and '.join(told)}. {OF_THE_ASKED}"
    )


def left_said(left: Mapping[str, Any]) -> str:
    """What the check left of the documents an artefact is told by (ADR-256).

    Args:
        left: What ``left_by_the_check`` returned, alone or among other facts.

    Returns:
        The sentences, « of them » being the documents told of just before; empty when it
        left nothing. The texts themselves are data, never these words.
    """
    lines, values = left["unresolved_lines"], left["unwritten_values"]
    said = []
    if lines:
        said.append(
            f"{lines} line(s) of {left['unresolved_documents']} of them were not transcribed "
            "whole: the data keeps them among the remarks, as the document writes them "
            "(unresolved_in quotes the first)."
        )
    if values:
        said.append(
            f"{values} value(s) of {left['unwritten_documents']} of them are not written "
            "there as transcribed (unwritten_in quotes the first)."
        )
    return " ".join([*said, OF_THE_ASKED]) if said else ""


def _facts_of(
    entries: Sequence[Mapping[str, Any]], checked: Sequence[DocumentData] | None
) -> dict[str, Any]:
    """The counts and names of some documents, with what the check left of each of them.

    Args:
        entries: The documents, as an artefact reads them.
        checked: The same documents as the dataset keeps them; None when nobody does.
    """
    facts: dict[str, Any] = {
        "documents": len(entries),
        "files": [entry["file"] for entry in entries[: settings.rag_spaces_document_page_max]],
        "records": sum(len(entry["records"]) for entry in entries),
        "remarks": sum(len(entry["remarks"]) for entry in entries),
    }
    return facts if checked is None else facts | left_by_the_check(checked)


@dataclass(frozen=True, slots=True)
class ReadDataset:
    """The data an artefact is built on, as it was read.

    Attributes:
        dataset: The dataset it was read from, as it was kept; None for data read back from
            a page, which carries neither a reference nor what a check found.
        data: What the artefact reads of it, one entry per document.
        facts: What the artefact's result says it was built on (``built_on``).
    """

    dataset: Dataset | None
    data: list[dict[str, Any]]
    facts: dict[str, Any]

    def told(self) -> str:
        """What the writer of the artefact is told of the data."""
        return writer_told(self.dataset.record_type if self.dataset else None, self.data)

    def shown(self, whole: Collection[int], in_part: Collection[int] = ()) -> dict[str, Any]:
        """What the result says it was built on, by the documents the artefact shows.

        A plan transcribes every document a listing ranked, and the artefact shows those
        the request is about. Told of the fifty, an answer listed them all as what a page of
        three statements rests on, with the gaps the check had left in the others.

        Args:
            whole: The places in the data of the documents it shows.
            in_part: The places of those it shows a part of.

        Returns:
            The facts of these documents, with how many the data holds: all its facts when
            the artefact shows every document, or when nobody could tell which. Of the
            others, only those that say something and gave no record are told: an artefact
            made of records shows nothing of them, and nothing else would say so.
        """
        places = sorted({*whole, *in_part})
        facts = self.facts
        if 0 < len(places) < len(self.data):
            documents = self.dataset.documents if self.dataset else None
            facts = {
                **facts,
                **_facts_of(
                    [self.data[place] for place in places],
                    [documents[place] for place in places] if documents is not None else None,
                ),
                "documents_in_data": len(self.data),
                **self._gave_nothing(places),
            }
        if in_part:
            named = settings.rag_spaces_document_page_max
            facts = facts | {
                "files_in_part": [self.data[place]["file"] for place in sorted(in_part)][:named]
            }
        return facts

    def _gave_nothing(self, shown: Collection[int]) -> dict[str, Any]:
        """The documents out of those shown that say something no record was made of."""
        lost = [
            document
            for place, document in enumerate(self.dataset.documents if self.dataset else ())
            if place not in shown and document.gave_nothing
        ]
        if not lost:
            return {}
        return {
            "nothing_from_documents": len(lost),
            "nothing_from_lines": sum(len(document.unresolved) for document in lost),
            "nothing_from": _quoted(lost, "lines", lambda document: document.unresolved),
        }


def built_on(data: Sequence[Mapping[str, Any]], dataset: Dataset | None) -> dict[str, Any]:
    """What an artefact's result says it was built on.

    Args:
        data: What the artefact reads.
        dataset: The dataset it was read from; None for data read back from a page, which
            carries neither a reference nor what a check found.

    Returns:
        The exact counts, the documents by their names, and what the check left of them
        (``left_by_the_check``); a fact nobody knows is left out, never guessed. The names
        are cut at what one listing holds, the counts beside them never are.
    """
    facts = _facts_of(data, dataset.documents if dataset else None)
    return facts | {"data_bytes": carried_bytes(data)}


def _check_said(facts: Mapping[str, Any]) -> str:
    """What the dataset's check found in the documents the facts are about.

    Nothing is said of a check nobody kept (ADR-292: unknown is neither « none » nor
    « some »).
    """
    if "unresolved_lines" not in facts:
        return "."
    if left := left_said(facts):
        return f". {left}"
    return "; its check left no line of the documents out and found every value written in them."


def _lost_said(facts: Mapping[str, Any]) -> str:
    """The documents an artefact made of records shows nothing of: none was made of them."""
    if "nothing_from" not in facts:
        return ""
    return (
        f" {facts['nothing_from_documents']} other document(s) gave no record: the data "
        f"keeps their {facts['nothing_from_lines']} line(s) among the remarks, as they write "
        f"them (nothing_from quotes the first). {OF_THE_ASKED}"
    )


def built_on_said(facts: Mapping[str, Any], *, found: str = _FOUND_IN_IT) -> str:
    """The sentence that tells a model what an artefact was built on (ADR-256).

    Args:
        facts: What ``built_on`` returned, or ``ReadDataset.shown`` for an artefact that
            shows some of the documents.
        found: What tells which documents these are.

    Returns:
        The counts, then what the dataset's check left: lines no record holds, values their
        documents do not write, or that there are none. It ends on what is owed the person:
        which documents the artefact rests on. In a plan nobody chooses between the documents a
        listing ranked, so the person is the one who can say that one is missing, or is not
        theirs to include. The names themselves are data (``built_on``), never these words.
    """
    # What a check found is known of a dataset alone: a page carries its data without it.
    source = "the dataset" if "unresolved_lines" in facts else "the data it carried"
    counts = f"{facts['records']} record(s) and {facts['remarks']} remark(s)"
    if "documents_in_data" in facts:
        what = (
            f"{facts['documents']} of the {facts['documents_in_data']} document(s) of "
            f"{source}, {found}: {counts}"
        )
    else:
        what = f"{source}: {facts['documents']} document(s), {counts}"
    return f" Built on {what}{_check_said(facts)}{_lost_said(facts)}{_NAME_THE_DOCUMENTS}"


async def read_artefact_dataset(user_id: UUID, reference: str) -> ReadDataset | UnifiedToolOutput:
    """Read the dataset an artefact is asked to be built on.

    Args:
        user_id: The account of the call: a reference is read for it alone.
        reference: The reference the dataset was kept under.

    Returns:
        The dataset and what the artefact reads of it, or the failure to return as is
        when the account keeps no such dataset.
    """
    dataset = await read_dataset(user_id, reference)
    if dataset is None:
        return UnifiedToolOutput.failure(
            message=(
                "No dataset has this reference (a dataset is kept for a limited time). "
                f"Transcribe the documents again with {EXTRACT_TOOL_NAME} and pass the "
                "reference it returns. Nothing was produced."
            ),
            error_code=ToolErrorCode.NOT_FOUND.value,
        )
    data = artefact_data(dataset)
    return ReadDataset(dataset=dataset, data=data, facts=built_on(data, dataset))
