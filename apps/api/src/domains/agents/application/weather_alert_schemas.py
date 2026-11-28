"""The assistant's weather alerts: strict inputs and exact before/after snapshots.

A rule the assistant proposes is validated by the very contract the settings send
(``WeatherAlertRuleCreate``: the name cleaned, the threshold within its measure's
published bounds), so a confirmation never shows a rule the server would refuse.
A snapshot carries the rule's ``updated_at``: execution compares the row it locks
with the snapshot the person approved, and any change in between is a conflict.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from src.core.constants import WEATHER_ALERT_NAME_MAX_LENGTH
from src.domains.weather_alerts.models import WeatherAlertRule
from src.domains.weather_alerts.schemas import WeatherAlertRuleCreate
from src.domains.weather_alerts.vocabulary import (
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
)

#: The preference fields a draft names, each mapped to the service's own field.
PREFERENCE_FIELDS: dict[str, str] = {
    "weather_alerts_enabled": "enabled",
    "weather_alerts_official_level": "official_level",
    "weather_alerts_notify_start_hour": "notify_start_hour",
    "weather_alerts_notify_end_hour": "notify_end_hour",
}


class WeatherAlertField(StrEnum):
    """The keys a weather alert act names in its UI invalidation hint."""

    ENABLED = "weather_alerts_enabled"
    OFFICIAL_LEVEL = "weather_alerts_official_level"
    NOTIFY_START_HOUR = "weather_alerts_notify_start_hour"
    NOTIFY_END_HOUR = "weather_alerts_notify_end_hour"
    RULE_CREATE = "weather_alert_rule_to_create"
    RULE_UPDATE = "weather_alert_rule"
    RULE_DELETE = "weather_alert_rule_to_delete"


def _explicit(model: BaseModel, subject: str) -> None:
    """A sparse change names at least one field and never sets one to null."""
    if not model.model_fields_set:
        raise ValueError(f"Name at least one {subject}")
    if any(getattr(model, name) is None for name in model.model_fields_set):
        raise ValueError(f"A confirmed {subject} requires explicit non-null values")


class WeatherAlertRuleConfiguration(WeatherAlertRuleCreate):
    """A rule's whole configuration, as the settings would send it."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class WeatherAlertRuleSnapshot(WeatherAlertRuleConfiguration):
    """A stored rule as the person saw it when approving."""

    id: UUID = Field(description="The rule's id.")
    updated_at: datetime = Field(description="When the rule last changed.")

    @classmethod
    def of(cls, row: WeatherAlertRule) -> WeatherAlertRuleSnapshot:
        """The snapshot of a stored rule."""
        return cls.model_validate(
            {
                "id": row.id,
                "name": row.name,
                "metric": row.metric,
                "operator": row.operator,
                "threshold": row.threshold,
                "window": row.window,
                "place": row.place,
                "severity": row.severity,
                "enabled": row.enabled,
                "updated_at": row.updated_at,
            }
        )

    @property
    def configuration(self) -> WeatherAlertRuleConfiguration:
        """The configuration alone (what the settings would send)."""
        return WeatherAlertRuleConfiguration.model_validate(
            self.model_dump(exclude={"id", "updated_at"})
        )


class WeatherAlertRuleCreation(BaseModel):
    """A rule to create, under the confirmed command's identity."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    id: UUID = Field(description="The new rule's id (the command's own).")
    configuration: WeatherAlertRuleConfiguration


class WeatherAlertRuleCreatePatch(BaseModel):
    """What a creation draft approves."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    weather_alert_rule_to_create: WeatherAlertRuleCreation


class WeatherAlertRuleChanges(BaseModel):
    """A sparse change of a rule; the merged rule is checked against the bounds."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str | None = Field(
        default=None, min_length=1, max_length=WEATHER_ALERT_NAME_MAX_LENGTH, description="Name."
    )
    metric: AlertMetric | None = Field(default=None, description="The measure watched.")
    operator: AlertOperator | None = Field(default=None, description="gte (at least) or lte.")
    threshold: float | None = Field(default=None, description="Within the measure's bounds.")
    window: AlertWindow | None = Field(default=None, description="now or next_24h.")
    place: AlertPlace | None = Field(default=None, description="all, position or home.")
    severity: AlertSeverity | None = Field(default=None, description="critical passes quiet hours.")
    enabled: StrictBool | None = Field(default=None, description="false pauses the rule.")

    @model_validator(mode="after")
    def _explicit_change(self) -> Self:
        _explicit(self, "rule change")
        return self


class WeatherAlertRuleUpdateRequest(BaseModel):
    """The tool's input: one owned rule and its sparse change."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    rule_id: UUID = Field(description="An owned rule id from get_lia_weather_alerts_tool.")
    changes: WeatherAlertRuleChanges


class WeatherAlertRuleUpdatePatch(BaseModel):
    """What an update draft approves: the rule as it will read."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    weather_alert_rule: WeatherAlertRuleSnapshot


class WeatherAlertRuleDeleteRequest(BaseModel):
    """The tool's input: one owned rule."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    rule_id: UUID = Field(description="An owned rule id from get_lia_weather_alerts_tool.")


class WeatherAlertRuleDeletePatch(BaseModel):
    """What a deletion draft approves: the rule as it reads now."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    weather_alert_rule_to_delete: WeatherAlertRuleSnapshot


class WeatherAlertPreferencesPatch(BaseModel):
    """A sparse change of the switch, the authorities' level and the quiet hours."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    weather_alerts_enabled: StrictBool | None = Field(
        default=None, description="Turn the person's weather alerts on or off."
    )
    weather_alerts_official_level: OfficialLevel | None = Field(
        default=None, description="Authorities' alerts notified from this level (off: never)."
    )
    weather_alerts_notify_start_hour: StrictInt | None = Field(
        default=None, ge=0, le=23, description="First local hour notifications arrive."
    )
    weather_alerts_notify_end_hour: StrictInt | None = Field(
        default=None, ge=0, le=23, description="Local hour notifications stop arriving."
    )

    @model_validator(mode="after")
    def _explicit_change(self) -> Self:
        _explicit(self, "weather alert preference")
        return self

    def service_changes(self) -> dict[str, object]:
        """The change in the service's own field names."""
        return {
            PREFERENCE_FIELDS[name]: value
            for name, value in self.model_dump(mode="json", exclude_unset=True).items()
        }
