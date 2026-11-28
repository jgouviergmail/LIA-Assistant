"""Request and response contracts of the weather alerts API.

A threshold is checked against its measure's bounds (``vocabulary.METRIC_SPECS``),
the very table the overview publishes, so the form can never send a value the
validator refuses without having read the bound first (ADR-184).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.constants import WEATHER_ALERT_NAME_MAX_LENGTH
from src.domains.weather_alerts.models import FiringKind, FiringStatus
from src.domains.weather_alerts.vocabulary import (
    METRIC_SPECS,
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
    threshold_within_bounds,
)


def _clean_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise ValueError("a rule needs a name")
    return name


def _check_bounds(metric: AlertMetric, threshold: float) -> None:
    if not threshold_within_bounds(metric, threshold):
        spec = METRIC_SPECS[metric]
        raise ValueError(
            f"threshold for {metric.value} must lie within [{spec.minimum}, {spec.maximum}]"
        )


class WeatherAlertRuleCreate(BaseModel):
    """A new rule."""

    name: str = Field(
        min_length=1, max_length=WEATHER_ALERT_NAME_MAX_LENGTH, description="The rule's name."
    )
    metric: AlertMetric = Field(description="The measure watched.")
    operator: AlertOperator = Field(description="At least (gte) or at most (lte).")
    threshold: float = Field(description="The threshold, within the measure's bounds.")
    window: AlertWindow = Field(description="Now, or any forecast hour of the next 24 hours.")
    place: AlertPlace = Field(description="The places watched: position, home, or both (all).")
    severity: AlertSeverity = Field(description="Info, warning, or critical (passes quiet hours).")
    enabled: bool = Field(default=True, description="Whether the rule is evaluated.")

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _clean_name(value)

    @model_validator(mode="after")
    def _threshold_within_bounds(self) -> WeatherAlertRuleCreate:
        _check_bounds(self.metric, self.threshold)
        return self


class WeatherAlertRuleUpdate(BaseModel):
    """A partial change of a rule; the merged result is checked against the bounds."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=WEATHER_ALERT_NAME_MAX_LENGTH,
        description="The rule's name.",
    )
    metric: AlertMetric | None = Field(default=None, description="The measure watched.")
    operator: AlertOperator | None = Field(default=None, description="At least or at most.")
    threshold: float | None = Field(default=None, description="The threshold.")
    window: AlertWindow | None = Field(default=None, description="Now, or the next 24 hours.")
    place: AlertPlace | None = Field(default=None, description="The places watched.")
    severity: AlertSeverity | None = Field(default=None, description="The rule's severity.")
    enabled: bool | None = Field(default=None, description="Whether the rule is evaluated.")

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_name(value)


class WeatherAlertRuleResponse(BaseModel):
    """A stored rule."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="The rule's id.")
    name: str = Field(description="The rule's name.")
    metric: AlertMetric = Field(description="The measure watched.")
    operator: AlertOperator = Field(description="At least or at most.")
    threshold: float = Field(description="The threshold.")
    window: AlertWindow = Field(description="Now, or the next 24 hours.")
    place: AlertPlace = Field(description="The places watched.")
    severity: AlertSeverity = Field(description="The rule's severity.")
    enabled: bool = Field(description="Whether the rule is evaluated.")
    created_at: datetime = Field(description="When the rule was created.")
    updated_at: datetime = Field(description="When the rule last changed.")


class WeatherAlertPreferencesResponse(BaseModel):
    """A person's switch, authorities' level and quiet hours."""

    model_config = ConfigDict(from_attributes=True)

    enabled: bool = Field(description="Whether the person receives weather alerts.")
    official_level: OfficialLevel = Field(
        description="From which level the authorities' alerts are notified (off: never)."
    )
    notify_start_hour: int = Field(ge=0, le=23, description="First hour notifications arrive.")
    notify_end_hour: int = Field(ge=0, le=23, description="Hour notifications stop arriving.")


class WeatherAlertPreferencesUpdate(BaseModel):
    """A partial change of the preferences."""

    enabled: bool | None = Field(default=None, description="Turn the alerts on or off.")
    official_level: OfficialLevel | None = Field(
        default=None, description="The authorities' level notified from."
    )
    notify_start_hour: int | None = Field(
        default=None, ge=0, le=23, description="First hour notifications arrive."
    )
    notify_end_hour: int | None = Field(
        default=None, ge=0, le=23, description="Hour notifications stop arriving."
    )


class MetricSpecResponse(BaseModel):
    """A measure's unit and threshold bounds, as the form must read them."""

    metric: AlertMetric = Field(description="The measure.")
    unit: str = Field(description="The unit read (°C, %, km/h; empty for the UV index).")
    minimum: float = Field(description="The lowest threshold accepted.")
    maximum: float = Field(description="The highest threshold accepted.")
    step: float = Field(description="The form's step.")


class PresetResponse(BaseModel):
    """A ready-made rule; its name is the reader's, from its key."""

    key: str = Field(description="The preset's key (its name is translated client-side).")
    metric: AlertMetric = Field(description="The measure watched.")
    operator: AlertOperator = Field(description="At least or at most.")
    threshold: float = Field(description="The threshold.")
    window: AlertWindow = Field(description="Now, or the next 24 hours.")
    severity: AlertSeverity = Field(description="The preset's severity.")


class PlaceAvailability(StrEnum):
    """Whether a person's place can be read: they gave it, or not."""

    KNOWN = "known"
    UNKNOWN = "unknown"


class WeatherAlertsOverviewResponse(BaseModel):
    """Everything the settings section shows, in one read."""

    preferences: WeatherAlertPreferencesResponse = Field(description="The preferences.")
    rules: list[WeatherAlertRuleResponse] = Field(description="The rules, oldest first.")
    max_rules: int = Field(description="How many rules one person keeps.")
    name_max_length: int = Field(description="How long a rule's name may be.")
    metrics: list[MetricSpecResponse] = Field(description="Every measure's bounds.")
    presets: list[PresetResponse] = Field(description="The ready-made rules.")
    position: PlaceAvailability = Field(description="Whether a last known position exists.")
    home: PlaceAvailability = Field(description="Whether a home address exists.")


class WeatherAlertFiringResponse(BaseModel):
    """A fact notified (the history)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="The firing's id.")
    kind: FiringKind = Field(description="A rule, or an authority's alert.")
    rule_id: UUID | None = Field(description="The rule, while it exists.")
    title: str = Field(description="The rule's name or the authority's title, as notified.")
    severity: str = Field(description="The rule's severity or the authority's level.")
    place: AlertPlace = Field(description="The place whose weather it concerned.")
    metric: AlertMetric | None = Field(description="The measure, for a rule.")
    operator: AlertOperator | None = Field(description="The comparison, for a rule.")
    threshold: float | None = Field(description="The threshold, for a rule.")
    observed: float | None = Field(description="The value that met it, for a rule.")
    unit: str | None = Field(None, description="Unit of the observed value and threshold.")
    event_at: datetime = Field(description="When it is met, or when the alert starts.")
    status: FiringStatus = Field(description="Claimed, delivered, or failed.")
    claimed_at: datetime = Field(description="When it was notified.")

    @model_validator(mode="after")
    def _published_unit(self) -> WeatherAlertFiringResponse:
        self.unit = METRIC_SPECS[self.metric].unit if self.metric is not None else None
        return self


class WeatherAlertFiringPage(BaseModel):
    """A page of the history and its exact total (ADR-185)."""

    items: list[WeatherAlertFiringResponse] = Field(description="The requested page.")
    total: int = Field(description="Exact total of owned firings matching the search.")
    as_of: datetime | None = Field(None, description="Upper creation instant for paging.")


class PreviewPlaceState(StrEnum):
    """What a preview could read of a place."""

    READ = "read"
    NOT_REQUESTED = "not_requested"
    NOT_COVERED = "not_covered"
    INCOMPLETE = "incomplete"
    NO_PLACE = "no_place"
    UNAVAILABLE = "unavailable"


class PreviewTrigger(BaseModel):
    """What would be notified now (nothing is sent by a preview)."""

    kind: FiringKind = Field(description="A rule, or an authority's alert.")
    rule_id: UUID | None = Field(description="The rule met.")
    title: str = Field(description="The rule's name or the authority's title.")
    severity: str = Field(description="The rule's severity or the authority's level.")
    place: AlertPlace = Field(description="The place concerned.")
    metric: AlertMetric | None = Field(description="The measure, for a rule.")
    operator: AlertOperator | None = Field(description="The comparison, for a rule.")
    threshold: float | None = Field(description="The threshold, for a rule.")
    observed: float | None = Field(description="The value that meets it, for a rule.")
    event_at: datetime = Field(description="When it is met, or when the alert starts.")
    quiet_hours_pass: bool = Field(description="Whether it would arrive inside the quiet hours.")


class WeatherAlertPreviewResponse(BaseModel):
    """The rules and alerts the places' weather meets now; nothing is notified."""

    triggers: list[PreviewTrigger] = Field(description="What would be notified now.")
    position: PreviewPlaceState = Field(description="What could be read at the position.")
    home: PreviewPlaceState = Field(description="What could be read at home.")
