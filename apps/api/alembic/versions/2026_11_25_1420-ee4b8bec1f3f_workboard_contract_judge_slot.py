"""The workboard contract check's slot starts on the semantic validator's row (lot 29b).

Revision ID: ee4b8bec1f3f
Revises: cdb1ef9def39
Create Date: 2026-11-25 14:20:00.000000

The check judges what a run produced against what the owner asked, like the slot
that already judges a plan against a request: it starts on that row, so it runs on
a model the instance pays for — the one every turn asks. The output cap is held to
the check's floor, because a judge's report cut short is a refusal paid in full. An
instance with no validator row starts it on the response's, the model it surely
runs; with neither, the code default stands. A row already there — an
administrator's — is kept, and ``updated_by`` stays empty: nobody saved this one.
The downgrade removes the one row: the former code has no slot to read it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ee4b8bec1f3f"
down_revision: str | None = "cdb1ef9def39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SLOT = "workboard_contract_judge"
#: ``WORKBOARD_CONTRACT_JUDGE_MAX_OUTPUT_TOKENS`` as this revision shipped it.
_FLOOR = 1500


def upgrade() -> None:
    """Start the slot on the row of the semantic validator, else on the response's."""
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
        WHERE llm_type = COALESCE(
            (SELECT llm_type FROM llm_config_overrides WHERE llm_type = 'semantic_validator'),
            'response'
        )
        ON CONFLICT (llm_type) DO NOTHING
        """)


def downgrade() -> None:
    """Remove the slot's row."""
    op.execute(f"DELETE FROM llm_config_overrides WHERE llm_type = '{_SLOT}'")
