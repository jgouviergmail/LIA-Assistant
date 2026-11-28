"""Materialize local paragraph properties while keeping the original snapshot anchor stable."""

from collections.abc import Iterator, Sequence
from copy import deepcopy

from lxml import etree

from src.domains.writing.errors import refuse
from src.domains.writing.schemas import WordBlock
from src.domains.writing.style_ranges import utf16_length
from src.domains.writing.style_schemas import WordParagraphFormatting
from src.domains.writing.word_formatting import apply_paragraph_formatting
from src.domains.writing.word_lists import apply_list
from src.domains.writing.word_package import WORD
from src.domains.writing.word_runs import read_text, with_text


def paragraph_sections(block: WordBlock) -> Iterator[tuple[int, WordParagraphFormatting | None]]:
    """Yield the end and overrides of each native paragraph, including the untouched gaps."""
    offset = 0
    for span in block.paragraph_styles:
        if offset < span.start:
            yield span.start, None
        yield span.end, span.formatting
        offset = span.end
    end = utf16_length(block.text)
    if offset < end or not block.paragraph_styles:
        yield end, None


def paragraph_count(block: WordBlock) -> int:
    """Bound the exported structure by the same budget as an imported document."""
    return sum(1 for _ in paragraph_sections(block)) if block.paragraph_styles else 1


def materialized_cursor(blocks: Sequence[WordBlock], block_id: int, offset: int) -> tuple[int, int]:
    """Translate the editor's anchor through the exporter's exact paragraph partition."""
    index = 0
    for block in blocks:
        if block.id != block_id:
            index += paragraph_count(block)
            continue
        if offset < 0 or offset > utf16_length(block.text) or not block.editable:
            refuse("writing_word_scope_conflict")
        start = 0
        for end, _ in paragraph_sections(block):
            if offset <= end:
                return index, offset - start
            start = end
            index += 1
        break
    refuse("writing_word_scope_conflict")


def _native_sections(
    paragraph: etree._Element, block: WordBlock, lists: dict[str, int]
) -> list[tuple[int, etree._Element]]:
    props = paragraph.find(WORD + "pPr")
    result: list[tuple[int, etree._Element]] = []
    for end, style in paragraph_sections(block):
        current = etree.Element(WORD + "p")
        if props is not None:
            current.append(deepcopy(props))
        if style is not None:
            apply_paragraph_formatting(current, style)
            apply_list(current, style.list_kind, lists)
        result.append((end, current))
    # Section breaks and revisions of the paragraph mark belong to its original end.
    for _, part in result[:-1]:
        etree.strip_elements(
            part, WORD + "sectPr", WORD + "ins", WORD + "del", WORD + "moveFrom", WORD + "moveTo"
        )
    # A page break before the original paragraph only belongs to its first fragment.
    for _, part in result[1:]:
        etree.strip_elements(part, WORD + "pageBreakBefore")
    result[0][1].attrib.update(paragraph.attrib)
    return result


def render_paragraph_spans(
    paragraph: etree._Element, block: WordBlock, lists: dict[str, int], revision_id: int
) -> int:
    """Split admitted runs in one pass, retaining their properties and native review marks."""
    parts = _native_sections(paragraph, block, lists)
    index = offset = 0
    for child in paragraph:
        if child.tag == WORD + "pPr":
            continue
        if offset == parts[index][0] and index + 1 < len(parts):
            index += 1
        # A tracked deletion has zero visible length and stays intact at this offset.
        limit = offset + utf16_length(read_text(child))
        if limit <= parts[index][0]:
            parts[index][1].append(deepcopy(child))
            offset = limit
            continue
        # The only wrapper with current text on an admitted edit is the insertion
        # produced by the native redline writer, containing its single styled run(s).
        runs = list(child) if child.tag == WORD + "ins" else [child]
        for run in runs:
            run_wire = read_text(run).encode("utf-16-le")
            consumed = 0
            while consumed < len(run_wire):
                if offset == parts[index][0]:
                    index += 1
                end, target = parts[index]
                size = min((end - offset) * 2, len(run_wire) - consumed)
                piece = with_text(run, run_wire[consumed : consumed + size].decode("utf-16-le"))
                if child.tag == WORD + "ins":
                    inserted = etree.SubElement(target, child.tag, attrib=dict(child.attrib))
                    inserted.set(WORD + "id", str(revision_id))
                    revision_id += 1
                    inserted.append(piece)
                else:
                    target.append(piece)
                consumed += size
                offset += size // 2
    for _, part in parts:
        paragraph.addprevious(part)
    parent = paragraph.getparent()
    assert parent is not None
    parent.remove(paragraph)
    return revision_id
