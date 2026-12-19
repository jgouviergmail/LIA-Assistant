"""Independent OOXML oracle for browser exports, using only the Python standard library."""

import base64
import re
import sys
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
RELATIONSHIP = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FIELD_LINK = re.compile(r'HYPERLINK\s+"([^"]+)"')
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"


def external_picture(raw: bytes) -> bytes:
    """Create an inert network-tracking fixture, preserving its unrelated Word parts."""
    output = BytesIO()
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            value = source.read(entry)
            if entry.filename == "word/_rels/document.xml.rels":
                root = ElementTree.fromstring(value)
                for relationship in root:
                    if relationship.get("Type", "").endswith("/image"):
                        relationship.set("TargetMode", "External")
                        relationship.set("Target", "https://doc-image.example.invalid/tracking.png")
                value = ElementTree.tostring(root)
            elif entry.filename == "word/document.xml":
                root = ElementTree.fromstring(value)
                for node in root.iter(
                    "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
                ):
                    identity = node.attrib.pop(rel + "embed", None)
                    if identity is not None:
                        node.set(rel + "link", identity)
                value = ElementTree.tostring(root)
            target.writestr(entry, value)
    return output.getvalue()


def encoded(value: str) -> str:
    """Encode one field without changing tabs, Unicode or paragraph breaks."""
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def tracked_source(raw: bytes) -> bytes:
    """Wrap fixture text without rewriting its namespace declarations or field values."""
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            value = source.read(entry)
            if entry.filename == "word/document.xml":
                # This constructor reads our fixed synthetic corpus, not uploaded XML.
                run = next(
                    (
                        match
                        for match in re.finditer(rb"<w:r(?:\s[^>]*)?>.*?</w:r>", value, re.S)
                        if b"<w:t" in match.group()
                    ),
                    None,
                )
                if run is None:
                    raise ValueError("The tracked fixture requires a text run")
                common = b' w:author="Fixture" w:date="2026-11-23T10:00:00Z"'
                changed = (
                    b'<w:ins w:id="1"'
                    + common
                    + b">"
                    + run.group()
                    + b"</w:ins>"
                    + b'<w:del w:id="2"'
                    + common
                    + b"><w:r><w:delText>Previously removed</w:delText></w:r></w:del>"
                )
                value = value[: run.start()] + changed + value[run.end() :]
            target.writestr(entry, value)
    return output.getvalue()


def visible(paragraph: ElementTree.Element) -> str:
    """Read the simple test corpus's actual Office text, not a mocked editor value."""
    return "".join(node.text or "" for node in paragraph.iter(WORD + "t"))


def main() -> None:
    """Return inventory and paragraph identities as a tab-separated test protocol."""
    raw = sys.stdin.buffer.read()
    if "--external-picture" in sys.argv:
        sys.stdout.buffer.write(external_picture(raw))
        return
    if "--tracked-source" in sys.argv:
        sys.stdout.buffer.write(tracked_source(raw))
        return
    with ZipFile(BytesIO(raw)) as package:
        root = ElementTree.fromstring(package.read("word/document.xml"))
        if "--hyperlinks" in sys.argv:
            # Every link the package states, an element or a field, its target and its words.
            rels = ElementTree.fromstring(package.read("word/_rels/document.xml.rels"))
            targets = {rel.get("Id"): rel.get("Target", "") for rel in rels}
            for link in root.iter(WORD + "hyperlink"):
                target = targets.get(link.get(RELATIONSHIP + "id"), "")
                sys.stdout.write(f"{encoded(target)}\t{encoded(visible(link))}\n")
            for instruction in root.iter(WORD + "instrText"):
                for target in FIELD_LINK.findall(instruction.text or ""):
                    sys.stdout.write(f"{encoded(target)}\t\n")
            return
        if "--body" in sys.argv:
            # The body's blocks in order: a table, or a paragraph with the pictures it holds
            # (their words for a reader who cannot see them) and its text.
            body = root.find(WORD + "body")
            for block in body if body is not None else ():
                if block.tag == WORD + "tbl":
                    sys.stdout.write("tbl\t\t\n")
                elif block.tag == WORD + "p":
                    described = "\n".join(
                        node.get("descr", "") for node in block.iter(DRAWING + "docPr")
                    )
                    pictures = len(list(block.iter(WORD + "drawing")))
                    sys.stdout.write(
                        f"p\t{pictures}\t{encoded(described)}\t{encoded(visible(block))}\n"
                    )
            return
        if "--tracked-counts" in sys.argv:
            inserted = len(list(root.iter(WORD + "ins")))
            deleted = len(list(root.iter(WORD + "del")))
            removed = "".join(node.text or "" for node in root.iter(WORD + "delText"))
            sys.stdout.write(f"{inserted}\t{deleted}\t{encoded(removed)}\n")
            return
        tables = len(list(root.iter(WORD + "tbl")))
        media = len([name for name in package.namelist() if name.startswith("word/media/")])
        bookmarks = len(list(root.iter(WORD + "bookmarkStart")))
        behind = sum(
            node.get("behindDoc") in ("1", "true") for node in root.iter(DRAWING + "anchor")
        )
        drawings = len(list(root.iter(WORD + "drawing")))
        page = next(root.iter(WORD + "pgSz"))
        sys.stdout.write(
            f"{tables}\t{media}\t{bookmarks}\t{behind}\t{drawings}\t{page.get(WORD + 'w')}\t{page.get(WORD + 'h')}\n"
        )
        for paragraph in root.iter(WORD + "p"):
            bold = []
            for run in paragraph.iter(WORD + "r"):
                marker = run.find(f"{WORD}rPr/{WORD}b")
                if marker is not None and marker.get(WORD + "val") not in ("0", "false", "off"):
                    bold.append(visible(run))
            style = paragraph.find(f"{WORD}pPr/{WORD}pStyle")
            alignment = paragraph.find(f"{WORD}pPr/{WORD}jc")
            # The paragraph's own numbering: its list instance, "0" or none when it is in no list.
            numbering = paragraph.find(f"{WORD}pPr/{WORD}numPr/{WORD}numId")
            sys.stdout.write(
                f"{paragraph.get(W14 + 'paraId', '')}\t{encoded(visible(paragraph))}\t{encoded(''.join(bold))}\t{style.get(WORD + 'val', '') if style is not None else ''}\t{alignment.get(WORD + 'val', '') if alignment is not None else ''}\t{numbering.get(WORD + 'val', '') if numbering is not None else ''}\n"
            )


if __name__ == "__main__":
    main()
