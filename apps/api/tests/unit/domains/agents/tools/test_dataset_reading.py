"""A dataset read by its reference, for the artefact built on it.

One door for the page and the generated document: the reference is the account's own or it
is nothing, and what the artefact's result says it was built on comes from the dataset's
own counts, never from what a writer says it used.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest

from src.core.config import settings
from src.domains.agents.tools import dataset_reading as mod
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.interactive_pages.data_slot import encoded
from src.domains.rag_spaces.datasets.control import Remark
from src.domains.rag_spaces.datasets.dataset import Dataset, DocumentData
from src.domains.rag_spaces.datasets.material import artefact_data
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType

pytestmark = pytest.mark.unit

OWNER = UUID("11111111-1111-1111-1111-111111111111")
REFERENCE = "ds_0123456789ab"


def _document(
    member: str, *, kept: Sequence[str] = (), unwritten: Sequence[str] = ()
) -> DocumentData:
    return DocumentData(
        document_id=f"id-{member}",
        filename=f"{member}.pdf",
        space="Club",
        document={"member": member},
        records=(
            {"discipline": "Nage libre", "score": "16,28"},
            {"discipline": "Dos", "score": "<15"},
        ),
        remarks=(
            Remark(about="the committee", text="Bon trimestre."),
            *(Remark(about="", text=line) for line in kept),
        ),
        lines_checked=6,
        lines_held=6 - len(kept),
        furniture=0,
        unresolved=tuple(kept),
        unwritten=tuple(unwritten),
    )


def _dataset(*documents: DocumentData) -> Dataset:
    return Dataset(
        reference=REFERENCE,
        purpose="Every score of every sheet",
        record_type=RecordType(
            record_is="one discipline of one sheet",
            record_fields=[FieldSpec(name="discipline"), FieldSpec(name="score")],
        ),
        documents=documents,
    )


async def _read(kept: Dataset | None) -> mod.ReadDataset | UnifiedToolOutput:
    with patch.object(mod, "read_dataset", AsyncMock(return_value=kept)) as store:
        read = await mod.read_artefact_dataset(OWNER, REFERENCE)
    store.assert_awaited_once_with(OWNER, REFERENCE)
    return read


async def test_a_reference_gives_the_data_an_artefact_reads_and_what_it_is_built_on() -> None:
    dataset = _dataset(
        _document("Camille", unwritten=["12,4"]),
        _document("Noa", kept=["Brasse | 9,1", "Papillon | 11,3"]),
    )

    read = await _read(dataset)

    assert isinstance(read, mod.ReadDataset)
    assert read.data == artefact_data(dataset)
    assert read.facts == {
        "documents": 2,
        # The documents by their names, in the dataset's order: data, never words.
        "files": ["Camille.pdf", "Noa.pdf"],
        "records": 4,
        # The two lines no record holds are among them, as Noa's sheet writes them.
        "remarks": 4,
        # What the check left is attributed and quoted: the documents a plan took along
        # are not all asked for, and a count alone cannot be judged.
        "unresolved_lines": 2,
        "unresolved_documents": 1,
        "unresolved_in": [
            {"file": "Noa.pdf", "lines": 2, "quoted": ["Brasse | 9,1", "Papillon | 11,3"]}
        ],
        "unwritten_values": 1,
        "unwritten_documents": 1,
        "unwritten_in": [{"file": "Camille.pdf", "values": 1, "quoted": ["12,4"]}],
        "data_bytes": mod.carried_bytes(read.data),
    }


def test_the_documents_named_are_bounded_and_their_count_stays_exact() -> None:
    # A dataset extended call after call may hold more documents than one result names:
    # the names are cut, the count never is.
    bound = settings.rag_spaces_document_page_max
    kept = ["Brasse | 9,1", "Papillon | 11,3"]
    dataset = _dataset(*(_document(f"m{index}", kept=kept) for index in range(bound + 3)))

    facts = mod.built_on(artefact_data(dataset), dataset)

    assert facts["documents"] == bound + 3
    assert facts["files"] == [f"m{index}.pdf" for index in range(bound)]
    assert (facts["unresolved_lines"], facts["unresolved_documents"]) == (
        2 * (bound + 3),
        bound + 3,
    )
    assert [left["file"] for left in facts["unresolved_in"]] == facts["files"]


def test_what_is_quoted_is_bounded_and_every_count_beside_it_stays_exact() -> None:
    # A statement whose balance no field holds leaves a line per movement: quoting
    # them all would fill the result with one document.
    lines = [f"0{day}/01 | {day},50 | " + "solde " * 60 for day in range(1, 8)]

    def left_in(documents: int) -> dict[str, Any]:
        held = _dataset(*(_document(f"m{index}", kept=lines) for index in range(documents)))
        return mod.left_by_the_check(held.documents)

    left = left_in(6)
    assert (left["unresolved_lines"], left["unresolved_documents"]) == (42, 6)
    assert [entry["lines"] for entry in left["unresolved_in"]] == [7] * 6
    for entry in left["unresolved_in"]:
        for text, line in zip(entry["quoted"], lines, strict=False):
            assert text.endswith("…") and line.startswith(text[:-1])
            # Cut on a word, the mark of the cut counted in the bound.
            assert 0 <= mod.QUOTED_CHARS - len(text) <= len(" solde")
    # The more documents lack something, the fewer lines of each: never none, so
    # that every gap named can be judged by what it says.
    quoted = {
        documents: {len(entry["quoted"]) for entry in left_in(documents)["unresolved_in"]}
        for documents in (1, 4, 6, 30)
    }
    assert quoted == {1: {3}, 4: {3}, 6: {2}, 30: {1}}


def test_a_value_written_over_two_lines_is_quoted_on_one() -> None:
    left = mod.left_by_the_check([_document("Camille", unwritten=["Bon trimestre,\n  à suivre."])])

    assert left["unwritten_in"][0]["quoted"] == ["Bon trimestre, à suivre."]


async def test_a_reference_nobody_kept_is_said_with_what_to_do() -> None:
    read = await _read(None)

    assert isinstance(read, UnifiedToolOutput)
    assert read.success is False
    assert read.error_code == ToolErrorCode.NOT_FOUND.value
    assert "extract_documents_data_tool" in read.message


def test_the_data_weighs_what_the_page_carries_of_it() -> None:
    data = artefact_data(_dataset(_document("Zoé")))

    # ONE figure: the one a dataset's result publishes is the one a page's bound reads.
    assert mod.carried_bytes(data) == len(encoded(data).encode("utf-8"))


async def test_what_an_artefact_is_built_on_is_said_with_what_the_check_left() -> None:
    held = await _read(_dataset(_document("Camille")))
    lacking = await _read(
        _dataset(_document("Camille"), _document("Noa", kept=["9,1", "11,3", "8"]))
    )
    assert isinstance(held, mod.ReadDataset) and isinstance(lacking, mod.ReadDataset)

    assert (held.facts["unresolved_documents"], held.facts["unresolved_in"]) == (0, [])
    assert mod.built_on_said(held.facts) == (
        " Built on the dataset: 1 document(s), 2 record(s) and 1 remark(s); "
        "its check left no line of the documents out and found every value written in them. "
        "Tell the person which documents it is built on."
    )
    said = mod.built_on_said(lacking.facts)
    assert "2 document(s), 4 record(s) and 5 remark(s)" in said
    # What the transcription left is said again where the artefact is announced, with
    # where it is: nothing of a document is missing from the data.
    assert (
        "3 line(s) of 1 of them were not transcribed whole: the data keeps them among the "
        "remarks, as the document writes them (unresolved_in quotes the first)." in said
    )
    # A plan takes along every document a listing ranked: measured on a real turn
    # (2026-12-24), a page holding every value asked for was announced as incomplete for
    # lines of documents nobody had asked about.
    assert mod.OF_THE_ASKED in said
    # Nobody chose between the documents a listing ranked: the person is told which ones
    # the artefact rests on, and can say that one is not theirs to include.
    assert said.endswith(" Tell the person which documents it is built on.")
    # A name is data: the tool's own words never carry one.
    assert "Camille" not in said and "Noa" not in said


def test_data_whose_check_nobody_kept_is_said_without_a_word_on_what_it_left() -> None:
    # A page revised later than its dataset is kept carries the data, never what the
    # check found of it: nothing is claimed of what nobody knows.
    data = artefact_data(_dataset(_document("Zoé")))

    said = mod.built_on_said(mod.built_on(data, None))

    assert said == (
        " Built on the data it carried: 1 document(s), 2 record(s) and 1 remark(s). Tell "
        "the person which documents it is built on."
    )


async def test_a_value_its_check_did_not_find_in_the_document_is_said() -> None:
    # Said by the transcription alone, it was lost for an artefact built in a later turn.
    unsure = await _read(_dataset(_document("Camille", unwritten=["9", "8,1"]), _document("Noa")))
    assert isinstance(unsure, mod.ReadDataset)

    said = mod.built_on_said(unsure.facts)

    assert (
        "2 value(s) of 1 of them are not written there as transcribed (unwritten_in quotes the "
        "first)." in said
    )
    assert "line(s) of" not in said
    assert mod.OF_THE_ASKED in said


class TestTheDocumentsFoundInAnArtefact:
    """A plan transcribes every document a listing ranked: the artefact shows a few of them.

    Told of the fifty, a real answer (2026-12-25) announced eleven lines left out and nine
    values unverified on a page of three statements, none of them concerned, and listed the
    other forty-seven as what the page rests on.
    """

    def _held(self) -> mod.ReadDataset:
        dataset = _dataset(
            _document("Camille", kept=["Brasse | 9,1"]),
            _document("Noa"),
            _document("Zoé", unwritten=["12,4"]),
            _document("Ilan"),
        )
        data = artefact_data(dataset)
        return mod.ReadDataset(dataset=dataset, data=data, facts=mod.built_on(data, dataset))

    def test_the_facts_are_those_of_the_documents_it_shows(self) -> None:
        held = self._held()

        facts = held.shown((3, 1))

        assert facts == {
            "documents": 2,
            "documents_in_data": 4,
            "files": ["Noa.pdf", "Ilan.pdf"],
            "records": 4,
            "remarks": 2,
            "unresolved_lines": 0,
            "unresolved_documents": 0,
            "unresolved_in": [],
            "unwritten_values": 0,
            "unwritten_documents": 0,
            "unwritten_in": [],
            # The page carries the whole of it, whatever it shows.
            "data_bytes": held.facts["data_bytes"],
        }

    def test_they_are_said_as_the_ones_found_in_it_and_nothing_of_the_others(self) -> None:
        assert mod.built_on_said(self._held().shown((1, 3))) == (
            " Built on 2 of the 4 document(s) of the dataset, the ones found in it: "
            "4 record(s) and 2 remark(s); its check left no line of the documents out and "
            "found every value written in them. Tell the person which documents it is built on."
        )

    def test_what_tells_which_documents_they_are_is_the_artefact_s_to_say(self) -> None:
        # A report writes about a document no table of it takes a row from.
        said = mod.built_on_said(self._held().shown((1, 3)), found="the ones of its tables")

        assert "2 of the 4 document(s) of the dataset, the ones of its tables: " in said

    def test_what_the_check_left_of_a_document_it_shows_is_told_and_of_no_other(self) -> None:
        facts = self._held().shown((0, 1))
        said = mod.built_on_said(facts)

        assert facts["unresolved_in"] == [
            {"file": "Camille.pdf", "lines": 1, "quoted": ["Brasse | 9,1"]}
        ]
        assert "1 line(s) of 1 of them were not transcribed whole" in said
        assert "value(s)" not in said
        # Quoted, a line is judged by what it says: the rate of a tax is no gap in a list
        # of amounts, a score is one in a list of scores.
        assert mod.OF_THE_ASKED in said

    def test_documents_shown_in_part_are_named_among_them(self) -> None:
        facts = self._held().shown((1,), (0,))

        assert facts["files"] == ["Camille.pdf", "Noa.pdf"]
        assert facts["files_in_part"] == ["Camille.pdf"]

    @pytest.mark.parametrize("places", [(), (0, 1, 2, 3)])
    def test_all_of_them_or_nobody_knows_which_is_the_whole_data(
        self, places: tuple[int, ...]
    ) -> None:
        held = self._held()

        assert held.shown(places) == held.facts

    def test_a_part_of_each_of_them_is_named_all_the_same(self) -> None:
        held = self._held()

        assert held.shown((), (0, 1, 2, 3)) == held.facts | {"files_in_part": held.facts["files"]}

    def test_data_read_back_from_a_page_is_narrowed_the_same_way(self) -> None:
        data = artefact_data(_dataset(_document("Camille"), _document("Noa")))
        held = mod.ReadDataset(dataset=None, data=data, facts=mod.built_on(data, None))

        assert mod.built_on_said(held.shown((1,))) == (
            " Built on 1 of the 2 document(s) of the data it carried, the ones found in it: 2 "
            "record(s) and 1 remark(s). Tell the person which documents it is built on."
        )

    def test_a_document_that_gave_nothing_though_it_says_something_is_never_hidden(self) -> None:
        # A page of records shows nothing of it because none was transcribed: of the
        # documents not found in it, this one alone is a loss nobody would see.
        lines = [f"Épreuve {index} | {index},5" for index in range(12)]
        blank = _document("Ana", kept=lines).model_copy(
            update={"records": (), "remarks": tuple(Remark("", line) for line in lines)}
        )
        dataset = _dataset(_document("Camille"), _document("Noa", kept=["9,1"]), blank)
        data = artefact_data(dataset)
        held = mod.ReadDataset(dataset=dataset, data=data, facts=mod.built_on(data, dataset))

        facts = held.shown((0,))
        said = mod.built_on_said(facts)

        assert facts["nothing_from"] == [{"file": "Ana.pdf", "lines": 12, "quoted": lines[:3]}]
        assert facts["nothing_from_documents"] == 1
        assert (
            "1 other document(s) gave no record: the data keeps their 12 line(s) among the "
            "remarks, as they write them (nothing_from quotes the first)." in said
        )
        assert mod.OF_THE_ASKED in said
        assert "nothing_from" not in held.shown((0, 2)), "found in it, it is told with the others"
