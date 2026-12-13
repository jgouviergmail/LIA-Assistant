"""What was said is kept beyond its discussion: the exchange history (ADR-416).

Revision ID: 74a0848ef16a
Revises: 072f066e1ab0
Create Date: 2026-12-10 08:00:00.000000

The weak memory of the four: everything said in a discussion, by the person and by
LIA, dated with its author, kept when its discussion is reset or deleted and erased by
its age alone.

- ``exchange_history`` holds one row per archived message, as words. It is a COPY:
  ``message_id`` and ``conversation_id`` carry no foreign key, so retiring a discussion
  never touches a row; only the account's own deletion cascades.
- ``users.exchange_history_enabled`` is the account's switch (on by default) and
  ``users.exchange_history_retention_days`` its count of days (90 by default), held
  between 1 and 36 500 by a CHECK: the nightly statement turns it into an interval.

The upgrade also ADOPTS what the archive still holds, once: without it the history
would start empty and the first reset after the upgrade would lose what the person
expects to find again. It applies the rule of the door that writes the history
(``conversations/exchange_history.py``):

- a visible row the person or LIA wrote, in a discussion that is not deleted, younger
  than its account's count of days;
- never a notice of the instance's administration (the two the notification registry
  filed under that group at this revision, frozen below);
- the person's words as typed, and an answer of LIA that holds no ``<`` as written: no
  such text is an HTML document. One statement adopts them all;
- an answer that holds one goes through the application's one reader of an answer
  (``core.html_markdown.as_markdown``), which keeps Markdown as written and turns an
  HTML document into its text. That is Python work on each answer, and the migrations
  run while the container starts: the newest answers are read first, within a budget
  of seconds, and what the budget leaves stays in its discussion, counted in a log line.

The downgrade drops the table and both columns. It erases the history: the former code
cannot read it, and the archived messages it copied are untouched.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "74a0848ef16a"
down_revision: str | None = "072f066e1ab0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Frozen at this revision: the ORM columns carry the same comments and bounds.
_DAYS_DEFAULT = 90
_DAYS_CHECK = "ck_users_exchange_history_retention_days"
_RUN_ID_MAX_CHARS = 255
_KIND_MAX_CHARS = 64
_ENABLED_COMMENT = (
    "Whether what is said in the person's discussions is kept in their exchange "
    "history; off, nothing new is kept and what was stays until it ages out."
)
_DAYS_COMMENT = (
    "Days the exchange history keeps what was said, counted from when it was "
    "said; the person's own setting."
)

#: Seconds the upgrade may spend reading answers through the application's reader. The
#: migrations run while the container starts: past this budget the older answers are
#: left in their discussion rather than adopted at the cost of the boot.
_READING_BUDGET_SECONDS = 20.0
_READING_BATCH_ROWS = 20

_FROM_THE_ARCHIVE = """
    FROM conversation_messages AS message
    JOIN conversations AS discussion ON discussion.id = message.conversation_id
    JOIN users AS account ON account.id = discussion.user_id
"""
#: What the archive declares of a row the history keeps. A day is counted as 24 elapsed
#: hours, like the nightly statement (ADR-318).
_KEPT = """
        message.role IN ('user', 'assistant')
        AND NOT message.hidden
        AND discussion.deleted_at IS NULL
        AND account.exchange_history_enabled
        AND message.created_at
            >= now() - make_interval(hours => account.exchange_history_retention_days * 24)
        AND COALESCE(message.message_metadata ->> 'type', '')
            NOT IN ('proactive_diagnostics', 'proactive_mcp_contract')
"""
#: An answer that may be an HTML document: only the application's reader can tell.
_MAY_BE_A_DOCUMENT = "message.role = 'assistant' AND position('<' in message.content) > 0"
#: One row of the history from one archived row; a value is read from the JSON only
#: where it is a string, an identifier whole or not at all.
_KEEP = f"""
    INSERT INTO exchange_history (
        id, user_id, message_id, conversation_id, run_id, author, kind, automated,
        words, written_at, created_at, updated_at
    )
    SELECT
        gen_random_uuid(),
        discussion.user_id,
        message.id,
        message.conversation_id,
        CASE
            WHEN jsonb_typeof(message.message_metadata -> 'run_id') = 'string'
                AND char_length(message.message_metadata ->> 'run_id')
                    BETWEEN 1 AND {_RUN_ID_MAX_CHARS}
            THEN message.message_metadata ->> 'run_id'
        END,
        CASE message.role WHEN 'user' THEN 'person' ELSE 'lia' END,
        CASE
            WHEN jsonb_typeof(message.message_metadata -> 'type') = 'string'
                AND message.message_metadata ->> 'type' <> ''
            THEN left(message.message_metadata ->> 'type', {_KIND_MAX_CHARS})
        END,
        COALESCE(
            message.message_metadata -> 'is_automated_source' = CAST('true' AS jsonb),
            false
        ),
        {{words}},
        message.created_at,
        now(),
        now()
    {_FROM_THE_ARCHIVE}
    WHERE {{rows}}
"""
#: Python's Unicode whitespace, frozen at this revision: what ``str.strip()`` removes.
#: Handed to ``btrim`` so that the statement and the door agree on a row with no word.
_BLANKS = "\t\n\v\f\r\x1c\x1d\x1e\x1f \x85\xa0 " "           " "    　"
_ADOPT_AS_SAID = sa.text(
    _KEEP.format(
        words="message.content",
        rows=(
            f"{_KEPT} AND NOT ({_MAY_BE_A_DOCUMENT}) " "AND btrim(message.content, :blanks) <> ''"
        ),
    )
).bindparams(sa.bindparam("blanks", value=_BLANKS, type_=sa.Text()))
_ANSWERS_TO_READ = sa.text(
    f"SELECT message.id {_FROM_THE_ARCHIVE} WHERE {_KEPT} AND {_MAY_BE_A_DOCUMENT} "
    "ORDER BY message.created_at DESC, message.id"
)
_CONTENT_OF = sa.text(
    "SELECT id, content FROM conversation_messages WHERE id = ANY(:ids)"
).bindparams(sa.bindparam("ids", type_=postgresql.ARRAY(sa.UUID())))
# The words are bound once, typed: a parameter of a select list has no column to take
# its type from (ADR-305).
_ADOPT_AS_READ = sa.text(
    _KEEP.format(words="CAST(:words AS text)", rows="message.id = :message_id")
)


def _adopt_answers_through_the_reader() -> None:
    """Adopt LIA's answers that hold a « < », the newest first, within the budget."""
    bind = op.get_bind()
    waiting = list(bind.execute(_ANSWERS_TO_READ).scalars())
    if not waiting:
        return
    # The one reader of an answer (ADR-291): Markdown as written, a document as its text.
    from src.core.html_markdown import as_markdown

    deadline = time.monotonic() + _READING_BUDGET_SECONDS
    read = adopted = unreadable = 0
    while read < len(waiting) and time.monotonic() < deadline:
        batch = waiting[read : read + _READING_BATCH_ROWS]
        read += len(batch)
        kept = []
        for message_id, content in bind.execute(_CONTENT_OF, {"ids": batch}):
            try:
                words = as_markdown(content)
            except Exception:
                # One answer the reader cannot read is left behind, counted below.
                unreadable += 1
                continue
            if words.strip():
                kept.append({"message_id": message_id, "words": words})
        if kept:
            bind.execute(_ADOPT_AS_READ, kept)
            adopted += len(kept)
    logger.info(
        "exchange history: %d answers read and adopted, %d unreadable, %d left for lack of time",
        adopted,
        unreadable,
        len(waiting) - read,
    )


def upgrade() -> None:
    """Add the account's switch and count, create the history, adopt what the archive holds."""
    op.add_column(
        "users",
        sa.Column(
            "exchange_history_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment=_ENABLED_COMMENT,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "exchange_history_retention_days",
            sa.Integer(),
            nullable=False,
            server_default=str(_DAYS_DEFAULT),
            comment=_DAYS_COMMENT,
        ),
    )
    op.create_check_constraint(
        _DAYS_CHECK, "users", "exchange_history_retention_days BETWEEN 1 AND 36500"
    )
    op.create_table(
        "exchange_history",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "message_id",
            sa.UUID(),
            nullable=False,
            comment="The archived message this row copies; no foreign key: it outlives it.",
        ),
        sa.Column(
            "conversation_id",
            sa.UUID(),
            nullable=False,
            comment="The discussion it was said in; no foreign key: it outlives it.",
        ),
        sa.Column(
            "run_id",
            sa.String(_RUN_ID_MAX_CHARS),
            nullable=True,
            comment="The turn it belongs to: what joins an answer to the words that asked for it.",
        ),
        sa.Column(
            "author",
            sa.Enum(
                "person",
                "lia",
                name="exchange_history_author",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
            comment="Who said it: the person, or LIA.",
        ),
        sa.Column(
            "kind",
            sa.String(_KIND_MAX_CHARS),
            nullable=True,
            comment="What the archive named the row (a notification, a reminder); NULL: a turn.",
        ),
        sa.Column(
            "automated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="A routine's instruction replayed by the scheduler, not words typed then.",
        ),
        sa.Column(
            "words",
            sa.Text(),
            nullable=False,
            comment="What was said, as words: an HTML answer is kept as its text.",
        ),
        sa.Column(
            "written_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="When it was said; the instant its count of days starts from.",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.CheckConstraint("char_length(words) > 0", name="ck_exchange_history_words"),
    )
    op.execute(_ADOPT_AS_SAID)
    _adopt_answers_through_the_reader()
    # Built once the rows are in: one pass instead of one insertion per adopted row.
    op.create_index("uq_exchange_history_message", "exchange_history", ["message_id"], unique=True)
    op.create_index(
        "ix_exchange_history_owner_written",
        "exchange_history",
        ["user_id", "written_at", "id"],
    )


def downgrade() -> None:
    """Drop the history and the account's switch and count; the archive is untouched."""
    op.drop_index("ix_exchange_history_owner_written", table_name="exchange_history")
    op.drop_index("uq_exchange_history_message", table_name="exchange_history")
    op.drop_table("exchange_history")
    op.drop_constraint(_DAYS_CHECK, "users", type_="check")
    op.drop_column("users", "exchange_history_retention_days")
    op.drop_column("users", "exchange_history_enabled")
