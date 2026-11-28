"""The Media section's two AI slots start on the Tools' assists' row.

Revision ID: d4b82e6f1a37
Revises: c3a91f6d2b84
Create Date: 2026-11-27 09:00:00.000000

The curator (tonight's reasons, a search's filters, why watch it) and the translation start on
the model an instance already chose for the same class of call — the Tools' assists, a short
structured answer someone waits for on a page — so a click runs on something the instance pays
for, until an administrator sizes them apart. The output cap is held to each slot's floor: a
lower cap would cut an answer, a refusal paid in full. Nobody saved these rows, so
``updated_by`` stays empty, and a row already there is kept. An instance with no assists' row
starts them on the response's, the one model it surely pays for: the code default needs a key
the installer never asks for. With neither, the code default stands. The downgrade removes the
two rows: the former code has no slot to read them.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4b82e6f1a37"
down_revision: str | None = "c3a91f6d2b84"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: ``MEDIA_*_MAX_OUTPUT_TOKENS`` as this revision shipped them: a migration keeps its own.
_FLOORS = {"media_curator": 4000, "media_translation": 4000}


def _start_on_a_row_it_pays_for(slot: str, floor: int) -> str:
    """The row of ``slot``, copied from the assists' row, else from the response's."""
    return f"""
        INSERT INTO llm_config_overrides (
            id, llm_type, provider, model, temperature, top_p, frequency_penalty,
            presence_penalty, max_tokens, timeout_seconds, context_window, reasoning_effort,
            provider_config, created_at, updated_at
        )
        SELECT
            gen_random_uuid(), '{slot}', provider, model, temperature, top_p,
            frequency_penalty, presence_penalty, GREATEST(max_tokens, {floor}),
            timeout_seconds, context_window, reasoning_effort, provider_config, now(), now()
        FROM llm_config_overrides
        WHERE llm_type = COALESCE(
            (SELECT llm_type FROM llm_config_overrides WHERE llm_type = 'tool_assist'),
            'response'
        )
        ON CONFLICT (llm_type) DO NOTHING
    """


def upgrade() -> None:
    """Start each slot on the row of the assists, else on the response's."""
    for slot, floor in _FLOORS.items():
        op.execute(_start_on_a_row_it_pays_for(slot, floor))


def downgrade() -> None:
    """Remove the slots' rows."""
    slots = ", ".join(f"'{slot}'" for slot in _FLOORS)
    op.execute(f"DELETE FROM llm_config_overrides WHERE llm_type IN ({slots})")
