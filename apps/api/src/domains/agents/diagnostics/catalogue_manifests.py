"""Catalogue manifests for the self-diagnostics tools (spec 2026-08-27).

Every bound the builders ENFORCE is PUBLISHED here (ADR-184 doctrine): the
window/limit clamps and the closed service/level sets appear as constraints so
the planner can produce valid calls instead of discovering the bounds by
rejection. Mirrors the devops module layout.
"""

from src.core.constants import (
    DIAGNOSTICS_AGENT_NAME,
    DIAGNOSTICS_LOKI_MAX_LINES,
    DIAGNOSTICS_LOKI_MAX_RANGE_HOURS,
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
    BEHAVIOUR_SWITCH,
    CUT_FLAG,
    EXACT_COUNT,
    RESULT_BOUND,
    RESULT_COLLECTION,
)
from src.domains.diagnostics.logql import ALLOWED_LEVELS, DiagService

_PERMISSIONS = PermissionProfile(
    required_scopes=[],
    allowed_roles=[],  # Admin check at call time (shared gate) + DIAGNOSTICS_ENABLED flag
    hitl_required=False,  # Read-only tools: nothing to confirm
    data_classification="RESTRICTED",
)

_DISPLAY = DisplayMetadata(
    emoji="🩺",
    i18n_key="platform_diagnostics",
    visible=True,
    category="tool",
)


def _cost(latency_ms: int) -> CostProfile:
    """Uniform cost profile: local HTTP reads, no paid API."""
    return CostProfile(
        est_tokens_in=200,
        est_tokens_out=800,
        est_cost_usd=0.0,
        est_latency_ms=latency_ms,
    )


platform_health_catalogue_manifest = ToolManifest(
    name="platform_health_tool",
    mutation_policy="read",
    agent=DIAGNOSTICS_AGENT_NAME,
    description=(
        "**Tool: platform_health_tool** - Current platform health (administrators only).\n"
        "Returns the latest self-check snapshot (per-check verdicts with exact values), "
        "currently firing alerts, and the exact count of open incidents.\n"
        "**Use for**: 'diagnose yourself', 'is everything healthy', platform status questions."
    ),
    parameters=[],
    outputs=[
        OutputFieldSchema(
            path="overall",
            type="string",
            description="ok/degraded/critical",
            semantic_disposition=SemanticDisposition(
                "description", "The platform's overall health verdict"
            ),
        ),
        OutputFieldSchema(
            path="checks",
            type="array",
            description="Per-check results",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="active_alerts",
            type="array",
            description="Firing alerts",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="open_incidents",
            type="integer",
            description="Exact open-incident count",
            semantic_disposition=RESULT_COLLECTION,
        ),
    ],
    cost=_cost(1500),
    permissions=_PERMISSIONS,
    semantic_keywords=[
        "platform health status diagnose yourself",
        "system status check everything healthy",
        "self diagnostics overall verdict alerts",
    ],
    tool_category="readonly",
    version="1.0.0",
    maintainer="Team AI",
    display=_DISPLAY,
    initiative_eligible=False,
)

platform_metrics_catalogue_manifest = ToolManifest(
    name="platform_metrics_tool",
    mutation_policy="read",
    agent=DIAGNOSTICS_AGENT_NAME,
    description=(
        "**Tool: platform_metrics_tool** - Run ONE curated platform metric query "
        "(administrators only).\n"
        "Free-form PromQL is not accepted: pick a query_id from the curated catalogue "
        "(api_error_rate, api_latency_p95, http_request_rate, llm_failure_rate, "
        "llm_errors_by_kind, background_job_errors, dependency_up, disk_usage_percent, "
        "memory_usage_percent, circuit_breakers_open)."
    ),
    parameters=[
        ParameterSchema(
            name="query_id",
            type="string",
            required=True,
            description="Curated catalogue key (see tool description for the full list).",
            semantic_disposition=SemanticDisposition(
                "control", "One of the declared metric queries, by its id"
            ),
        ),
        ParameterSchema(
            name="window_minutes",
            type="integer",
            required=False,
            description="Rate/increase window in minutes. Out-of-bounds values are clamped.",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=1440),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "How far back the samples go, in minutes"
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="samples",
            type="array",
            description="Label sets + exact values",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="unit",
            type="string",
            description="Value unit",
            semantic_disposition=SemanticDisposition(
                "description", "The unit the values beside it are expressed in"
            ),
        ),
        OutputFieldSchema(
            path="total_samples",
            type="integer",
            description="Exact sample count",
            semantic_disposition=EXACT_COUNT,
        ),
    ],
    cost=_cost(800),
    permissions=_PERMISSIONS,
    semantic_keywords=[
        "platform metric error rate latency",
        "llm failure rate disk memory usage",
        "prometheus metric query platform",
    ],
    tool_category="readonly",
    version="1.0.0",
    maintainer="Team AI",
    display=_DISPLAY,
    initiative_eligible=False,
)

platform_logs_catalogue_manifest = ToolManifest(
    name="platform_logs_tool",
    mutation_policy="read",
    agent=DIAGNOSTICS_AGENT_NAME,
    description=(
        "**Tool: platform_logs_tool** - Read bounded platform logs from Loki "
        "(administrators only).\n"
        "Filters: service (closed set), level, exact structlog event name. "
        "Range and line count are clamped to hard caps."
    ),
    parameters=[
        ParameterSchema(
            name="service",
            type="string",
            required=True,
            description="Compose service whose logs to read.",
            constraints=[
                ParameterConstraint(kind="enum", value=[s.value for s in DiagService]),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "One of the declared services, by its name"
            ),
        ),
        ParameterSchema(
            name="level",
            type="string",
            required=False,
            description="Level filter; empty = all levels.",
            constraints=[
                ParameterConstraint(kind="enum", value=sorted(ALLOWED_LEVELS)),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "Keeps the log lines from one level up"
            ),
        ),
        ParameterSchema(
            name="event",
            type="string",
            required=False,
            description="Exact structlog event name (snake_case); empty = all events.",
            constraints=[
                ParameterConstraint(kind="pattern", value=r"^[a-z0-9_.]{1,64}$"),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "Keeps the log lines of one event name"
            ),
        ),
        ParameterSchema(
            name="minutes",
            type="integer",
            required=False,
            description="Look-back window in minutes.",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=DIAGNOSTICS_LOKI_MAX_RANGE_HOURS * 60),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "How far back the read goes, in minutes"
            ),
        ),
        ParameterSchema(
            name="limit",
            type="integer",
            required=False,
            description="Max lines returned (0 = configured default).",
            constraints=[
                ParameterConstraint(kind="minimum", value=0),
                ParameterConstraint(kind="maximum", value=DIAGNOSTICS_LOKI_MAX_LINES),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="lines",
            type="array",
            description="Compact log entries",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="count",
            type="integer",
            description="Exact returned count",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            description="True when the cap was hit",
            semantic_disposition=CUT_FLAG,
        ),
    ],
    cost=_cost(1200),
    permissions=_PERMISSIONS,
    semantic_keywords=[
        "platform logs errors api service",
        "loki log search event level",
        "recent error logs diagnose",
    ],
    tool_category="readonly",
    version="1.0.0",
    maintainer="Team AI",
    display=_DISPLAY,
    initiative_eligible=False,
)

platform_incidents_catalogue_manifest = ToolManifest(
    name="platform_incidents_tool",
    mutation_policy="read",
    result_class="PlatformIncident",
    agent=DIAGNOSTICS_AGENT_NAME,
    description=(
        "**Tool: platform_incidents_tool** - List platform incidents or show one with its "
        "stored diagnosis (administrators only). Totals are exact."
    ),
    parameters=[
        ParameterSchema(
            name="incident_id",
            type="string",
            required=False,
            semantic_type="incident_id",
            description="Incident UUID for the detail view; empty lists incidents instead.",
        ),
        ParameterSchema(
            name="include_resolved",
            type="boolean",
            required=False,
            description="When listing, include resolved incidents too.",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="incidents",
            type="array",
            description="Incident summaries (list view)",
            nullable=True,
            semantic_type="PlatformIncident",
        ),
        OutputFieldSchema(
            path="incidents[].id",
            type="string",
            description="Incident UUID (list view)",
            semantic_type="incident_id",
            nullable=True,
        ),
        OutputFieldSchema(
            path="incidents[].opened_at",
            type="string",
            description="ISO instant the incident opened (list view)",
            semantic_type="datetime",
            nullable=True,
        ),
        OutputFieldSchema(
            path="total",
            type="integer",
            description="Exact total count (list view)",
            nullable=True,
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="id",
            type="string",
            description="Incident UUID (detail view)",
            semantic_type="incident_id",
            nullable=True,
        ),
        OutputFieldSchema(
            path="opened_at",
            type="string",
            description="ISO instant the incident opened (detail view)",
            semantic_type="datetime",
            nullable=True,
        ),
        OutputFieldSchema(
            path="last_seen_at",
            type="string",
            description="ISO instant the incident last recurred (detail view)",
            semantic_type="datetime",
            nullable=True,
        ),
        OutputFieldSchema(
            path="diagnosis",
            type="object",
            description="Stored diagnosis (detail view, absent until diagnosed)",
            nullable=True,
            semantic_disposition=SemanticDisposition(
                "description", "What the diagnosis found, in its own words"
            ),
        ),
    ],
    cost=_cost(600),
    permissions=_PERMISSIONS,
    semantic_keywords=[
        "platform incidents open resolved",
        "incident diagnosis root cause",
        "what went wrong outage history",
    ],
    tool_category="readonly",
    version="1.0.0",
    maintainer="Team AI",
    display=_DISPLAY,
    initiative_eligible=False,
)

DIAGNOSTICS_TOOL_MANIFESTS = (
    platform_health_catalogue_manifest,
    platform_metrics_catalogue_manifest,
    platform_logs_catalogue_manifest,
    platform_incidents_catalogue_manifest,
)
