"""The « Rebel » personality reaches every existing instance, and an administrator's own rows stay.

The migration runs its real SQL against isolated SQLite tables shaped like the catalogue's:
it adds the stock row with its OCEAN profile and its six translations once, never overwrites a
personality an administrator already filed under the same code, and its downgrade removes the
stock row alone, leaving whoever chose it on the default personality (the schema's
``ON DELETE SET NULL``).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa

from src.core.constants import SUPPORTED_LANGUAGES

pytestmark = pytest.mark.unit

_MIGRATION = next(
    (Path(__file__).parents[2] / "alembic" / "versions").glob("*_rebel_personality.py"), None
)
_TRAITS = (
    "trait_openness",
    "trait_conscientiousness",
    "trait_extraversion",
    "trait_agreeableness",
    "trait_neuroticism",
)
_PADS = ("pad_pleasure_override", "pad_arousal_override", "pad_dominance_override")


def _load() -> ModuleType:
    assert _MIGRATION is not None, "the « Rebel » personality migration is missing"
    spec = importlib.util.spec_from_file_location(_MIGRATION.stem, _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def database():
    """The catalogue's three tables, the user's choice falling back to NULL on a delete."""
    engine = sa.create_engine("sqlite://")
    sa.event.listen(engine, "connect", lambda dbapi, _: dbapi.execute("PRAGMA foreign_keys=ON"))
    metadata = sa.MetaData()
    sa.Table(
        "personalities",
        metadata,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("code", sa.String, nullable=False, unique=True),
        sa.Column("emoji", sa.String, nullable=False),
        sa.Column("is_default", sa.Boolean, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False),
        sa.Column("prompt_instruction", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        *(sa.Column(name, sa.Float) for name in (*_TRAITS, *_PADS)),
    )
    sa.Table(
        "personality_translations",
        metadata,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column(
            "personality_id",
            sa.String,
            sa.ForeignKey("personalities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("language_code", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("is_auto_translated", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("personality_id", "language_code"),
    )
    sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column(
            "personality_id",
            sa.String,
            sa.ForeignKey("personalities.id", ondelete="SET NULL"),
        ),
    )
    metadata.create_all(engine)
    try:
        with engine.begin() as connection:
            yield connection
    finally:
        engine.dispose()


def _run(module: ModuleType, step: str, connection, monkeypatch) -> None:
    monkeypatch.setattr(module.op, "get_bind", lambda: connection)
    getattr(module, step)()


def _rows(connection, table: str) -> list[dict]:
    return [dict(row) for row in connection.exec_driver_sql(f"SELECT * FROM {table}").mappings()]


def test_upgrade_adds_the_rebel_with_its_profile_and_six_languages(database, monkeypatch):
    module = _load()
    _run(module, "upgrade", database, monkeypatch)
    [rebel] = _rows(database, "personalities")
    assert rebel["id"] == module.REBEL_ID and rebel["code"] == "rebel"
    assert not rebel["is_default"] and rebel["is_active"]
    [(identifier, *profile)] = module.PERSONALITY_TRAITS
    assert identifier == module.REBEL_ID
    assert tuple(rebel[name] for name in (*_TRAITS, *_PADS)) == tuple(profile)
    translations = _rows(database, "personality_translations")
    assert {row["language_code"] for row in translations} == set(SUPPORTED_LANGUAGES)
    assert all(row["personality_id"] == module.REBEL_ID for row in translations)
    assert all(row["title"].strip() and row["description"].strip() for row in translations)
    french = next(row for row in translations if row["language_code"] == "fr")
    assert french["title"] == "Rebelle" and not french["is_auto_translated"]


def test_upgrade_run_twice_changes_nothing(database, monkeypatch):
    module = _load()
    _run(module, "upgrade", database, monkeypatch)
    before = (_rows(database, "personalities"), _rows(database, "personality_translations"))
    _run(module, "upgrade", database, monkeypatch)
    after = (_rows(database, "personalities"), _rows(database, "personality_translations"))
    assert after == before


def test_upgrade_keeps_a_personality_an_administrator_filed_as_rebel(database, monkeypatch):
    database.exec_driver_sql(
        "INSERT INTO personalities (id, code, emoji, is_default, is_active, sort_order, "
        "prompt_instruction, created_at, updated_at) VALUES ('admin-own', 'rebel', 'x', 0, 1, "
        "3, 'their own words', '2026-12-01', '2026-12-01')"
    )
    module = _load()
    _run(module, "upgrade", database, monkeypatch)
    [kept] = _rows(database, "personalities")
    assert kept["id"] == "admin-own" and kept["prompt_instruction"] == "their own words"
    assert _rows(database, "personality_translations") == []


def test_downgrade_removes_the_stock_rebel_and_its_chooser_falls_back(database, monkeypatch):
    module = _load()
    _run(module, "upgrade", database, monkeypatch)
    database.exec_driver_sql(
        f"INSERT INTO users (id, personality_id) VALUES ('person', '{module.REBEL_ID}')"
    )
    _run(module, "downgrade", database, monkeypatch)
    assert _rows(database, "personalities") == []
    assert _rows(database, "personality_translations") == []
    assert _rows(database, "users") == [{"id": "person", "personality_id": None}]


def test_downgrade_never_touches_an_administrators_own_rebel(database, monkeypatch):
    database.exec_driver_sql(
        "INSERT INTO personalities (id, code, emoji, is_default, is_active, sort_order, "
        "prompt_instruction, created_at, updated_at) VALUES ('admin-own', 'rebel', 'x', 0, 1, "
        "3, 'their own words', '2026-12-01', '2026-12-01')"
    )
    module = _load()
    _run(module, "downgrade", database, monkeypatch)
    assert [row["id"] for row in _rows(database, "personalities")] == ["admin-own"]


def test_downgrade_leaves_the_stock_row_an_administrator_renamed_whole(database, monkeypatch):
    module = _load()
    _run(module, "upgrade", database, monkeypatch)
    database.exec_driver_sql(
        f"UPDATE personalities SET code = 'insoumis' WHERE id = '{module.REBEL_ID}'"
    )
    _run(module, "downgrade", database, monkeypatch)
    assert [row["code"] for row in _rows(database, "personalities")] == ["insoumis"]
    assert len(_rows(database, "personality_translations")) == len(module.TRANSLATIONS)


def test_the_migration_follows_the_head_it_was_written_on():
    module = _load()
    assert module.down_revision == "d4e8b2f61a93"
