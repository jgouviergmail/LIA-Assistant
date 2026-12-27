"""The revision that lets a prepared News title name a figure to check (ADR-402 (t)).

The upgrade gives every projection its parts in doubt, none for a title prepared before: it had
passed the rule that refused any doubt. The base refuses a part no list shows, so that no reader
meets a name it cannot tell. The downgrade drops the parts and keeps the titles. Proven on
PostgreSQL, the revision's own statements run against the test connection.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.translation.evidence import TITLE_BLOCK
from src.domains.news.translation.schemas import NewsFigureMark
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import person

pytestmark = pytest.mark.integration

_REVISION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_25_0200-e5a27c91d4b8_news_figures_to_check.py"
)
_COLUMN = "figures_to_check"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_e5a27c91d4b8", _REVISION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_revision_follows_the_chain() -> None:
    module = _load()

    assert (module.revision, module.down_revision) == ("e5a27c91d4b8", "7750f6c3a86d")


async def test_a_title_prepared_before_has_nothing_to_check_and_survives_the_way_back(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)
    doubt = NewsFigureMark(block_id=TITLE_BLOCK, original="千二百人")
    await projected(db_session, owner.id, 0, "Un titre certain")
    await projected(db_session, owner.id, 1, "Un titre à vérifier", marks=(doubt,))
    module = _load()
    seen: dict[str, object] = {}

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        rows = text(f"SELECT title_text, {_COLUMN} FROM news_translations")
        seen["model"] = {row[0]: row[1] for row in connection.execute(rows)}
        module.downgrade()
        seen["columns before"] = {
            column["name"] for column in inspect(connection).get_columns("news_translations")
        }
        module.upgrade()
        seen["migrated"] = {row[0]: row[1] for row in connection.execute(rows)}

    await (await db_session.connection()).run_sync(migrate)

    assert seen["model"] == {"Un titre certain": [], "Un titre à vérifier": ["title"]}
    assert _COLUMN not in str(seen["columns before"])
    # The titles stay; what the older code never knew of is said of none of them.
    assert seen["migrated"] == {"Un titre certain": [], "Un titre à vérifier": []}


@pytest.mark.parametrize("value", ["'{summary}'", "'{title,summary}'", "NULL"])
async def test_the_base_refuses_a_part_no_list_shows(db_session: AsyncSession, value: str) -> None:
    owner = await person(db_session)
    await projected(db_session, owner.id, 0, "Un titre")

    with pytest.raises(IntegrityError):
        await db_session.execute(
            text(f"UPDATE news_translations SET {_COLUMN} = {value} WHERE user_id = :owner"),
            {"owner": owner.id},
        )
    await db_session.rollback()
