"""Daily JEV statistics: judgements by bucket, outcomes, what LIA decided of an answer
it did not apply, the usages' own sums (ADR-374).

Four counters, one row per natural key and UTC day, written only through the sorted
UPSERT of ``JevStatisticsRepository.upsert``. They hold the registry's own
vocabulary (a usage, a gate key, an outcome code, a declared tally) and counts, never
user content and never a user id: an instance-wide aggregate, like
``instance_daily_budget``. Each natural key opens with ``day``, so the unique index
also serves the window reads.

One of them compares JEV with what LIA decides without it: an answer that was not
applied beside what the existing processing then decided (2026-12-15). Another keeps
what a usage counts of its own work (``JevUsageSpec.tallies``, 2026-12-23): what the
operations did, beside how they ended. A fifth counter held the extraction observers'
verdicts beside their extractors' proposals until those usages were retired
(2026-12-23).
"""

from datetime import date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel

#: Mirrored EXACTLY by the migration's ``comment=`` (the replay check compares them).
USAGE_COMMENT = "The JEV usage (JevUsage value) the row counts for."
DAY_COMMENT = "The UTC day the counted events happened on."
COUNT_COMMENT = "How many events this key counted that day, summed across workers."
GATE_COMMENT = "The gate key within its usage (jev_gates.py)."
BUCKET_COMMENT = (
    "jev_gates.judgement_bucket: floor(score x 100) for a confidence, "
    "ceil(min(p, 1 - p) x 100) for a margin."
)
OUTCOME_COMMENT = "The outcome code the consumer counted (jev_decisions_total's label)."
AGREED_COMMENT = (
    "Whether the existing processing decided what the unapplied answer would have applied."
)
TALLY_COMMENT = "What the usage counts of its own work: a name its registry entry declares."
TALLY_COUNT_COMMENT = "The sum of what was counted under this name that day, across workers."


class JevJudgementDaily(BaseModel):
    """How many judgements of one gate landed in one bucket on one day."""

    __tablename__ = "jev_judgement_daily"

    day: Mapped[date] = mapped_column(Date, nullable=False, comment=DAY_COMMENT)
    usage: Mapped[str] = mapped_column(String(50), nullable=False, comment=USAGE_COMMENT)
    gate_key: Mapped[str] = mapped_column(String(40), nullable=False, comment=GATE_COMMENT)
    bucket: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment=BUCKET_COMMENT)
    count: Mapped[int] = mapped_column(Integer, nullable=False, comment=COUNT_COMMENT)

    __table_args__ = (
        UniqueConstraint("day", "usage", "gate_key", "bucket", name="uq_jev_judgement_daily_key"),
        CheckConstraint("bucket BETWEEN 0 AND 100", name="ck_jev_judgement_daily_bucket"),
        CheckConstraint("count > 0", name="ck_jev_judgement_daily_count"),
    )


class JevOutcomeDaily(BaseModel):
    """How many operations of one usage ended with one outcome on one day."""

    __tablename__ = "jev_outcome_daily"

    day: Mapped[date] = mapped_column(Date, nullable=False, comment=DAY_COMMENT)
    usage: Mapped[str] = mapped_column(String(50), nullable=False, comment=USAGE_COMMENT)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, comment=OUTCOME_COMMENT)
    count: Mapped[int] = mapped_column(Integer, nullable=False, comment=COUNT_COMMENT)

    __table_args__ = (
        UniqueConstraint("day", "usage", "outcome", name="uq_jev_outcome_daily_key"),
        CheckConstraint("count > 0", name="ck_jev_outcome_daily_count"),
    )


class JevFallbackAgreementDaily(BaseModel):
    """An answer that was not applied, beside what the existing processing then decided.

    Filed in the bucket of the gate's own judgement, so the administration reads, on one
    scale, how many answers a threshold would let through and how many of those the existing
    processing confirmed.
    """

    __tablename__ = "jev_fallback_agreement_daily"

    day: Mapped[date] = mapped_column(Date, nullable=False, comment=DAY_COMMENT)
    usage: Mapped[str] = mapped_column(String(50), nullable=False, comment=USAGE_COMMENT)
    gate_key: Mapped[str] = mapped_column(String(40), nullable=False, comment=GATE_COMMENT)
    bucket: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment=BUCKET_COMMENT)
    agreed: Mapped[bool] = mapped_column(Boolean, nullable=False, comment=AGREED_COMMENT)
    count: Mapped[int] = mapped_column(Integer, nullable=False, comment=COUNT_COMMENT)

    __table_args__ = (
        UniqueConstraint(
            "day",
            "usage",
            "gate_key",
            "bucket",
            "agreed",
            name="uq_jev_fallback_agreement_daily_key",
        ),
        CheckConstraint("bucket BETWEEN 0 AND 100", name="ck_jev_fallback_agreement_daily_bucket"),
        CheckConstraint("count > 0", name="ck_jev_fallback_agreement_daily_count"),
    )


class JevTallyDaily(BaseModel):
    """How much of one thing a usage did on one day: a sum its registry entry declares."""

    __tablename__ = "jev_tally_daily"

    day: Mapped[date] = mapped_column(Date, nullable=False, comment=DAY_COMMENT)
    usage: Mapped[str] = mapped_column(String(50), nullable=False, comment=USAGE_COMMENT)
    tally: Mapped[str] = mapped_column(String(40), nullable=False, comment=TALLY_COMMENT)
    count: Mapped[int] = mapped_column(Integer, nullable=False, comment=TALLY_COUNT_COMMENT)

    __table_args__ = (
        UniqueConstraint("day", "usage", "tally", name="uq_jev_tally_daily_key"),
        CheckConstraint("count > 0", name="ck_jev_tally_daily_count"),
    )
