"""The slot that transcribes documents into records starts on the answer's own row.

A page or a file made from WHOLE documents reads a dataset: each document transcribed into
ONE record type by the ``document_extraction`` slot, a document per call. The slot starts
on the row of ``response``: the model the instance already chose to write its answers, and
pays for, is the one the transcriptions were measured on (2026-12-23), until an
administrator sizes the slot apart. Three values are its own:

- a call lasts at least what a document slot's does (``_CALL_SECONDS``): a transcription
  writes about as much as it reads, where an answer of the chat is short;
- no penalty on repetition: every record repeats its field names, and a value is copied as
  the document writes it, however often it occurs;
- the two budgets of a writing slot stay empty: they are no part of this one.

The output budget is the copied row's: the code holds each call's window of text to what
that budget can write back. An instance with no ``response`` row keeps the code default,
which mirrors it; a row already there (an administrator's) is kept, and ``updated_by``
stays empty: nobody saved this one.

No schema change. The downgrade removes the slot's row: the former code reads no such slot.

Revision ID: af3477b1ab03
Revises: ef8167a574bf
Create Date: 2026-12-24 03:10:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "af3477b1ab03"
down_revision: str | None = "ef8167a574bf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SLOT = "document_extraction"
_SOURCE_SLOT = "response"
#: The time of one call, as this revision shipped it: a migration keeps its own.
_CALL_SECONDS = 300


def upgrade() -> None:
    """Start the slot on the answer's row, with a document slot's call time."""
    op.execute(f"""
        INSERT INTO llm_config_overrides (
            id, llm_type, provider, model, temperature, top_p, frequency_penalty,
            presence_penalty, max_tokens, timeout_seconds, context_window, reasoning_effort,
            provider_config, created_at, updated_at
        )
        SELECT
            gen_random_uuid(), '{_SLOT}', provider, model, temperature, top_p, 0, 0,
            max_tokens, GREATEST(timeout_seconds, {_CALL_SECONDS}), context_window,
            reasoning_effort, provider_config, now(), now()
        FROM llm_config_overrides
        WHERE llm_type = '{_SOURCE_SLOT}'
        ON CONFLICT (llm_type) DO NOTHING
        """)


def downgrade() -> None:
    """Remove the slot's row."""
    op.execute(f"DELETE FROM llm_config_overrides WHERE llm_type = '{_SLOT}'")
