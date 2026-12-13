"""
Catalogue manifests for Weather tools (the instance's Google Weather).
Optimized for orchestration efficiency.
"""

from src.core.config import settings
from src.core.constants import (
    WEATHER_HOURLY_DEFAULT_WINDOW_HOURS,
    WEATHER_HOURLY_FINE_MAX_HOURS,
    WEATHER_HOURLY_WINDOW_MAX_HOURS,
)
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    RESULT_COLLECTION,
)
from src.domains.agents.weather._catalogue_parameters import _LOC_PARAM
from src.domains.agents.weather._catalogue_parameters import (
    LOCATION_DESCRIPTION as LOCATION_DESCRIPTION,
)

# ============================================================================
# Shared Parameters
# ============================================================================
#: The units the weather tools serve (ADR-310): one vocabulary published by the
#: manifest and the tools' schemas, and read by the tools themselves — any other
#: value is refused, never sent to a provider that would answer in Kelvin.
WEATHER_UNITS: tuple[str, ...] = ("metric", "imperial")
UNITS_DESCRIPTION = "'metric' (Celsius, default) or 'imperial' (Fahrenheit)."
_UNIT_PARAM = ParameterSchema(
    name="units",
    type="string",
    required=False,
    description=UNITS_DESCRIPTION,
    semantic_type="unit_system",
    constraints=[ParameterConstraint(kind="enum", value=list(WEATHER_UNITS))],
)
#: The one wording of the forecast tools' ``date`` contract (ADR-310), read by the
#: planner through this manifest AND by the ReAct loop through the tools' own
#: schemas (``tools/weather_tools.py``). Two wordings had drifted: the ReAct schema
#: offered « 'demain', 'après-demain', 'dans 2 jours' », words the implementation
#: never read, and « demain » came back as today's forecast (2026-09-23).
FORECAST_DATE_DESCRIPTION = (
    "Target date: an ISO date (YYYY-MM-DD) or an ISO datetime — for weather at a "
    "CALENDAR EVENT, the event's start_datetime. Resolve a relative expression "
    "yourself from the current date before passing it."
)
_DATE_PARAM = ParameterSchema(
    name="date",
    type="string",
    required=False,
    description=FORECAST_DATE_DESCRIPTION,
    semantic_type="event_start_datetime",  # Cross-domain: weather for a calendar event
)
#: ONE text for the planner's manifest and the ReAct ``@tool`` schema (ADR-310);
#: the bound it states is the one ``forecast_window_days`` enforces (ADR-184).
FORECAST_DAYS_DESCRIPTION = (
    "Number of consecutive days to return, starting at 'date' (today when 'date' is "
    f"omitted), from 1 to {settings.weather_forecast_max_days}. Omit it with a 'date' to "
    "get that single day; for 'the next N days', pass days=N and no 'date'."
)
#: ONE text for the planner's manifest and the ReAct ``@tool`` schema of the hourly
#: tool's window; its bounds are the ones the tool enforces (ADR-184).
HOURLY_HOURS_DESCRIPTION = (
    f"Rolling window size in hours from now, from 1 to {WEATHER_HOURLY_WINDOW_MAX_HOURS} "
    f"(default {WEATHER_HOURLY_DEFAULT_WINDOW_HOURS}). Up to {WEATHER_HOURLY_FINE_MAX_HOURS} "
    "hours the forecast is stated hour "
    "by hour, beyond in 3-hour blocks. IGNORED when 'date' is given."
)
_DAYS_PARAM = ParameterSchema(
    name="days",
    type="integer",
    required=False,
    description=FORECAST_DAYS_DESCRIPTION,
    constraints=[
        ParameterConstraint(kind="minimum", value=1),
        ParameterConstraint(kind="maximum", value=settings.weather_forecast_max_days),
    ],
    semantic_disposition=SemanticDisposition("control", "How many days ahead the forecast goes"),
)

# ============================================================================
# 1. GET CURRENT WEATHER
# ============================================================================
_current_desc = (
    "**Tool: get_current_weather_tool** - Current weather conditions (right now).\n"
    "Returns temperature, today's low and high, humidity, wind and gusts, chances of "
    "rain and thunderstorm, sunrise and sunset, and the official alerts in force or "
    "announced within 24 hours.\n"
    "**Use for**: 'Weather now', 'Temperature in Paris', 'Current conditions'.\n"
    "**Output**: Single snapshot of current state."
)
get_current_weather_catalogue_manifest = ToolManifest(
    name="get_current_weather_tool",
    tool_category="readonly",
    concurrency_safe=True,
    result_reuse_ttl_seconds=30,
    mutation_policy="read",
    agent="weather_agent",
    description=_current_desc,
    # Discriminant phrases - Current weather conditions
    semantic_keywords=[
        "what is the current weather right now",
        "temperature outside at this moment",
        "is it raining or sunny now",
        "how cold or hot is it today",
        "current weather conditions in location",
        "check if it's raining outside now",
    ],
    # NOTE: No date parameter - current weather is always "now"
    # Calendar event dates should route to get_weather_forecast_tool via semantic_type
    parameters=[_LOC_PARAM, _UNIT_PARAM],
    # Registry-backed tool: the payload is grouped under the `weathers` context
    # key, never at the top level. Advertising bare `temperature` made the
    # planner emit `$steps.X.temperature`, which no execution can resolve.
    outputs=[
        OutputFieldSchema(
            path="weathers",
            type="array",
            description="Current weather readings",
            semantic_disposition=RESULT_COLLECTION,
        ),
        # The payload carries the resolved location as a RECORD (name / country /
        # lat / lon), not a label — declaring it `string` with a `locality`
        # semantic type invited the planner to chain a dict where a city name
        # was expected.
        OutputFieldSchema(
            path="weathers[].location",
            type="object",
            description="Resolved location (name / country / lat / lon)",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="weathers[].location.name",
            type="string",
            description="City name",
            semantic_type="locality",
        ),
        OutputFieldSchema(
            path="weathers[].temperature",
            type="string",
            description="Temp",
            semantic_type="temperature",
        ),
        OutputFieldSchema(
            path="weathers[].feels_like",
            type="string",
            description="Feels like",
            semantic_type="temperature",
        ),
        OutputFieldSchema(
            path="weathers[].humidity",
            type="string",
            description="Humidity %",
            semantic_type="humidity",
        ),
        OutputFieldSchema(
            path="weathers[].description",
            type="string",
            description="Condition",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="weathers[].wind_speed",
            type="string",
            description="Wind",
            semantic_type="wind_speed",
        ),
        OutputFieldSchema(
            path="weathers[].pressure",
            type="string",
            description="Pressure hPa",
            semantic_disposition=SemanticDisposition(
                "description", "Atmospheric pressure, with its unit"
            ),
        ),
        OutputFieldSchema(
            path="weathers[].official_alerts",
            type="object",
            description="Official alerts: status (used/empty/not_covered/unavailable) + alerts",
            semantic_disposition=RESULT_COLLECTION,
        ),
    ],
    # Measured 2026-11-20 (o200k): ~280-340 tokens, ~520 with an official alert.
    cost=CostProfile(est_tokens_in=100, est_tokens_out=350, est_cost_usd=0.001, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    context_key="weathers",  # Must match CONTEXT_DOMAIN_WEATHER in constants.py
    reference_examples=[
        # The city NAME, not the `location` record: a reference example is what
        # the planner will chain, and chaining a dict into a string parameter
        # fails at execution.
        "weathers[0].location.name",
        "weathers[0].temperature",
        "weathers[0].description",
    ],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🌤️", i18n_key="get_current_weather", visible=True, category="tool"
    ),
)

# ============================================================================
# 2. GET WEATHER FORECAST (the provider's own days)
# ============================================================================
_forecast_desc = (
    "**Tool: get_weather_forecast_tool** - Daily weather forecast: one summary per day "
    "(low/high temperature, day and night conditions, chances of rain and thunderstorm, "
    "rain amount, wind and gusts, UV, sunrise and sunset), with the official alerts "
    "of the window.\n"
    "**Use for**: 'Weather this week', 'Forecast for tomorrow', 'Best day for outdoor activity', "
    "'Weather at my calendar event'.\n"
    "**CALENDAR EVENTS**: Use event's start_datetime as 'date' parameter to get weather FOR that day.\n"
    "**Window**: 'date' is the first day returned, 'days' how many consecutive days."
)
get_weather_forecast_catalogue_manifest = ToolManifest(
    name="get_weather_forecast_tool",
    tool_category="readonly",
    concurrency_safe=True,
    result_reuse_ttl_seconds=30,
    mutation_policy="read",
    agent="weather_agent",
    description=_forecast_desc,
    # Discriminant phrases - Multi-day weather forecast
    semantic_keywords=[
        "weather forecast for the next few days",
        "what will weather be like tomorrow",
        "will it rain this week forecast",
        "weather prediction for upcoming days",
        "weekend weather forecast in location",
        "best day for outdoor activity weather",
        "weather for my calendar event appointment",
    ],
    parameters=[
        _LOC_PARAM,
        _DATE_PARAM,
        _DAYS_PARAM,
        _UNIT_PARAM,
    ],
    # The daily forecast exposes BOTH a flat `forecasts` list and the
    # registry-backed `weathers` entries. The collection is `forecasts`, not
    # `forecast`, and its temperatures are min/max/avg — there is no single
    # `temperature`, and no `datetime`: the slot is dated by `date`.
    outputs=[
        OutputFieldSchema(
            path="location",
            type="object",
            description="Resolved location (name / country / display)",
            semantic_type="Place",
        ),
        OutputFieldSchema(
            # The semantic type belongs on the string, not on the object above:
            # `location` is a record, and typing it `locality` would invite the
            # planner to chain a dict where a city name is expected.
            path="location.display",
            type="string",
            description="Location label for display",
            semantic_type="locality",
        ),
        OutputFieldSchema(
            path="days",
            type="integer",
            description="Number of days returned",
            semantic_disposition=SemanticDisposition(
                "description", "How many days the forecast covers"
            ),
        ),
        OutputFieldSchema(
            path="forecasts",
            type="array",
            description="Daily forecast points",
            semantic_type="DailyWeather",
        ),
        OutputFieldSchema(
            path="forecasts[].date",
            type="string",
            description="Day (ISO date)",
            semantic_type="Date",
        ),
        OutputFieldSchema(
            path="forecasts[].temp_min",
            type="string",
            description="Min temp",
            semantic_type="temperature",
        ),
        OutputFieldSchema(
            path="forecasts[].temp_max",
            type="string",
            description="Max temp",
            semantic_type="temperature",
        ),
        OutputFieldSchema(
            path="forecasts[].description",
            type="string",
            description="Daytime condition",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="forecasts[].precipitation_probability",
            type="string",
            description="Highest chance of rain of the day, %",
            semantic_disposition=SemanticDisposition(
                "description", "Chance of precipitation, in percent"
            ),
        ),
        OutputFieldSchema(
            path="forecasts[].wind_speed",
            type="string",
            description="Strongest wind of the day",
            semantic_type="wind_speed",
        ),
        OutputFieldSchema(
            path="official_alerts",
            type="object",
            description="Official alerts of the window: status + alerts",
            semantic_disposition=RESULT_COLLECTION,
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=800, est_cost_usd=0.002, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    context_key="weathers",  # Must match CONTEXT_DOMAIN_WEATHER in constants.py
    reference_examples=[
        "forecasts[0].date",
        "forecasts[0].temp_min",
        "forecasts[0].temp_max",
        "location.display",
    ],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="📅", i18n_key="get_weather_forecast", visible=True, category="tool"
    ),
)

# ============================================================================
# 3. GET HOURLY FORECAST (intra-day: hours, or 3-hour blocks)
# ============================================================================
_hourly_desc = (
    "**Tool: get_hourly_forecast_tool** - Intra-day weather forecast.\n"
    f"A rolling window of up to {WEATHER_HOURLY_FINE_MAX_HOURS} hours is hour by hour; a\n"
    "longer window, or a given day, comes in 3-hour blocks, each with the most severe\n"
    "condition, the highest chances and the summed rain of its three hours.\n"
    f"**Use for**: a TIME OF DAY, today or on a future day within "
    f"{settings.weather_forecast_max_days} days\n"
    "('next few hours', 'this afternoon', 'at 11am', 'for my 11:15 appointment').\n"
    "**Pass `date`** for any day other than today; omit it for a rolling window from now.\n"
    "For a whole-day summary use get_weather_forecast_tool instead."
)
get_hourly_forecast_catalogue_manifest = ToolManifest(
    name="get_hourly_forecast_tool",
    tool_category="search",
    agent="weather_agent",
    description=_hourly_desc,
    # Discriminant phrases - intra-day forecast
    semantic_keywords=[
        "weather hour by hour for today",
        "forecast for this afternoon",
        "weather tonight by time slot",
        "next few hours weather conditions",
        "weather at a specific time on a future day",
        "weather at the time of my appointment",
    ],
    parameters=[
        _LOC_PARAM,
        _DATE_PARAM,
        ParameterSchema(
            name="hours",
            type="integer",
            required=False,
            description=HOURLY_HOURS_DESCRIPTION,
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=WEATHER_HOURLY_WINDOW_MAX_HOURS),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "How many hours ahead the forecast goes"
            ),
        ),
        _UNIT_PARAM,
    ],
    # Registry-backed: the slots hang off the `weathers` entry, they are NOT a
    # top-level `hourly` list. The payload key is `temp` (see
    # weather_formatting._format_hourly_response), not `temperature`.
    outputs=[
        OutputFieldSchema(
            path="weathers",
            type="array",
            description="Hourly forecast entry",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="weathers[].location",
            type="object",
            description="Location",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="weathers[].location.name",
            type="string",
            description="Location name",
            semantic_type="locality",
        ),
        OutputFieldSchema(
            path="weathers[].location.country",
            type="string",
            description="ISO country code",
            semantic_type="country_code",
        ),
        OutputFieldSchema(
            path="weathers[].interval",
            type="string",
            description="Hours each entry covers ('1 hour' or '3 hours')",
            semantic_disposition=SemanticDisposition(
                "description", "The period the forecast covers"
            ),
        ),
        OutputFieldSchema(
            path="weathers[].hourly",
            type="array",
            description="Forecast entries, in order",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="weathers[].hourly[].datetime",
            type="integer",
            description="UTC epoch (datetime_text is the local wall clock)",
            semantic_type="unix_timestamp",
        ),
        OutputFieldSchema(
            path="weathers[].hourly[].datetime_text",
            type="string",
            description="Local wall-clock start of the entry (YYYY-MM-DD HH:MM:SS, user timezone)",
            semantic_type="formatted_time",
        ),
        OutputFieldSchema(
            path="weathers[].hourly[].temp",
            type="string",
            description="Temp",
            semantic_type="temperature",
        ),
        OutputFieldSchema(
            path="weathers[].hourly[].description",
            type="string",
            description="Condition",
            semantic_type="Text",
        ),
    ],
    # Measured 2026-11-20 (o200k): ~1 700-2 000 tokens for 24 hours in eight blocks.
    cost=CostProfile(
        est_tokens_in=100, est_tokens_out=1700, est_cost_usd=0.002, est_latency_ms=600
    ),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    context_key="weathers",  # Must match CONTEXT_DOMAIN_WEATHER in constants.py
    reference_examples=[
        "weathers[0].hourly[0].datetime_text",
        "weathers[0].hourly[0].temp",
    ],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="⏰", i18n_key="get_hourly_forecast", visible=True, category="tool"
    ),
    initiative_eligible=False,  # Too granular for proactive enrichment; forecast is sufficient
)

# ============================================================================
# ENVIRONMENT — AIR QUALITY + POLLEN (lot E, 2026-08, GOOGLE_ENVIRONMENT toggle)
# ============================================================================

get_air_quality_catalogue_manifest = ToolManifest(
    name="get_air_quality_tool",
    tool_category="search",
    agent="weather_agent",
    description=(
        "**Tool: get_air_quality_tool** - Current air quality at a location "
        "(universal AQI + local national index, exact values). Use for 'can I "
        "run tonight?', pollution questions, outdoor-activity health advice. "
        "Empty location = the user's current position."
    ),
    semantic_keywords=[
        "air quality index right now",
        "is the air polluted today can I run outside",
        "pollution level in my city",
        "is it healthy to exercise outdoors today",
    ],
    parameters=[_LOC_PARAM],
    outputs=[
        OutputFieldSchema(
            path="indexes",
            type="array",
            description="Air quality indexes",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="indexes[].code",
            type="string",
            description="Index code",
            semantic_disposition=SemanticDisposition(
                "description", "Which index scale the value is on"
            ),
        ),
        OutputFieldSchema(
            path="indexes[].aqi",
            type="integer",
            nullable=True,
            description="Exact index value",
            semantic_disposition=SemanticDisposition(
                "description", "The index value, on its own scale"
            ),
        ),
        OutputFieldSchema(
            path="indexes[].category",
            type="string",
            description="Band label",
            semantic_disposition=SemanticDisposition(
                "description", "The index's category, as its scale names it"
            ),
        ),
        OutputFieldSchema(
            path="indexes[].dominant_pollutant",
            type="string",
            description="Dominant pollutant",
            semantic_disposition=SemanticDisposition(
                "description", "The pollutant that drives the index"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=60, est_tokens_out=200, est_cost_usd=0.005, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="weathers",
    reference_examples=["indexes[0].aqi", "indexes[0].category"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🌬️", i18n_key="get_air_quality", visible=True, category="tool"),
)

get_pollen_forecast_catalogue_manifest = ToolManifest(
    name="get_pollen_forecast_tool",
    tool_category="search",
    agent="weather_agent",
    description=(
        "**Tool: get_pollen_forecast_tool** - Pollen forecast (grass, tree, "
        "weed) with per-day indices, up to 5 days. Use for allergy questions "
        "('is the pollen bad this week?') and proactive allergy warnings. "
        "Empty location = the user's current position."
    ),
    semantic_keywords=[
        "pollen forecast for my allergies",
        "is the grass pollen high this week",
        "allergy risk from trees pollen today",
        "hay fever pollen levels outlook",
    ],
    parameters=[
        _LOC_PARAM,
        ParameterSchema(
            name="days",
            type="integer",
            required=False,
            description="Forecast days (default 3)",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=5),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "How many days ahead the forecast goes"
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="days",
            type="array",
            description="Per-day pollen forecast",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="days[].date", type="string", description="Date (YYYY-MM-DD)", semantic_type="Date"
        ),
        OutputFieldSchema(
            path="days[].types",
            type="array",
            description="Pollen types",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="days[].types[].index_value",
            type="integer",
            nullable=True,
            description="Exact pollen index (absent out of season)",
            semantic_disposition=SemanticDisposition(
                "description", "The pollen index value, on its own scale"
            ),
        ),
        OutputFieldSchema(
            path="days[].types[].category",
            type="string",
            description="Band label",
            semantic_disposition=SemanticDisposition(
                "description", "The pollen level's category, as its scale names it"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=60, est_tokens_out=250, est_cost_usd=0.01, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="weathers",
    reference_examples=["days[0].date", "days[0].types[0].index_value"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🌾", i18n_key="get_pollen_forecast", visible=True, category="tool"
    ),
)

# Registration collection for the catalogue loader (lot E family)
ENVIRONMENT_TOOL_MANIFESTS: tuple[ToolManifest, ...] = (
    get_air_quality_catalogue_manifest,
    get_pollen_forecast_catalogue_manifest,
)

__all__ = [
    "get_current_weather_catalogue_manifest",
    "get_weather_forecast_catalogue_manifest",
    "get_hourly_forecast_catalogue_manifest",
    "get_air_quality_catalogue_manifest",
    "get_pollen_forecast_catalogue_manifest",
    "ENVIRONMENT_TOOL_MANIFESTS",
]
