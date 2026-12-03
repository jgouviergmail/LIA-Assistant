"""Exactly two durable work/finance tables; no parallel ledger or budget buckets."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import NEWS_DIGEST_LENGTH
from src.domains.news.job_state import NewsCallState, NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.models import _enum
from src.infrastructure.database.models import BaseModel


class NewsJob(BaseModel):
    """Private prepared words and one command receipt, removed with the account.

    Joined commands are wordless aliases in this same table, each binding its own
    command to the original request. A canonical job owns all calls. No alias owns
    a reservation, and aliases only ever point directly to the canonical job.
    """

    __tablename__ = "news_jobs"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    command_id: Mapped[UUID] = mapped_column()
    operation: Mapped[NewsOperation] = mapped_column(_enum(NewsOperation, "news_operation"))
    operation_key: Mapped[str] = mapped_column(String(NEWS_DIGEST_LENGTH))
    evidence_key: Mapped[str | None] = mapped_column(String(NEWS_DIGEST_LENGTH))
    assist_language: Mapped[str | None] = mapped_column(String(10))
    work_class: Mapped[NewsWorkClass] = mapped_column(_enum(NewsWorkClass, "news_work_class"))
    canonical_id: Mapped[UUID | None] = mapped_column()
    replaces_job_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("news_jobs.id", ondelete="SET NULL", name="fk_news_job_replacement")
    )
    state: Mapped[NewsJobState] = mapped_column(_enum(NewsJobState, "news_job_state"))
    plan_encrypted: Mapped[str | None] = mapped_column(Text)
    results_encrypted: Mapped[str | None] = mapped_column(Text)
    token: Mapped[UUID | None] = mapped_column()
    fence: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_served_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("user_id", "command_id", name="uq_news_job_command"),
        UniqueConstraint("user_id", "id", name="uq_news_job_owner_id"),
        ForeignKeyConstraint(
            ["user_id", "canonical_id"],
            ["news_jobs.user_id", "news_jobs.id"],
            ondelete="CASCADE",
            name="fk_news_job_alias_owner",
        ),
        CheckConstraint("fence >= 0", name="ck_news_job_fence"),
        CheckConstraint("(token IS NULL) = (claimed_at IS NULL)", name="ck_news_job_claim"),
        CheckConstraint(
            "(canonical_id IS NULL AND state <> 'alias' AND (plan_encrypted IS NOT NULL OR (state IN ('succeeded', 'failed', 'cancelled', 'uncertain') AND results_encrypted IS NULL))) OR (canonical_id IS NOT NULL AND state = 'alias' AND plan_encrypted IS NULL)",
            name="ck_news_job_alias",
        ),
        Index(
            "uq_news_job_operation",
            "user_id",
            "operation",
            "operation_key",
            unique=True,
            postgresql_where=text("canonical_id IS NULL"),
        ),
        Index("ix_news_job_due", "state", "due_at", "user_id"),
        Index("ix_news_job_last_served", "user_id", "last_served_at"),
        Index("ix_news_job_evidence", "user_id", "evidence_key", "created_at", "id"),
        Index(
            "ix_news_job_feed",
            "user_id",
            "work_class",
            "assist_language",
            "operation",
            "created_at",
            "id",
            postgresql_where=text("canonical_id IS NULL AND plan_encrypted IS NOT NULL"),
        ),
        Index(
            "ix_news_job_feed_outcome",
            "user_id",
            "work_class",
            "assist_language",
            "operation",
            "state",
            "created_at",
            "id",
            postgresql_where=text("canonical_id IS NULL AND plan_encrypted IS NOT NULL"),
        ),
    )


class NewsJobCall(BaseModel):
    """Minimal financial facts outlive content, aliases, jobs and account erasure.

    The job FK alone is SET NULL. Immutable user/class still attribute every open
    hold and eventual invoice. No prompt, question, URL or model output is retained.
    Native receipts own billing; this table only fences dispatch and reconciles debt.
    """

    __tablename__ = "news_job_calls"
    user_id: Mapped[UUID] = mapped_column()
    billing_run_id: Mapped[UUID] = mapped_column()
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("news_jobs.id", ondelete="SET NULL"))
    work_class: Mapped[NewsWorkClass] = mapped_column(_enum(NewsWorkClass, "news_call_work_class"))
    ordinal: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    state: Mapped[NewsCallState] = mapped_column(_enum(NewsCallState, "news_call_state"))
    reserved_eur: Mapped[Decimal] = mapped_column(Numeric(24, 12))
    actual_eur: Mapped[Decimal | None] = mapped_column(Numeric(24, 12))
    admitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Past this instant a dispatched call has no executor left: its own wall clock, then the
    # settlement margin. Declared at the dispatch mark, read by the lost-dispatch sweep alone.
    dispatch_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    native_batch_id: Mapped[UUID | None] = mapped_column(unique=True)
    usage_complete: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    tariff_digest: Mapped[str] = mapped_column(String(NEWS_DIGEST_LENGTH))
    __table_args__ = (
        UniqueConstraint("job_id", "ordinal", "attempt", name="uq_news_call_unit"),
        CheckConstraint("attempt >= 0", name="ck_news_call_attempt"),
        CheckConstraint(
            "(state IN ('applied', 'released')) = (settled_at IS NOT NULL)",
            name="ck_news_call_closed",
        ),
        CheckConstraint(
            "ordinal >= 0 AND reserved_eur >= 0 AND (actual_eur IS NULL OR actual_eur >= 0)",
            name="ck_news_call_amount",
        ),
        CheckConstraint(
            "(state = 'applied') = (actual_eur IS NOT NULL)", name="ck_news_call_actual"
        ),
        CheckConstraint(
            "(state IN ('received', 'applied')) = (native_batch_id IS NOT NULL)",
            name="ck_news_call_receipt",
        ),
        CheckConstraint(
            "state <> 'dispatched' OR dispatch_deadline_at IS NOT NULL",
            name="ck_news_call_dispatch_deadline",
        ),
        Index(
            "ix_news_call_open",
            "user_id",
            "work_class",
            postgresql_where=text("settled_at IS NULL"),
        ),
        Index(
            "uq_news_call_open_unit",
            "job_id",
            "ordinal",
            unique=True,
            postgresql_where=text("settled_at IS NULL"),
        ),
        Index("ix_news_call_received", "received_at", "user_id", "work_class"),
        Index("ix_news_call_active", "state", "user_id"),
        Index(
            "ix_news_call_lost",
            "dispatch_deadline_at",
            postgresql_where=text("state = 'dispatched'"),
        ),
    )
