"""The stock personalities' descriptions are spelled as their language spells them.

Six French descriptions were shipped without their accents on 2025-12-03 (« Pedagogue et
bienveillant, explications claires et structurees. »), and one Italian description with a
stray schwa. A migration corrects every instance that still holds the shipped words; the
reference seed carries the corrected ones for a fresh install. What an administrator
rewrote is theirs and stays.

The proofs here run real SQL on isolated tables: no application database, no provider.
"""

from __future__ import annotations

import ast
import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit
ROOT = repo_root_or_skip()
VERSIONS = ROOT / "apps/api/alembic/versions"
CORRECTION = VERSIONS / "2026_12_24_0710-6d387815212b_personality_description_spelling.py"
FIRST = VERSIONS / "2025_12_03_0000-add_personalities.py"
SEED = ROOT / "infrastructure/database/seeds/personalities_seed.sql"


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _corrections() -> tuple[tuple[str, str, str, str], ...]:
    """Each correction of the migration: (code, language, shipped, corrected)."""
    corrections: tuple[tuple[str, str, str, str], ...] = _load(CORRECTION).CORRECTIONS
    return corrections


def _strings_of(path: Path) -> set[str]:
    """Every string a Python file writes, as Python reads it (escapes resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


Tables = tuple[sa.Connection, sa.Table, sa.Table]


@pytest.fixture
def database() -> Iterator[Tables]:
    """The two tables the correction reads and writes, on an engine of their own."""
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    personalities = sa.Table(
        "personalities",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("code", sa.String, nullable=False),
    )
    translations = sa.Table(
        "personality_translations",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("personality_id", sa.Uuid, nullable=False),
        sa.Column("language_code", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("updated_at", sa.String),
    )
    metadata.create_all(engine)
    try:
        with engine.begin() as connection:
            yield connection, personalities, translations
    finally:
        engine.dispose()


def _hold(tables: Tables, code: str, language: str, description: str) -> UUID:
    """An instance's row: the personality of that code says this in that language."""
    connection, personalities, translations = tables
    personality = connection.execute(
        sa.select(personalities.c.id).where(personalities.c.code == code)
    ).scalar()
    if personality is None:
        personality = uuid4()
        connection.execute(personalities.insert().values(id=personality, code=code))
    row = uuid4()
    connection.execute(
        translations.insert().values(
            id=row,
            personality_id=personality,
            language_code=language,
            title=code,
            description=description,
            updated_at="shipped",
        )
    )
    return row


def _said(tables: Tables, row: UUID) -> str:
    connection, _, translations = tables
    return str(
        connection.execute(
            sa.select(translations.c.description).where(translations.c.id == row)
        ).scalar_one()
    )


def _run(tables: Tables, monkeypatch: pytest.MonkeyPatch, direction: str) -> None:
    module = _load(CORRECTION)
    monkeypatch.setattr(module.op, "get_bind", lambda: tables[0])
    getattr(module, direction)()


def test_it_corrects_what_the_first_migration_shipped() -> None:
    """A correction whose « shipped » words no instance holds would correct nothing."""
    shipped_then = _strings_of(FIRST)

    corrections = _corrections()

    assert len(corrections) == 7
    for code, language, shipped, corrected in corrections:
        assert shipped in shipped_then, (code, language)
        assert corrected != shipped
        assert corrected not in shipped_then


def test_the_seed_of_a_fresh_install_carries_the_corrected_words() -> None:
    seed = SEED.read_text(encoding="utf-8")

    for _code, language, shipped, corrected in _corrections():
        in_sql = corrected.replace("'", "''")
        assert f"'{language}', " in seed
        assert seed.count(f"'{in_sql}'") == 1, corrected
        assert shipped.replace("'", "''") not in seed, shipped


def test_every_shipped_description_is_corrected(
    database: Tables, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = {
        (code, language): (_hold(database, code, language, shipped), corrected)
        for code, language, shipped, corrected in _corrections()
    }

    _run(database, monkeypatch, "upgrade")

    for row, corrected in rows.values():
        assert _said(database, row) == corrected


def test_words_an_administrator_wrote_stay(
    database: Tables, monkeypatch: pytest.MonkeyPatch
) -> None:
    theirs = _hold(database, "professor", "fr", "Un prof patient, qui explique sans jargon.")

    _run(database, monkeypatch, "upgrade")

    assert _said(database, theirs) == "Un prof patient, qui explique sans jargon."


def test_the_same_words_under_another_personality_or_language_stay(
    database: Tables, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, language, shipped, _corrected = _corrections()[0]
    elsewhere = _hold(database, "of-an-administrator", language, shipped)
    other_language = _hold(database, code, "xx", shipped)

    _run(database, monkeypatch, "upgrade")

    assert _said(database, elsewhere) == shipped
    assert _said(database, other_language) == shipped


def test_a_corrected_row_says_when_it_changed(
    database: Tables, monkeypatch: pytest.MonkeyPatch
) -> None:
    connection, _, translations = database
    code, language, shipped, _corrected = _corrections()[0]
    row = _hold(database, code, language, shipped)
    kept = _hold(database, "professor", "fr", "Un prof patient, qui explique sans jargon.")

    _run(database, monkeypatch, "upgrade")

    stamps: dict[UUID, str] = {
        held.id: held.updated_at
        for held in connection.execute(sa.select(translations.c.id, translations.c.updated_at))
    }
    assert stamps[row] != "shipped"
    assert stamps[kept] == "shipped"


def test_the_way_back_restores_the_shipped_words_and_only_them(
    database: Tables, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, language, shipped, corrected = _corrections()[0]
    row = _hold(database, code, language, shipped)
    theirs = _hold(database, "professor", "fr", "Un prof patient, qui explique sans jargon.")
    _run(database, monkeypatch, "upgrade")
    assert _said(database, row) == corrected

    _run(database, monkeypatch, "downgrade")

    assert _said(database, row) == shipped
    assert _said(database, theirs) == "Un prof patient, qui explique sans jargon."
