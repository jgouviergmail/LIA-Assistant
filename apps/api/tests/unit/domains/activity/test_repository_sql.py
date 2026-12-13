"""SQL predicate guards for the activity read-model statement builders.

The builders are pure; compiling them to PostgreSQL SQL lets the WHERE
contracts be asserted without a database (same doctrine as the ADR-232
``select(User)`` WHERE asserts). These guards pin the claims the timeline
makes: manual journal entries never surface, only ended loops count as
closed, and every rows statement is user-scoped, windowed and capped.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from src.domains.activity.repository import (
    habit_rows_stmt,
    heartbeat_rows_stmt,
    interest_rows_stmt,
    journal_rows_stmt,
    memories_forgotten_rows_stmt,
    memories_learned_rows_stmt,
    open_loops_closed_rows_stmt,
    open_loops_created_rows_stmt,
    scheduled_action_rows_stmt,
)

USER_ID = uuid4()
SINCE = datetime(2026, 7, 20, tzinfo=UTC)


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect())).lower()


@pytest.mark.unit
class TestRowStatements:
    @pytest.mark.parametrize(
        "builder",
        [
            heartbeat_rows_stmt,
            interest_rows_stmt,
            journal_rows_stmt,
            habit_rows_stmt,
            open_loops_created_rows_stmt,
            open_loops_closed_rows_stmt,
            scheduled_action_rows_stmt,
            memories_learned_rows_stmt,
            memories_forgotten_rows_stmt,
        ],
    )
    def test_every_rows_statement_is_user_scoped_and_capped(self, builder):
        sql = _sql(builder(USER_ID, SINCE, 50))

        assert "user_id" in sql
        assert "limit" in sql
        assert "order by" in sql and "desc" in sql

    def test_journal_statement_excludes_manual_and_archived(self):
        sql = _sql(journal_rows_stmt(USER_ID, SINCE, 50))

        assert "source in (" in sql
        assert "status =" in sql

    def test_scheduled_actions_require_a_past_execution(self):
        sql = _sql(scheduled_action_rows_stmt(USER_ID, SINCE, 50))

        assert "last_executed_at is not null" in sql
        assert "last_executed_at >=" in sql


@pytest.mark.unit
class TestWhatLiaDidToTheMemory:
    """The two memory streams claim LIA's own acts, never the person's (ADR-415)."""

    def test_a_learned_fact_carries_its_origin_and_is_still_held(self):
        sql = _sql(memories_learned_rows_stmt(USER_ID, SINCE, 50))

        # Learned by the extraction: it pointed the memory at its conversation.
        assert "exists (select" in sql
        assert "provenance_references.memory_id = memories.id" in sql
        assert "provenance_references.outcome =" in sql
        # Still held: a fact a correction retired, or that faded, is not shown as learned.
        assert "memories.invalidated_at is null" in sql
        assert "memories.created_at >=" in sql

    def test_a_faded_fact_is_dated_when_it_left_and_never_a_corrected_one(self):
        sql = _sql(memories_forgotten_rows_stmt(USER_ID, SINCE, 50))

        assert "memories.forgotten is true" in sql
        assert "memories.invalidated_at is not null" in sql
        assert "memories.invalidated_at >=" in sql
        assert "order by memories.invalidated_at desc" in sql

    @pytest.mark.parametrize("builder", [memories_learned_rows_stmt, memories_forgotten_rows_stmt])
    def test_the_vectors_stay_in_the_database(self, builder):
        sql = _sql(builder(USER_ID, SINCE, 50))

        assert "embedding" not in sql


@pytest.mark.unit
class TestIndependentLoopStreams:
    def test_loop_streams_split_created_and_ended(self):
        created_sql = _sql(open_loops_created_rows_stmt(USER_ID, SINCE, 50))
        closed_sql = _sql(open_loops_closed_rows_stmt(USER_ID, SINCE, 50))
        assert "created_at >=" in created_sql
        assert "status in" not in created_sql
        assert "status in" in closed_sql
        assert "updated_at >=" in closed_sql
