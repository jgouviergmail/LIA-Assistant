"""Catalogue manifest of ``get_inbox_analysis_tool`` — what the inbox analysis shows (L10b).

« What is urgent in my mail? » has an answer already, where the person's inbox analysis runs
(« Tools › Mail », 2026-11-24): every mail of the inbox it covers sorted into one category, the
most pressing first, judged at the reading. The tool reads THAT — the panel's own reading
(``mail_analysis.panel.read_panel``) —, never a second judgement of the same mails.

Beside ``catalogue_manifests.py`` because that module is at its size cap (the
``self_send_manifest.py`` precedent). The vocabulary published here is the analysis' own
(``MailCategory``), pinned to it by a test; the bound is the setting the tool enforces
(ADR-184). Registered where the analysis ships (``MAIL_ANALYSIS_ENABLED``), removed by the
operator's switch (``CapabilitySpec.tools``), offered to an account whose analysis is on
(``inbox_analysis_availability``).
"""

from datetime import UTC, datetime
from typing import Final, Literal, get_args

from src.core.config import settings
from src.domains.agents.constants import AGENT_EMAIL
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.output_declarations import collection_output
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    CONTENT_TEXT,
    CUT_FLAG,
    DISPLAY_LABEL,
    EXACT_COUNT,
    RESULT_BOUND,
)

#: The tool's one name: the manifest, the function and every list that names it.
INBOX_ANALYSIS_TOOL_NAME: Final = "get_inbox_analysis_tool"

#: A category the analysis shows a mail in — ``MailCategory``, pinned to it by a test.
InboxAnalysisCategory = Literal["urgent", "action", "important", "information", "billing", "noise"]
INBOX_ANALYSIS_CATEGORIES: tuple[str, ...] = get_args(InboxAnalysisCategory)

#: What the analysis says of a mail: its own judgement, read by the person, filtered on.
_JUDGEMENT = SemanticDisposition(
    "description", "The analysis' own reading of the mail: a vocabulary value, names no object"
)
#: A moment that describes the mail itself; it is no time to act at.
_MAIL_MOMENT = SemanticDisposition(
    "description", "When something happened to the mail, on the person's wall; describes it"
)
#: Money as the mail writes it: kept beside its currency, never computed with alone.
_WRITTEN_MONEY = SemanticDisposition(
    "description", "Money as the mail writes it, read with the currency it states beside it"
)

#: The wording of the tool's parameters, read by the manifest AND the schema.
INBOX_ANALYSIS_CATEGORY_DESCRIPTION = (
    "Only the mails of this category, as the analysis shows them: urgent, action (something to "
    "do), important, information, billing (money), noise. Omitted: every category, the most "
    "pressing first."
)
INBOX_ANALYSIS_MAX_RESULTS_DESCRIPTION = (
    f"Most mails to list, 1 to {settings.mail_analysis_tool_max_rows} (default: the maximum), "
    "the most pressing first. The counts are always exact."
)

get_inbox_analysis_catalogue_manifest = ToolManifest(
    name=INBOX_ANALYSIS_TOOL_NAME,
    agent=AGENT_EMAIL,
    concurrency_safe=True,
    result_reuse_ttl_seconds=30,
    description=(
        "**Tool: get_inbox_analysis_tool** - What the user's INBOX ANALYSIS shows (Tools > "
        "Mail): every mail of the inbox it covers, sorted into one category — urgent, action, "
        "important, information, billing, noise — the most pressing first, each with its "
        "sender, subject, what it says, its deadline or appointment, what it calls for "
        "(reply, event, task, reminder) and the money it states; and the EXACT count per "
        "category. Use it for 'what is urgent in my mail', 'what do my e-mails ask me to do', "
        "'which bills arrived', 'anything important in my inbox': it is the analysis' own "
        "judgement, so answer from it rather than judging the mails again. A row's "
        "`message_id` opens the mail with get_emails_tool. NOT a search of the mailbox "
        "(get_emails_tool)."
    ),
    parameters=[
        ParameterSchema(
            name="category",
            type="string",
            required=False,
            description=INBOX_ANALYSIS_CATEGORY_DESCRIPTION,
            constraints=[ParameterConstraint(kind="enum", value=list(INBOX_ANALYSIS_CATEGORIES))],
            semantic_disposition=SemanticDisposition(
                "control", "Keeps the mails of one category of the analysis' vocabulary"
            ),
        ),
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description=INBOX_ANALYSIS_MAX_RESULTS_DESCRIPTION,
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=settings.mail_analysis_tool_max_rows),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="state",
            type="string",
            description="used, empty, not_read_yet (no read of the mailbox yet), disabled (off)",
            semantic_disposition=SemanticDisposition(
                "description", "Why the rows hold what they hold (ADR-292); names no object"
            ),
        ),
        OutputFieldSchema(
            path="rows",  # Each row judges one mail: its fields are the mail's.
            type="array",
            description="The mails, most pressing first",
            semantic_type="EmailMessage",
        ),
        OutputFieldSchema(
            path="rows[].message_id",
            type="string",
            description="The mail's id: get_emails_tool opens it",
            semantic_type="message_id",
        ),
        OutputFieldSchema(
            path="rows[].thread_id",
            type="string",
            nullable=True,
            description="Its conversation, as get_emails_tool names it, when the provider does",
            semantic_type="thread_id",
        ),
        OutputFieldSchema(
            path="rows[].subject",
            type="string",
            description="Its subject",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="rows[].sender",
            type="string",
            description="Who wrote it, as the mail names them",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path="rows[].sender_address",
            type="string",
            description="The sender's address",
            semantic_type="email_address",
        ),
        OutputFieldSchema(
            path="rows[].category",
            type="string",
            description="Its category",
            semantic_disposition=_JUDGEMENT,
        ),
        OutputFieldSchema(
            path="rows[].summary",
            type="string",
            description="What it says",
            semantic_disposition=CONTENT_TEXT,
        ),
        OutputFieldSchema(
            path="rows[].deadline",
            type="string",
            nullable=True,
            description="The civil day it asks something by (YYYY-MM-DD), in no timezone",
            semantic_type="Date",
        ),
        collection_output(
            "rows[].appointment",
            "The appointment it sets or moves: an instant or a whole day",
            kind="object",
            nullable=True,
        ),
        OutputFieldSchema(
            path="rows[].appointment.start",
            type="string",
            nullable=True,
            description="Its start when the mail says a time: an instant on the person's wall",
            semantic_type="event_start_datetime",
        ),
        OutputFieldSchema(
            path="rows[].appointment.day",
            type="string",
            nullable=True,
            description="Its day when the mail says no time: a whole day (YYYY-MM-DD)",
            semantic_type="Date",
        ),
        OutputFieldSchema(
            path="rows[].needs",
            type="array",
            description="What it calls for: reply, event, task, reminder",
            semantic_disposition=_JUDGEMENT,
        ),
        collection_output(
            "rows[].bill",
            "The money it states: amount, currency, debit or credit",
            kind="object",
            nullable=True,
        ),
        OutputFieldSchema(
            path="rows[].bill.amount",
            type="string",
            nullable=True,
            description="The total as the mail writes it, digits and separators kept",
            semantic_disposition=_WRITTEN_MONEY,
        ),
        OutputFieldSchema(
            path="rows[].bill.currency",
            type="string",
            nullable=True,
            description="Its ISO 4217 code; absent when the mail states none (never assumed)",
            semantic_disposition=_WRITTEN_MONEY,
        ),
        OutputFieldSchema(
            path="rows[].bill.direction",
            type="string",
            nullable=True,
            description="debit (the person pays) or credit (the person is paid)",
            semantic_disposition=_JUDGEMENT,
        ),
        OutputFieldSchema(
            path="rows[].proposed_label",
            type="string",
            nullable=True,
            description=(
                "The person's own label (Gmail) or folder it belongs under, as the analysis "
                "proposes; never applied by itself, absent when none fits"
            ),
            semantic_disposition=_JUDGEMENT,
        ),
        OutputFieldSchema(
            path="rows[].answered",
            type="string",
            nullable=True,
            description=(
                "When the person answered it, when the mailbox could tell; absent is NOT "
                "« unanswered »"
            ),
            semantic_disposition=_MAIL_MOMENT,
        ),
        OutputFieldSchema(
            path="counts",
            type="object",
            description="EXACT mails per category and in analysis",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="matching",
            type="integer",
            description="EXACT mails the filter keeps",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="listed",
            type="integer",
            description="Mails listed here",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="truncated",
            type="boolean",
            description="More matching mails than listed",
            semantic_disposition=CUT_FLAG,
        ),
    ],
    cost=CostProfile(est_tokens_in=40, est_tokens_out=900, est_cost_usd=0.0, est_latency_ms=400),
    permissions=PermissionProfile(
        # LIA's own record of the person's mail: the mailbox is read by the analysis' door.
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "what is urgent in my mail",
        "what do my e-mails ask me to do",
        "which bills or invoices arrived by e-mail",
        "anything important in my inbox today",
        "my inbox sorted by priority",
    ],
    reference_examples=["rows[0].message_id", "counts.urgent"],
    display=DisplayMetadata(
        emoji="📥", i18n_key="get_inbox_analysis", visible=True, category="tool"
    ),
    tool_category="search",
    # The person's own record, read when asked — not an enrichment of another request.
    initiative_eligible=False,
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


__all__ = [
    "INBOX_ANALYSIS_CATEGORIES",
    "INBOX_ANALYSIS_CATEGORY_DESCRIPTION",
    "INBOX_ANALYSIS_MAX_RESULTS_DESCRIPTION",
    "INBOX_ANALYSIS_TOOL_NAME",
    "InboxAnalysisCategory",
    "get_inbox_analysis_catalogue_manifest",
]
