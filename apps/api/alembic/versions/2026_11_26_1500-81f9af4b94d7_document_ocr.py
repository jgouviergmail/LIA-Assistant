"""Documents whose words are pictures are read by OCR: their figures, and the slot that reads.

Revision ID: 81f9af4b94d7
Revises: ee4b8bec1f3f
Create Date: 2026-11-26 15:00:00.000000

Owner request 2026-11-26: a scanned PDF, a photographed page, a Word file of pasted scans are read
by the ``document_ocr`` slot wherever LIA reads a document. Two changes:

- a knowledge space's document says what reading its pictures read and cost, beside what
  embedding it cost: pages read, pages left unread (a cut, stated), tokens and euros. Every row
  starts at zero, which is what each has spent on OCR so far;
- the slot starts on the vision slot's row: a page's picture is read by the model the instance
  already chose to see pictures, and pays for, until an administrator sizes it apart. Its output
  cap is held to a floor a dense page of small print needs, because a page cut at its budget is a
  refusal paid in full. An instance with no vision row keeps the code default; a row already there
  (an administrator's) is kept, and ``updated_by`` stays empty: nobody saved this one.

The downgrade removes the slot's row and the four columns: the former code reads neither.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "81f9af4b94d7"
down_revision: str | None = "ee4b8bec1f3f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SLOT = "document_ocr"
#: The output a dense page needs, as this revision shipped it: a migration keeps its own.
_FLOOR = 8000
_COLUMNS = (
    ("ocr_pages", sa.Integer(), "0", "Pages (or embedded pictures) of this document read by OCR"),
    (
        "ocr_unread_pages",
        sa.Integer(),
        "0",
        "Pages of pictures left unread (a call failed, an answer was cut, OCR off)",
    ),
    ("ocr_tokens", sa.Integer(), "0", "Tokens billed to read this document's pictures by OCR"),
    ("ocr_cost_eur", sa.Float(), "0", "Cost in EUR of reading this document's pictures by OCR"),
)


def upgrade() -> None:
    """Add the document's OCR figures and start the slot on the vision slot's row."""
    for name, kind, default, comment in _COLUMNS:
        op.add_column(
            "rag_documents",
            sa.Column(name, kind, nullable=False, server_default=default, comment=comment),
        )
    op.execute(f"""
        INSERT INTO llm_config_overrides (
            id, llm_type, provider, model, temperature, top_p, frequency_penalty,
            presence_penalty, max_tokens, timeout_seconds, context_window, reasoning_effort,
            provider_config, created_at, updated_at
        )
        SELECT
            gen_random_uuid(), '{_SLOT}', provider, model, temperature, top_p,
            frequency_penalty, presence_penalty, GREATEST(max_tokens, {_FLOOR}),
            timeout_seconds, context_window, reasoning_effort, provider_config, now(), now()
        FROM llm_config_overrides
        WHERE llm_type = 'vision_analysis'
        ON CONFLICT (llm_type) DO NOTHING
        """)


def downgrade() -> None:
    """Remove the slot's row and the document's OCR figures."""
    op.execute(f"DELETE FROM llm_config_overrides WHERE llm_type = '{_SLOT}'")
    for name, _kind, _default, _comment in reversed(_COLUMNS):
        op.drop_column("rag_documents", name)
