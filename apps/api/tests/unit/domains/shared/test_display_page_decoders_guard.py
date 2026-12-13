"""A display page's decoder reads its own columns, never the row's whole mapping.

``read_display_page`` counts an unfiltered page in SQL: the count rides every row as
one more column, so the row's mapping holds a key the reader never selected. A
decoder that handed the whole mapping to a model forbidding unknown fields raised on
every row, and only on the default view, the one path a search or a name order never
takes (measured 2026-12-03: the discussions list of the alerts hub answered 500 for
any account holding an opening).

The door is the only one that knows its column: it hands a reader its own columns by
name (``display_fields``). The guard reads every call of the door and refuses a
decoder that reads ``_mapping`` itself, whatever model it feeds, so a strict model
stays strict and a lenient one cannot hide the same leak until the day it tightens.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, literal, select

from src.domains.shared.display_queries import display_fields
from tests._repo_paths import find_apps_api_root

pytestmark = pytest.mark.unit

DOOR = "read_display_page"


def _called(node: ast.Call) -> str:
    """The bare name a call invokes."""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    return func.attr if isinstance(func, ast.Attribute) else ""


def _decoders(tree: ast.Module) -> Iterator[ast.AST]:
    """Every ``decode`` handed to the door: the lambda itself, or the function it names."""
    functions = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _called(node) == DOOR:
            for keyword in node.keywords:
                if keyword.arg == "decode":
                    value = keyword.value
                    yield functions.get(value.id, value) if isinstance(value, ast.Name) else value


def findings(module: str, source: str) -> tuple[int, list[str]]:
    """Read one module's calls of the door.

    Args:
        module: The module's dotted name.
        source: Its text.

    Returns:
        How many decoders the module hands to the door, and one sentence per
        decoder that reads the row's whole mapping itself.
    """
    seen = 0
    problems: list[str] = []
    for decoder in _decoders(ast.parse(source)):
        seen += 1
        problems.extend(
            f"{module}:{node.lineno}: a display decoder reads the row's whole mapping, the "
            "door's count column included: read its columns through display_fields(row)"
            for node in ast.walk(decoder)
            if isinstance(node, ast.Attribute) and node.attr == "_mapping"
        )
    return seen, problems


def test_no_decoder_reads_the_rows_whole_mapping() -> None:
    root = find_apps_api_root() / "src"
    seen = 0
    problems: list[str] = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if DOOR not in source or path.name == "display_queries.py":
            continue
        module = "src." + ".".join(path.relative_to(root).with_suffix("").parts)
        count, found = findings(module, source)
        seen += count
        problems.extend(found)

    assert not problems, "\n".join(problems)
    # A scan that reads no decoder guards nothing.
    assert seen >= 1


def test_the_door_hands_a_reader_its_own_columns_and_keeps_its_count_to_itself() -> None:
    statement = select(
        literal("opening").label("id"),
        literal("words").label("content"),
        literal(7).label("_display_total"),
    )
    engine = create_engine("sqlite://")
    try:
        with engine.connect() as connection:
            row = connection.execute(statement).one()
    finally:
        engine.dispose()  # the pool holds the sqlite3 connection until the engine is disposed

    assert display_fields(row) == {"id": "opening", "content": "words"}
    # The row itself is untouched: a reader by position or by name sees what it selected.
    assert (row[0], row.content) == ("opening", "words")


def _fixture(decode: str, prelude: str = "") -> str:
    return (
        f"{prelude}"
        "async def page(db, statement):\n"
        f"    return await read_display_page(db, statement, decode={decode}, query='', limit=1)\n"
    )


class TestTheGuardReadsWhatItClaims:
    def test_a_decoder_that_reads_the_whole_mapping_is_refused_whatever_it_feeds(self) -> None:
        for decode in (
            "lambda row: View.model_validate(dict(row._mapping))",
            "lambda row: View.model_validate(row._mapping, extra='ignore')",
            "lambda row: View.model_validate({**row._mapping, 'id': str(row.id)})",
            "lambda row: build(**row._mapping)",
        ):
            assert findings("m", _fixture(decode)) == (
                1,
                [
                    "m:2: a display decoder reads the row's whole mapping, the door's count "
                    "column included: read its columns through display_fields(row)"
                ],
            ), decode

    def test_a_decoder_that_asks_the_door_for_its_columns_passes(self) -> None:
        source = _fixture("lambda row: View.model_validate(display_fields(row))")

        assert findings("m", source) == (1, [])

    def test_a_named_decoder_is_read_like_a_lambda(self) -> None:
        source = _fixture(
            "project",
            prelude="def project(row):\n    return View.model_validate(dict(row._mapping))\n",
        )

        assert len(findings("m", source)[1]) == 1

    def test_a_projection_by_position_or_by_name_passes(self) -> None:
        source = _fixture("lambda row: build(row[0], row.content)")

        assert findings("m", source) == (1, [])
