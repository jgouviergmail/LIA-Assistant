"""Catalogue manifest of the whole read of the user's documents (ADR-141).

``read_user_document_tool`` reads one document or several WHOLE, by stated windows. Its
wording lives here once: the manifest reads it for the planner, the ``@tool`` schema for
the ReAct loop (which binds the schema, never the manifest).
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
from src.domains.agents.registry.read_offset import READ_OFFSET_DESCRIPTION
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import DISPLAY_LABEL, RESULT_COLLECTION

#: Where a read window starts or the next one does, in characters of the text read.
_WINDOW_OFFSET = SemanticDisposition(
    "control", "Character position of a window within the same documents' whole text"
)

READ_DOCUMENTS_DESCRIPTION: Final = (
    "Read documents of the USER'S OWN spaces WHOLE, by windows: for a summary, a complete "
    "answer, or anything excerpts cannot settle. One document or several, read one after "
    "the other as one text, each announced by a line naming it.\n\n"
    "Pass document_ids: the document_id values a listing (list_user_documents_tool) or a "
    "search excerpt (search_user_documents_tool) returned. A long text comes in windows: "
    "read on with the same document_ids and offset=next_offset until next_offset is null.\n"
    "Returns documents (document_id, filename, space, start, chars), content (a window of "
    "the text), total_chars and next_offset; not_read names what could not be read."
)
READ_DOCUMENT_IDS_DESCRIPTION: Final = (
    f"The documents to read whole, one or several (at most {DOCUMENTS_PER_CALL}): the "
    "document_id values a listing or a search excerpt returned."
)

read_user_document_catalogue_manifest = ToolManifest(
    name="read_user_document_tool",
    agent="document_agent",
    mutation_policy="read",
    description=READ_DOCUMENTS_DESCRIPTION,
    parameters=[
        ParameterSchema(
            name="document_ids",
            schema={
                "type": "array",
                "items": {"type": "string", "x-semantic-type": KNOWLEDGE_DOCUMENT_ID},
                "minItems": 1,
                "maxItems": DOCUMENTS_PER_CALL,
            },
            type="array",
            required=True,
            description=READ_DOCUMENT_IDS_DESCRIPTION,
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
            description="A window of the documents' text",
            semantic_type="file_content",
        ),
        OutputFieldSchema(
            path="documents",
            type="array",
            description="The documents read, in the order of the text",
            semantic_type="KnowledgeDocument",
        ),
        OutputFieldSchema(
            path="documents[].document_id",
            type="string",
            description="A document read",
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
            path="documents[].start",
            type="integer",
            description="Where the document starts in the whole text",
            semantic_disposition=_WINDOW_OFFSET,
        ),
        OutputFieldSchema(
            path="documents[].chars",
            type="integer",
            description="Length of the document's own text",
            semantic_disposition=SemanticDisposition(
                "description", "Length of one document's whole text, in characters"
            ),
        ),
        OutputFieldSchema(
            path="total_chars",
            type="integer",
            description="Length of the whole text",
            semantic_disposition=SemanticDisposition(
                "description", "Length of the whole text read, in characters"
            ),
        ),
        OutputFieldSchema(
            path="next_offset",
            type="integer",
            description="Where the next window starts; null once the end is read",
            nullable=True,
            semantic_disposition=_WINDOW_OFFSET,
        ),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            description="True while the text goes on after this window",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the text read goes on after the window returned"
            ),
        ),
        OutputFieldSchema(
            path="not_read",
            type="array",
            nullable=True,
            description="The identifiers asked that named no readable document, with the reason",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="not_read[].document_id",
            type="string",
            description="An identifier asked that was not read",
            semantic_disposition=SemanticDisposition(
                "description", "An identifier given to the call that named no readable document"
            ),
        ),
        OutputFieldSchema(
            path="not_read[].reason",
            type="string",
            description="not_found, or not_ready while the document is being indexed",
            semantic_disposition=SemanticDisposition(
                "description", "Why one identifier was not read; a closed code"
            ),
        ),
    ],
    cost=CostProfile(
        est_tokens_in=60,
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
        "read every one of these documents in full",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="📖",
        i18n_key="read_user_document",
        visible=True,
        category="tool",
    ),
    tool_category="readonly",
    binding_unit=DOCUMENT_READING_UNIT,
    version="2.0.0",
    updated_at=datetime.now(UTC),
)
