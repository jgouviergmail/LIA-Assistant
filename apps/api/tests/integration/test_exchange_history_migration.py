"""ADR-416's migration: the history's table, the account's switch and count, the adoption.

The upgrade creates the exchange history and adopts what the archive still holds, by
the rule of the door that writes it: the person's words as typed, LIA's answers through
the one reader of an answer, never a row that is no exchange. Reading answers is bounded
in time — the newest first — because the migrations run while the container starts.
The downgrade drops everything it created and leaves the archive untouched.
"""

from __future__ import annotations

import importlib.util
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import html_markdown
from src.core.constants import (
    CONVERSATION_RUN_ID_MAX_LENGTH,
    EXCHANGE_HISTORY_KIND_MAX_CHARS,
    EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT,
    EXCHANGE_HISTORY_VECTOR_DIMENSIONS,
    UNICODE_WHITESPACE,
)
from src.core.conversation_target import ConversationKind
from src.core.field_names import FIELD_HIDDEN, FIELD_IS_AUTOMATED_SOURCE, FIELD_RUN_ID
from src.domains.conversations.exchange_history_models import ExchangeRecord
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_VERSIONS = Path(__file__).resolve().parents[2] / "alembic/versions"
_MIGRATION = _VERSIONS / "2026_12_10_0800-74a0848ef16a_exchange_history.py"
#: ADR-417's revision: the vector a turn keeps beside the person's words.
_VECTOR_MIGRATION = _VERSIONS / "2026_12_10_1100-0b9e504e2844_exchange_history_vector.py"
#: What a later revision adds to the table: no part of what the first one creates.
_ADDED_LATER = frozenset({"embedding"})
_SWITCH = "exchange_history_enabled"
_DAYS = "exchange_history_retention_days"
_CHECK = "ck_users_exchange_history_retention_days"
_CARD = (
    '<div class="lia-response"><h2>Weather</h2>'
    "<p>Sunny, <strong>21 °C</strong> this afternoon.</p></div>"
)


def _load(revision: Path = _MIGRATION) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"migration_{revision.stem[-12:]}", revision)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _columns(connection: Connection, table: str) -> dict[str, dict[str, object]]:
    return {column["name"]: dict(column) for column in inspect(connection).get_columns(table)}


def _checks(connection: Connection, table: str) -> set[str | None]:
    return {check["name"] for check in inspect(connection).get_check_constraints(table)}


def _adopted(connection: Connection, owner: UUID) -> dict[UUID, Any]:
    """The history as stored, read without the ORM (a mapped column may be absent)."""
    rows = connection.execute(
        text(
            "SELECT message_id, conversation_id, run_id, author, kind, automated, words, "
            "written_at FROM exchange_history WHERE user_id = :owner"
        ),
        {"owner": owner},
    ).all()
    return {row.message_id: row for row in rows}


class _Archive:
    """A discussion's archived rows, each under the name its test reads it by."""

    def __init__(self, db: AsyncSession, owner: UUID) -> None:
        self._db = db
        self.owner = owner
        self.discussion = owner
        self.rows: dict[str, ConversationMessage] = {}
        db.add(
            Conversation(
                id=owner,
                user_id=owner,
                kind=ConversationKind.MAIN,
                runtime_id=uuid4(),
                title="Topic",
                message_count=0,
                total_tokens=0,
            )
        )

    def said(
        self,
        name: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        *,
        age: timedelta = timedelta(hours=1),
        discussion: UUID | None = None,
    ) -> None:
        stamped = metadata or {}
        row = ConversationMessage(
            conversation_id=discussion or self.discussion,
            role=role,
            content=content,
            message_metadata=stamped,
            hidden=bool(stamped.get(FIELD_HIDDEN, False)),
            created_at=datetime.now(UTC) - age,
        )
        self.rows[name] = row
        self._db.add(row)

    def ids(self, *names: str) -> set[UUID]:
        return {self.rows[name].id for name in names}


async def _archive(db: AsyncSession, owner: User) -> _Archive:
    archive = _Archive(db, owner.id)
    await db.flush()
    return archive


async def test_the_migration_creates_the_history_and_adopts_what_the_archive_holds(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = await _archive(async_session, test_user)
    deleted = uuid4()
    async_session.add(
        Conversation(
            id=deleted,
            user_id=test_user.id,
            kind=ConversationKind.SECONDARY,
            runtime_id=uuid4(),
            title="Deleted before the upgrade",
            message_count=0,
            total_tokens=0,
            deleted_at=datetime.now(UTC),
        )
    )
    await async_session.flush()
    archive.said("asked", "user", "When is the next train?", {FIELD_RUN_ID: "run-1"})
    archive.said("typed markup", "user", "<b>is this bold?</b>")
    archive.said("answered", "assistant", "At **14:05**.", {FIELD_RUN_ID: "run-1"})
    archive.said("card", "assistant", _CARD)
    archive.said("markdown with a sign", "assistant", "Keep `a < b` and the `<div>` as written")
    archive.said("notified", "assistant", "A new article", {"type": "proactive_interest"})
    archive.said("replayed", "user", "Summarise my day", {FIELD_IS_AUTOMATED_SOURCE: True})
    archive.said(
        "long run id",
        "user",
        "A turn named too long",
        {FIELD_RUN_ID: "r" * (CONVERSATION_RUN_ID_MAX_LENGTH + 1), "type": 7},
    )
    archive.said("long kind", "assistant", "A long name", {"type": "k" * 200})
    # What is no exchange, by each rule of the door.
    archive.said("incident", "assistant", "An incident", {"type": "proactive_diagnostics"})
    archive.said("contract", "assistant", "A contract", {"type": "proactive_mcp_contract"})
    archive.said("brief", "user", "A run's brief", {FIELD_HIDDEN: True})
    archive.said("system", "system", "A system line")
    archive.said("blank", "assistant", " \n\t ")
    # Blank for Python's ``strip()``, which the door applies: no-break and em spaces.
    archive.said("blank of other spaces", "user", "   ")
    archive.said("empty card", "assistant", "<div><p> </p></div>")
    archive.said(
        "aged",
        "user",
        "Said long ago",
        age=timedelta(days=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT, hours=1),
    )
    archive.said("in a deleted discussion", "user", "Deleted with it", discussion=deleted)
    await async_session.commit()
    kept = archive.ids(
        "asked",
        "typed markup",
        "answered",
        "card",
        "markdown with a sign",
        "notified",
        "replayed",
        "long run id",
        "long kind",
    )
    written = {name: row.created_at for name, row in archive.rows.items()}
    ids = {name: row.id for name, row in archive.rows.items()}
    owner = test_user.id
    module = _load()

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        assert not inspect(connection).has_table("exchange_history")
        assert {_SWITCH, _DAYS}.isdisjoint(_columns(connection, "users"))
        assert _CHECK not in _checks(connection, "users")
        archived = connection.execute(
            text("SELECT count(*) FROM conversation_messages WHERE id = ANY(:ids)"),
            {"ids": list(ids.values())},
        ).scalar_one()
        assert archived == len(ids), "the downgrade leaves the archive untouched"

        for _ in range(2):
            module.upgrade()
            account = _columns(connection, "users")
            for name in (_SWITCH, _DAYS):
                assert account[name]["nullable"] is False
                assert account[name]["comment"] == User.__table__.c[name].comment
            assert _CHECK in _checks(connection, "users")
            assert connection.execute(
                text(f"SELECT {_SWITCH}, {_DAYS} FROM users WHERE id = :id"), {"id": owner}
            ).one() == (True, EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT)

            history = _columns(connection, "exchange_history")
            # What THIS revision creates: the model's columns, but those a later one adds.
            created = [
                column
                for column in ExchangeRecord.__table__.columns
                if column.name not in _ADDED_LATER
            ]
            assert set(history) == {column.name for column in created}
            for column in created:
                assert history[column.name]["nullable"] is column.nullable, column.name
                assert history[column.name]["comment"] == column.comment, column.name
            indexes = {
                index["name"]: (index["column_names"], bool(index["unique"]))
                for index in inspect(connection).get_indexes("exchange_history")
            }
            assert indexes == {
                "uq_exchange_history_message": (["message_id"], True),
                "ix_exchange_history_owner_written": (["user_id", "written_at", "id"], False),
            }
            assert {"ck_exchange_history_words", "exchange_history_author"} <= _checks(
                connection, "exchange_history"
            )

            adopted = _adopted(connection, owner)
            assert set(adopted) == kept
            for name in ("asked", "typed markup", "replayed", "long run id"):
                assert adopted[ids[name]].author == "person", name
            for name in ("answered", "card", "markdown with a sign", "notified", "long kind"):
                assert adopted[ids[name]].author == "lia", name
            assert adopted[ids["asked"]].words == "When is the next train?"
            assert adopted[ids["typed markup"]].words == "<b>is this bold?</b>"
            assert adopted[ids["answered"]].words == "At **14:05**."
            assert (
                adopted[ids["markdown with a sign"]].words
                == "Keep `a < b` and the `<div>` as written"
            )
            card = adopted[ids["card"]].words
            assert "<" not in card and "Weather" in card and "21 °C" in card
            assert adopted[ids["asked"]].run_id == adopted[ids["answered"]].run_id == "run-1"
            assert adopted[ids["long run id"]].run_id is None
            assert adopted[ids["long run id"]].kind is None
            assert adopted[ids["notified"]].kind == "proactive_interest"
            assert adopted[ids["long kind"]].kind == "k" * EXCHANGE_HISTORY_KIND_MAX_CHARS
            assert adopted[ids["replayed"]].automated is True
            assert adopted[ids["asked"]].automated is False
            for name in ("asked", "card"):
                row = adopted[ids[name]]
                assert row.written_at == written[name], name
                assert row.conversation_id == owner, name
            module.downgrade()
        module.upgrade()

    await (await async_session.connection()).run_sync(migrate)


async def test_the_vector_revision_adds_the_column_the_model_reads_and_embeds_nothing(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-417: both revisions together make the table the model reads; the words stay."""
    archive = await _archive(async_session, test_user)
    archive.said("asked", "user", "When is the next train?")
    archive.said("answered", "assistant", "At **14:05**.")
    await async_session.commit()
    owner = test_user.id
    history_revision, vector_revision = _load(), _load(_VECTOR_MIGRATION)
    assert vector_revision.down_revision == history_revision.revision

    def migrate(connection: Connection) -> None:
        operations = Operations(MigrationContext.configure(connection))
        monkeypatch.setattr(history_revision, "op", operations)
        monkeypatch.setattr(vector_revision, "op", operations)
        # The table as the previous revision leaves it, what the archive held adopted.
        history_revision.downgrade()
        history_revision.upgrade()
        assert "embedding" not in _columns(connection, "exchange_history")
        adopted = set(_adopted(connection, owner))
        assert len(adopted) == 2

        for _ in range(2):
            vector_revision.upgrade()

            columns = _columns(connection, "exchange_history")
            model = ExchangeRecord.__table__
            assert set(columns) == {column.name for column in model.columns}
            assert columns["embedding"]["nullable"] is True
            assert columns["embedding"]["comment"] == model.c.embedding.comment
            width = connection.execute(
                text(
                    "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                    "WHERE attrelid = 'exchange_history'::regclass AND attname = 'embedding'"
                )
            ).scalar_one()
            assert width == f"vector({EXCHANGE_HISTORY_VECTOR_DIMENSIONS})"
            # Nothing is embedded by the upgrade, and the column carries no index.
            embedded = connection.execute(
                text("SELECT count(*) FROM exchange_history WHERE embedding IS NOT NULL")
            ).scalar_one()
            assert embedded == 0
            assert all(
                "embedding" not in index["column_names"]
                for index in inspect(connection).get_indexes("exchange_history")
            )
            assert set(_adopted(connection, owner)) == adopted

            vector_revision.downgrade()
            assert "embedding" not in _columns(connection, "exchange_history")
            assert set(_adopted(connection, owner)) == adopted, "the words stay"
        vector_revision.upgrade()

    await (await async_session.connection()).run_sync(migrate)


def test_the_migration_reads_a_blank_row_as_the_door_does() -> None:
    """Its frozen alphabet is the application's: what ``str.strip()`` removes."""
    assert _load()._BLANKS == UNICODE_WHITESPACE
    assert all(not character.strip() for character in UNICODE_WHITESPACE)


async def test_reading_answers_is_bounded_and_takes_the_newest_first(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    archive = await _archive(async_session, test_user)
    archive.said("asked", "user", "Two cards, please")
    archive.said("older card", "assistant", _CARD, age=timedelta(days=3))
    archive.said("newer card", "assistant", _CARD, age=timedelta(hours=2))
    await async_session.commit()
    ids = {name: row.id for name, row in archive.rows.items()}
    owner = test_user.id
    module = _load()

    class _Clock:
        """One batch fits: the budget is read, the first pass admitted, the second refused."""

        def __init__(self) -> None:
            self.readings = iter([0.0, 0.0, module._READING_BUDGET_SECONDS + 1.0])

        def monotonic(self) -> float:
            return next(self.readings)

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        monkeypatch.setattr(module, "_READING_BATCH_ROWS", 1)
        monkeypatch.setattr(module, "time", _Clock())
        module.downgrade()
        with caplog.at_level(logging.INFO, logger="alembic.runtime.migration"):
            module.upgrade()

        # What needs no reading is adopted whole; of the answers, the newest alone.
        assert set(_adopted(connection, owner)) == {ids["asked"], ids["newer card"]}

    await (await async_session.connection()).run_sync(migrate)

    said = [record.getMessage() for record in caplog.records if "exchange history" in record.msg]
    assert said == [
        "exchange history: 1 answers read and adopted, 0 unreadable, 1 left for lack of time"
    ]


async def test_an_answer_the_reader_cannot_read_never_costs_the_upgrade(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    archive = await _archive(async_session, test_user)
    archive.said("readable", "assistant", _CARD)
    archive.said("unreadable", "assistant", "<div>an answer the reader refuses</div>")
    await async_session.commit()
    ids = {name: row.id for name, row in archive.rows.items()}
    owner = test_user.id
    module = _load()
    read = html_markdown.as_markdown

    def refusing(content: str) -> str:
        if "refuses" in content:
            raise ValueError("unreadable markup")
        return read(content)

    monkeypatch.setattr(html_markdown, "as_markdown", refusing)

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        with caplog.at_level(logging.INFO, logger="alembic.runtime.migration"):
            module.upgrade()

        assert set(_adopted(connection, owner)) == {ids["readable"]}

    await (await async_session.connection()).run_sync(migrate)

    said = [record.getMessage() for record in caplog.records if "exchange history" in record.msg]
    assert said == [
        "exchange history: 1 answers read and adopted, 1 unreadable, 0 left for lack of time"
    ]
