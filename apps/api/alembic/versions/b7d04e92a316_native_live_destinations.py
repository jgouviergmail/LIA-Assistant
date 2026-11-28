"""Share native Live ownership across ordinary and private training destinations.

Revision ID: b7d04e92a316
Revises: a6f90c31d852
"""

import sqlalchemy as sa
from alembic import op

revision: str = "b7d04e92a316"
down_revision: str | None = "a6f90c31d852"
branch_labels: str | None = None
depends_on: str | None = None


def _work_fk(target: str) -> None:
    """Replace the one activity FK using its actual deployed constraint name."""
    keys = sa.inspect(op.get_bind()).get_foreign_keys("conversation_reservation_work")
    activity = [key for key in keys if "activity_id" in key["constrained_columns"]]
    if len(activity) != 1 or activity[0]["name"] is None:
        raise RuntimeError("Expected one native Live work parent")
    op.drop_constraint(activity[0]["name"], "conversation_reservation_work", type_="foreignkey")
    op.create_foreign_key(
        "fk_live_work_parent",
        "conversation_reservation_work",
        target,
        ["activity_id", "user_id"] if target == "live_reservations" else ["activity_id"],
        ["id", "user_id"] if target == "live_reservations" else ["id"],
        ondelete="CASCADE",
    )


def upgrade() -> None:
    """Backfill explicitly ordinary bindings and keep one worker contribution ledger."""
    op.create_table(
        "live_reservations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("ordinary_execution_id", sa.Uuid(), unique=True),
        sa.Column("feature", sa.String(32)),
        sa.Column("attempt_id", sa.Uuid()),
        sa.Column("attempt_revision", sa.BigInteger()),
        sa.Column("generation", sa.BigInteger()),
        sa.Column("capability_revision", sa.BigInteger()),
        sa.Column("source_revision", sa.BigInteger()),
        sa.Column("live_capability_revision", sa.BigInteger()),
        sa.Column("phase", sa.String(10), nullable=False),
        sa.Column("fence", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("owner_token", sa.Uuid(), nullable=False),
        sa.Column("worker_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.String(255), nullable=False),
        sa.Column("stream_id", sa.String(255), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("capacity_held", sa.Boolean(), nullable=False),
        sa.Column("capacity_release_pending", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("id", "user_id", name="uq_live_owner"),
        sa.CheckConstraint(
            "phase IN ('running','draining','recovering','closed')", name="live_reservation_phase"
        ),
        sa.CheckConstraint(
            "(ordinary_execution_id IS NOT NULL AND feature IS NULL AND attempt_id IS NULL "
            "AND attempt_revision IS NULL AND generation IS NULL AND capability_revision IS NULL AND source_revision IS NULL AND live_capability_revision IS NULL) OR "
            "(ordinary_execution_id IS NULL AND feature IS NOT NULL AND attempt_id IS NOT NULL "
            "AND attempt_revision IS NOT NULL AND attempt_revision >= 0 "
            "AND generation IS NOT NULL AND generation > 0 AND capability_revision IS NOT NULL AND live_capability_revision IS NOT NULL)",
            name="ck_live_destination",
        ),
        sa.CheckConstraint("fence > 0", name="ck_live_fence"),
        sa.CheckConstraint(
            "(phase = 'closed') = (closed_at IS NOT NULL)", name="ck_live_closed_at"
        ),
        sa.CheckConstraint(
            "(NOT capacity_release_pending OR capacity_held) AND (phase <> 'closed' OR NOT capacity_held)",
            name="ck_live_capacity",
        ),
    )
    op.create_index(
        "uq_live_reservation_active_owner",
        "live_reservations",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase <> 'closed'"),
    )
    op.create_index(
        "uq_live_reservation_owner_stream",
        "live_reservations",
        ["user_id", "stream_id"],
        unique=True,
    )
    op.execute(
        sa.text(
            "INSERT INTO live_reservations (id,created_at,updated_at,user_id,ordinary_execution_id,"
            "phase,fence,owner_token,worker_id,run_id,stream_id,closed_at,capacity_held,capacity_release_pending) "
            "SELECT id,created_at,updated_at,user_id,id,phase,fence,owner_token,worker_id,run_id,stream_id,closed_at,phase <> 'closed',false "
            "FROM conversation_executions WHERE kind = 'live'"
        )
    )
    op.execute(
        sa.text(
            "SELECT setval(pg_get_serial_sequence('live_reservations','fence'), "
            "GREATEST(COALESCE((SELECT max(fence) FROM live_reservations),0),1), "
            "EXISTS(SELECT 1 FROM live_reservations))"
        )
    )
    op.add_column("conversation_reservation_work", sa.Column("user_id", sa.Uuid()))
    op.execute(
        sa.text(
            "UPDATE conversation_reservation_work w SET user_id=r.user_id FROM live_reservations r WHERE r.id=w.activity_id"
        )
    )
    op.alter_column("conversation_reservation_work", "user_id", nullable=False)
    _work_fk("live_reservations")
    op.create_table(
        "conversation_reservation_recaps",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "work_id",
            sa.Uuid(),
            sa.ForeignKey("conversation_reservation_work.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "execution_id",
            sa.Uuid(),
            sa.ForeignKey("conversation_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_conversation_reservation_recaps_execution_id",
        "conversation_reservation_recaps",
        ["execution_id"],
    )
    op.execute(
        sa.text(
            "INSERT INTO conversation_reservation_recaps (id,created_at,updated_at,work_id,execution_id,content_encrypted) "
            "SELECT id,created_at,updated_at,id,activity_id,standby_recap FROM conversation_reservation_work "
            "WHERE standby_recap IS NOT NULL"
        )
    )
    op.drop_constraint(
        "ck_conversation_reservation_work_standby_recap",
        "conversation_reservation_work",
        type_="check",
    )
    op.drop_column("conversation_reservation_work", "standby_recap")
    op.create_check_constraint(
        "ck_conversation_reservation_work_standby_recap",
        "conversation_reservation_work",
        "NOT standby_relay_settled OR purpose = 'relay'",
    )
    op.add_column(
        "training_attempts",
        sa.Column("modality", sa.String(16), nullable=False, server_default="written"),
    )
    op.add_column(
        "training_attempts",
        sa.Column("live_generation", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column("training_attempts", sa.Column("live_revision", sa.BigInteger()))
    op.alter_column("training_attempts", "modality", server_default=None)
    op.alter_column("training_attempts", "live_generation", server_default=None)
    op.create_check_constraint(
        "ck_training_modality", "training_attempts", "modality IN ('written','live')"
    )
    op.create_check_constraint(
        "ck_training_live_generation",
        "training_attempts",
        "live_generation >= 0 AND (live_revision IS NULL OR live_revision > 0)",
    )


def downgrade() -> None:
    """Refuse unresolved native work before returning to conversation-only ownership."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM live_reservations WHERE phase <> 'closed') OR "
            "EXISTS(SELECT 1 FROM conversation_reservation_work WHERE phase <> 'closed') OR "
            "EXISTS(SELECT 1 FROM conversation_executions WHERE kind = 'live' AND phase <> 'closed')"
        )
    ):
        raise RuntimeError("Drain every native Live reservation before downgrade")
    op.drop_constraint(
        "ck_conversation_reservation_work_standby_recap",
        "conversation_reservation_work",
        type_="check",
    )
    op.add_column("conversation_reservation_work", sa.Column("standby_recap", sa.Text()))
    op.execute(
        sa.text(
            "UPDATE conversation_reservation_work w SET standby_recap=r.content_encrypted "
            "FROM conversation_reservation_recaps r WHERE r.work_id=w.id"
        )
    )
    op.create_check_constraint(
        "ck_conversation_reservation_work_standby_recap",
        "conversation_reservation_work",
        "(NOT standby_relay_settled OR purpose = 'relay') AND (standby_recap IS NULL OR standby_relay_settled)",
    )
    op.drop_table("conversation_reservation_recaps")
    # Closed training work has no ordinary parent in the older schema.
    op.execute(
        sa.text(
            "DELETE FROM conversation_reservation_work WHERE activity_id IN "
            "(SELECT id FROM live_reservations WHERE ordinary_execution_id IS NULL)"
        )
    )
    _work_fk("conversation_executions")
    op.drop_column("conversation_reservation_work", "user_id")
    op.drop_table("live_reservations")
    op.drop_constraint("ck_training_modality", "training_attempts", type_="check")
    op.drop_constraint("ck_training_live_generation", "training_attempts", type_="check")
    op.drop_column("training_attempts", "live_revision")
    op.drop_column("training_attempts", "live_generation")
    op.drop_column("training_attempts", "modality")
