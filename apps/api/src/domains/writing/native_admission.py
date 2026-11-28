"""Enforce insertion budgets at the native package boundary, including clipboard edits."""

from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from lxml import etree

from src.core.config import settings
from src.domains.writing.errors import refuse
from src.domains.writing.word_images import raster_picture
from src.domains.writing.word_package import WORD, check_archive, read_xml


def _span(node: etree._Element, path: str) -> int:
    element = node.find(path)
    if element is None:
        return 1
    value = element.get(WORD + "val", "")
    try:
        result = int(value)
    except ValueError:
        refuse("writing_word_invalid", 415)
    if result < 1:
        refuse("writing_word_invalid", 415)
    return result


def _table_cells(table: etree._Element) -> int:
    rows = table.findall(WORD + "tr")
    grid = table.find(WORD + "tblGrid")
    columns = len(grid) if grid is not None else 0
    for row in rows:
        columns = max(
            columns,
            sum(
                _span(cell, WORD + "tcPr/" + WORD + "gridSpan") for cell in row.findall(WORD + "tc")
            ),
        )
    return len(rows) * columns


def _tables(package: ZipFile) -> list[int]:
    sizes: list[int] = []
    for name in package.namelist():
        if name.startswith("word/") and name.endswith(".xml"):
            sizes.extend(
                _table_cells(table) for table in read_xml(package, name).iter(WORD + "tbl")
            )
    return sizes


def _pictures(package: ZipFile) -> dict[str, str]:
    return {
        sha256(package.read(name)).hexdigest(): name
        for name in package.namelist()
        if name.startswith("word/media/") and not name.endswith("/")
    }


def _admit_tables(before: ZipFile, after: ZipFile) -> None:
    ceiling = settings.writing_max_table_cells
    if not ceiling:
        return
    # Previously imported oversized tables may be retained or reduced. An
    # insertion or an expansion cannot borrow that grandfathering twice.
    retained = sorted((size for size in _tables(before) if size > ceiling), reverse=True)
    proposed = sorted((size for size in _tables(after) if size > ceiling), reverse=True)
    if len(proposed) > len(retained) or any(
        size > retained[index] for index, size in enumerate(proposed)
    ):
        refuse("writing_file_too_large", 413)


def validate_native_growth(before: bytes, after: bytes) -> None:
    """Admit new tables and pictures without invalidating previously retained assets.

    The caller runs this CPU work before opening its commit transaction. Package
    size, XML and active-content validation remain the importer's responsibility;
    the archive envelope is also checked here before reading any member.
    """
    with ZipFile(BytesIO(before)) as previous, ZipFile(BytesIO(after)) as proposed:
        check_archive(previous)
        check_archive(proposed)
        _admit_tables(previous, proposed)
        existing = _pictures(previous)
        for digest, name in _pictures(proposed).items():
            if digest not in existing and raster_picture(proposed.read(name)) is None:
                refuse("writing_word_unsupported", 415)
