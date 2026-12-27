"""Catalogue manifests for Documents tools (P1, ADR-141).

User RAG spaces as an active routable capability. Internal, no OAuth,
read-only — the passive response-context injection is unchanged.

Three reads, one family: a search answers passages (here), a listing answers documents
(``list_manifest``: the exact content of a space, or every document ranked by a subject), a
reader reads documents whole (``read_manifest``). A tool's wording lives once, beside its
manifest: the manifest reads it for the planner, the ``@tool`` schema for the ReAct loop,
which binds the schema and never the manifest.
"""

from datetime import UTC, datetime
from typing import Final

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
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    CUT_FLAG,
    DISPLAY_LABEL,
    EXACT_COUNT,
    FREE_QUERY,
    RESULT_BOUND,
    RESULT_COLLECTION,
)

#: One identity for a space document: found by a search excerpt or a listing, read whole by
#: its reader.
KNOWLEDGE_DOCUMENT_ID = "knowledge_document_id"
#: How many documents one call lists, or reads whole: a page of a listing is what one whole
#: read takes, so the two publish and enforce ONE bound.
DOCUMENTS_PER_CALL: Final = settings.rag_spaces_document_page_max
#: The listing and the whole read are ONE affordance (ADR-293): a document identified and
#: never read is a dead end, so the ReAct loop binds the two together or not at all. The
#: search stands beside them on a seat of its own: it answers a precise question alone.
DOCUMENT_READING_UNIT: Final = "user_document_reading"
#: Where an excerpt lies in its document, counted in parts: a place, never an identifier.
_DOCUMENT_PLACE = SemanticDisposition(
    "description", "Place of the excerpt among the parts of its own document"
)

SEARCH_DOCUMENTS_DESCRIPTION: Final = (
    "Search the USER'S OWN document spaces by meaning (hybrid RAG): the passages that "
    "best answer a precise question, each with its space, filename, document_id, score "
    "and its part of its document.\n\n"
    "The passages are a SAMPLE, and the result says what it covers: how many passages "
    "matched (truncated when some are not shown) and what each space it touches holds. "
    "Use it for a precise question about the user's documents, notes, contracts or "
    "quotes, and to cross-check them against emails or web results.\n"
    "- A request about a SET of documents (all of them, each of them, every period): "
    "list them with list_user_documents_tool, never by repeated searches.\n"
    "- A summary or an answer about a WHOLE document: read it with "
    "read_user_document_tool (document_ids, one or several).\n"
    "NOT for cloud-drive file browsing (file domain) or the public web."
)
SEARCH_QUERY_DESCRIPTION: Final = (
    "Semantic search query in the USER'S language (documents are stored as written: do "
    "not translate)."
)
SEARCH_MAX_RESULTS_DESCRIPTION: Final = "Max excerpts to return (1-10, default 5)."

# =============================================================================
# Agent Manifest: document_agent
# =============================================================================

DOCUMENT_AGENT_MANIFEST = AgentManifest(
    name="document_agent",
    description=(
        "Agent specialized in the user's own document spaces (uploaded PDFs, "
        "notes, synced files). Semantic search over their content, the list of "
        "the documents a space holds or a subject concerns, and whole reads: "
        "quotes, contracts, guides, personal knowledge. Read-only."
    ),
    tools=[
        "search_user_documents_tool",
        "list_user_documents_tool",
        "read_user_document_tool",
        "extract_documents_data_tool",
    ],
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
    description=SEARCH_DOCUMENTS_DESCRIPTION,
    parameters=[
        ParameterSchema(
            name="query",
            type="string",
            required=True,
            description=SEARCH_QUERY_DESCRIPTION,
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
            description=SEARCH_MAX_RESULTS_DESCRIPTION,
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="documents",
            type="array",
            description="Excerpts: content, space, filename, score",
            semantic_type="KnowledgeDocument",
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
            # ``semantic_type`` alone: the reader's parameter of the same type takes it.
        ),
        OutputFieldSchema(
            path="documents[].part",
            type="integer",
            nullable=True,
            description="Where the excerpt lies in its document: its part, from 1",
            semantic_disposition=_DOCUMENT_PLACE,
        ),
        OutputFieldSchema(
            path="documents[].parts",
            type="integer",
            nullable=True,
            description="How many parts its document holds; 1 means the excerpt is the whole document",
            semantic_disposition=_DOCUMENT_PLACE,
        ),
        OutputFieldSchema(
            path="matched",
            type="integer",
            nullable=True,
            description="Passages that matched the query; a floor when matched_at_least is true",
            semantic_disposition=SemanticDisposition(
                "description", "Number of passages the search admitted, exact or a stated floor"
            ),
        ),
        OutputFieldSchema(
            path="matched_at_least",
            type="boolean",
            nullable=True,
            description="True when the search stopped looking at its bound: more may match",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the matched figure is a floor rather than an exact count"
            ),
        ),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            nullable=True,
            description="True when passages that matched are not among the excerpts returned",
            semantic_disposition=CUT_FLAG,
        ),
        OutputFieldSchema(
            path="spaces",
            type="array",
            nullable=True,
            description="What each space the excerpts come from holds",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="spaces[].space",
            type="string",
            description="Knowledge-space display name",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="spaces[].documents_shown",
            type="integer",
            description="Documents of the space the excerpts come from",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="spaces[].documents",
            type="integer",
            description="Documents the space holds in all",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="spaces[].passages",
            type="integer",
            description="Passages the space holds in all",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].sent_at",
            type="string",
            nullable=True,
            description=(
                "Excerpt of a followed mail thread only: when its message was sent "
                "(ISO 8601, UTC, to the minute)"
            ),
            semantic_disposition=SemanticDisposition(
                "description", "The thread's own stamp of the excerpt's message, read with it"
            ),
        ),
        OutputFieldSchema(
            path="documents[].sender",
            type="string",
            nullable=True,
            description=(
                "Excerpt of a followed mail thread only: who sent its message, as the "
                "thread names them (RFC 5322 name-addr)"
            ),
            semantic_disposition=SemanticDisposition(
                "description", "The sender line of the excerpt's message, never a resolved person"
            ),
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
