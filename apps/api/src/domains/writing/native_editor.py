"""Build private editor packages without rewriting the separately retained originals."""

import base64
import hashlib
import re
from collections import Counter
from collections.abc import Sequence
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from src.domains.writing.native_schemas import NativeAnchor, NativeEditorDocument
from src.domains.writing.schemas import WordBlock
from src.domains.writing.style_ranges import utf16_length
from src.domains.writing.word_package import MAIN, WORD, open_body
from src.domains.writing.word_paragraphs import paragraph_sections
from src.domains.writing.word_runs import read_text

_PARA_ID = "{http://schemas.microsoft.com/office/word/2010/wordml}paraId"


def _ids(paragraphs: list[etree._Element], identity: str) -> None:
    """Repair missing or duplicated identities in the editor copy only."""
    counts = Counter((paragraph.get(_PARA_ID) or "").upper() for paragraph in paragraphs)
    used = {value for value in counts if value}
    for index, paragraph in enumerate(paragraphs):
        previous = (paragraph.get(_PARA_ID) or "").upper()
        if (
            previous != "00000000"
            and re.fullmatch(r"[0-9A-F]{8}", previous)
            and counts[previous] == 1
        ):
            paragraph.set(_PARA_ID, previous)
            continue
        attempt = 0
        while True:
            digest = hashlib.blake2s(
                f"{identity}:{index}:{attempt}".encode(), digest_size=4
            ).digest()
            # Word's paragraph identity is a nonzero signed-range hexadecimal value.
            value = f"{int.from_bytes(digest, 'big') & 0x7FFFFFFF:08X}"
            if value != "00000000" and value not in used:
                break
            attempt += 1
        used.add(value)
        paragraph.set(_PARA_ID, value)


def _anchors(
    paragraphs: list[etree._Element], blocks: Sequence[WordBlock]
) -> tuple[NativeAnchor, ...]:
    """Reverse the writer's exact partition; mismatched text is never bound by guesswork."""
    result: list[NativeAnchor] = []
    physical = 0
    for block in blocks:
        start = 0
        wire = block.text.encode("utf-16-le")
        for end, _ in paragraph_sections(block):
            if physical >= len(paragraphs):
                return ()
            paragraph = paragraphs[physical]
            physical += 1
            text = read_text(paragraph)
            expected = wire[start * 2 : end * 2].decode("utf-16-le")
            # Retained v1 projections counted pPr tab stops as visible prefixes.
            prefix = len(expected) - len(expected.lstrip("\t"))
            mapped_start = start
            if text == expected:
                pass
            elif prefix and text == expected[prefix:]:
                mapped_start += prefix
            else:
                start = end
                continue
            result.append(
                NativeAnchor(
                    node_id=paragraph.get(_PARA_ID, ""),
                    block_id=block.id,
                    start=mapped_start,
                    end=mapped_start + utf16_length(text),
                )
            )
            start = end
    return tuple(result) if physical == len(paragraphs) else ()


def editor_document(
    raw: bytes,
    blocks: Sequence[WordBlock],
    *,
    revision: int,
    identity: str,
    include_file: bool = True,
) -> NativeEditorDocument:
    """Return an exact source and selection bindings outside any SQL transaction."""
    with ZipFile(BytesIO(raw)) as source:
        body = open_body(source)
        paragraphs = list(body.iter(WORD + "p"))
        _ids(paragraphs, identity)
        anchors = _anchors(paragraphs, blocks)
        output = BytesIO()
        if include_file:
            with ZipFile(output, "w", compression=ZIP_DEFLATED) as target:
                for part in source.infolist():
                    data = (
                        etree.tostring(body.getroottree(), xml_declaration=True, encoding="UTF-8")
                        if part.filename == MAIN
                        else source.read(part)
                    )
                    target.writestr(part, data)
    return NativeEditorDocument(
        revision=revision,
        anchors=anchors,
        file_base64=base64.b64encode(output.getvalue()).decode("ascii") if include_file else None,
    )
