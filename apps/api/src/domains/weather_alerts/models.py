"""Weather alert persistence: a person's preferences, their rules, and what was notified.

- ``weather_alert_preferences``: one row per person (created at the first change),
  the switch, the authorities' level and the quiet hours.
- ``weather_alert_rules``: the thresholds a person set.
- ``weather_alert_firings``: one row per fact notified — CLAIMED before the push
  leaves (unique on the person and the fact's key, so two sweeps never notify it
  twice) and SETTLED from the delivery's explicit result (ADR-263). It is also the
  history the settings list. A rule deleted later leaves its firings (``SET NULL``):
  what was said stays said.

Enums are stored by VALUE (``values_callable``), the vocabulary the API speaks.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import (
    WEATHER_ALERT_FIRING_TITLE_MAX_LENGTH,
    WEATHER_ALERT_NAME_MAX_LENGTH,
    WEATHER_ALERTS_NOTIFY_END_HOUR_DEFAULT,
    WEATHER_ALERTS_NOTIFY_START_HOUR_DEFAULT,
)
from src.domains.weather_alerts.vocabulary import (
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
)
from src.infrastructure.database.models import Base, BaseModel, TimestampMixin


class FiringKind(StrEnum):
    """What a firing notified: a person's rule, or an authority's alert."""

    RULE = "rule"
    OFFICIAL = "official"


class FiringStatus(StrEnum):
    """Where a firing stands: claimed, then settled from the delivery's result."""

    CLAIMED = "claimed"
    DELIVERED = "delivered"
    FAILED = "failed"


def _by_value(enum: type[StrEnum], name: str, length: int = 32) -> SAEnum:
    return SAEnum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class WeatherAlertPreferences(TimestampMixin, Base):
    """A person's weather alert switch, authorities' level and quiet hours."""

    __tablename__ = "weather_alert_preferences"
    __table_args__ = (
        CheckConstraint(
            "notify_start_hour BETWEEN 0 AND 23 AND notify_end_hour BETWEEN 0 AND 23",
            name="ck_weather_alert_preferences_hours",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    official_level: Mapped[OfficialLevel] = mapped_column(
        _by_value(OfficialLevel, "weather_alert_official_level"),
        default=OfficialLevel.SEVERE,
        server_default=OfficialLevel.SEVERE.value,
        nullable=False,
    )
    notify_start_hour: Mapped[int] = mapped_column(
        Integer,
        default=WEATHER_ALERTS_NOTIFY_START_HOUR_DEFAULT,
        server_default=str(WEATHER_ALERTS_NOTIFY_START_HOUR_DEFAULT),
        nullable=False,
    )
    notify_end_hour: Mapped[int] = mapped_column(
        Integer,
        default=WEATHER_ALERTS_NOTIFY_END_HOUR_DEFAULT,
        server_default=str(WEATHER_ALERTS_NOTIFY_END_HOUR_DEFAULT),
        nullable=False,
    )


class WeatherAlertRule(BaseModel):
    """A threshold a person set on their places' weather."""

    __tablename__ = "weather_alert_rules"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(WEATHER_ALERT_NAME_MAX_LENGTH), nullable=False)
    metric: Mapped[AlertMetric] = mapped_column(
        _by_value(AlertMetric, "weather_alert_metric", 40), nullable=False
    )
    operator: Mapped[AlertOperator] = mapped_column(
        _by_value(AlertOperator, "weather_alert_operator", 8), nullable=False
    )
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    window: Mapped[AlertWindow] = mapped_column(
        _by_value(AlertWindow, "weather_alert_window", 16), nullable=False
    )
    place: Mapped[AlertPlace] = mapped_column(
        _by_value(AlertPlace, "weather_alert_place", 16), nullable=False
    )
    severity: Mapped[AlertSeverity] = mapped_column(
        _by_value(AlertSeverity, "weather_alert_severity", 16), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )


class WeatherAlertFiring(BaseModel):
    """One fact notified to a person, claimed before the push and settled after it."""

    __tablename__ = "weather_alert_firings"
    __table_args__ = (
        UniqueConstraint("user_id", "dedup_key", name="uq_weather_alert_firings_user_key"),
        Index("ix_weather_alert_firings_user_claimed", "user_id", "claimed_at"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    rule_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("weather_alert_rules.id", ondelete="SET NULL"), nullable=True, index=True
    )
    kind: Mapped[FiringKind] = mapped_column(
        _by_value(FiringKind, "weather_alert_firing_kind", 16), nullable=False
    )
    dedup_key: Mapped[str] = mapped_column(String(255), nullable=False)
    place: Mapped[AlertPlace] = mapped_column(
        _by_value(AlertPlace, "weather_alert_firing_place", 16), nullable=False
    )
    #: A rule's severity, or the authority's level (``extreme``…``minor``, ``unknown``).
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    #: The rule's name, or the authority's title, as they were when notified.
    title: Mapped[str] = mapped_column(
        String(WEATHER_ALERT_FIRING_TITLE_MAX_LENGTH), nullable=False
    )
    metric: Mapped[AlertMetric | None] = mapped_column(
        _by_value(AlertMetric, "weather_alert_firing_metric", 40), nullable=True
    )
    operator: Mapped[AlertOperator | None] = mapped_column(
        _by_value(AlertOperator, "weather_alert_firing_operator", 8), nullable=True
    )
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed: Mapped[float | None] = mapped_column(Float, nullable=True)
    #: The instant the rule is met, or the authority's alert starts.
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[FiringStatus] = mapped_column(
        _by_value(FiringStatus, "weather_alert_firing_status", 16),
        default=FiringStatus.CLAIMED,
        server_default=FiringStatus.CLAIMED.value,
        nullable=False,
    )
    claimed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
