"""Declare how many tools each model takes: deferred loading and an eager ceiling (ADR-404).

Revision ID: fe468ff245d8
Revises: e7b3c9d1f5a2
Create Date: 2026-12-07 12:00:00.000000

Two catalogue columns no vendored registry carries, so neither is ever imported:

* ``supports_deferred_tools`` -- the vendor defers tool loading for this model on
  the API LIA calls it through. Read on the vendors' own pages on 2026-12-07:
  OpenAI's tool search guide (« In the Responses API, only gpt-5.4 and later
  models support tool_search »), Anthropic's tool search tool compatibility table
  (Claude 4.5 and later; « Claude Opus 4.1 and earlier models don't support the
  tool search tool »). Gemini's tool retrieval is a preview of the Interactions
  API only (« The generateContent method doesn't support it »), the API LIA
  calls: false. DeepSeek, Qwen, Ollama and Perplexity offer none.
* ``max_tools`` -- the most tools LIA may bind to one request eagerly. Measured on
  2026-12-07 with paid calls through LIA's own factory and the ReAct node's path:
  the whole ReAct catalogue (369 tools, 78K to 125K tokens) refused -- HTTP 500,
  HTTP 400, a lost connection, or a response ``incomplete`` with NO token billed
  -- then 128 tools accepted, on every model below but the two pro models, which
  a passing probe would have cost over a dollar each: they carry the ceiling every
  measured model of their vendor accepts. The gpt-4o family states 128 itself
  (« Expected an array with maximum length 128 », Chat Completions). Every model
  that took the 369 tools, or was not measured, keeps NULL: no known ceiling.

An upgraded instance never replays the seed bundle; a fresh install runs this
first, then the bundle, whose own block sets the rows it inserts. A guard test
holds the two lists equal.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "fe468ff245d8"
down_revision: str | None = "e7b3c9d1f5a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the vendors' pages as read on 2026-12-07.
DEFERRED_TOOL_MODELS: tuple[str, ...] = (
    # OpenAI Responses API, gpt-5.4 and later.
    "gpt-5.4",
    "gpt-5.4-mini",
    "gpt-5.5",
    "gpt-5.6-luna",
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gpt-6-astra",
    "gpt-6-luna",
    "gpt-6-sol",
    "gpt-6.1-sol",
    "gpt-6.1-terra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    # Anthropic tool search tool, Claude 4.5 and later.
    "claude-fable-5",
    "claude-fable-5-1",
    "claude-fable-5-2",
    "claude-haiku-4-5",
    "claude-haiku-5-5",
    "claude-opus-4-5",
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-opus-5",
    "claude-opus-5-5",
    "claude-sonnet-4-5",
    "claude-sonnet-4-6",
    "claude-sonnet-5",
    "claude-sonnet-5-5",
)

#: The ceiling every measured model below accepted (128 tools, 29K tokens).
MEASURED_MAX_TOOLS = 128

#: Refused the whole catalogue on 2026-12-07 (or, for the two pro models, carry
#: their vendor's measured ceiling unprobed); each accepted 128 tools.
CEILING_MODELS: tuple[str, ...] = (
    "gpt-4.1",
    "gpt-4.1-mini",
    "gpt-4o",
    "gpt-4o-mini",
    "gpt-5-mini",
    "gpt-5-nano",
    "gpt-5-pro",
    "gpt-5.2-pro",
    "gpt-5.3-codex",
    "gpt-5.4-mini",
    "gpt-5.6-sol",
    "gpt-6-astra",
    "gpt-6-luna",
    "gpt-6-sol",
    "gpt-6.1-sol",
    "gpt-6.1-terra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    "o3",
    "o3-pro",
)

_CHECK = "ck_llm_models_max_tools_positive"


def upgrade() -> None:
    """Add the two columns, then qualify the rows this instance already holds."""
    op.add_column(
        "llm_models",
        sa.Column(
            "supports_deferred_tools",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment=(
                "The vendor defers tool loading for this model on the API LIA calls it "
                "through (tool search); inert for a provider LIA has no mechanism for"
            ),
        ),
    )
    op.add_column(
        "llm_models",
        sa.Column(
            "max_tools",
            sa.Integer(),
            nullable=True,
            comment=(
                "The most tools LIA may bind to one request eagerly; NULL = no known "
                "ceiling (measured to take the whole catalogue, or never measured)"
            ),
        ),
    )
    op.create_check_constraint(_CHECK, "llm_models", "max_tools IS NULL OR max_tools > 0")
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE llm_models SET supports_deferred_tools = true "
            "WHERE model_name IN :names"
        ).bindparams(sa.bindparam("names", expanding=True)),
        {"names": list(DEFERRED_TOOL_MODELS)},
    )
    bind.execute(
        sa.text("UPDATE llm_models SET max_tools = :ceiling WHERE model_name IN :names").bindparams(
            sa.bindparam("names", expanding=True)
        ),
        {"ceiling": MEASURED_MAX_TOOLS, "names": list(CEILING_MODELS)},
    )


def downgrade() -> None:
    """Drop the two columns: the qualification is lost with them."""
    op.drop_constraint(_CHECK, "llm_models", type_="check")
    op.drop_column("llm_models", "max_tools")
    op.drop_column("llm_models", "supports_deferred_tools")
