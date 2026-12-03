"""Provider occurrence identity is complete, shared, and refuses widening an act."""

from types import SimpleNamespace

import pytest
import vobject

from src.domains.connectors.clients import calendar_targets
from src.domains.connectors.clients.event_recurrence import (
    RecurrenceNotHeldError,
    require_safe_series_edit,
)
from src.domains.connectors.clients.normalizers.calendar_normalizer import normalize_vevent
from src.domains.connectors.models import CONNECTOR_FUNCTIONAL_CATEGORIES, ConnectorType
from src.domains.workbench.features import PROVIDER_FEATURES, WorkbenchFeature
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "line",
    ["RDATE:20270105T090000Z", "EXDATE;TZID=Europe/Berlin:20270105T090000", "EXRULE:FREQ=WEEKLY"],
)
def test_native_fixed_dates_refuse_schedule_changes_but_allow_other_series_edits(line: str) -> None:
    event = {"recurrence": ["RRULE:FREQ=DAILY", line]}
    require_safe_series_edit(event, changes_schedule=False)
    with pytest.raises(RecurrenceNotHeldError):
        require_safe_series_edit(event, changes_schedule=True)


@pytest.mark.parametrize(
    "event", [{}, {"recurrence": ["RRULE:FREQ=DAILY"]}, {"recurrence_pattern": {"type": "daily"}}]
)
def test_native_master_only_rules_keep_schedule_editing(event: dict[str, object]) -> None:
    require_safe_series_edit(event, changes_schedule=True)


@pytest.mark.parametrize(
    "recurrence",
    [
        "RDATE:20270105T090000Z,20270106T090000Z\r\n",
        "EXDATE:20270105T090000Z\r\n",
        "RRULE:FREQ=YEARLY;BYSECOND=" + ",".join(["1"] * 600) + "\r\n",
    ],
)
def test_caldav_recurrence_identity_survives_missing_or_bounded_rule_text(recurrence: str) -> None:
    resource = SimpleNamespace(
        vobject_instance=vobject.readOne(
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:series\r\n"
            "DTSTART:20270104T090000Z\r\nDTEND:20270104T100000Z\r\n"
            + recurrence
            + "END:VEVENT\r\nEND:VCALENDAR\r\n"
        ),
        url="https://calendar.example.test/a/event.ics",
    )
    normalized = normalize_vevent(resource)
    with pytest.raises(RecurrenceNotHeldError):
        calendar_targets.require_safe_event_target(ConnectorType.APPLE_CALENDAR, normalized, None)
    calendar_targets.require_safe_event_target(ConnectorType.APPLE_CALENDAR, normalized, "series")


@pytest.mark.parametrize("provider", sorted(CONNECTOR_FUNCTIONAL_CATEGORIES["calendar"]))
def test_workbench_offer_uses_the_same_occurrence_identity(provider: ConnectorType) -> None:
    assert (
        WorkbenchFeature.OCCURRENCE_EDIT in PROVIDER_FEATURES[provider]
    ) is calendar_targets.OCCURRENCE_IDS[provider]


def test_an_undeclared_calendar_provider_stops_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar_targets, "OCCURRENCE_IDS", {ConnectorType.APPLE_CALENDAR: False})
    with pytest.raises(StartupCompletenessError):
        calendar_targets.assert_calendar_target_completeness()


@pytest.mark.parametrize("provider", sorted(CONNECTOR_FUNCTIONAL_CATEGORIES["calendar"]))
@pytest.mark.parametrize(
    "payload", [{"recurrence": ["RRULE:FREQ=DAILY"]}, {"recurrence_pattern": {"type": "daily"}}]
)
def test_a_master_requires_explicit_series_scope(
    provider: ConnectorType, payload: dict[str, object]
) -> None:
    with pytest.raises(RecurrenceNotHeldError):
        calendar_targets.require_safe_event_target(provider, payload, None)
    calendar_targets.require_safe_event_target(provider, payload, "series")


@pytest.mark.parametrize("scope", ["all", "SERIES", "", False, [], {}])
def test_unreadable_scope_is_never_assumed(scope: object) -> None:
    with pytest.raises(RecurrenceNotHeldError):
        calendar_targets.require_safe_event_target(ConnectorType.GOOGLE_CALENDAR, {}, scope)
