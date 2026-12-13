"""Catalogue manifests of the spreadsheet tools, beside the drive's (ADR-369, lot 11).

Out of ``catalogue_manifests.py``, which holds them in ``WORKSPACE_DOCS_TOOL_MANIFESTS`` and
re-exports them, because that module reached its size cap (the ``self_send_manifest.py``
precedent): reading and writing a sheet are one cohesive pair.
"""

from src.core.constants import (
    GOOGLE_DRIVE_SCOPES,
    SHEETS_WRITE_MAX_ROWS,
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
from src.domains.agents.registry.output_declarations import (
    count_output,
    outcome_output,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    CUT_FLAG,
    RESULT_BOUND,
)

read_spreadsheet_catalogue_manifest = ToolManifest(
    name="read_spreadsheet_tool",
    mutation_policy="read",
    # ADR-256: reads.
    tool_category="readonly",
    agent="file_agent",
    description=(
        "**Tool: read_spreadsheet_tool** - Read the CELL VALUES of a "
        "spreadsheet ('read this sheet and answer', budgets, lists, trackers): "
        "a Google Sheet, or an .xlsx or .xlsm workbook on OneDrive. Chain from "
        "get_files_tool: pass files[].id as file_id. "
        "Returns the sheet list, one sheet's values (bounded page) and an "
        "explicit truncation flag. Use get_files_tool for file METADATA."
    ),
    semantic_keywords=[
        "read the values of my google sheet",
        "read my excel workbook",
        "what does this spreadsheet contain",
        "answer from my budget tracking sheet",
        "look up a number in my spreadsheet",
    ],
    parameters=[
        ParameterSchema(
            name="file_id",
            type="string",
            required=True,
            description="File id of the spreadsheet (from get_files_tool)",
            semantic_type="file_id",
        ),
        ParameterSchema(
            name="sheet_name",
            type="string",
            required=False,
            description="Sheet (tab) name; empty = first sheet. Case-insensitive.",
            semantic_disposition=SemanticDisposition(
                "control", "A sheet of the same spreadsheet by its name"
            ),
        ),
        ParameterSchema(
            name="max_rows",
            type="integer",
            required=False,
            description="Max rows to read (default 50)",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=200),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="title", type="string", description="Spreadsheet title", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="sheet",
            type="string",
            description="Sheet actually read",
            semantic_disposition=SemanticDisposition(
                "description", "The sheet this read served, by its name"
            ),
        ),
        OutputFieldSchema(
            path="sheets",
            type="array",
            description="Available sheets",
            semantic_disposition=SemanticDisposition(
                "description", "The spreadsheet's sheets, by name"
            ),
        ),
        OutputFieldSchema(
            path="values",
            type="array",
            description="Rows of cell values",
            semantic_disposition=SemanticDisposition(
                "dynamic", "The cells as rows: a shape the spreadsheet decides"
            ),
        ),
        count_output("returned_rows", "Exact rows returned"),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            description="True when more rows may exist",
            semantic_disposition=CUT_FLAG,
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=600, est_cost_usd=0.002, est_latency_ms=700),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_DRIVE_SCOPES, hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="files",
    reference_examples=["values[0]", "sheet", "returned_rows"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="📊", i18n_key="read_spreadsheet", visible=True, category="tool"),
)


write_spreadsheet_catalogue_manifest = ToolManifest(
    name="write_spreadsheet_tool",
    mutation_policy="draft",
    # ADR-256: WRITES cells. The name carries none of the nine mutation verbs,
    # so it was classified read-only and sat outside the unconverged-plan net.
    tool_category="update",
    agent="file_agent",
    description=(
        "**Tool: write_spreadsheet_tool** - WRITE into a spreadsheet ('add "
        "this expense to my budget sheet'): a Google Sheet, or an .xlsx or "
        ".xlsm workbook on a work OneDrive (a personal OneDrive refuses: it "
        "holds no workbook API). mode='append' "
        "adds rows below the table (default); mode='update' overwrites the "
        "cells of a1_range. Chain from get_files_tool (files[].id as "
        "file_id). Returns a confirmation draft: nothing is written until "
        "the user approves the exact rows/cells shown."
    ),
    semantic_keywords=[
        "add a row to my google sheet",
        "add a row to my excel workbook",
        "write this expense into my budget spreadsheet",
        "update a cell in my tracking sheet",
        "record these values in the spreadsheet",
    ],
    parameters=[
        ParameterSchema(
            name="file_id",
            type="string",
            required=True,
            description="File id of the spreadsheet (from get_files_tool)",
            semantic_type="file_id",
        ),
        ParameterSchema(
            name="values",
            type="array",
            required=True,
            description=f"Row-major cell values, e.g. [['Loyer','1200']]. Max {SHEETS_WRITE_MAX_ROWS} rows.",
            semantic_disposition=SemanticDisposition(
                "control", "Ordered spreadsheet rows to write"
            ),
            schema={
                "type": "array",
                "items": {
                    "type": "array",
                    "x-semantic-disposition": {
                        "category": "control",
                        "reason": "Ordered cells in one spreadsheet row",
                    },
                    "items": {"type": "string", "x-semantic-type": "Text"},
                },
            },
        ),
        ParameterSchema(
            name="mode",
            type="string",
            required=False,
            description="'append' (default) or 'update'",
            constraints=[ParameterConstraint(kind="enum", value=["append", "update"])],
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="a1_range",
            type="string",
            required=False,
            description=(
                "Target cells WITHOUT sheet prefix (update mode): one cell where the rows "
                "start, e.g. 'B2', or a rectangle that holds every row and cell, e.g. 'B2:C3'"
            ),
            semantic_disposition=SemanticDisposition(
                "control", "A cell range of the same sheet, in A1 notation"
            ),
        ),
        ParameterSchema(
            name="sheet_name",
            type="string",
            required=False,
            description="Sheet (tab) name; empty = first sheet. Case-insensitive.",
            semantic_disposition=SemanticDisposition(
                "control", "A sheet of the same spreadsheet by its name"
            ),
        ),
    ],
    outputs=[
        outcome_output("Success"),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=80, est_cost_usd=0.005, est_latency_ms=700),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_DRIVE_SCOPES,
        # Draft-based: HITL is handled by draft_critique (preview before
        # writing), like send_email. hitl_required MUST stay False — the flag
        # only drives ReAct's pre-execution interrupt, redundant for drafts.
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="📊", i18n_key="write_spreadsheet", visible=True, category="tool"
    ),
)


__all__ = [
    "read_spreadsheet_catalogue_manifest",
    "write_spreadsheet_catalogue_manifest",
]
