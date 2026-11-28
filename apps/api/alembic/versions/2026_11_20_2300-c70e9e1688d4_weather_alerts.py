"""Weather alerts: a person's preferences, rules and notified facts.

Revision ID: c70e9e1688d4
Revises: 1e76e2554a04
Create Date: 2026-11-20 23:00:00.000000

Three tables, all owned by the person (``ON DELETE CASCADE``): the preferences
(one row, created at the first change), the rules, and the firings — one row per
fact notified, unique on the person and the fact's key, the claim a sweep takes
before a push leaves (ADR-263). A rule deleted later leaves its firings
(``SET NULL``). Enums are stored by value, as the API speaks them.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c70e9e1688d4"
down_revision: str | None = "1e76e2554a04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_METRICS = (
    "temperature",
    "precipitation_probability",
    "wind_speed",
    "wind_gust",
    "uv_index",
    "humidity",
    "thunderstorm_probability",
    "cloud_cover",
)


def _enum(name: str, values: Sequence[str], length: int) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=length)


def _timestamps() -> list[sa.Column[object]]:
    """``TimestampMixin``: written by the application, no server default."""
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "weather_alert_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "official_level",
            _enum(
                "weather_alert_official_level",
                ("off", "minor", "moderate", "severe", "extreme"),
                32,
            ),
            server_default="severe",
            nullable=False,
        ),
        sa.Column("notify_start_hour", sa.Integer(), server_default="7", nullable=False),
        sa.Column("notify_end_hour", sa.Integer(), server_default="22", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "notify_start_hour BETWEEN 0 AND 23 AND notify_end_hour BETWEEN 0 AND 23",
            name="ck_weather_alert_preferences_hours",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "weather_alert_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("metric", _enum("weather_alert_metric", _METRICS, 40), nullable=False),
        sa.Column("operator", _enum("weather_alert_operator", ("gte", "lte"), 8), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("window", _enum("weather_alert_window", ("now", "next_24h"), 16), nullable=False),
        sa.Column(
            "place",
            _enum("weather_alert_place", ("all", "position", "home"), 16),
            nullable=False,
        ),
        sa.Column(
            "severity",
            _enum("weather_alert_severity", ("info", "warning", "critical"), 16),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_weather_alert_rules_user_id", "weather_alert_rules", ["user_id"])
    op.create_table(
        "weather_alert_firings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rule_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "kind", _enum("weather_alert_firing_kind", ("rule", "official"), 16), nullable=False
        ),
        sa.Column("dedup_key", sa.String(length=255), nullable=False),
        sa.Column(
            "place",
            _enum("weather_alert_firing_place", ("all", "position", "home"), 16),
            nullable=False,
        ),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("metric", _enum("weather_alert_firing_metric", _METRICS, 40), nullable=True),
        sa.Column(
            "operator", _enum("weather_alert_firing_operator", ("gte", "lte"), 8), nullable=True
        ),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("observed", sa.Float(), nullable=True),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            _enum("weather_alert_firing_status", ("claimed", "delivered", "failed"), 16),
            server_default="claimed",
            nullable=False,
        ),
        sa.Column(
            "claimed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rule_id"], ["weather_alert_rules.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "dedup_key", name="uq_weather_alert_firings_user_key"),
    )
    op.create_index("ix_weather_alert_firings_rule_id", "weather_alert_firings", ["rule_id"])
    op.create_index(
        "ix_weather_alert_firings_user_claimed",
        "weather_alert_firings",
        ["user_id", "claimed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_weather_alert_firings_user_claimed", table_name="weather_alert_firings")
    op.drop_index("ix_weather_alert_firings_rule_id", table_name="weather_alert_firings")
    op.drop_table("weather_alert_firings")
    op.drop_index("ix_weather_alert_rules_user_id", table_name="weather_alert_rules")
    op.drop_table("weather_alert_rules")
    op.drop_table("weather_alert_preferences")
