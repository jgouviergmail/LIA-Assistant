"""Independent immutable native package deltas, assembled only on CPU worker paths."""

import base64
from dataclasses import dataclass, field
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from lxml import etree
from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import WRITING_WORD_MAX_PACKAGE_BYTES, WRITING_WORD_MAX_PARTS
from src.domains.writing.errors import refuse
from src.domains.writing.word_package import WORD, check_archive, read_xml

_WORD_2010 = "{http://schemas.microsoft.com/office/word/2010/wordml}"


def _parts(raw: bytes) -> dict[str, bytes]:
    """Read a bounded part inventory without ever extracting paths to disk."""
    if len(raw) > WRITING_WORD_MAX_PACKAGE_BYTES:
        refuse("writing_word_package_too_large", 413)
    try:
        with ZipFile(BytesIO(raw)) as package:
            check_archive(package)
            return {part.filename: package.read(part) for part in package.infolist()}
    except BadZipFile, ValueError, OSError:
        refuse("writing_word_invalid", 415)


def _packed(parts: dict[str, bytes]) -> bytes:
    """Encode an already admitted inventory independently of ZIP timestamps."""
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as package:
        for name, value in parts.items():
            package.writestr(name, value)
    return output.getvalue()


def _ignored_attribute(name: str) -> bool:
    """Editing identities do not change the document's words, form or relationships."""
    return name in (_WORD_2010 + "paraId", _WORD_2010 + "textId") or name.startswith(WORD + "rsid")


def _xml_signature(root: etree._Element) -> tuple[object, ...]:
    """Compare expanded XML names, preserving leaf text and all layout properties."""
    items: list[object] = []
    for node in root.iter("*"):
        text = node.text
        if len(node) and text is not None and not text.strip():
            text = None
        items.append(
            (
                node.tag,
                tuple(sorted((k, v) for k, v in node.attrib.items() if not _ignored_attribute(k))),
                text,
                node.tail if node.tail and node.tail.strip() else None,
                len(node),
            )
        )
    return tuple(items)


def _same_part(name: str, before: bytes, after: bytes) -> bool:
    if before == after:
        return True
    if not name.lower().endswith((".xml", ".rels")):
        return False
    # Reuse the XML admission door (size, DTD and external-entity rules included).
    try:
        with ZipFile(BytesIO(_packed({name: before}))) as left:
            with ZipFile(BytesIO(_packed({name: after}))) as right:
                return _xml_signature(read_xml(left, name)) == _xml_signature(read_xml(right, name))
    except etree.XMLSyntaxError:
        refuse("writing_word_invalid", 415)


class WordSourceDelta(BaseModel):
    """Changed ZIP parts and deletions against one immutable package, never a delta chain."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    parts_base64: str = Field(description="Compressed changed parts", repr=False)
    removed: tuple[str, ...] = Field(default=(), description="Removed baseline part names")

    @property
    def changed_names(self) -> tuple[str, ...]:
        """Return the admitted part inventory."""
        return tuple(self.parts())

    def parts(self) -> dict[str, bytes]:
        """Decode a bounded delta through the same inventory rules as full packages."""
        if len(self.parts_base64) > (WRITING_WORD_MAX_PACKAGE_BYTES + 2) // 3 * 4:
            refuse("writing_word_package_too_large", 413)
        try:
            raw = base64.b64decode(self.parts_base64, validate=True)
        except ValueError:
            refuse("writing_word_invalid", 415)
        return _parts(raw)


@dataclass(frozen=True)
class NativeWordSource:
    """Read recipe detached from SQL; original bytes remain independently recoverable."""

    raw: bytes = field(repr=False)
    delta: WordSourceDelta | None = field(default=None, repr=False)

    def materialize(self) -> bytes:
        """Assemble this exact snapshot, never the live head."""
        if self.delta is None:
            return self.raw
        parts = _parts(self.raw)
        changed = self.delta.parts()
        removed = self.delta.removed
        if len(set(removed)) != len(removed) or any(
            name not in parts or name in changed for name in removed
        ):
            refuse("writing_word_invalid", 415)
        for name in removed:
            del parts[name]
        parts.update(changed)
        if (
            len(parts) > WRITING_WORD_MAX_PARTS
            or sum(map(len, parts.values())) > WRITING_WORD_MAX_PACKAGE_BYTES
        ):
            refuse("writing_word_package_too_large", 413)
        raw = _packed(parts)
        _parts(raw)
        return raw


def package_delta(baseline: bytes, current: bytes) -> WordSourceDelta | None:
    """Prepare changed parts against an immutable native baseline."""
    before, after = _parts(baseline), _parts(current)
    changed = {name: value for name, value in after.items() if before.get(name) != value}
    removed = tuple(name for name in before if name not in after)
    if not changed and not removed:
        return None
    return WordSourceDelta(
        parts_base64=base64.b64encode(_packed(changed)).decode("ascii"), removed=removed
    )


def same_package(before: bytes, after: bytes) -> bool:
    """Compare document meaning independently of ZIP compression and editing identities."""
    left, right = _parts(before), _parts(after)
    return left.keys() == right.keys() and all(
        _same_part(name, value, right[name]) for name, value in left.items()
    )
