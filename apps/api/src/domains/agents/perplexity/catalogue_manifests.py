"""
Catalogue manifests for Perplexity tools (Web Search AI).
Optimized for orchestration efficiency.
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
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    FREE_QUERY,
    RESULT_COLLECTION,
)

# ============================================================================
# 1. PERPLEXITY SEARCH
# ============================================================================
_search_desc = (
    "**Tool: perplexity_search_tool** - Real-time web search with AI synthesis.\n"
    "**Use for**: Web search, current events, prices, factual lookups, recent news, knowledge after 2024.\n"
    "**Features**: Aggregates multiple sources, returns citations.\n"
    "**Output**: Synthesized answer + source URLs + follow-up queries."
)
perplexity_search_catalogue_manifest = ToolManifest(
    name="perplexity_search_tool",
    tool_category="readonly",
    mutation_policy="read",
    agent="perplexity_agent",
    description=_search_desc,
    semantic_keywords=[
        "search web",
        "web search",
        "search online",
        "search internet",
        "look up online",
        "find online",
        "current news",
        "latest news",
        "what is happening",
        "recent events",
        "google search",
        "internet search",
        "perplexity search",
        "search for",
        "information about",
    ],
    parameters=[
        ParameterSchema(
            name="query",
            type="string",
            required=True,
            description="Search query",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="recency",
            type="string",
            required=False,
            description="'day', 'week', 'month', 'year' (def: none)",
            semantic_type="recency_filter",
        ),
        ParameterSchema(
            name="include_citations",
            type="boolean",
            required=False,
            description="Include URLs (def: True)",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    # Registry-backed: the answer hangs off the `perplexitys` context entry, it
    # is never a top-level key. `related_queries` was advertised but the tool
    # does not carry the provider's follow-up questions into its payload at all.
    outputs=[
        OutputFieldSchema(
            path="perplexitys",
            type="array",
            description="Answer entries",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="perplexitys[].answer",
            type="string",
            description="Synthesized answer",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="perplexitys[].question",
            type="string",
            description="Question asked",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="perplexitys[].citations",
            type="array",
            description="Sources",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="perplexitys[].citations[].url",
            type="string",
            description="URL",
            semantic_type="citation_url",
        ),
        OutputFieldSchema(
            path="perplexitys[].citations[].title",
            type="string",
            description="Title",
            semantic_type="Text",
        ),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=800, est_cost_usd=0.01, est_latency_ms=3000),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="perplexitys",  # Must match CONTEXT_DOMAIN_PERPLEXITY (domain + "s" pattern)
    reference_examples=["perplexitys[0].answer", "perplexitys[0].citations[0].url"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🌐", i18n_key="perplexity_search", visible=True, category="tool"
    ),
    initiative_eligible=False,  # Web search tool, no personal data for cross-domain enrichment
)

# ============================================================================
# 2. PERPLEXITY ASK
# ============================================================================
_ask_desc = (
    "**Tool: perplexity_ask_tool** - Deep explanation using web context.\n"
    "**Use for**: Complex 'Why'/'How' questions requiring synthesis.\n"
    "**Difference**: Use perplexity_search_tool for facts, perplexity_ask_tool for understanding."
)
perplexity_ask_catalogue_manifest = ToolManifest(
    name="perplexity_ask_tool",
    tool_category="readonly",
    mutation_policy="read",
    agent="perplexity_agent",
    description=_ask_desc,
    semantic_keywords=[
        "explain",
        "how does",
        "why does",
        "what causes",
        "understand",
        "explain to me",
        "help me understand",
        "deep explanation",
        "complex question",
    ],
    parameters=[
        ParameterSchema(
            name="question",
            type="string",
            required=True,
            description="Complex question",
            constraints=[ParameterConstraint(kind="min_length", value=5)],
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="context",
            type="string",
            required=False,
            description="Focus domain (e.g. 'medical', 'finance')",
            semantic_type="Text",
        ),
    ],
    # Registry-backed, same shape as perplexity_search_tool. `confidence` was
    # advertised but never produced: the provider does not return one and the
    # tool invents none.
    outputs=[
        OutputFieldSchema(
            path="perplexitys",
            type="array",
            description="Answer entries",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="perplexitys[].answer",
            type="string",
            description="Detailed answer",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="perplexitys[].question",
            type="string",
            description="Question asked",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="perplexitys[].citations",
            type="array",
            description="Sources",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="perplexitys[].citations[].url",
            type="string",
            description="URL",
            semantic_type="citation_url",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=200, est_tokens_out=1000, est_cost_usd=0.015, est_latency_ms=5000
    ),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="PUBLIC"
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="perplexitys",  # Must match CONTEXT_DOMAIN_PERPLEXITY (domain + "s" pattern)
    reference_examples=["perplexitys[0].answer", "perplexitys[0].citations[0].url"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="❓", i18n_key="perplexity_ask", visible=True, category="tool"),
    initiative_eligible=False,  # Web search tool, no personal data for cross-domain enrichment
)

__all__ = [
    "perplexity_search_catalogue_manifest",
    "perplexity_ask_catalogue_manifest",
]
