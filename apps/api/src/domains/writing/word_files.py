"""Preserve the Office package and edit only explicitly admitted paragraphs."""

import re
from collections.abc import Iterator, Sequence
from io import BytesIO
from typing import Literal
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.shared import Mm
from lxml import etree
from pydantic import ValidationError

from src.core.constants import (
    WRITING_MAX_TITLE_CHARS,
    WRITING_WORD_A4_MM,
    WRITING_WORD_MAX_BLOCKS,
    WRITING_WORD_MAX_PARAGRAPH_CHARS,
)
from src.domains.writing.errors import refuse
from src.domains.writing.schemas import (
    CreateDocument,
    ImportedWord,
    WordBlock,
    WordReplacement,
    require_text_capacity,
)
from src.domains.writing.style_ranges import coalesce_styles, rebase_styles
from src.domains.writing.text_files import file_name
from src.domains.writing.word_formatting import (
    apply_paragraph_formatting,
    apply_run_formatting,
    apply_selected_formatting,
    read_run_styles,
)
from src.domains.writing.word_lists import apply_list, prepare_lists
from src.domains.writing.word_package import MAIN, WORD, has_native_revisions, open_body
from src.domains.writing.word_paragraphs import paragraph_count, render_paragraph_spans
from src.domains.writing.word_revisions import next_revision_id
from src.domains.writing.word_runs import read_text as _read_text
from src.domains.writing.word_runs import with_text as _with_text
from src.domains.writing.word_source import NativeWordSource

_PARAGRAPH_CHILDREN = frozenset(WORD + tag for tag in ("pPr", "r"))
_RUN_CHILDREN = frozenset(WORD + tag for tag in ("rPr", "t", "tab", "br", "cr"))
_BODY_ANCESTORS = frozenset(WORD + tag for tag in ("body", "tbl", "tr", "tc"))
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_RANGE_TAGS = {
    WORD + tag + suffix: (tag, suffix == "Start")
    for tag in ("commentRange", "bookmark", "moveFromRange", "moveToRange", "perm")
    for suffix in ("Start", "End")
}


def _editable(paragraph: etree._Element, text: str) -> bool:
    if (
        len(text) > WRITING_WORD_MAX_PARAGRAPH_CHARS
        or len(paragraph) > WRITING_WORD_MAX_PARAGRAPH_CHARS
    ):
        return False
    if any(
        node.tag not in _BODY_ANCESTORS
        for node in paragraph.iterancestors()
        if node.tag != WORD + "document"
    ):
        return False
    if any(node.tag not in _PARAGRAPH_CHILDREN for node in paragraph):
        return False
    if (
        next(paragraph.iter(WORD + "rPrChange", WORD + "pPrChange", WORD + "numPrChange"), None)
        is not None
    ):
        return False
    return all(
        node.tag in _RUN_CHILDREN
        and (node.tag != WORD + "br" or node.get(WORD + "type") in (None, "textWrapping"))
        for run in paragraph.findall(WORD + "r")
        for node in run
    )


def _heading(paragraph: etree._Element) -> int | None:
    style = paragraph.find(f"{WORD}pPr/{WORD}pStyle")
    identifier = "" if style is None else style.get(WORD + "val", "")
    match = re.fullmatch(r"Heading([1-9])", identifier, flags=re.IGNORECASE)
    return int(match[1]) if match else None


def _projection(
    body: etree._Element,
    *,
    check_text_capacity: bool = False,
    projection_version: Literal[1, 2] = 2,
) -> tuple[WordBlock, ...]:
    blocks: list[WordBlock] = []
    size = 0
    for index, (paragraph, protected) in enumerate(_paragraphs(body)):
        text = _read_text(paragraph, include_property_tabs=projection_version == 1)
        size += len(text) + bool(blocks)
        if index >= WRITING_WORD_MAX_BLOCKS:
            refuse("writing_word_too_many_blocks", 413)
        if check_text_capacity:
            require_text_capacity(size)
        blocks.append(
            WordBlock(
                id=index,
                text=text,
                editable=not protected and _editable(paragraph, text),
                heading=_heading(paragraph),
                styles=(
                    read_run_styles(paragraph)
                    if not protected and _editable(paragraph, text)
                    else ()
                ),
            )
        )
    return tuple(blocks)


def _paragraphs(body: etree._Element) -> Iterator[tuple[etree._Element, bool]]:
    """Walk paragraphs in order and protect fields or ranges crossing their boundary."""
    active: set[tuple[str, str]] = set()
    fields = 0
    for node in body.iter(WORD + "p", WORD + "fldChar", *_RANGE_TAGS):
        if node.tag == WORD + "p":
            yield node, bool(active or fields)
        elif node.tag == WORD + "fldChar":
            marker = node.get(WORD + "fldCharType")
            if marker == "begin":
                fields += 1
            elif marker == "end":
                fields = max(0, fields - 1)
        else:
            tag, starts = _RANGE_TAGS[node.tag]
            identity = tag, node.get(WORD + "id", "")
            if starts:
                active.add(identity)
            else:
                active.discard(identity)


def word_text(blocks: Sequence[WordBlock]) -> str:
    """Project editable content for text presentation and explicitly requested assistance."""
    return "\n".join(block.text for block in blocks)


def import_word(command_id: UUID, filename: str, raw: bytes) -> ImportedWord:
    """Admit a Word package and derive stable server-owned paragraph identities."""
    try:
        with ZipFile(BytesIO(raw)) as package:
            body = open_body(package)
            blocks = _projection(body, check_text_capacity=True)
            revisions = has_native_revisions(package, body)
            if package.testzip() is not None:
                refuse("writing_word_invalid", 415)
        result = ImportedWord(
            command_id=command_id,
            title=file_name(filename).rpartition(".")[0][:WRITING_MAX_TITLE_CHARS],
            format="docx",
            text=word_text(blocks),
            word_blocks=blocks,
            has_native_revisions=revisions,
        )
        if next(body.iter(WORD + "tabs"), None) is not None:
            legacy_blocks = _projection(body, projection_version=1)
            legacy = result.model_copy(
                update={"word_blocks": legacy_blocks, "text": word_text(legacy_blocks)}
            )
            result._legacy_serialized = legacy.model_dump_json()
        return result
    except (
        BadZipFile,
        etree.XMLSyntaxError,
        KeyError,
        NotImplementedError,
        RuntimeError,
        ValidationError,
    ):
        refuse("writing_word_invalid", 415)


def new_word(payload: CreateDocument) -> tuple[ImportedWord, bytes]:
    """Create the immutable starting package for an empty or seeded Word draft."""
    require_text_capacity(len(payload.text))
    if _INVALID_XML.search(payload.text):
        refuse("writing_invalid_file", 422)
    doc = Document()
    doc.sections[0].page_width, doc.sections[0].page_height = (
        Mm(value) for value in WRITING_WORD_A4_MM
    )
    doc.core_properties.title = payload.title
    for paragraph in payload.text.split("\n"):
        doc.add_paragraph(paragraph)
    output = BytesIO()
    doc.save(output)
    raw = output.getvalue()
    prepared = import_word(payload.command_id, "draft.docx", raw).model_copy(
        update={"title": payload.title}
    )
    return prepared, raw


def apply_word_edits(
    blocks: tuple[WordBlock, ...], changes: Sequence[WordReplacement]
) -> tuple[WordBlock, ...]:
    """Apply replacements only to paragraphs explicitly admitted by the parser."""
    proposed = {change.id: change for change in changes}
    eligible = {block.id for block in blocks if block.editable}
    if len(proposed) != len(changes) or not proposed.keys() <= eligible:
        refuse("writing_word_scope_conflict")
    if any(_INVALID_XML.search(change.text) or "\r" in change.text for change in changes):
        refuse("writing_word_invalid_text", 422)
    updated = tuple(_replace_word_block(block, proposed.get(block.id)) for block in blocks)
    if sum(paragraph_count(block) for block in updated) > WRITING_WORD_MAX_BLOCKS:
        refuse("writing_word_too_many_blocks", 413)
    require_text_capacity(len(word_text(updated)))
    return updated


def _replace_word_block(block: WordBlock, change: WordReplacement | None) -> WordBlock:
    if change is None:
        return block
    formatting = block.formatting if change.formatting is None else change.formatting
    styles = (
        change.styles
        if change.styles is not None
        else rebase_styles(block.text, change.text, block.styles)
    )
    if change.formatting is not None:
        overrides = change.formatting.model_dump(exclude_none=True)
        styles = tuple(
            span.model_copy(update={"formatting": span.formatting.model_copy(update=overrides)})
            for span in styles
        )
    return block.model_copy(
        update={
            "text": change.text,
            "styles": coalesce_styles(styles),
            "paragraph_styles": (
                change.paragraph_styles
                if change.paragraph_styles is not None
                else rebase_styles(block.text, change.text, block.paragraph_styles)
            ),
            "paragraph_formatting": (
                change.paragraph_formatting
                if change.paragraph_formatting is not None
                else block.paragraph_formatting
            ),
            "formatting": (
                formatting if formatting is not None and formatting.has_overrides else None
            ),
        }
    )


def _change_bounds(before: str, after: str) -> tuple[int, int, str]:
    prefix = next(
        (i for i, (a, b) in enumerate(zip(before, after, strict=False)) if a != b),
        min(len(before), len(after)),
    )
    suffix = next(
        (
            i
            for i, (a, b) in enumerate(
                zip(reversed(before[prefix:]), reversed(after[prefix:]), strict=False)
            )
            if a != b
        ),
        min(len(before), len(after)) - prefix,
    )
    return prefix, len(before) - suffix, after[prefix : len(after) - suffix]


def _partition(
    paragraph: etree._Element, start: int, stop: int
) -> tuple[list[etree._Element], list[etree._Element], list[etree._Element]]:
    left: list[etree._Element] = []
    deleted: list[etree._Element] = []
    right: list[etree._Element] = []
    offset = 0
    for run in paragraph.findall(WORD + "r"):
        text = _read_text(run)
        end = offset + len(text)
        if end <= start:
            left.append(run)
        elif offset >= stop:
            right.append(run)
        else:
            first, last = max(start - offset, 0), min(stop - offset, len(text))
            if first:
                left.append(_with_text(run, text[:first]))
            if first < last:
                deleted.append(_with_text(run, text[first:last], deleted=True))
            if last < len(text):
                right.append(_with_text(run, text[last:]))
        offset = end
    return left, deleted, right


def _patch(paragraph: etree._Element, previous: str, new: str) -> None:
    start, stop, words = _change_bounds(previous, new)
    left, deleted, right = _partition(paragraph, start, stop)
    template = next(iter(deleted), left[-1] if left else next(iter(right), None))
    paragraph[:] = paragraph.findall(WORD + "pPr") + left
    if words:
        paragraph.append(_with_text(template, words))
    paragraph.extend(right)


def _render_paragraph(paragraph: etree._Element, source: WordBlock, target: WordBlock) -> bool:
    if source.id != target.id:
        refuse("writing_word_scope_conflict")
    if source == target:
        return False
    if not source.editable:
        refuse("writing_word_scope_conflict")
    if source.text != target.text:
        _patch(paragraph, source.text, target.text)
    if target.formatting is not None:
        apply_run_formatting(paragraph, target.formatting)
    apply_selected_formatting(paragraph, target.styles)
    if target.paragraph_formatting is not None:
        apply_paragraph_formatting(paragraph, target.paragraph_formatting)
    return True


def _patch_paragraphs(
    body: etree._Element, blocks: Sequence[WordBlock], projection_version: Literal[1, 2]
) -> bool:
    original = _projection(body, projection_version=projection_version)
    if len(original) != len(blocks):
        refuse("writing_word_scope_conflict")
    changed = False
    for paragraph, source, target in zip(
        list(body.iter(WORD + "p")), original, blocks, strict=True
    ):
        changed |= _render_paragraph(paragraph, source, target)
    return changed


def render_word(
    raw: bytes | NativeWordSource,
    blocks: Sequence[WordBlock],
    *,
    projection_version: Literal[1, 2] = 2,
) -> bytes:
    """Write the edition a projection describes on its retained package."""
    if isinstance(raw, NativeWordSource):
        raw = raw.materialize()
    with ZipFile(BytesIO(raw)) as original:
        body = open_body(original)
        if not _patch_paragraphs(body, blocks, projection_version):
            return raw
        parts, mapping = prepare_lists(original, blocks)
        revision_id = next_revision_id(body)
        for paragraph, block in zip(list(body.iter(WORD + "p")), blocks, strict=True):
            if block.paragraph_formatting is not None:
                apply_list(paragraph, block.paragraph_formatting.list_kind, mapping)
            if block.paragraph_styles:
                revision_id = render_paragraph_spans(paragraph, block, mapping, revision_id)
        updated = etree.tostring(body.getroottree(), encoding="UTF-8", xml_declaration=True)
        parts[MAIN] = updated
        result = BytesIO()
        with ZipFile(result, "w") as output:
            for part in original.infolist():
                output.writestr(
                    part,
                    parts.pop(part.filename) if part.filename in parts else original.read(part),
                )
            for name, content in parts.items():
                output.writestr(name, content)
    return result.getvalue()
