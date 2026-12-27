"""Apply the catalogue correction after the registries were refreshed (ADR-244).

Revision ID: 7750f6c3a86d
Revises: caacf5a43f26
Create Date: 2026-12-24 22:00:00.000000

The vendored registries were refreshed on 2026-12-24: they no longer say what an instance's
catalogue holds, and ``task llm:catalogue:sync`` prints the difference. This revision writes the
part of that report no human decision stands behind, by the three rules of the first correction
(``b1c2d3e4f5a6``):

1. the capability fields of a ``declared`` row take the registries' values and the row becomes
   ``imported``. A row a human curated keeps every figure it has: what the registries now say
   of it stays a proposal in the report;
2. ``deprecation_date`` is stamped whatever the provenance: it records what the vendor
   announced and no human curates it;
3. a model stops being offered only when ``is_retired`` holds — an uncontradicted published
   date already in the past — AND nothing on the instance names it: no slot, no person's own
   live connector, no setting, no variable, no constant of the code. A named one stays active
   and is reported: without its row, whatever names it falls back to a conservative profile,
   a live conversation loses its camera, a failover chain loses a target.

The decision is ``sync_diff.plan_correction`` and what the instance names is
``references.models_an_instance_references``: both shared with the first correction and with
the pre-deployment report (``task llm:catalogue:preflight``), so the three cannot disagree.
The statements stay here, frozen with the schema of this revision.

A row an operator switched off is not read: it is neither corrected nor offered again. A
second run writes nothing, and so does a run on an instance the registries agree with.

The correction the next refresh calls for is a copy of this one under an identity of its own:
``task llm:catalogue:correct`` writes it.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7750f6c3a86d"
down_revision: str | None = "caacf5a43f26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

ACTIVE_ROWS = sa.text("""
    SELECT provider::text AS provider, model_name, kind::text AS kind,
           max_input_tokens, max_output_tokens, supports_tools,
           supports_structured_output, supports_vision,
           capability_provenance::text AS capability_provenance,
           deprecation_date, is_active
      FROM llm_models
     WHERE is_active
     ORDER BY model_name
    """)

#: The slots' configuration, and the live model each person chose on their own connector.
MODELS_NAMED_HERE = sa.text("""
    SELECT model FROM llm_config_overrides WHERE model IS NOT NULL
    UNION
    SELECT metadata->>'model' FROM connectors WHERE metadata->>'model' IS NOT NULL
""")

STAMP_DATE = sa.text(
    "UPDATE llm_models SET deprecation_date = :value, updated_at = NOW() "
    "WHERE model_name = :model_name"
)

STOP_OFFERING = sa.text(
    "UPDATE llm_models SET is_active = false, updated_at = NOW() WHERE model_name = :model_name"
)


class Outcome(NamedTuple):
    """What one run wrote, by name where a reader will want the names.

    A named tuple, not a dataclass: Alembic executes a revision without registering its
    module, and a dataclass reads its own module to resolve the annotations.
    """

    rows: int
    corrected: int
    promoted: int
    stamped: int
    deactivated: tuple[str, ...]
    kept_because_referenced: tuple[str, ...]


def correct(bind: sa.engine.Connection, *, today: date) -> Outcome:
    """Write on ``bind`` what the plan decides for the instance it belongs to.

    Args:
        bind: The connection of the instance being corrected.
        today: The day retirements are judged on (timezone-aware UTC date at the call site).

    Returns:
        What was written.
    """
    from src.infrastructure.llm.catalogue.references import models_an_instance_references
    from src.infrastructure.llm.catalogue.sync_diff import CatalogueRow, plan_correction

    rows = [
        CatalogueRow(
            model_name=r.model_name,
            provider=r.provider,
            kind=r.kind,
            max_input_tokens=r.max_input_tokens,
            max_output_tokens=r.max_output_tokens,
            supports_tools=r.supports_tools,
            supports_structured_output=r.supports_structured_output,
            supports_vision=r.supports_vision,
            provenance=r.capability_provenance,
            deprecation_date=r.deprecation_date,
            is_active=r.is_active,
        )
        for r in bind.execute(ACTIVE_ROWS).fetchall()
    ]
    referenced = models_an_instance_references(
        row[0] for row in bind.execute(MODELS_NAMED_HERE).fetchall()
    )

    corrected = promoted = stamped = 0
    deactivated: list[str] = []
    kept: list[str] = []
    for correction in plan_correction(rows, today=today, referenced=referenced):
        updates: dict[str, object] = dict(correction.capability_updates)
        if correction.set_provenance is not None:
            updates["capability_provenance"] = correction.set_provenance
        if updates:
            # The column names are interpolated, the values are bound. The keys can only come
            # from ``sync_diff.CORRECTABLE_FIELDS`` plus the literal ``capability_provenance``:
            # a frozen tuple in code, never input.
            assignments = ", ".join(f"{column} = :{column}" for column in updates)
            bind.execute(
                sa.text(
                    f"UPDATE llm_models SET {assignments}, updated_at = NOW() "
                    "WHERE model_name = :model_name"
                ),
                {**updates, "model_name": correction.model_name},
            )
            if correction.capability_updates:
                corrected += 1
            else:
                promoted += 1
        if correction.deprecation_date is not None:
            bind.execute(
                STAMP_DATE,
                {"value": correction.deprecation_date, "model_name": correction.model_name},
            )
            stamped += 1
        if correction.deactivate:
            bind.execute(STOP_OFFERING, {"model_name": correction.model_name})
            deactivated.append(correction.model_name)
        if correction.kept_because_referenced:
            kept.append(correction.model_name)

    return Outcome(
        rows=len(rows),
        corrected=corrected,
        promoted=promoted,
        stamped=stamped,
        deactivated=tuple(deactivated),
        kept_because_referenced=tuple(kept),
    )


def upgrade() -> None:
    """Correct the uncurated rows, stamp the announced dates, stop offering the retired."""
    outcome = correct(op.get_bind(), today=datetime.now(UTC).date())
    for name in outcome.kept_because_referenced:
        logger.warning("catalogue correction: %s is retired but referenced - kept active", name)
    logger.info(
        "catalogue correction: rows=%d corrected=%d promoted=%d stamped=%d deactivated=%s "
        "kept_because_referenced=%s",
        outcome.rows,
        outcome.corrected,
        outcome.promoted,
        outcome.stamped,
        list(outcome.deactivated),
        list(outcome.kept_because_referenced),
    )


def downgrade() -> None:
    """Nothing is undone.

    The figures a declared row carried were column defaults, the dates are the vendors', and a
    model whose retirement nothing contradicts was no longer served: the state before this
    revision was a lag behind the registries, not a version of the data. Offering again every
    row that carries a date, as the first correction's downgrade does, would also offer again
    a model an operator switched off.
    """
