"""Database models of operations runs and of the credential the Claude CLI runs with.

``devops_runs`` holds one row per run of the CLI on a host. The row is written
BEFORE the host is asked to start (an effect is claimed before it happens) and
settled from the host's verdict alone. What the run was asked and what it
answered are encrypted: a task and a report name containers, paths and the
state of a production host. Counts, codes and durations stay readable, for the
journal's list and the metrics.

``follower_boot_id`` is the worker boot that is following the run on the host.
A run whose follower is gone — a worker killed, or LIA restarted by the very
action it ran — is taken over once PostgreSQL attests that boot's liveness
session is gone (ADR-378), never on an age.

What the run SPENT is not kept, by decision: the CLI runs on the
administrator's own Claude credential, and the platform records neither the
cost nor the usage window of a service a person pays with their own key. The
host's verdict states both; nothing here stores them.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.conversation_origin import ConversationOriginMixin
from src.infrastructure.database.models import BaseModel, liveness_attested_column

#: The one row of ``devops_credentials``.
CREDENTIAL_ROW_ID = UUID("00000000-0000-0000-0000-000000000000")


class DevOpsRunKind(StrEnum):
    """What a run is for."""

    #: Read and analyse: nothing is approved, no confirmation is asked.
    INSPECT = "inspect"
    #: Run commands the administrator approved, exactly as shown.
    ACT = "act"
    #: The kit's own canaries, proving its rules hold on the host.
    SELFTEST = "selftest"


class DevOpsRunStatus(StrEnum):
    """Where a run stands. Every member is written by the run service and read by the journal."""

    #: Recorded; the host has not confirmed it started.
    STARTING = "starting"
    #: The host started it.
    RUNNING = "running"
    #: The host's verdict says it succeeded.
    SUCCEEDED = "succeeded"
    #: The host's verdict says it failed, or the host refused to start it.
    FAILED = "failed"
    #: Nobody will ever read this run's outcome: the host does not know it (it never
    #: started there), or an administrator closed it when its host could not be asked.
    LOST = "lost"


#: The states a run leaves only through a verdict.
UNSETTLED_STATUSES = (DevOpsRunStatus.STARTING.value, DevOpsRunStatus.RUNNING.value)


def _in(column: str, values: type[StrEnum]) -> str:
    members = ", ".join(f"'{member.value}'" for member in values)
    return f"{column} IN ({members})"


class DevOpsRun(BaseModel, ConversationOriginMixin):
    """One run of the Claude CLI on a host. Its id is the run id the host knows it by.

    The discussion it was asked from is kept as its origin (ADR-378): a late
    answer returns there while that generation lives, and to Main otherwise.
    """

    __tablename__ = "devops_runs"
    __table_args__ = (
        CheckConstraint(_in("kind", DevOpsRunKind), name="ck_devops_runs_kind"),
        CheckConstraint(_in("status", DevOpsRunStatus), name="ck_devops_runs_status"),
        Index("ix_devops_runs_user_created", "user_id", "created_at"),
        Index(
            "ix_devops_runs_unsettled",
            "created_at",
            postgresql_where=sql_text("status IN ('starting', 'running')"),
        ),
        # The recovery pass reads the two lists every few seconds: each is an index
        # holding the handful of rows it is about, whatever the journal's length.
        Index(
            "ix_devops_runs_untold",
            "created_at",
            postgresql_where=sql_text("delivered_at IS NULL"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The administrator who asked.",
    )
    server: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=DevOpsRunStatus.STARTING.value
    )
    error_code: Mapped[str | None] = mapped_column(
        String(32), comment="Why it failed: the host's code, or the transport's. Never text."
    )
    session_id: Mapped[UUID | None] = mapped_column(
        comment="The CLI session, which a later run may resume."
    )
    task_encrypted: Mapped[str | None] = mapped_column(Text)
    result_encrypted: Mapped[str | None] = mapped_column(
        Text, comment="The verdict's content: report, commands, refusals. Fernet, JSON inside."
    )
    commands_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    denied_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    cli_version: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(100))
    follower_boot_id: Mapped[UUID | None] = mapped_column(
        comment="The worker boot following the run on the host; NULL once handed over."
    )
    liveness_attested: Mapped[bool] = liveness_attested_column()
    claim_token: Mapped[UUID | None] = mapped_column(
        comment="The follower's token: a settle or a release holds only while it is unchanged."
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="When the run's outcome reached the person: in its turn, or afterwards.",
    )


class DevOpsCredential(BaseModel):
    """What the Claude CLI authenticates with, set by an administrator. One row at most."""

    __tablename__ = "devops_credentials"
    __table_args__ = (
        CheckConstraint(
            f"id = '{CREDENTIAL_ROW_ID}'::uuid", name="ck_devops_credentials_singleton"
        ),
        CheckConstraint("kind IN ('oauth_token', 'api_key')", name="ck_devops_credentials_kind"),
    )

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    value_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


__all__ = [
    "CREDENTIAL_ROW_ID",
    "UNSETTLED_STATUSES",
    "DevOpsCredential",
    "DevOpsRun",
    "DevOpsRunKind",
    "DevOpsRunStatus",
]
