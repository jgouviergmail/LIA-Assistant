"""Catalogue manifest of the transcription of the user's documents into a dataset (ADR-141).

``extract_documents_data_tool`` transcribes documents WHOLE into ONE table of records,
each checked against its document, and keeps the dataset under a reference. An artefact is
then built on it by that reference (``source_dataset`` of a page or of a generated
document): a dataset nobody could read would have a model copy its figures by hand again,
which is the defect the dataset exists to end.

Its wording lives here once: the manifest reads it for the planner, the ``@tool`` schema
for the ReAct loop (which binds the schema, never the manifest).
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
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    CONTENT_TEXT,
    DISPLAY_LABEL,
    EXACT_COUNT,
    RESULT_COLLECTION,
)

EXTRACT_TOOL_NAME: Final = "extract_documents_data_tool"
#: The reference a dataset is kept and read by.
DOCUMENT_DATASET_ID: Final = "document_dataset_id"

EXTRACT_DOCUMENTS_DESCRIPTION: Final = (
    "Transcribe documents of the USER'S OWN spaces into ONE table of records, every "
    "document WHOLE: the DATA a set of documents gives (every line of every invoice, "
    "every decision of every meeting, every result of every report), where a search "
    "gives excerpts and a read gives text. Each transcription is checked line by line "
    "against its document.\n\n"
    "Pass document_ids (the document_id values a list_user_documents_tool listing or a "
    "search excerpt returned) and purpose: what the data is for, which tells what ONE "
    "record is. Every document is transcribed whole, whatever the purpose names.\n"
    "Returns dataset (the reference the whole data is kept under), the record type "
    "(record_is, document_fields, record_fields), documents (each with its counts and "
    "what the check found: lines_checked, lines_held, unresolved), data_bytes and "
    "not_transcribed. A small dataset comes with its records (shown=all), a large one "
    "with a sample.\n"
    "To build a page or a document on the data, pass the reference as source_dataset to "
    "generate_interactive_page or generate_document: it then holds ALL the records, and "
    "none is copied by hand."
)
EXTRACT_DOCUMENT_IDS_DESCRIPTION: Final = (
    f"The documents to transcribe, one or several (at most {DOCUMENTS_PER_CALL}): the "
    "document_id values a listing or a search excerpt returned."
)
EXTRACT_PURPOSE_DESCRIPTION: Final = (
    "What the data is for, in the person's own words (their request): it tells what ONE "
    "record is, an invoice line, a decision, a measurement. Never a list of fields: every "
    "document is transcribed whole."
)
EXTRACT_DATASET_DESCRIPTION: Final = (
    "Only to ADD documents to a dataset this conversation already made: its reference "
    "(the dataset value returned). The documents take its record type. A document it "
    "already holds is replaced by its new transcription. Leave empty to make a new "
    "dataset."
)

_LINE_COUNT = SemanticDisposition("description", "A count of lines of one document's text")

extract_documents_data_catalogue_manifest = ToolManifest(
    name=EXTRACT_TOOL_NAME,
    agent="document_agent",
    mutation_policy="read",
    description=EXTRACT_DOCUMENTS_DESCRIPTION,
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
            description=EXTRACT_DOCUMENT_IDS_DESCRIPTION,
            semantic_type=KNOWLEDGE_DOCUMENT_ID,
        ),
        ParameterSchema(
            name="purpose",
            type="string",
            required=True,
            description=EXTRACT_PURPOSE_DESCRIPTION,
            semantic_disposition=SemanticDisposition(
                "description", "What the data is for, in the person's words; names no object"
            ),
        ),
        ParameterSchema(
            name="dataset",
            type="string",
            required=False,
            description=EXTRACT_DATASET_DESCRIPTION,
            semantic_type=DOCUMENT_DATASET_ID,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="dataset",
            type="string",
            description=(
                "The reference the whole dataset is kept under: what a page or a document "
                "takes as source_dataset"
            ),
            semantic_type=DOCUMENT_DATASET_ID,
        ),
        OutputFieldSchema(
            path="record_is",
            type="string",
            description="What one record stands for",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="document_fields",
            type="array",
            description="The fields that say what a document is as a whole",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="document_fields[].name",
            type="string",
            description="A document field's name",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="document_fields[].meaning",
            type="string",
            description="What the field holds",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="record_fields",
            type="array",
            description="The fields every record comes with",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="record_fields[].name",
            type="string",
            description="A record field's name",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="record_fields[].meaning",
            type="string",
            description="What the field holds",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="documents",
            type="array",
            description="The documents of the dataset",
            semantic_type="KnowledgeDocument",
        ),
        OutputFieldSchema(
            path="documents[].document_id",
            type="string",
            description="A transcribed document",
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
            path="documents[].document",
            type="object",
            description="What the document is as a whole, by document field",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="documents[].records",
            type="array",
            nullable=True,
            description="Its records, by record field (shown=all only)",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="documents[].remarks",
            type="array",
            nullable=True,
            description=(
                "What it says that belongs to no record, then the lines the transcription "
                "left, as the document writes them (shown=all only)"
            ),
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="documents[].record_count",
            type="integer",
            description="How many records the document gave",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].remark_count",
            type="integer",
            description="How many remarks the document gave",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].lines_checked",
            type="integer",
            description="Its lines that hold a number or a sentence",
            semantic_disposition=_LINE_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].lines_held",
            type="integer",
            description="Those the transcription holds",
            semantic_disposition=_LINE_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].furniture",
            type="integer",
            description="Missing lines declared page furniture (an address, a page number)",
            semantic_disposition=_LINE_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].unresolved",
            type="integer",
            description="Lines its transcription left: kept among its remarks as written",
            semantic_disposition=_LINE_COUNT,
        ),
        OutputFieldSchema(
            path="documents[].unwritten",
            type="integer",
            description="Transcribed values the document does not write",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="shown",
            type="string",
            description="all when the records are in documents, sample when only sample is",
            semantic_disposition=SemanticDisposition(
                "control", "Whether the result carries every record or a sample; a closed word"
            ),
        ),
        OutputFieldSchema(
            path="sample",
            type="object",
            nullable=True,
            description="The first records of one document, when the dataset is large",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="document_count",
            type="integer",
            description="Documents the dataset holds",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="record_count",
            type="integer",
            description="Records the dataset holds",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="remark_count",
            type="integer",
            description="Remarks the dataset holds",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="data_bytes",
            type="integer",
            description=(
                "What the data weighs where a page carries it, in bytes: what the bound of "
                "a page's data is read against"
            ),
            semantic_disposition=SemanticDisposition(
                "description", "Size of the dataset's data in bytes; a measure, not an object"
            ),
        ),
        OutputFieldSchema(
            path="unresolved_lines",
            type="integer",
            description=(
                "Lines the transcriptions left, in all: the data keeps them among the remarks, "
                "as the documents write them"
            ),
            semantic_disposition=_LINE_COUNT,
        ),
        OutputFieldSchema(
            path="unresolved_documents",
            type="integer",
            description="Documents that have such lines",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="unresolved_in",
            type="array",
            description="These documents, each with its count and its first lines",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="unresolved_in[].file",
            type="string",
            description="Display name of one of them",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="unresolved_in[].lines",
            type="integer",
            description="How many of its lines the transcription left",
            semantic_disposition=_LINE_COUNT,
        ),
        OutputFieldSchema(
            path="unresolved_in[].quoted",
            type="array",
            description="The first of these lines, as the document writes them",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="unwritten_values",
            type="integer",
            description="Transcribed values their documents do not write, in all",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="unwritten_documents",
            type="integer",
            description="Documents that have such values",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="unwritten_in",
            type="array",
            description="These documents, each with its count and its first values",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="unwritten_in[].file",
            type="string",
            description="Display name of one of them",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="unwritten_in[].values",
            type="integer",
            description="How many transcribed values it does not write",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="unwritten_in[].quoted",
            type="array",
            description="The first of these values, as they were transcribed",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            description="True when documents asked were left untranscribed",
            semantic_disposition=SemanticDisposition(
                "description", "Whether documents asked for are missing from the dataset"
            ),
        ),
        OutputFieldSchema(
            path="not_transcribed",
            type="array",
            nullable=True,
            description="The documents asked that were not transcribed, with the reason",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="not_transcribed[].document_id",
            type="string",
            description="A document asked that the dataset does not hold",
            semantic_disposition=SemanticDisposition(
                "description", "An identifier given to the call that was not transcribed"
            ),
        ),
        OutputFieldSchema(
            path="not_transcribed[].reason",
            type="string",
            description=(
                "not_found, not_ready, empty, failed, refused, usage_limit, out_of_time "
                "(call again with these documents and the dataset) or too_long (read it "
                "whole instead)"
            ),
            semantic_disposition=SemanticDisposition(
                "description", "Why one document was not transcribed; a closed code"
            ),
        ),
    ],
    cost=CostProfile(
        est_tokens_in=60,
        est_tokens_out=3000,
        est_cost_usd=0.1,
        est_latency_ms=150_000,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    # The reference is the dataset's own; the documents it names are typed where they sit.
    result_class="DocumentDataset",
    semantic_keywords=[
        "every figure of all my documents as a table",
        "the data of every report in my space",
        "all the lines of all my invoices",
        "a page or a chart built from every document of a set",
        "compare what each of my documents gives",
        "extract the records of my documents",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="🧮",
        i18n_key="extract_documents_data",
        visible=True,
        category="tool",
    ),
    tool_category="readonly",
    binding_unit=DOCUMENT_READING_UNIT,
    version="1.0.0",
    updated_at=datetime.now(UTC),
)
