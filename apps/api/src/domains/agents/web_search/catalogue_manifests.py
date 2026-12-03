"""
Catalogue manifests for Unified Web Search tools.
Orchestrates triple source search: Perplexity + Brave + Wikipedia.
"""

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
    FREE_QUERY,
    RESULT_COLLECTION,
)

# ============================================================================
# UNIFIED WEB SEARCH
# ============================================================================

_unified_search_desc = (
    "**Tool: unified_web_search_tool** - Comprehensive web search combining 3 sources.\n"
    "**Executes in parallel**: Perplexity AI (synthesis), Brave Search (URLs), Wikipedia (encyclopedia).\n"
    "**Use for**: Any web search, encyclopedic questions, current events, research.\n"
    "**Fallback chain**: Continues if one source fails, Wikipedia always available.\n"
    "**Output**: Unified results with synthesis, web links, and Wikipedia context.\n"
    "**IMPORTANT — COST CONSTRAINT**: This tool calls 3 APIs in parallel (expensive). "
    "Use it AT MOST ONCE per plan. If multiple different searches are needed, "
    "use brave_search_tool for additional queries (lightweight, single API)."
)

unified_web_search_catalogue_manifest = ToolManifest(
    name="unified_web_search_tool",
    mutation_policy="read",
    # ADR-256: external search, no user data.
    tool_category="readonly",
    agent="web_search_agent",
    description=_unified_search_desc,
    # Broad keywords in ENGLISH ONLY (semantic pivot translates all queries to English)
    semantic_keywords=[
        # General search intents
        "search",
        "search for",
        "find",
        "look up",
        "look for",
        "search on the internet",
        "search online",
        "web search",
        # Question patterns
        "what is",
        "who is",
        "how to",
        "why",
        "when did",
        "when is",
        "when will",
        "where is",
        "which",
        # Information seeking
        "information about",
        "info about",
        "tell me about",
        "learn about",
        "explain",
        "definition of",
        # News and current events
        "news about",
        "latest news",
        "recent news",
        "current events",
        # Factual questions
        "date of",
        "history of",
        "facts about",
    ],
    parameters=[
        ParameterSchema(
            name="force_refresh",
            type="boolean",
            required=False,
            description="Bypass the unified search cache for this query.",
            schema={
                "type": "boolean",
                "default": False,
                "x-semantic-disposition": {
                    "category": "control",
                    "reason": "Explicit cache bypass for the requested search",
                },
            },
        ),
        ParameterSchema(
            name="query",
            type="string",
            required=True,
            description="Search query or question",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="recency",
            type="string",
            required=False,
            semantic_type="recency_filter",
            description=(
                "Freshness filter. MUST be one of these exact values: "
                "'day' (last 24h), 'week' (last 7 days), 'month' (last 30 days), "
                "'year' (last 365 days). Omit or set to null for no time filter. "
                "Do NOT use abbreviations like '7d', '30d', '365d' — the tool's "
                "runtime normalizer accepts them as a fallback, but the planner "
                "must emit one of the four canonical values above."
            ),
            constraints=[
                ParameterConstraint(kind="enum", value=["day", "week", "month", "year"]),
            ],
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="query",
            type="string",
            description="Search query",
            semantic_disposition=SemanticDisposition(
                "description", "The query as the search ran it"
            ),
        ),
        OutputFieldSchema(
            path="synthesis",
            type="string",
            nullable=True,
            description="Perplexity AI synthesized answer",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="results",
            type="array",
            description="Brave Search web results",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="results[].title", type="string", description="Result title", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="results[].url", type="string", description="URL", semantic_type="URL"
        ),
        OutputFieldSchema(
            path="results[].snippet", type="string", description="Description", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="results[].source",
            type="string",
            description="Source name",
            semantic_disposition=SemanticDisposition("description", "Which engine gave the result"),
        ),
        OutputFieldSchema(
            path="wikipedia",
            type="object",
            nullable=True,
            description="Wikipedia article info",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="wikipedia.title", type="string", description="Article title", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="wikipedia.summary",
            type="string",
            description="Article summary",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="wikipedia.url", type="string", description="Wikipedia URL", semantic_type="URL"
        ),
        OutputFieldSchema(
            path="sources",
            type="array",
            description="All configured sources",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="sources_used",
            type="array",
            description="Sources that returned results",
            semantic_disposition=SemanticDisposition(
                "description", "The engines the search reached"
            ),
        ),
        OutputFieldSchema(
            path="related_questions",
            type="array",
            nullable=True,
            description="Related questions from Perplexity",
            semantic_disposition=SemanticDisposition(
                "description", "Questions the engines relate to the query"
            ),
        ),
        OutputFieldSchema(
            path="citations",
            type="array",
            nullable=True,
            description="Citation URLs from Perplexity",
            semantic_disposition=RESULT_COLLECTION,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=200,
        est_tokens_out=2000,
        est_cost_usd=0.005,
        est_latency_ms=1500,
    ),
    permissions=PermissionProfile(
        required_scopes=[],  # No OAuth needed - Wikipedia always available
        hitl_required=False,
        data_classification="PUBLIC",
    ),
    context_key="web_searchs",  # Must match CONTEXT_DOMAIN_WEB_SEARCH (domain + "s" pattern)
    reference_examples=["synthesis", "results[0].title", "wikipedia.summary"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🔍",
        i18n_key="unified_web_search",
        visible=True,
        category="tool",
    ),
    initiative_eligible=False,  # Web search tool, no personal data for cross-domain enrichment
)

__all__ = [
    "unified_web_search_catalogue_manifest",
]
