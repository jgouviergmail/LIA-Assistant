"""A Word proposal is the document itself in revision markup: accepting it is the proposal,
rejecting it is the document as read, whatever the structure changes."""

from collections.abc import Callable, Sequence
from copy import deepcopy
from io import BytesIO
from time import perf_counter
from uuid import uuid4
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree

from src.core.exceptions import BaseAPIException
from src.domains.writing.review_schemas import WordParagraphPlan, WordRangeEdit
from src.domains.writing.review_scope import PassageSlice
from src.domains.writing.schemas import WordBlock
from src.domains.writing.word_files import import_word
from src.domains.writing.word_package import MAIN, WORD
from src.domains.writing.word_proposal import (
    WordProposalPackages,
    build_word_proposal,
    build_word_revision,
)
from src.domains.writing.word_revisions import resolve_revisions
from src.domains.writing.word_runs import read_text

pytestmark = pytest.mark.unit

DATE = "2026-11-26T03:00:00Z"
_BULLETS = [
    ("Heading 1", "Détails de l'entretien"),
    ("List Bullet", "D'autres indicateurs seraient intéressants à suivre :"),
    ("List Bullet 2", "Animation : disposer d'un comparatif par année"),
    ("List Bullet 2", "Animation : axes d'analyse du CA par canaux"),
    ("List Bullet 2", "Développement : suivre les indicateurs ADA"),
    ("List Bullet 2", "GC : carte géographique en temps réel"),
    ("Normal", "Conclusion inchangée."),
]


def _docx(paragraphs: Sequence[tuple[str, str]]) -> bytes:
    document = Document()
    for style, text in paragraphs:
        document.add_paragraph(text, style=style)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _blocks(raw: bytes) -> tuple[WordBlock, ...]:
    return import_word(uuid4(), "fixture.docx", raw).word_blocks


def _body(raw: bytes) -> etree._Element:
    with ZipFile(BytesIO(raw)) as package:
        return etree.fromstring(package.read(MAIN)).find(WORD + "body")


def _style(paragraph: etree._Element) -> str:
    style = paragraph.find(f"{WORD}pPr/{WORD}pStyle")
    return "" if style is None else style.get(WORD + "val", "")


def _shape(body: etree._Element) -> list[tuple[str, str]]:
    return [(_style(paragraph), read_text(paragraph)) for paragraph in body.iter(WORD + "p")]


def _forms(body: etree._Element) -> list[bytes]:
    """Each paragraph's properties as written; an empty ``w:pPr`` says nothing, like none."""
    result = []
    for paragraph in body.iter(WORD + "p"):
        props = paragraph.find(WORD + "pPr")
        empty = props is None or len(props) == 0
        result.append(b"" if empty else etree.tostring(props, method="c14n"))
    return result


def _rejected(packages: WordProposalPackages) -> etree._Element:
    body = _body(packages.revision)
    resolve_revisions(body, packages.issued, accept=False)
    return body


def _whole(blocks: Sequence[WordBlock], first: int, last: int) -> list[PassageSlice]:
    return [PassageSlice(block, 0, len(block.text)) for block in blocks[first : last + 1]]


def _plan(*paragraphs: tuple[str | None, int]) -> tuple[WordParagraphPlan, ...]:
    return tuple(WordParagraphPlan(text=text, like=like) for text, like in paragraphs)


def _build(
    raw: bytes,
    passage: Sequence[PassageSlice],
    *edits: WordRangeEdit,
    blocks: Sequence[WordBlock] | None = None,
) -> WordProposalPackages:
    return build_word_proposal(
        raw,
        _blocks(raw) if blocks is None else blocks,
        passage,
        edits,
        author="LIA",
        date=DATE,
    )


def _assert_round_trip(raw: bytes, packages: WordProposalPackages) -> None:
    """Rejecting every revision gives back the document as read, properties included."""
    original = _body(raw)
    rejected = _rejected(packages)
    assert _shape(rejected) == _shape(original)
    assert _forms(rejected) == _forms(original)
    # The final package is a document Word and the projection read without revisions.
    final = import_word(uuid4(), "final.docx", packages.final)
    assert final.has_native_revisions is False


def test_a_summary_of_bullets_replaces_them_with_fewer_bullets_in_their_forms() -> None:
    raw = _docx(_BULLETS)
    blocks = _blocks(raw)
    edit = WordRangeEdit(
        first=1,
        last=5,
        paragraphs=_plan(
            ("Indicateurs complémentaires à suivre :", 1),
            ("Animation : comparatif annuel, CA par canaux", 2),
            ("Développement : candidats, ouvertures et fermetures", 4),
            ("GC : carte géographique en temps réel", 5),
        ),
    )

    packages = _build(raw, _whole(blocks, 1, 5), edit)

    assert _shape(_body(packages.final)) == [
        ("Heading1", "Détails de l'entretien"),
        ("ListBullet", "Indicateurs complémentaires à suivre :"),
        ("ListBullet2", "Animation : comparatif annuel, CA par canaux"),
        ("ListBullet2", "Développement : candidats, ouvertures et fermetures"),
        ("ListBullet2", "GC : carte géographique en temps réel"),
        ("", "Conclusion inchangée."),
    ]
    revision = _body(packages.revision)
    deleted_marks = revision.findall(f".//{WORD}pPr/{WORD}rPr/{WORD}del")
    assert len(deleted_marks) == 1
    assert all(node.get(WORD + "author") == "LIA" for node in revision.iter(WORD + "ins"))
    assert {node.get(WORD + "date") for node in revision.iter(WORD + "del")} == {DATE}
    # Unchanged words stay outside every revision.
    assert "à suivre :" in "".join(
        node.text or ""
        for node in revision.iter(WORD + "t")
        if next(node.iterancestors(WORD + "ins", WORD + "del"), None) is None
    )
    _assert_round_trip(raw, packages)


def test_paragraphs_added_after_the_last_one_record_enter_as_word_does() -> None:
    raw = _docx([("Normal", "Point final à prolonger.")])
    blocks = _blocks(raw)
    end = len(blocks[0].text)
    edit = WordRangeEdit(
        first=0,
        last=0,
        paragraphs=_plan(("", 0), ("Nouvelle phrase ajoutée.", 0), ("Encore une.", 0)),
    )

    packages = _build(raw, [PassageSlice(blocks[0], end, end)], edit)

    assert [text for _, text in _shape(_body(packages.final))] == [
        "Point final à prolonger.",
        "Nouvelle phrase ajoutée.",
        "Encore une.",
    ]
    revision = _body(packages.revision)
    paragraphs = list(revision.iter(WORD + "p"))
    # The kept words end with an inserted mark; the last new paragraph holds the original one.
    assert paragraphs[0].find(f"{WORD}pPr/{WORD}rPr/{WORD}ins") is not None
    assert paragraphs[-1].find(f"{WORD}pPr/{WORD}rPr/{WORD}ins") is None
    assert next(paragraphs[0].iter(WORD + "del"), None) is None
    _assert_round_trip(raw, packages)


def test_removing_the_last_paragraphs_of_the_body_keeps_its_last_mark() -> None:
    raw = _docx(
        [
            ("Normal", "Conclusion inchangée."),
            ("List Bullet 2", "Dernière puce à retirer"),
            ("List Bullet 2", "Et celle-ci aussi"),
        ]
    )
    blocks = _blocks(raw)

    packages = _build(raw, _whole(blocks, 1, 2), WordRangeEdit(first=1, last=2, paragraphs=()))

    assert _shape(_body(packages.final)) == [("", "Conclusion inchangée.")]
    assert next(_body(packages.revision).iter(WORD + "pPrChange"), None) is not None
    _assert_round_trip(raw, packages)


def test_a_selection_across_two_paragraphs_merges_their_kept_ends() -> None:
    raw = _docx([("Normal", "Il faut garder ce texte"), ("Normal", "et celui-ci la fin.")])
    blocks = _blocks(raw)
    passage = [PassageSlice(blocks[0], 15, len(blocks[0].text)), PassageSlice(blocks[1], 0, 12)]

    packages = _build(raw, passage, WordRangeEdit(first=0, last=1, paragraphs=()))

    assert _shape(_body(packages.final)) == [("", "Il faut garder la fin.")]
    _assert_round_trip(raw, packages)


def test_a_selection_inside_one_paragraph_keeps_the_words_around_it() -> None:
    raw = _docx([("List Bullet", "Le marché progresse fortement cette année.")])
    blocks = _blocks(raw)
    start = blocks[0].text.index("progresse")
    end = blocks[0].text.index(" cette")
    edit = WordRangeEdit(first=0, last=0, paragraphs=_plan(("recule", 0), ("Nouvelle puce", 0)))

    packages = _build(raw, [PassageSlice(blocks[0], start, end)], edit)

    assert _shape(_body(packages.final)) == [
        ("ListBullet", "Le marché recule"),
        ("ListBullet", "Nouvelle puce cette année."),
    ]
    _assert_round_trip(raw, packages)


def test_formatting_of_kept_words_survives_a_rewrite() -> None:
    document = Document()
    paragraph = document.add_paragraph(style="List Bullet 2")
    paragraph.add_run("Animation :").bold = True
    paragraph.add_run(" disposer d'un comparatif par année")
    output = BytesIO()
    document.save(output)
    raw = output.getvalue()
    blocks = _blocks(raw)
    edit = WordRangeEdit(
        first=0, last=0, paragraphs=_plan(("Animation : comparatif annuel des canaux", 0))
    )

    packages = _build(raw, _whole(blocks, 0, 0), edit)

    final = _body(packages.final)
    bold = [
        read_text(run)
        for run in final.iter(WORD + "r")
        if run.find(f"{WORD}rPr/{WORD}b") is not None
    ]
    assert "".join(bold) == "Animation :"
    assert _shape(final) == [("ListBullet2", "Animation : comparatif annuel des canaux")]
    _assert_round_trip(raw, packages)


def _protect(raw: bytes, index: int, identity: str = "7") -> bytes:
    """Put a bookmark inside one paragraph: the parser then reads it as protected."""
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == MAIN:
                root = etree.fromstring(data)
                paragraph = list(root.iter(WORD + "p"))[index]
                start = etree.Element(
                    WORD + "bookmarkStart", {WORD + "id": identity, WORD + "name": f"Ref{identity}"}
                )
                end = etree.Element(WORD + "bookmarkEnd", {WORD + "id": identity})
                run = paragraph.find(WORD + "r")
                run.addprevious(start)
                run.addnext(end)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            target.writestr(entry, data)
    return output.getvalue()


def test_a_protected_paragraph_stays_whole_where_the_proposal_keeps_it() -> None:
    raw = _protect(_docx(_BULLETS), 3)
    blocks = _blocks(raw)
    assert blocks[3].editable is False
    edit = WordRangeEdit(
        first=2,
        last=4,
        paragraphs=_plan(("Animation : comparatif annuel", 2), (None, 3), ("Développement", 4)),
    )

    packages = _build(raw, _whole(blocks, 2, 4), edit)

    final = _body(packages.final)
    assert [text for _, text in _shape(final)][2:5] == [
        "Animation : comparatif annuel",
        "Animation : axes d'analyse du CA par canaux",
        "Développement",
    ]
    kept = list(final.iter(WORD + "p"))[3]
    assert kept.find(WORD + "bookmarkStart") is not None
    revision = _body(packages.revision)
    protected = list(revision.iter(WORD + "p"))[3]
    assert next(protected.iter(WORD + "ins", WORD + "del"), None) is None
    _assert_round_trip(raw, packages)


def _section_break_at(raw: bytes, index: int) -> bytes:
    """End a section with one paragraph, as Word writes a section break."""
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == MAIN:
                root = etree.fromstring(data)
                body = root.find(WORD + "body")
                paragraph = list(body.iter(WORD + "p"))[index]
                props = paragraph.find(WORD + "pPr")
                if props is None:
                    props = etree.Element(WORD + "pPr")
                    paragraph.insert(0, props)
                props.append(deepcopy(body.find(WORD + "sectPr")))
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            target.writestr(entry, data)
    return output.getvalue()


def test_a_section_break_stays_with_its_paragraph() -> None:
    raw = _section_break_at(
        _docx([("Normal", "Avant la coupure"), ("Normal", "Fin de section"), ("Normal", "Suite")]),
        1,
    )
    blocks = _blocks(raw)
    edit = WordRangeEdit(
        first=0, last=2, paragraphs=_plan(("Avant", 0), ("Fin", 1), ("Nouvelle suite", 2))
    )

    packages = _build(raw, _whole(blocks, 0, 2), edit)

    final = list(_body(packages.final).iter(WORD + "p"))
    assert [read_text(p) for p in final] == ["Avant", "Fin", "Nouvelle suite"]
    assert final[1].find(f"{WORD}pPr/{WORD}sectPr") is not None
    _assert_round_trip(raw, packages)


def test_a_section_break_is_never_lost_with_its_paragraph_mark() -> None:
    raw = _section_break_at(
        _docx([("Normal", "Avant la coupure"), ("Normal", "Fin de section"), ("Normal", "Suite")]),
        1,
    )
    blocks = _blocks(raw)
    # No proposed paragraph takes the form of the paragraph that ends the section.
    edit = WordRangeEdit(first=0, last=2, paragraphs=_plan(("Tout en un", 0), ("Suite", 2)))

    with pytest.raises(BaseAPIException) as refused:
        _build(raw, _whole(blocks, 0, 2), edit)
    assert refused.value.status_code == 422
    assert refused.value.detail == {"error_code": "writing_word_edit_invalid"}


def _with_table(cell_text: str) -> bytes:
    document = Document()
    document.add_paragraph("Avant le tableau")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).paragraphs[0].text = cell_text
    document.add_paragraph("Après le tableau")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_a_cell_is_never_left_without_a_paragraph() -> None:
    raw = _with_table("Seul paragraphe de la cellule")
    blocks = _blocks(raw)

    packages = _build(raw, _whole(blocks, 1, 1), WordRangeEdit(first=1, last=1, paragraphs=()))

    final = _body(packages.final)
    cell = next(final.iter(WORD + "tc"))
    assert [read_text(p) for p in cell.iter(WORD + "p")] == [""]
    _assert_round_trip(raw, packages)


def test_a_range_across_a_table_is_refused() -> None:
    raw = _with_table("Cellule")
    blocks = _blocks(raw)

    with pytest.raises(BaseAPIException) as refused:
        _build(
            raw,
            _whole(blocks, 0, 2),
            WordRangeEdit(first=0, last=2, paragraphs=_plan(("Tout", 0))),
        )
    assert refused.value.status_code == 422
    assert refused.value.detail == {"error_code": "writing_word_edit_invalid"}


def test_several_ranges_of_a_whole_document_review_are_independent() -> None:
    raw = _docx(_BULLETS)
    blocks = _blocks(raw)
    edits = (
        WordRangeEdit(first=1, last=1, paragraphs=_plan(("Indicateurs à suivre :", 1))),
        WordRangeEdit(first=6, last=6, paragraphs=_plan(("Conclusion revue.", 6))),
    )

    packages = _build(raw, _whole(blocks, 0, len(blocks) - 1), *edits)

    texts = [text for _, text in _shape(_body(packages.final))]
    assert texts[1] == "Indicateurs à suivre :"
    assert texts[6] == "Conclusion revue."
    assert texts[2:6] == [text for _, text in _BULLETS[2:6]]
    _assert_round_trip(raw, packages)


def test_revision_ids_are_new_in_the_part_and_listed() -> None:
    raw = _protect(_docx(_BULLETS), 3)
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=1, last=1, paragraphs=_plan(("Réécrit", 1)))

    packages = _build(raw, _whole(blocks, 1, 1), edit)

    revision = _body(packages.revision)
    written = {
        node.get(WORD + "id")
        for node in revision.iter(WORD + "ins", WORD + "del", WORD + "pPrChange")
    }
    assert written == set(packages.issued)
    assert all(int(identity) > 7 for identity in packages.issued)


def test_an_unchanged_proposal_writes_no_revision() -> None:
    raw = _docx(_BULLETS)
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=1, last=2, paragraphs=_plan((None, 1), (None, 2)))

    packages = _build(raw, _whole(blocks, 1, 2), edit)

    assert packages.issued == frozenset()
    assert _shape(_body(packages.final)) == _shape(_body(raw))


def test_the_proposal_never_changes_the_document_it_reads() -> None:
    raw = _docx(_BULLETS)
    before = deepcopy(raw)
    blocks = _blocks(raw)

    _build(raw, _whole(blocks, 1, 5), WordRangeEdit(first=1, last=5, paragraphs=()))

    assert raw == before


def _mark_inserted_by(raw: bytes, index: int, author: str) -> bytes:
    """Record one paragraph's mark as inserted by another author, as Word writes it."""
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == MAIN:
                root = etree.fromstring(data)
                paragraph = list(root.iter(WORD + "p"))[index]
                props = paragraph.find(WORD + "pPr")
                if props is None:
                    props = etree.SubElement(paragraph, WORD + "pPr")
                    paragraph.insert(0, props)
                mark = etree.SubElement(props, WORD + "rPr")
                etree.SubElement(mark, WORD + "ins", {WORD + "id": "3", WORD + "author": author})
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            target.writestr(entry, data)
    return output.getvalue()


def test_a_paragraph_carrying_another_authors_revision_is_held_as_it_is() -> None:
    raw = _mark_inserted_by(_docx(_BULLETS), 3, "Ana")
    blocks = _blocks(raw)
    assert blocks[3].editable is True
    edit = WordRangeEdit(
        first=2,
        last=4,
        paragraphs=_plan(("Animation : comparatif annuel", 2), (None, 3), ("Développement", 4)),
    )

    packages = _build(raw, _whole(blocks, 2, 4), edit)

    held = list(_body(packages.revision).iter(WORD + "p"))[3]
    assert [node.get(WORD + "author") for node in held.iter(WORD + "ins", WORD + "del")] == ["Ana"]
    assert read_text(held) == _BULLETS[3][1]
    assert "3" not in packages.issued
    rejected = _rejected(packages)
    assert _shape(rejected) == _shape(_body(raw))
    assert _forms(rejected) == _forms(_body(raw))
    # Accepting LIA's proposal leaves the other author's revision pending, for its owner.
    final = list(_body(packages.final).iter(WORD + "p"))[3]
    assert [node.get(WORD + "author") for node in final.iter(WORD + "ins")] == ["Ana"]


def test_tabs_and_line_breaks_of_removed_words_are_removed_with_them() -> None:
    document = Document()
    document.add_paragraph("Old\tline\nKeep")
    output = BytesIO()
    document.save(output)
    raw = output.getvalue()
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=0, last=0, paragraphs=_plan(("Keep", 0)))

    packages = _build(raw, _whole(blocks, 0, 0), edit)

    revision = list(_body(packages.revision).iter(WORD + "p"))[0]
    removed = [node for mark in revision.iter(WORD + "del") for node in mark.iter()]
    assert {WORD + "tab", WORD + "br"} <= {node.tag for node in removed}
    assert not [node for node in removed if node.tag == WORD + "t"]
    final = list(_body(packages.final).iter(WORD + "p"))[0]
    assert read_text(final) == "Keep"
    assert next(final.iter(WORD + "tab", WORD + "br"), None) is None
    _assert_round_trip(raw, packages)


# -- held paragraphs and hard cases (adversarial review of lot 1, 2026-11-26) -----------------


def _edit_part(raw: bytes, change: Callable[[etree._Element], None], part: str = MAIN) -> bytes:
    """Rewrite one XML part of a package with ``change``; every other part is copied."""
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == part:
                root = etree.fromstring(data)
                change(root)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            target.writestr(entry, data)
    return output.getvalue()


def _paragraph(root: etree._Element, index: int) -> etree._Element:
    return list(root.iter(WORD + "p"))[index]


def _properties(paragraph: etree._Element) -> etree._Element:
    props = paragraph.find(WORD + "pPr")
    if props is None:
        props = etree.Element(WORD + "pPr")
        paragraph.insert(0, props)
    return props


def _ana(tag: str, identity: str) -> etree._Element:
    return etree.Element(WORD + tag, {WORD + "id": identity, WORD + "author": "Ana"})


def _form_changed_by_ana(index: int) -> Callable[[etree._Element], None]:
    def change(root: etree._Element) -> None:
        record = _ana("pPrChange", "4")
        etree.SubElement(record, WORD + "pPr")
        _properties(_paragraph(root, index)).append(record)

    return change


def _authors(paragraph: etree._Element) -> list[str | None]:
    return [
        node.get(WORD + "author")
        for node in paragraph.iter(
            WORD + "ins", WORD + "del", WORD + "pPrChange", WORD + "rPrChange"
        )
    ]


def _plain_docx(*texts: str) -> bytes:
    return _docx([("Normal", text) for text in texts])


@pytest.mark.parametrize("closing", [False, True])
def test_removing_a_paragraph_after_a_held_one_never_touches_its_mark(closing: bool) -> None:
    texts = ["Relu par Ana", "À retirer"] + ([] if closing else ["Après"])
    raw = _mark_inserted_by(_plain_docx(*texts), 0, "Ana")
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=0, last=1, paragraphs=_plan((None, 0)))

    packages = _build(raw, _whole(blocks, 0, 1), edit)

    held = _paragraph(_body(packages.revision), 0)
    assert _authors(held) == ["Ana"]
    final = [text for _, text in _shape(_body(packages.final))]
    assert final == (["Relu par Ana", ""] if closing else ["Relu par Ana", "Après"])
    assert _authors(_paragraph(_body(packages.final), 0)) == ["Ana"]
    rejected = _rejected(packages)
    assert _shape(rejected) == _shape(_body(raw))
    assert _forms(rejected) == _forms(_body(raw))


def test_deleting_the_last_paragraphs_never_borrows_a_held_paragraph_before_them() -> None:
    raw = _mark_inserted_by(_plain_docx("Relu par Ana", "Fin un", "Fin deux"), 0, "Ana")
    blocks = _blocks(raw)

    packages = _build(raw, _whole(blocks, 1, 2), WordRangeEdit(first=1, last=2, paragraphs=()))

    revision = _body(packages.revision)
    assert _authors(_paragraph(revision, 0)) == ["Ana"]
    assert [text for _, text in _shape(_body(packages.final))] == ["Relu par Ana", ""]
    assert _shape(_rejected(packages)) == _shape(_body(raw))


def test_a_held_form_change_is_never_doubled_by_lia() -> None:
    raw = _edit_part(_plain_docx("Premier", "Relu", "Après"), _form_changed_by_ana(1))
    blocks = _blocks(raw)
    edit = WordRangeEdit(
        first=0, last=1, paragraphs=_plan(("Premier revu", 0), (None, 1), ("Nouveau", 0))
    )

    packages = _build(raw, _whole(blocks, 0, 1), edit)

    held = next(
        paragraph
        for paragraph in _body(packages.revision).iter(WORD + "p")
        if read_text(paragraph) == "Relu"
    )
    assert len(held.findall(f"{WORD}pPr/{WORD}pPrChange")) == 1
    assert _authors(held) == ["Ana"]
    assert [text for _, text in _shape(_body(packages.final))] == [
        "Premier revu",
        "Relu",
        "Nouveau",
        "Après",
    ]
    assert _shape(_rejected(packages)) == _shape(_body(raw))


@pytest.mark.parametrize("order", ["new_before", "new_after"])
def test_new_text_around_a_protected_paragraph_is_written_where_it_was_asked(
    order: str,
) -> None:
    raw = _protect(_plain_docx("Repère", "Corps", "Fin"), 0)
    blocks = _blocks(raw)
    plan = (
        _plan(("Avant le repère", 1), (None, 0))
        if order == "new_before"
        else _plan((None, 0), ("Après le repère", 1))
    )

    packages = _build(raw, _whole(blocks, 0, 1), WordRangeEdit(first=0, last=1, paragraphs=plan))

    final = [text for _, text in _shape(_body(packages.final))]
    expected = (
        ["Avant le repère", "Repère"] if order == "new_before" else ["Repère", "Après le repère"]
    )
    assert final[:2] == expected
    assert final[-1] == "Fin"
    assert _shape(_rejected(packages)) == _shape(_body(raw))


def test_text_added_after_a_locked_last_paragraph_is_recorded_as_enter_at_its_end() -> None:
    raw = _protect(_plain_docx("Début", "Dernier repère"), 1)
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=1, last=1, paragraphs=_plan((None, 1), ("Conclusion ajoutée", 0)))

    packages = _build(raw, _whole(blocks, 1, 1), edit)

    final = _body(packages.final)
    assert [text for _, text in _shape(final)] == ["Début", "Dernier repère", "Conclusion ajoutée"]
    assert _paragraph(final, 1).find(WORD + "bookmarkStart") is not None
    _assert_round_trip(raw, packages)


def test_text_after_a_last_paragraph_carrying_a_revision_is_refused() -> None:
    raw = _mark_inserted_by(_plain_docx("Début", "Dernier relu"), 1, "Ana")
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=1, last=1, paragraphs=_plan((None, 1), ("Ajout", 0)))

    with pytest.raises(BaseAPIException) as refused:
        _build(raw, _whole(blocks, 1, 1), edit)
    assert refused.value.status_code == 422
    assert refused.value.detail == {"error_code": "writing_word_edit_invalid"}


def test_a_translation_is_one_deletion_and_one_insertion_written_quickly() -> None:
    source = " ".join(f"mot{index} de la phrase originale" for index in range(120))
    translated = " ".join(f"word{index} of the original sentence" for index in range(120))
    raw = _plain_docx(source[:3900])
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=0, last=0, paragraphs=_plan((translated[:3900], 0)))

    started = perf_counter()
    packages = _build(raw, _whole(blocks, 0, 0), edit)
    elapsed = perf_counter() - started

    revision = _paragraph(_body(packages.revision), 0)
    assert len(revision.findall(WORD + "del")) == 1
    assert len(revision.findall(WORD + "ins")) == 1
    assert elapsed < 2.0
    _assert_round_trip(raw, packages)


def test_new_words_never_carry_another_authors_formatting_revision() -> None:
    def ana_formatted(root: etree._Element) -> None:
        run = _paragraph(root, 1).find(WORD + "r")
        assert run is not None
        props = run.find(WORD + "rPr")
        if props is None:
            props = etree.Element(WORD + "rPr")
            run.insert(0, props)
        record = _ana("rPrChange", "5")
        etree.SubElement(record, WORD + "rPr")
        props.append(record)

    raw = _edit_part(_plain_docx("Premier", "Mis en forme par Ana"), ana_formatted)
    blocks = _blocks(raw)
    assert blocks[1].editable is False
    edit = WordRangeEdit(first=0, last=1, paragraphs=_plan(("Nouveau", 1), (None, 1)))

    packages = _build(raw, _whole(blocks, 0, 1), edit)

    revision = _body(packages.revision)
    assert [node.get(WORD + "id") for node in revision.iter(WORD + "rPrChange")] == ["5"]
    _assert_round_trip_text(raw, packages)


def _assert_round_trip_text(raw: bytes, packages: WordProposalPackages) -> None:
    rejected = _rejected(packages)
    assert _shape(rejected) == _shape(_body(raw))
    assert _forms(rejected) == _forms(_body(raw))


def test_line_breaks_and_their_kind_come_back_exactly_on_rejection() -> None:
    def breaks(root: etree._Element) -> None:
        paragraph = _paragraph(root, 0)
        for child in [child for child in paragraph if child.tag == WORD + "r"]:
            paragraph.remove(child)
        run = etree.SubElement(paragraph, WORD + "r")
        etree.SubElement(run, WORD + "t").text = "Ligne"
        etree.SubElement(run, WORD + "cr")
        etree.SubElement(run, WORD + "t").text = "suite"
        etree.SubElement(run, WORD + "br", {WORD + "clear": "all"})
        etree.SubElement(run, WORD + "t").text = "fin du paragraphe"

    raw = _edit_part(_plain_docx("x"), breaks)
    blocks = _blocks(raw)
    edit = WordRangeEdit(
        first=0, last=0, paragraphs=_plan((blocks[0].text.replace("fin", "bout"), 0))
    )

    packages = _build(raw, _whole(blocks, 0, 0), edit)

    def controls(body: etree._Element) -> list[tuple[str, dict[str, str]]]:
        return [
            (etree.QName(node).localname, dict(node.attrib))
            for node in body.iter(WORD + "br", WORD + "cr", WORD + "tab")
        ]

    assert controls(_rejected(packages)) == controls(_body(raw))
    assert controls(_body(packages.final)) == controls(_body(raw))


def test_merging_paragraphs_whose_marks_differ_only_by_formatting_changes_no_form() -> None:
    def bold_mark(root: etree._Element) -> None:
        mark = etree.SubElement(_properties(_paragraph(root, 0)), WORD + "rPr")
        etree.SubElement(mark, WORD + "b")

    raw = _edit_part(_plain_docx("Premier", "Second"), bold_mark)
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=0, last=1, paragraphs=_plan(("Premier et second", 0)))

    packages = _build(raw, _whole(blocks, 0, 1), edit)

    assert next(_body(packages.revision).iter(WORD + "pPrChange"), None) is None
    _assert_round_trip(raw, packages)


def test_revision_ids_stay_above_the_ids_of_notes_and_comments() -> None:
    def footnote_ids(root: etree._Element) -> None:
        for node in root.iter():
            if node.get(WORD + "id") is not None:
                node.set(WORD + "id", "900")

    document = Document()
    document.add_paragraph("Commenté")
    document.add_comment(document.paragraphs[0].runs, text="Remarque", author="Ana")
    document.add_paragraph("Texte")
    output = BytesIO()
    document.save(output)
    raw = _edit_part(output.getvalue(), footnote_ids, part="word/comments.xml")
    blocks = _blocks(raw)

    packages = _build(
        raw, _whole(blocks, 1, 1), WordRangeEdit(first=1, last=1, paragraphs=_plan(("Revu", 1)))
    )

    assert packages.issued and all(int(identity) > 900 for identity in packages.issued)


def test_the_revision_alone_is_the_proposals_revision_package() -> None:
    raw = _plain_docx("Un", "Deux")
    blocks = _blocks(raw)
    edit = WordRangeEdit(first=0, last=0, paragraphs=_plan(("Une", 0)))

    shown = build_word_revision(raw, blocks, _whole(blocks, 0, 0), (edit,), author="LIA", date=DATE)

    assert shown.revision == _build(raw, _whole(blocks, 0, 0), edit).revision
    assert shown.issued


def test_a_held_last_paragraph_moved_first_keeps_its_place_and_the_rest_follows() -> None:
    raw = _protect(_plain_docx("Premier", "Repère final"), 1)
    blocks = _blocks(raw)
    # The model puts the locked paragraph first and an empty one after it.
    edit = WordRangeEdit(first=0, last=1, paragraphs=_plan((None, 1), ("", 1)))

    packages = _build(raw, _whole(blocks, 0, 1), edit)

    assert [text for _, text in _shape(_body(packages.final))] == ["Repère final", ""]
    _assert_round_trip(raw, packages)


def test_free_paragraphs_never_pair_past_a_held_one_the_proposal_puts_before_them() -> None:
    raw = _protect(_protect(_plain_docx("Début", "Repère", "Corps", "Fin"), 1), 3, "8")
    blocks = _blocks(raw)
    edit = WordRangeEdit(
        first=1,
        last=3,
        paragraphs=_plan(
            (None, 1), (None, 3), ("Nouveau un", 3), ("Nouveau deux", 2), ("Nouveau trois", 2)
        ),
    )

    packages = _build(raw, _whole(blocks, 1, 3), edit)

    final = [text for _, text in _shape(_body(packages.final))]
    assert final == ["Début", "Repère", "Fin", "Nouveau un", "Nouveau deux", "Nouveau trois"]
    _assert_round_trip(raw, packages)
