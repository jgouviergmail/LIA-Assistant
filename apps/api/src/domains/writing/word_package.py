"""Strict admission of a bounded main body in an OOXML Word package."""

from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from lxml import etree

from src.core.constants import (
    WRITING_WORD_MAX_PACKAGE_BYTES,
    WRITING_WORD_MAX_PARTS,
    WRITING_WORD_MAX_XML_BYTES,
)
from src.domains.writing.errors import refuse

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAIN = "word/document.xml"
_TYPES = "[Content_Types].xml"
_ROOT_RELATIONSHIPS = "_rels/.rels"
_MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
_CONTENT_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_ACTIVE_PREFIXES = ("word/vba", "word/activex/", "word/embeddings/", "customui/", "_xmlsignatures/")
_WORD_2010 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
_REVISION_ELEMENTS = frozenset({"ins", "del", "cellIns", "cellDel", "cellMerge"})
_REVISION_PREFIXES = (
    "moveFrom",
    "moveTo",
    "customXmlInsRange",
    "customXmlDelRange",
    "customXmlMove",
    "conflictIns",
    "conflictDel",
)


def _supported_entry(entry: ZipInfo) -> bool:
    path = entry.filename
    return (
        bool(path)
        and not path.startswith("/")
        and "\\" not in path
        and ":" not in path
        and not {"..", "."}.intersection(PurePosixPath(path).parts)
        and not entry.flag_bits & 1
        and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED)
        and not path.casefold().startswith(_ACTIVE_PREFIXES)
    )


def read_xml(package: ZipFile, name: str) -> etree._Element:
    """Read a bounded XML part without external resources or document type declarations."""
    if package.getinfo(name).file_size > WRITING_WORD_MAX_XML_BYTES:
        refuse("writing_word_package_too_large", 413)
    root = etree.fromstring(
        package.read(name),
        parser=etree.XMLParser(
            resolve_entities=False, no_network=True, load_dtd=False, recover=False
        ),
    )
    if root.getroottree().docinfo.doctype:
        refuse("writing_word_invalid", 415)
    return root


def check_archive(package: ZipFile) -> None:
    """Refuse packages whose inventory is unsafe or outside the admitted envelope."""
    parts = package.infolist()
    if (
        len(parts) > WRITING_WORD_MAX_PARTS
        or sum(p.file_size for p in parts) > WRITING_WORD_MAX_PACKAGE_BYTES
    ):
        refuse("writing_word_package_too_large", 413)
    if len({p.filename.casefold() for p in parts}) != len(parts) or not all(
        map(_supported_entry, parts)
    ):
        refuse("writing_word_unsupported", 415)


def _check_package_identity(package: ZipFile) -> None:
    """Cross-check the two declarations of the Word package's main part."""
    types = read_xml(package, _TYPES)
    main_types = [
        item.get("ContentType")
        for item in types.iter(_CONTENT_TYPES + "Override")
        if item.get("PartName") == "/" + MAIN
    ]
    if types.tag != _CONTENT_TYPES + "Types" or main_types != [_MAIN_TYPE]:
        refuse("writing_word_invalid", 415)
    root_rels = read_xml(package, _ROOT_RELATIONSHIPS)
    office = [
        (item.get("Target"), item.get("TargetMode", "Internal"))
        for item in root_rels.iter(_REL + "Relationship")
        if item.get("Type") == _OFFICE_DOCUMENT
    ]
    if root_rels.tag != _REL + "Relationships" or office not in (
        [(MAIN, "Internal")],
        [("/" + MAIN, "Internal")],
    ):
        refuse("writing_word_invalid", 415)


def open_body(package: ZipFile) -> etree._Element:
    """Admit the qualified package shape and return its WordprocessingML body."""
    check_archive(package)
    _check_package_identity(package)
    document = read_xml(package, MAIN)
    bodies = document.findall(WORD + "body")
    if document.tag != WORD + "document" or len(bodies) != 1:
        refuse("writing_word_invalid", 415)
    if (
        next(
            document.iter(WORD + "altChunk", WORD + "object", WORD + "control", WORD + "subDoc"),
            None,
        )
        is not None
    ):
        refuse("writing_word_unsupported", 415)
    return bodies[0]


def _revision_element(tag: str) -> bool:
    if not tag.startswith((WORD, _WORD_2010)):
        return False
    local = tag.rpartition("}")[2]
    return (
        local in _REVISION_ELEMENTS
        or local.endswith("Change")
        or local.startswith(_REVISION_PREFIXES)
    )


def has_native_revisions(package: ZipFile, body: etree._Element) -> bool:
    """Inventory pending native edits in the admitted body and other Word parts."""
    if any(_revision_element(node.tag) for node in body.iter("*")):
        return True
    for part in package.namelist():
        folded = part.casefold()
        if part == MAIN or not folded.startswith("word/") or not folded.endswith(".xml"):
            continue
        if any(_revision_element(node.tag) for node in read_xml(package, part).iter("*")):
            return True
    return False
