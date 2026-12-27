"""Catalogue manifest of the listing of the user's documents (ADR-141).

``list_user_documents_tool`` answers WHICH documents a request about a set is about: the
exact content of a space, or every document ranked by a subject, each with its opening
words. Its wording lives here once: the manifest reads it for the planner, the ``@tool``
schema for the ReAct loop (which binds the schema, never the manifest).
"""

from datetime import UTC, datetime
from typing import Final

from src.domains.agents.documents.catalogue_manifests import (
    DOCUMENT_READING_UNIT,
    DOCUMENTS_PER_CALL,
    KNOWLEDGE_DOCUMENT_ID,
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
    CONTENT_TEXT,
    CUT_FLAG,
    DISPLAY_LABEL,
    EXACT_COUNT,
    FREE_QUERY,
    RESULT_BOUND,
)

#: Words matched against names the person gave: they designate nothing by themselves.
_NAME_WORDS = SemanticDisposition(
    "control", "Free words matched against a display name; never an identifier"
)
#: Where a page of a listing starts, counted in documents.
_PAGE_OFFSET = SemanticDisposition("control", "Position of a page within the same listing")

LIST_DOCUMENTS_DESCRIPTION: Final = (
    "List documents of the USER'S OWN spaces: the exact content of a space, or every "
    "document ranked by how well it matches a subject. A search returns passages; this "
    "returns documents.\n\n"
    "Use it for a request about a SET of documents (all of them, each of them, every "
    "period, a whole folder): find WHICH documents before reading or using them.\n"
    "- subject: every document ranked by its best passage for that subject, most relevant "
    "first, each with its relevance. A ranking is never a selection: keep the documents "
    "the request is about, and ask for the next page while documents still belong to the "
    "set.\n"
    "- space, name_contains: the exact list of a space's documents, or of the files whose "
    "name holds some words.\n"
    "Each document comes with its opening words (whom or what it is about, its period): "
    "two documents with look-alike names are told apart by their opening. Read the "
    "documents you keep whole with read_user_document_tool; when the request is about "
    "the DATA they give (every figure, every line, for a page, a table or a chart), "
    "transcribe them into a dataset with extract_documents_data_tool.\n"
    "Returns documents (document_id, filename, space, parts, opening, relevance), "
    "document_ids (the page's identifiers, in order), returned, total (exact) and "
    "next_offset."
)
LIST_SUBJECT_DESCRIPTION: Final = (
    "What the documents are about, in the documents' language: the SUBJECT of the request "
    "(whose documents, of which kind), never its instruction (make a page, summarise). "
    "Ranks every document by relevance."
)
LIST_SPACE_DESCRIPTION: Final = (
    "Words of the name of one of the user's spaces: lists the documents of that space alone."
)
LIST_NAME_DESCRIPTION: Final = "Words a file's name must hold."
LIST_LIMIT_DESCRIPTION: Final = (
    f"How many documents to list (1 to {DOCUMENTS_PER_CALL}, default {DOCUMENTS_PER_CALL})."
)
LIST_OFFSET_DESCRIPTION: Final = (
    "Where the page starts: a previous page's next_offset. 0 starts at the first document."
)

list_user_documents_catalogue_manifest = ToolManifest(
    name="list_user_documents_tool",
    agent="document_agent",
    mutation_policy="read",
    description=LIST_DOCUMENTS_DESCRIPTION,
    parameters=[
        ParameterSchema(
            name="subject",
            type="string",
            required=False,
            description=LIST_SUBJECT_DESCRIPTION,
            semantic_disposition=FREE_QUERY,
            constraints=[ParameterConstraint(kind="max_length", value=300)],
        ),
        ParameterSchema(
            name="space",
            type="string",
            required=False,
            description=LIST_SPACE_DESCRIPTION,
            semantic_disposition=_NAME_WORDS,
        ),
        ParameterSchema(
            name="name_contains",
            type="string",
            required=False,
            description=LIST_NAME_DESCRIPTION,
            semantic_disposition=_NAME_WORDS,
        ),
        ParameterSchema(
            name="limit",
            type="integer",
            required=False,
            description=LIST_LIMIT_DESCRIPTION,
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=DOCUMENTS_PER_CALL),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
        ParameterSchema(
            name="offset",
            type="integer",
            required=False,
            description=LIST_OFFSET_DESCRIPTION,
            constraints=[ParameterConstraint(kind="minimum", value=0)],
            semantic_disposition=_PAGE_OFFSET,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="documents",
            type="array",
            description="The documents of this page: document_id, filename, space, parts, opening",
            semantic_type="KnowledgeDocument",
        ),
        OutputFieldSchema(
            path="document_ids",
            type="array",
            description=(
                "The identifiers of every document of this page, in order: what "
                "read_user_document_tool takes to read the whole page"
            ),
            semantic_type=KNOWLEDGE_DOCUMENT_ID,
        ),
        OutputFieldSchema(
            path="documents[].document_id",
            type="string",
            description="The document: read_user_document_tool reads it whole",
            semantic_type=KNOWLEDGE_DOCUMENT_ID,
        ),
        OutputFieldSchema(
            path="documents[].filename",
            type="string",
            description="Its display name",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="documents[].space",
            type="string",
            description="Knowledge-space display name",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="documents[].parts",
            type="integer",
            description="How many parts the document holds: its size",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].opening",
            type="string",
            description="The document's first words: whom or what it is about",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="documents[].relevance",
            type="number",
            nullable=True,
            description="With a subject: how well its best passage matches it",
            semantic_disposition=SemanticDisposition(
                "description", "Relevance rank of the document in this listing, not a measure"
            ),
        ),
        OutputFieldSchema(
            path="returned",
            type="integer",
            description="Number of documents in this page",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="total",
            type="integer",
            description="Exact number of documents the whole listing holds",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="next_offset",
            type="integer",
            nullable=True,
            description="Where the next page starts; null once the last page is listed",
            semantic_disposition=_PAGE_OFFSET,
        ),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            description="True when documents of the listing remain after this page",
            semantic_disposition=CUT_FLAG,
        ),
        OutputFieldSchema(
            path="active_spaces",
            type="array",
            nullable=True,
            description=(
                "Only when a space was named that the account does not have: the names of "
                "its active spaces"
            ),
            semantic_disposition=DISPLAY_LABEL,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=60,
        est_tokens_out=2500,
        est_cost_usd=0.0002,
        est_latency_ms=1200,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    # Every root field of the result is a property of the documents it lists.
    result_class="KnowledgeDocument",
    semantic_keywords=[
        "all my documents about a subject",
        "every document of one of my spaces",
        "which documents do I have on this",
        "list the files of my knowledge space",
        "use each of my documents of this kind",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="🗂️",
        i18n_key="list_user_documents",
        visible=True,
        category="tool",
    ),
    tool_category="search",
    binding_unit=DOCUMENT_READING_UNIT,
    version="1.0.0",
    updated_at=datetime.now(UTC),
)
