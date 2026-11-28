"""The inbox analysis' two slots start on the e-mail digest's row.

Revision ID: 4726c484585e
Revises: 3d09fe50be45
Create Date: 2026-11-24 10:10:00.000000

The sort and the brief start on the model an instance already chose for short mail work — the slot
the bench measured them on — so an analysis runs on something the instance pays for, until an
administrator sizes them apart. The output cap is held to each slot's floor: a digest's cap set
lower would cut an answer, a refusal paid in full. Nobody saved these rows, so ``updated_by``
stays empty, and a row already there is kept. An instance with no digest row starts them on the
response's, the one model it surely pays for: the code default needs a key the installer never
asks for. With neither, the code default stands. The downgrade removes the two rows: the former
code has no slot to read them.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4726c484585e"
down_revision: str | None = "3d09fe50be45"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: ``MAIL_ANALYSIS_*_MAX_OUTPUT_TOKENS`` as this revision shipped them: a migration keeps its own.
_FLOORS = {"mail_analysis_sort": 1000, "mail_analysis_brief": 1000}


def _start_on_a_row_it_pays_for(slot: str, floor: int) -> str:
    """The row of ``slot``, copied from the digest's row, else from the response's."""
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
            (SELECT llm_type FROM llm_config_overrides WHERE llm_type = 'email_digest'),
            'response'
        )
        ON CONFLICT (llm_type) DO NOTHING
    """


def upgrade() -> None:
    """Start each slot on the row of the digest, else on the response's."""
    for slot, floor in _FLOORS.items():
        op.execute(_start_on_a_row_it_pays_for(slot, floor))


def downgrade() -> None:
    """Remove the slots' rows."""
    slots = ", ".join(f"'{slot}'" for slot in _FLOORS)
    op.execute(f"DELETE FROM llm_config_overrides WHERE llm_type IN ({slots})")
