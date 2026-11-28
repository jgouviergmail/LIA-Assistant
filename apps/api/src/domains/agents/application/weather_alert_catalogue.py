"""The weather alerts manifests: the settings' overview read, and four confirmed acts."""

from src.domains.agents.application.operation_spec import ApplicationEmptyRead
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertPreferencesPatch,
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleDeleteRequest,
    WeatherAlertRuleUpdateRequest,
)
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)

_DRAFT_OUTPUT = [
    OutputFieldSchema(path="draft", type="object", description="Pending exact confirmation")
]
_BINDING_UNIT = "lia_weather_alerts"

WEATHER_ALERTS_READ_MANIFEST = ToolManifest(
    name="get_lia_weather_alerts_tool",
    agent="setting_agent",
    description="Read the person's weather alert settings: whether alerts are on, the official warning level notified from, the local notification hours, every rule (id, name, measure, at least/at most, threshold, now or next 24 hours, place, severity, paused or not), the maximum rule count, each measure's unit and bounds, the ready-made presets and whether a home address and a position are known. Outside the hours only a critical rule or an extreme official warning is notified. No weather is read and nothing is sent.",
    parameters=[
        ParameterSchema(
            name="query",
            type="object",
            required=False,
            description="No selector: the whole settings overview",
            schema=ApplicationEmptyRead.model_json_schema(),
        )
    ],
    outputs=[
        OutputFieldSchema(path="preferences", type="object", description="Switch, level, hours"),
        OutputFieldSchema(path="rules", type="array", description="Every rule, oldest first"),
        OutputFieldSchema(path="rules[].id", type="string", description="Owned rule id"),
        OutputFieldSchema(path="max_rules", type="integer", description="Rule count ceiling"),
        OutputFieldSchema(path="metrics", type="array", description="Units and bounds"),
    ],
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="read",
    tool_category="readonly",
    binding_unit=_BINDING_UNIT,
    initiative_eligible=False,
    semantic_keywords=[
        "my weather alerts",
        "which weather thresholds notify me",
        "are frost alerts on",
    ],
    display=DisplayMetadata(emoji="⛈️", i18n_key="get_lia_weather_alerts", category="tool"),
)

WEATHER_ALERT_PREFERENCES_UPDATE_MANIFEST = ToolManifest(
    name="update_lia_weather_alert_preferences_tool",
    agent="setting_agent",
    description="Save the weather alert switch, the official warning level notified from (off, minor, moderate, severe, extreme) or the local notification hours (0-23) directly: these reversible preferences need no confirmation. Name only the fields to change; never send null. Saving reads no weather and sends nothing.",
    parameters=[
        ParameterSchema(
            name="patch",
            type="object",
            required=True,
            description="The preferences to change",
            schema=WeatherAlertPreferencesPatch.model_json_schema(),
        )
    ],
    outputs=_DRAFT_OUTPUT,
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="draft",
    tool_category="update",
    binding_unit=_BINDING_UNIT,
    initiative_eligible=False,
    semantic_keywords=[
        "turn on weather alerts",
        "only extreme weather warnings",
        "weather alerts between 8 and 21",
    ],
    display=DisplayMetadata(
        emoji="⛈️", i18n_key="update_lia_weather_alert_preferences", category="tool"
    ),
)

WEATHER_ALERT_RULE_CREATE_MANIFEST = ToolManifest(
    name="create_lia_weather_alert_rule_tool",
    agent="setting_agent",
    description="Prepare human confirmation to create one weather alert rule: a name, a measure, gte (at least) or lte (at most), a threshold within the measure's bounds read by get_lia_weather_alerts_tool, now or next_24h, the place (all, position, home) and a severity (critical is notified even outside the notification hours). The rule count is capped. Nothing is written before approval.",
    parameters=[
        ParameterSchema(
            name="configuration",
            type="object",
            required=True,
            description="The whole rule",
            schema=WeatherAlertRuleConfiguration.model_json_schema(),
        )
    ],
    outputs=_DRAFT_OUTPUT,
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="draft",
    tool_category="create",
    binding_unit=_BINDING_UNIT,
    initiative_eligible=False,
    semantic_keywords=[
        "alert me when it freezes",
        "warn me about strong wind gusts",
        "notify me if rain is likely tomorrow",
    ],
    display=DisplayMetadata(emoji="⛈️", i18n_key="create_lia_weather_alert_rule", category="tool"),
)

WEATHER_ALERT_RULE_UPDATE_MANIFEST = ToolManifest(
    name="update_lia_weather_alert_rule_tool",
    agent="setting_agent",
    description="Prepare human confirmation to change one owned weather alert rule: name only the fields to change (enabled=false pauses it). The merged threshold must fit its measure's bounds. If the rule changes before approval, prepare a fresh confirmation. Nothing is written before approval.",
    parameters=[
        ParameterSchema(
            name="selection",
            type="object",
            required=True,
            description="Owned rule id and sparse changes",
            schema=WeatherAlertRuleUpdateRequest.model_json_schema(),
        )
    ],
    outputs=_DRAFT_OUTPUT,
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="draft",
    tool_category="update",
    binding_unit=_BINDING_UNIT,
    initiative_eligible=False,
    semantic_keywords=["pause my frost alert", "raise the wind alert threshold"],
    display=DisplayMetadata(emoji="⛈️", i18n_key="update_lia_weather_alert_rule", category="tool"),
)

WEATHER_ALERT_RULE_DELETE_MANIFEST = ToolManifest(
    name="delete_lia_weather_alert_rule_tool",
    agent="setting_agent",
    description="Prepare human confirmation to delete one owned weather alert rule. What it already notified stays in the history. If the rule changes before approval, prepare a fresh confirmation. Nothing is deleted before approval.",
    parameters=[
        ParameterSchema(
            name="selection",
            type="object",
            required=True,
            description="Owned rule id",
            schema=WeatherAlertRuleDeleteRequest.model_json_schema(),
        )
    ],
    outputs=_DRAFT_OUTPUT,
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="draft",
    tool_category="delete",
    binding_unit=_BINDING_UNIT,
    initiative_eligible=False,
    semantic_keywords=["delete my weather alert", "stop the heat alert rule"],
    display=DisplayMetadata(emoji="🗑️", i18n_key="delete_lia_weather_alert_rule", category="tool"),
)
