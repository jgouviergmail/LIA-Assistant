"""
Catalogue manifests for Query (LocalQueryEngine) tools.
Optimized for orchestration efficiency.
"""

from src.core.constants import EXECUTION_MODE_PIPELINE
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
)

# ============================================================================
# 1. LOCAL QUERY ENGINE
# ============================================================================
_query_desc = (
    "**Tool: local_query_engine_tool** - Analyze/filter in-memory data.\n"
    "**Operations**: filter, sort, group, aggregate (sum/avg/count), similarity.\n"
    "**Syntax**: Dot notation (e.g. 'payload.addresses.0.city').\n"
    "**Prerequisite**: Data MUST be fetched first via search/list tools."
)

local_query_engine_catalogue_manifest = ToolManifest(
    name="local_query_engine_tool",
    tool_category="system",
    mutation_policy="read",
    agent="query_agent",
    description=_query_desc,
    semantic_keywords=[
        "filter results",
        "sort results",
        "group by",
        "count",
        "aggregate",
        "analyze data",
        "filter contacts",
        "filter emails",
        "who has",
        "which ones have",
    ],
    parameters=[
        ParameterSchema(
            name="query",
            type="object",
            required=True,
            description="Query spec object: {operation, target_type, conditions, group_by, sort_by...}",
            semantic_disposition=SemanticDisposition(
                "dynamic", "A query over the turn's data: a shape the engine reads"
            ),
        ),
        ParameterSchema(
            name="source",
            type="string",
            required=False,
            description="Data source (def: 'registry')",
            semantic_disposition=SemanticDisposition(
                "control", "Which of the turn's data the query reads"
            ),
        ),
        ParameterSchema(
            name="output_as_registry",
            type="boolean",
            required=False,
            description="Update registry with results (def: True)",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="summary_for_llm",
            type="string",
            description="Natural language summary",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="registry_updates",
            type="object",
            description="Result items map",
            semantic_disposition=SemanticDisposition(
                "control", "Registry items the query produced for the turn's context"
            ),
        ),
        OutputFieldSchema(
            path="tool_metadata",
            type="object",
            description="Stats (total, returned)",
            semantic_disposition=SemanticDisposition(
                "description", "What the engine says of its own run"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=200, est_tokens_out=500, est_cost_usd=0.001, est_latency_ms=100),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="INTERNAL"
    ),
    context_key="querys",  # Must match CONTEXT_DOMAIN_QUERY (domain + "s" pattern)
    reference_examples=["summary_for_llm", "tool_metadata.total"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🧠", i18n_key="local_query_engine", visible=True, category="tool"
    ),
    initiative_eligible=False,  # Infrastructure tool, analyzes in-memory data not user sources
    # Its registry is injected by parallel_executor alone: offered to ReAct it
    # answered "No registry data available" on every call (ADR-286; the mirror
    # of run_python_tool's ADR-249 rule — a mode never sees a tool it cannot run).
    execution_modes=frozenset({EXECUTION_MODE_PIPELINE}),
)

__all__ = ["local_query_engine_catalogue_manifest"]
