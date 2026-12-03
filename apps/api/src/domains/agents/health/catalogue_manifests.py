"""Catalogue manifests for the Health Metrics agent and tools (v1.17.2).

Single ``health_agent`` owning seven hand-crafted tools (steps, heart
rate, cross-kind overview + change detection). Registered by
:func:`src.domains.agents.registry.catalogue_loader.initialize_catalogue`
behind the ``health_metrics_enabled`` feature flag.

Per-user opt-in is enforced at tool entry via
``_check_user_toggle_or_error`` in ``tools/health_tools.py`` — not at
catalogue level (mirrors the ``user_memory_enabled`` / ``journals_enabled``
pattern).

Phase: evolution — Health Metrics (assistant agents v1.17.2)
Created: 2026-04-22
"""

from __future__ import annotations

from src.core.date_contract import ISO_MOMENT_DESCRIPTION
from src.domains.agents.constants import AGENT_HEALTH, CONTEXT_DOMAIN_HEALTH_SIGNALS
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.registry.catalogue import (
    AgentManifest,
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
    EXACT_COUNT,
    RESULT_COLLECTION,
)
from src.domains.health_metrics.kinds import HEALTH_KINDS

# Register the Health Signals context type at module import time.
# The catalogue_loader imports this module before it validates that every
# tool manifest's ``context_key`` is registered, so the registration
# must live here.
ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_HEALTH_SIGNALS,
        agent_name=AGENT_HEALTH,
        # No item_schema — these tools return metric dicts (varied shapes
        # per tool). The domain registration exists primarily to satisfy
        # the tool-manifest context_key validator.
        primary_id_field="kind",
        display_name_field="kind",
        reference_fields=["kind", "unit", "from_ts", "to_ts"],
        icon="🩺",
    )
)


# ============================================================================
# Shared parameters
# ============================================================================

#: The wording of the window parameters, read by the manifest AND the ``@tool``
#: schema (ADR-310): a date is a whole day in the user's timezone, the window
#: starting at their midnight when omitted (ADR-148 amendment 2026-11-14).
HEALTH_TIME_MIN_DESCRIPTION = (
    f"First day (or instant) of the window, inclusive. {ISO_MOMENT_DESCRIPTION} "
    "Omitted: today, from the user's midnight."
)
HEALTH_TIME_MAX_DESCRIPTION = (
    "Last day of the window, inclusive (an instant is exclusive). "
    f"{ISO_MOMENT_DESCRIPTION} Omitted: now."
)

_TIME_MIN_PARAM = ParameterSchema(
    name="time_min",
    type="string",
    required=False,
    description=HEALTH_TIME_MIN_DESCRIPTION,
    semantic_type="datetime",
)

_TIME_MAX_PARAM = ParameterSchema(
    name="time_max",
    type="string",
    required=False,
    description=HEALTH_TIME_MAX_DESCRIPTION,
    semantic_type="datetime",
)

_DAYS_PARAM = ParameterSchema(
    name="days",
    type="integer",
    required=False,
    description="Window length in days (1-30). Default 7.",
    constraints=[
        ParameterConstraint(kind="minimum", value=1),
        ParameterConstraint(kind="maximum", value=30),
    ],
    semantic_disposition=SemanticDisposition("control", "How many days the window spans"),
)

_WINDOW_DAYS_PARAM = ParameterSchema(
    name="window_days",
    type="integer",
    required=False,
    description=(
        "Recent window length in days (1-14) to compare against the 28-day baseline. Default 7."
    ),
    constraints=[
        ParameterConstraint(kind="minimum", value=1),
        ParameterConstraint(kind="maximum", value=14),
    ],
    semantic_disposition=SemanticDisposition("control", "How many days the window spans"),
)

#: A measure's unit travels beside its value; it names no object.
_UNIT = SemanticDisposition("description", "The unit the values beside it are expressed in")

_BASELINE_OUTPUTS = [
    OutputFieldSchema(
        path="kind",
        type="string",
        description="Kind discriminator",
        semantic_type="health_metric_kind",
    ),
    OutputFieldSchema(
        path="unit",
        type="string",
        description="Unit label (bpm, steps...)",
        semantic_disposition=_UNIT,
    ),
    OutputFieldSchema(
        path="mode",
        type="string",
        description="Baseline mode: empty / bootstrap / rolling",
        semantic_disposition=SemanticDisposition("description", "How the comparison was computed"),
    ),
    OutputFieldSchema(
        path="baseline_value",
        type="number",
        nullable=True,
        description="Median baseline value",
        semantic_type="QuantitativeValue",
    ),
    OutputFieldSchema(
        path="window_value",
        type="number",
        nullable=True,
        description="Recent window aggregate",
        semantic_type="QuantitativeValue",
    ),
    OutputFieldSchema(
        path="delta_pct",
        type="number",
        nullable=True,
        description="Signed delta in %",
        semantic_disposition=SemanticDisposition(
            "description", "Change against the baseline, in percent"
        ),
    ),
]


def _summary_metadata(prefix: str = "") -> list[OutputFieldSchema]:
    """The window and freshness metadata compute_kind_summary always produces."""
    return [
        OutputFieldSchema(
            path=f"{prefix}from_ts",
            type="string",
            description="Window start (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path=f"{prefix}to_ts",
            type="string",
            description="Window end (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path=f"{prefix}unit",
            type="string",
            description="Declared measurement unit",
            semantic_disposition=_UNIT,
        ),
    ]


# ============================================================================
# Tool manifests (7 tools, all owned by health_agent)
# ============================================================================

get_steps_summary_catalogue_manifest = ToolManifest(
    name="get_steps_summary_tool",
    tool_category="search",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: get_steps_summary_tool** — Total step count for a time window.\n"
        "Returns the sum of steps between ``time_min`` and ``time_max`` "
        "(ISO 8601), plus freshness metadata (last sample timestamp, sample count).\n"
        "**Use for**: 'How many steps today?', 'Steps this week?'.\n"
        "**Output**: `{kind, unit, total, samples_count, last_sample_at, from_ts, to_ts}`."
    ),
    semantic_keywords=[
        "how many steps today",
        "how many steps this week",
        "step count this month",
        "daily steps count",
        "total steps over a date range",
    ],
    parameters=[_TIME_MIN_PARAM, _TIME_MAX_PARAM],
    outputs=[
        OutputFieldSchema(
            path="kind", type="string", description="'steps'", semantic_type="health_metric_kind"
        ),
        *_summary_metadata(),
        OutputFieldSchema(
            path="total",
            type="integer",
            description="Total steps (period)",
            nullable=True,
            semantic_type="QuantitativeValue",
        ),
        OutputFieldSchema(
            path="samples_count",
            type="integer",
            description="Number of raw samples",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="last_sample_at",
            type="string",
            description="ISO timestamp",
            nullable=True,
            semantic_type="datetime",
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=150, est_cost_usd=0.0005, est_latency_ms=200),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="👟", i18n_key="get_steps_summary", visible=True, category="tool"
    ),
)

get_steps_daily_breakdown_catalogue_manifest = ToolManifest(
    name="get_steps_daily_breakdown_tool",
    tool_category="search",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: get_steps_daily_breakdown_tool** — Per-day step totals over N days.\n"
        "Returns one entry per day that has data, sorted ascending.\n"
        "**Use for**: 'Show my steps day by day', 'Evolution on the last 10 days'.\n"
        "**Output**: `{days: [{date, value}, ...], window}`."
    ),
    semantic_keywords=[
        "steps day by day",
        "steps evolution over the week",
        "steps breakdown by day",
        "steps trend over days",
    ],
    parameters=[_DAYS_PARAM],
    outputs=[
        OutputFieldSchema(
            path="days",
            type="array",
            description="Per-day entries",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="days[].date",
            type="string",
            description="Calendar day (YYYY-MM-DD)",
            semantic_type="Date",
        ),
        OutputFieldSchema(
            path="days[].value",
            type="number",
            description="Daily total in steps",
            semantic_type="QuantitativeValue",
        ),
        OutputFieldSchema(
            path="window",
            type="integer",
            description="Window length (days)",
            semantic_disposition=SemanticDisposition(
                "description", "The period the breakdown covers"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=250, est_cost_usd=0.0007, est_latency_ms=250),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="📊", i18n_key="get_steps_daily_breakdown", visible=True, category="tool"
    ),
)

compare_steps_to_baseline_catalogue_manifest = ToolManifest(
    name="compare_steps_to_baseline_tool",
    mutation_policy="read",
    # ADR-256: derives a delta from stored signals.
    tool_category="readonly",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: compare_steps_to_baseline_tool** — Delta vs the user's rolling baseline.\n"
        "Returns the baseline mode (bootstrap < 7 days / rolling ≥ 7 days), "
        "the baseline value, the recent window value, and the signed percent delta.\n"
        "**Use for**: 'Am I walking less than usual?', 'Compared with my average?'.\n"
        "**Output**: `{kind, unit, mode, baseline_value, window_value, delta_pct, window_days}`."
    ),
    semantic_keywords=[
        "steps compared to baseline",
        "am I walking less than usual",
        "am I walking more than usual",
        "baseline vs recent steps",
    ],
    parameters=[_WINDOW_DAYS_PARAM],
    outputs=_BASELINE_OUTPUTS,
    cost=CostProfile(est_tokens_in=80, est_tokens_out=200, est_cost_usd=0.0006, est_latency_ms=300),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="📉", i18n_key="compare_steps_to_baseline", visible=True, category="tool"
    ),
)

get_heart_rate_summary_catalogue_manifest = ToolManifest(
    name="get_heart_rate_summary_tool",
    tool_category="search",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: get_heart_rate_summary_tool** — Heart rate avg/min/max for a time window.\n"
        "Returns the average, min, and max bpm between ``time_min`` and ``time_max`` "
        "(ISO 8601), plus freshness.\n"
        "**Use for**: 'What's my average heart rate today?', 'Heart rate this week'.\n"
        "**Output**: `{kind, unit, avg, min, max, samples_count, last_sample_at, from_ts, to_ts}`."
    ),
    semantic_keywords=[
        "average heart rate today",
        "mean heart rate",
        "bpm over a date range",
        "resting pulse this month",
    ],
    parameters=[_TIME_MIN_PARAM, _TIME_MAX_PARAM],
    outputs=[
        OutputFieldSchema(
            path="kind",
            type="string",
            description="'heart_rate'",
            semantic_type="health_metric_kind",
        ),
        *_summary_metadata(),
        OutputFieldSchema(
            path="last_sample_at",
            type="string",
            nullable=True,
            description="Last sample instant (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="avg",
            type="number",
            nullable=True,
            description="Average bpm",
            semantic_type="QuantitativeValue",
        ),
        OutputFieldSchema(
            path="min",
            type="integer",
            nullable=True,
            description="Min bpm",
            semantic_type="QuantitativeValue",
        ),
        OutputFieldSchema(
            path="max",
            type="integer",
            nullable=True,
            description="Max bpm",
            semantic_type="QuantitativeValue",
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=180, est_cost_usd=0.0005, est_latency_ms=200),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="❤️", i18n_key="get_heart_rate_summary", visible=True, category="tool"
    ),
)

compare_heart_rate_to_baseline_catalogue_manifest = ToolManifest(
    name="compare_heart_rate_to_baseline_tool",
    mutation_policy="read",
    # ADR-256: derives a delta from stored signals.
    tool_category="readonly",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: compare_heart_rate_to_baseline_tool** — Delta vs the user's baseline HR.\n"
        "Returns baseline mode, baseline value, recent window value, and signed delta.\n"
        "**Use for**: 'Is my heart rate higher than usual?', 'Heart rate vs my average'.\n"
        "**Output**: `{kind, unit, mode, baseline_value, window_value, delta_pct, window_days}`."
    ),
    semantic_keywords=[
        "heart rate compared to baseline",
        "heart rate higher than usual",
        "pulse trend vs average",
    ],
    parameters=[_WINDOW_DAYS_PARAM],
    outputs=_BASELINE_OUTPUTS,
    cost=CostProfile(est_tokens_in=80, est_tokens_out=200, est_cost_usd=0.0006, est_latency_ms=300),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="📈", i18n_key="compare_heart_rate_to_baseline", visible=True, category="tool"
    ),
)

get_health_overview_catalogue_manifest = ToolManifest(
    name="get_health_overview_tool",
    tool_category="search",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: get_health_overview_tool** — Kind-by-kind summary for a time window.\n"
        "Cross-kind aggregation between ``time_min`` and ``time_max`` (ISO 8601): "
        "emits one summary entry per registered kind (steps, heart_rate, and any future additions).\n"
        "**Use for**: 'How's my health today?', 'Summarise my health this week'.\n"
        "**Output**: `{overview: {kind: {from_ts, to_ts, ...}}}`."
    ),
    semantic_keywords=[
        "overall health today",
        "weekly health summary",
        "health summary",
        "overall health status",
    ],
    parameters=[_TIME_MIN_PARAM, _TIME_MAX_PARAM],
    outputs=[
        OutputFieldSchema(
            path="overview",
            type="object",
            description="Per-kind summary dict",
            semantic_disposition=RESULT_COLLECTION,
        ),
        *[
            OutputFieldSchema(
                path=f"overview.{kind}",
                type="object",
                description=f"{kind} summary",
                semantic_disposition=RESULT_COLLECTION,
            )
            for kind in HEALTH_KINDS
        ],
        *[field for kind in HEALTH_KINDS for field in _summary_metadata(f"overview.{kind}.")],
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=400, est_cost_usd=0.0009, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🩺", i18n_key="get_health_overview", visible=True, category="tool"
    ),
)

detect_health_changes_catalogue_manifest = ToolManifest(
    name="detect_health_changes_tool",
    mutation_policy="read",
    # ADR-256: derives variations from stored signals.
    tool_category="readonly",
    agent=AGENT_HEALTH,
    description=(
        "**Tool: detect_health_changes_tool** — Notable recent variations across kinds.\n"
        "Returns directional streaks (rising/falling over ≥ 3 days with ≥ 20% avg delta) "
        "and structural events (e.g. inactivity streak on steps).\n"
        "**Use for**: 'Has anything changed in my health recently?', 'Anything unusual?'.\n"
        "**Output**: `{window_days, variations: [{kind, trend/event, days, delta_pct?}, ...]}`."
    ),
    semantic_keywords=[
        "anything unusual in my health",
        "changes in my health",
        "something is changing in my health",
        "notable variations",
    ],
    parameters=[_WINDOW_DAYS_PARAM],
    outputs=[
        OutputFieldSchema(
            path="variations",
            type="array",
            description="Variation/event entries",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="window_days",
            type="integer",
            description="Window length",
            semantic_disposition=SemanticDisposition(
                "description", "How many days the analysis covered"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=350, est_cost_usd=0.0008, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="SENSITIVE"
    ),
    context_key="health_signals",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🔍", i18n_key="detect_health_changes", visible=True, category="tool"
    ),
)


# ============================================================================
# Agent manifest (single health_agent owning all 7 tools)
# ============================================================================

HEALTH_AGENT_MANIFEST = AgentManifest(
    name=AGENT_HEALTH,
    description=(
        "Agent specialised in the health data ingested from the iPhone: steps and heart "
        "rate (heart_rate). Totals per period, day-by-day evolution, comparison with the "
        "baseline, a multi-kind overview and detection of notable variations. Answers with "
        "factual figures only. Never a diagnosis — it points to a doctor when the user asks "
        "for medical advice."
    ),
    tools=[
        "get_steps_summary_tool",
        "get_steps_daily_breakdown_tool",
        "compare_steps_to_baseline_tool",
        "get_heart_rate_summary_tool",
        "compare_heart_rate_to_baseline_tool",
        "get_health_overview_tool",
        "detect_health_changes_tool",
    ],
    max_parallel_runs=2,
    default_timeout_ms=5000,
    prompt_version="v1",
    owner_team="Team AI",
    version="1.0.0",
)


HEALTH_AGENT_MANIFESTS = [HEALTH_AGENT_MANIFEST]

HEALTH_TOOL_MANIFESTS = [
    get_steps_summary_catalogue_manifest,
    get_steps_daily_breakdown_catalogue_manifest,
    compare_steps_to_baseline_catalogue_manifest,
    get_heart_rate_summary_catalogue_manifest,
    compare_heart_rate_to_baseline_catalogue_manifest,
    get_health_overview_catalogue_manifest,
    detect_health_changes_catalogue_manifest,
]
