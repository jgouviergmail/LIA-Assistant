"""Catalogue manifests for Documents tools (P1, ADR-141).

User RAG spaces as an active routable capability. Internal, no OAuth,
read-only — the passive response-context injection is unchanged.
"""

from datetime import UTC, datetime

from src.core.config import settings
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
from src.domains.agents.registry.read_offset import READ_OFFSET_DESCRIPTION
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    DISPLAY_LABEL,
    EXACT_COUNT,
    FREE_QUERY,
    RESULT_BOUND,
    RESULT_COLLECTION,
)

#: One identity for a space document: found by a search excerpt, read whole by its reader.
KNOWLEDGE_DOCUMENT_ID = "knowledge_document_id"
#: Where a read window starts or the next one does, in characters of one document.
_WINDOW_OFFSET = SemanticDisposition(
    "control", "Character position of a window within the same document's whole text"
)

# =============================================================================
# Agent Manifest: document_agent
# =============================================================================

DOCUMENT_AGENT_MANIFEST = AgentManifest(
    name="document_agent",
    description=(
        "Agent specialized in the user's own document spaces (uploaded PDFs, "
        "notes, synced files). Semantic search over their content: quotes, "
        "contracts, guides, personal knowledge. Read-only."
    ),
    tools=["search_user_documents_tool", "read_user_document_tool"],
    max_parallel_runs=2,
    default_timeout_ms=settings.default_tool_timeout_ms,
    display=DisplayMetadata(
        emoji="📚",
        i18n_key="document_agent",
        visible=True,
        category="agent",
    ),
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


# =============================================================================
# Tool Manifest: search_user_documents_tool
# =============================================================================

search_user_documents_catalogue_manifest = ToolManifest(
    name="search_user_documents_tool",
    agent="document_agent",
    description=(
        "Semantic (hybrid RAG) search over the USER'S OWN uploaded document "
        "spaces. Returns relevant excerpts with space, filename, document_id and "
        "score. Use for 'in my documents/notes/contracts/quotes' questions and to "
        "cross-check personal documents against emails or web results. To "
        "summarize or answer about a WHOLE document, read it with "
        "read_user_document_tool (its document_id). NOT for cloud-drive file "
        "browsing (file domain) or the public web."
    ),
    parameters=[
        ParameterSchema(
            name="query",
            type="string",
            required=True,
            description=(
                "Semantic search query in the USER'S language (documents are "
                "stored as written — do not translate)."
            ),
            semantic_disposition=FREE_QUERY,
            constraints=[
                ParameterConstraint(kind="min_length", value=2),
                ParameterConstraint(kind="max_length", value=300),
            ],
        ),
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description="Max excerpts to return (1-10, default 5)",
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="documents",
            type="array",
            description="Excerpts: content, space, filename, score",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="documents[].content",
            type="string",
            description="Excerpt text from the user's uploaded file",
            # Verified against the real payload (documents_tools.py): the
            # excerpt IS file content. A document→file identity bridge would
            # need a `file_name` ontology type + a drive consumer — flagged
            # as follow-up (lot 4), not faked here.
            semantic_type="file_content",
        ),
        OutputFieldSchema(
            path="count",
            type="integer",
            description="Number of excerpts returned",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].filename",
            type="string",
            description="Original document filename",
            semantic_type="file_name",
            nullable=True,
        ),
        OutputFieldSchema(
            path="documents[].space",
            type="string",
            description="Knowledge-space display name",
            nullable=True,
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="documents[].score",
            type="number",
            description="Hybrid retrieval relevance score",
            semantic_disposition=SemanticDisposition(
                "description", "Relevance rank of the excerpt in this search, not a measure"
            ),
        ),
        OutputFieldSchema(
            path="documents[].document_id",
            type="string",
            description="The document the excerpt comes from: read_user_document_tool reads it whole",
            semantic_type=KNOWLEDGE_DOCUMENT_ID,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=60,
        est_tokens_out=400,
        est_cost_usd=0.0002,
        est_latency_ms=600,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "search inside my uploaded documents and notes",
        "what does my contract or quote document say",
        "find information in my personal knowledge spaces",
        "look up something in the files I gave you",
        "compare my document with another source",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="🔎",
        i18n_key="search_user_documents",
        visible=True,
        category="tool",
    ),
    tool_category="search",
    # Vectors plus a BM25 bonus (ADR-242): conceptual terms are legitimate here,
    # never a leak the validator should strip (ADR-318).
    text_search_mode="hybrid",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


# =============================================================================
# Tool Manifest: read_user_document_tool
# =============================================================================

read_user_document_catalogue_manifest = ToolManifest(
    name="read_user_document_tool",
    agent="document_agent",
    mutation_policy="read",
    description=(
        "Read ONE document of the user's own spaces WHOLE, by windows: for a summary, a "
        "complete answer, or anything excerpts cannot settle. Chain from "
        "search_user_documents_tool: pass documents[].document_id. A long document comes in "
        "windows: read on with offset=next_offset until next_offset is null."
    ),
    parameters=[
        ParameterSchema(
            name="document_id",
            type="string",
            required=True,
            description="The document_id a search_user_documents_tool excerpt returned",
            semantic_type=KNOWLEDGE_DOCUMENT_ID,
        ),
        ParameterSchema(
            name="offset",
            type="integer",
            required=False,
            description=READ_OFFSET_DESCRIPTION,
            constraints=[ParameterConstraint(kind="minimum", value=0)],
            semantic_disposition=_WINDOW_OFFSET,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="content",
            type="string",
            description="A window of the document's text",
            semantic_type="file_content",
        ),
        OutputFieldSchema(
            path="filename",
            type="string",
            description="Original document filename",
            semantic_type="file_name",
        ),
        OutputFieldSchema(
            path="space",
            type="string",
            description="Knowledge-space name",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="total_chars",
            type="integer",
            description="Length of the whole text",
            semantic_disposition=SemanticDisposition(
                "description", "Length of the document's whole text, in characters"
            ),
        ),
        OutputFieldSchema(
            path="next_offset",
            type="integer",
            description="Where the next window starts; null once the end is read",
            nullable=True,
            semantic_disposition=_WINDOW_OFFSET,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=40,
        est_tokens_out=4000,
        est_cost_usd=0.0001,
        est_latency_ms=300,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "summarize a whole document from my spaces",
        "read my uploaded document from start to end",
        "what does the whole report I gave you say",
        "give me a complete summary of my file",
        "read the full minutes stored in my documents",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="📖",
        i18n_key="read_user_document",
        visible=True,
        category="tool",
    ),
    tool_category="readonly",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)
