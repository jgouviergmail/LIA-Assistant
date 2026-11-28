"""What the model reads of a Word passage, and how its edits are held to what the passage allows."""

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from docx.oxml.ns import qn

from src.core.constants import WRITING_WORD_MAX_BLOCKS
from src.core.exceptions import BaseAPIException
from src.domains.writing.review_schemas import WordParagraphPlan, WordRangeEdit
from src.domains.writing.review_scope import PassageSlice
from src.domains.writing.schemas import WordBlock
from src.domains.writing.word_files import import_word
from src.domains.writing.word_passage import (
    PassageParagraph,
    describe_passage,
    model_passage,
    normalize_edits,
)

pytestmark = pytest.mark.unit


@dataclass
class _Paragraph:
    text: str | None
    like: int


@dataclass
class _Edit:
    first: int
    last: int
    paragraphs: Sequence[_Paragraph]


def _edit(first: int, last: int, *items: tuple[str | None, int]) -> _Edit:
    return _Edit(first, last, [_Paragraph(text, like) for text, like in items])


def _paragraphs(
    texts: Sequence[str],
    *,
    locked: Sequence[int] = (),
    breaks: Sequence[int] = (),
    containers: Sequence[int] | None = None,
) -> list[PassageParagraph]:
    result = []
    for index, text in enumerate(texts):
        block = WordBlock(id=index, text=text, editable=index not in locked)
        result.append(
            PassageParagraph(
                slice=PassageSlice(block, 0, len(text)),
                form=None,
                cell=None,
                container=0 if containers is None else containers[index],
                host=None,
                section_break=index in breaks,
            )
        )
    return result


def _plans(edits: Sequence[WordRangeEdit]) -> list[tuple[int, int, list[tuple[str | None, int]]]]:
    return [
        (edit.first, edit.last, [(item.text, item.like) for item in edit.paragraphs])
        for edit in edits
    ]


def test_the_model_reads_forms_cells_and_what_stays_around_a_cut_selection() -> None:
    document = Document()
    document.add_paragraph("Détails", style="Heading 1")
    document.add_paragraph("Indicateurs à suivre :", style="List Bullet")
    document.add_paragraph("Animation : comparatif", style="List Bullet 2")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 1).paragraphs[0].text = "Cellule"
    output = BytesIO()
    document.save(output)
    raw = output.getvalue()
    blocks = import_word(uuid4(), "doc.docx", raw).word_blocks
    passage = [
        PassageSlice(blocks[0], 0, len(blocks[0].text)),
        PassageSlice(blocks[1], 0, len(blocks[1].text)),
        PassageSlice(blocks[2], 0, 9),
        PassageSlice(blocks[4], 0, len(blocks[4].text)),
    ]

    view = model_passage(describe_passage(raw, blocks, passage))

    assert view[0] == {"id": 0, "text": "Détails", "editable": True, "form": "heading 1"}
    assert view[1]["form"] == "list item •, level 1"
    assert str(view[2]["form"]).endswith("level 2")
    assert view[2]["text"] == "Animation"
    assert view[2]["text_after_kept"] is True
    assert view[3]["cell"] == "table 1, row 1, column 2"
    assert "text_before_kept" not in view[0]


def test_a_paragraph_carrying_another_authors_revision_is_read_as_locked() -> None:
    document = Document()
    document.add_paragraph("Mine")
    pending = document.add_paragraph("Inserted by a reviewer")
    props = pending._p.get_or_add_pPr()
    mark = props.makeelement(qn("w:rPr"), {})
    mark.append(mark.makeelement(qn("w:ins"), {qn("w:id"): "1", qn("w:author"): "Ana"}))
    props.append(mark)
    output = BytesIO()
    document.save(output)
    raw = output.getvalue()
    blocks = import_word(uuid4(), "doc.docx", raw).word_blocks
    passage = [PassageSlice(block, 0, len(block.text)) for block in blocks]

    view = model_passage(describe_passage(raw, blocks, passage))

    assert blocks[1].editable is True
    assert [item["editable"] for item in view] == [True, False]
    edits = normalize_edits(
        describe_passage(raw, blocks, passage), [_edit(0, 1, ("Rewritten", 0), ("Gone", 1))]
    )
    assert _plans(edits) == [(0, 1, [("Rewritten", 0), (None, 1), ("Gone", 1)])]


def test_a_summary_edit_passes_through_unchanged() -> None:
    paragraphs = _paragraphs(["A", "B", "C", "D"])

    edits = normalize_edits(paragraphs, [_edit(0, 3, ("Résumé", 0), ("Point", 1))])

    assert _plans(edits) == [(0, 3, [("Résumé", 0), ("Point", 1)])]


def test_reversed_boundaries_are_read_in_order_and_text_is_cleaned() -> None:
    paragraphs = _paragraphs(["A", "B"])

    # A lone surrogate (JSON may escape one) is no character a Word paragraph can carry.
    edits = normalize_edits(paragraphs, [_edit(1, 0, ("Un\r\ndeux\x07\ud800 🌱", 0))])

    assert _plans(edits) == [(0, 1, [("Un\ndeux 🌱", 0)])]


def test_an_edit_outside_the_passage_or_overlapping_another_is_refused() -> None:
    paragraphs = _paragraphs(["A", "B", "C"])
    for edits in (
        [_edit(0, 9, ("X", 0))],
        [_edit(0, 1, ("X", 0)), _edit(1, 2, ("Y", 2))],
    ):
        with pytest.raises(BaseAPIException) as refused:
            normalize_edits(paragraphs, edits)
        assert refused.value.detail == {"error_code": "writing_word_edit_invalid"}


def test_adjacent_edits_become_one_range() -> None:
    paragraphs = _paragraphs(["A", "B", "C"])

    edits = normalize_edits(paragraphs, [_edit(0, 0, ("X", 0)), _edit(1, 2, ("Y", 2))])

    assert _plans(edits) == [(0, 2, [("X", 0), ("Y", 2)])]


def test_a_form_or_a_keep_outside_the_range_is_repaired() -> None:
    paragraphs = _paragraphs(["A", "B", "C", "D"])

    edits = normalize_edits(paragraphs, [_edit(1, 2, ("X", 3), (None, 0), (None, 2), (None, 2))])

    # A form from outside takes the range's first paragraph; an outside keep or a repeated
    # keep adds nothing.
    assert _plans(edits) == [(1, 2, [("X", 1), (None, 2)])]


def test_a_protected_paragraph_is_kept_whole_where_it_belongs() -> None:
    paragraphs = _paragraphs(["A", "B", "P", "C"], locked=[2])

    left_out = normalize_edits(paragraphs, [_edit(0, 3, ("A2", 0), ("B2", 1), ("C2", 3))])
    rewritten = normalize_edits(paragraphs, [_edit(0, 3, ("A2", 0), ("P2", 2), ("C2", 3))])

    assert _plans(left_out) == [(0, 3, [("A2", 0), ("B2", 1), (None, 2), ("C2", 3)])]
    assert _plans(rewritten) == [(0, 3, [("A2", 0), (None, 2), ("P2", 2), ("C2", 3)])]


def test_protected_paragraphs_keep_their_order() -> None:
    paragraphs = _paragraphs(["P", "A", "Q"], locked=[0, 2])

    edits = normalize_edits(paragraphs, [_edit(0, 2, (None, 2), ("A2", 1), (None, 0))])

    assert _plans(edits) == [(0, 2, [(None, 0), ("A2", 1), (None, 2)])]


def test_a_section_break_is_never_left_without_its_paragraph() -> None:
    paragraphs = _paragraphs(["A", "S", "C"], breaks=[1])

    forgotten = normalize_edits(paragraphs, [_edit(0, 2, ("Tout", 0), ("C2", 2))])
    last = normalize_edits(paragraphs, [_edit(0, 2, ("A2", 0), ("S2", 1))])

    assert _plans(forgotten) == [(0, 2, [("Tout", 0), ("", 1), ("C2", 2)])]
    # The paragraph closing a section is not the range's last: one more ends the range.
    assert _plans(last) == [(0, 2, [("A2", 0), ("S2", 1), ("", 2)])]


def test_an_edit_that_changes_nothing_is_dropped() -> None:
    paragraphs = _paragraphs(["A", "B"])

    assert normalize_edits(paragraphs, [_edit(0, 1, (None, 0), ("B", 1))]) == ()


def test_an_edit_across_containers_is_split_by_the_form_of_each_paragraph() -> None:
    paragraphs = _paragraphs(["Corps", "Cellule", "Après"], containers=[0, 1, 0])

    edits = normalize_edits(
        paragraphs, [_edit(0, 2, ("Corps 2", 0), ("Cellule 2", 1), ("Après 2", 2))]
    )

    assert _plans(edits) == [
        (0, 0, [("Corps 2", 0)]),
        (1, 1, [("Cellule 2", 1)]),
        (2, 2, [("Après 2", 2)]),
    ]
    # Body words placed after the cell's, where no body paragraph follows the cell, have no home.
    body_then_cell = _paragraphs(["Corps", "Cellule"], containers=[0, 1])
    with pytest.raises(BaseAPIException):
        normalize_edits(body_then_cell, [_edit(0, 1, ("Cellule 2", 1), ("Corps 2", 0))])


def test_normalized_edits_are_valid_stored_plans() -> None:
    paragraphs = _paragraphs(["A", "B"])

    edits = normalize_edits(paragraphs, [_edit(0, 1, ("X", 0))])

    assert edits == (
        WordRangeEdit(first=0, last=1, paragraphs=(WordParagraphPlan(text="X", like=0),)),
    )


def test_a_text_box_paragraph_outside_its_host_is_no_range_boundary() -> None:
    body, boxed = _paragraphs(["Corps", "Dans la zone de texte"])
    boxed = PassageParagraph(
        slice=boxed.slice, form=None, cell=None, container=1, host=7, section_break=False
    )

    with pytest.raises(BaseAPIException) as refused:
        normalize_edits([body, boxed], [_edit(1, 1, ("Réécrit", 1))])

    assert refused.value.status_code == 422
    assert refused.value.detail == {"error_code": "writing_word_edit_invalid"}


def test_an_edit_longer_than_a_document_is_refused_not_cut() -> None:
    paragraphs = _paragraphs(["Seul"])
    many = [("Ligne", 0)] * (WRITING_WORD_MAX_BLOCKS + 1)

    with pytest.raises(BaseAPIException) as refused:
        normalize_edits(paragraphs, [_edit(0, 0, *many)])

    assert refused.value.detail == {"error_code": "writing_word_edit_invalid"}
