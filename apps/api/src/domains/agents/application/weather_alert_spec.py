"""The assistant's weather alerts: one read and four confirmed acts on the settings' records."""

from src.domains.agents.application.operation_spec import (
    ApplicationEmptyRead,
    ApplicationOperationSpec,
    OperationKind,
)
from src.domains.agents.application.outcomes import ApplicationExecutionOutcome
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertPreferencesPatch,
    WeatherAlertRuleCreatePatch,
    WeatherAlertRuleDeletePatch,
    WeatherAlertRuleUpdatePatch,
)
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.weather_alerts.schemas import WeatherAlertsOverviewResponse

_SECTIONS = ("weather-alerts",)
_CAPABILITIES = (PlatformCapability.WEATHER_ALERTS,)

WEATHER_ALERTS_READ_OPERATION = ApplicationOperationSpec(
    operation_id="weather_alerts.read",
    tool_name="get_lia_weather_alerts_tool",
    sections=_SECTIONS,
    input_model=ApplicationEmptyRead,
    output_model=WeatherAlertsOverviewResponse,
    kind=OperationKind.READ,
    required_capabilities=_CAPABILITIES,
)
WEATHER_ALERT_PREFERENCES_UPDATE_OPERATION = ApplicationOperationSpec(
    operation_id="weather_alert_preferences.update",
    tool_name="update_lia_weather_alert_preferences_tool",
    sections=_SECTIONS,
    input_model=WeatherAlertPreferencesPatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)
WEATHER_ALERT_RULE_CREATE_OPERATION = ApplicationOperationSpec(
    operation_id="weather_alert_rule.create",
    tool_name="create_lia_weather_alert_rule_tool",
    sections=_SECTIONS,
    input_model=WeatherAlertRuleCreatePatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)
WEATHER_ALERT_RULE_UPDATE_OPERATION = ApplicationOperationSpec(
    operation_id="weather_alert_rule.update",
    tool_name="update_lia_weather_alert_rule_tool",
    sections=_SECTIONS,
    input_model=WeatherAlertRuleUpdatePatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)
WEATHER_ALERT_RULE_DELETE_OPERATION = ApplicationOperationSpec(
    operation_id="weather_alert_rule.delete",
    tool_name="delete_lia_weather_alert_rule_tool",
    sections=_SECTIONS,
    input_model=WeatherAlertRuleDeletePatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)
