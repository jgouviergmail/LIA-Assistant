"""Catalogue manifests for the mailbox settings tool family (lot I, 2026-08; ADR-369, lot 12).

Split from ``catalogue_manifests`` (size-frozen by the file-size ratchet):
one cohesive family — reading mailbox settings and the HITL-drafted vacation
responder write — registered by the catalogue loader via
``GMAIL_SETTINGS_TOOL_MANIFESTS``.
"""

from src.core.constants import GOOGLE_GMAIL_SCOPES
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
    EXACT_COUNT,
    FREE_QUERY,
    OUTCOME_FLAG,
    RESULT_COLLECTION,
)

# ============================================================================
# 1. GET GMAIL SETTINGS
# ============================================================================
_get_mailbox_settings_desc = (
    "**Tool: get_mailbox_settings_tool** - Read the mailbox's settings.\n"
    "\n"
    "Returns the vacation responder state (enabled, subject, body, dates), the "
    "exact list of filters (id, criteria and actions) and the send-as aliases.\n"
    "Use for 'is my auto-reply on?', 'what filters do I have?', or before "
    "changing the vacation responder. Gmail and Outlook, no parameters."
)

get_mailbox_settings_catalogue_manifest = ToolManifest(
    name="get_mailbox_settings_tool",
    tool_category="search",
    agent="email_agent",
    description=_get_mailbox_settings_desc,
    semantic_keywords=[
        "gmail settings",
        "vacation responder status",
        "auto reply status",
        "out of office status",
        "list email filters",
        "email aliases",
        "send as addresses",
    ],
    parameters=[],
    outputs=[
        OutputFieldSchema(
            path="vacation_responder",
            type="object",
            description="Auto-reply state",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="vacation_responder.body",
            type="string",
            description="Auto-reply text body",
            semantic_type="email_body",
        ),
        OutputFieldSchema(
            path="vacation_responder.enabled",
            type="boolean",
            description="Auto-reply on/off",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the vacation responder is on"
            ),
        ),
        OutputFieldSchema(
            path="filters",
            type="array",
            description="Filters or Outlook rules",
            semantic_type="EmailFilter",
        ),
        OutputFieldSchema(
            path="filters[].id",
            type="string",
            description="Filter id",
            semantic_type="email_filter_id",
        ),
        OutputFieldSchema(
            path="filter_count",
            type="integer",
            description="Exact filter count",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="send_as",
            type="array",
            description="Send-as aliases",
            semantic_type="MailboxIdentity",
        ),
        OutputFieldSchema(
            path="send_as[].email",
            type="string",
            description="Send-as email address",
            semantic_type="email_address",
        ),
        OutputFieldSchema(
            path="send_as[].display_name",
            type="string",
            description="Alias display name, possibly a team or organization",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="send_as_count",
            type="integer",
            description="Exact alias count",
            semantic_disposition=EXACT_COUNT,
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=200, est_cost_usd=0.002, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES, hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["vacation_responder", "filter_count"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="⚙️", i18n_key="get_mailbox_settings", visible=True, category="tool"
    ),
)


# ============================================================================
# 2. SET VACATION RESPONDER (HITL draft)
# ============================================================================
_set_vacation_desc = (
    "**Tool: set_vacation_responder_tool** - Set or disable the mailbox's auto-reply.\n"
    "\n"
    "**USAGE**:\n"
    "- Enable: enable=true with body (required) and optional subject/dates\n"
    "- Disable: enable=false alone\n"
    "- Dates are YYYY-MM-DD in the user's timezone; end_date is INCLUSIVE\n"
    "\n"
    "Returns a confirmation draft: nothing is written until the user approves "
    "the exact wording (the auto-reply is sent verbatim to every sender)."
)

set_vacation_responder_catalogue_manifest = ToolManifest(
    name="set_vacation_responder_tool",
    mutation_policy="draft",
    # ADR-256: changes a mailbox setting that auto-replies to every sender.
    tool_category="update",
    agent="email_agent",
    description=_set_vacation_desc,
    semantic_keywords=[
        "vacation responder",
        "auto reply",
        "out of office message",
        "away message",
        "holiday auto response",
        "disable auto reply",
    ],
    parameters=[
        ParameterSchema(
            name="enable",
            type="boolean",
            required=True,
            description="True to turn the auto-reply on, False to turn it off",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="subject",
            type="string",
            required=False,
            description="Auto-reply subject (when enabling)",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="body",
            type="string",
            required=False,
            description="Auto-reply message body, sent verbatim. Required when enabling.",
            semantic_type="email_body",
        ),
        # Bare calendar dates remain distinct from instants and provider epoch milliseconds.
        ParameterSchema(
            name="start_date",
            type="string",
            required=False,
            description="First active day, YYYY-MM-DD (user timezone)",
            semantic_type="Date",
        ),
        ParameterSchema(
            name="end_date",
            type="string",
            required=False,
            description="Last active day INCLUSIVE, YYYY-MM-DD (user timezone)",
            semantic_type="Date",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="success", type="boolean", description="Success", semantic_disposition=OUTCOME_FLAG
        ),
        OutputFieldSchema(
            path="enabled",
            type="boolean",
            description="Auto-reply on/off",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the vacation responder is on"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=80, est_cost_usd=0.005, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # Draft-based: HITL is handled by draft_critique (preview before writing),
        # like send_email/delete_email. hitl_required MUST stay False — the flag
        # only drives ReAct's pre-execution interrupt, redundant for draft tools.
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success", "enabled"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🌴", i18n_key="set_vacation_responder", visible=True, category="tool"
    ),
)


# ============================================================================
# 3. CREATE EMAIL FILTER (HITL draft)
# ============================================================================
_create_filter_desc = (
    "**Tool: create_email_filter_tool** - Create a Gmail filter or an Outlook rule.\n"
    "\n"
    "**USAGE**:\n"
    "- At least ONE criterion: from_sender, subject_contains or query\n"
    "- At least ONE action: label_name (existing label), archive, mark_as_read\n"
    "- The label must exist — create it first with create_label_tool\n"
    "\n"
    "Returns a confirmation draft: a filter rewrites how every future "
    "matching email is handled, so nothing is created until the user approves."
)

create_email_filter_catalogue_manifest = ToolManifest(
    name="create_email_filter_tool",
    tool_category="create",
    mutation_policy="draft",
    agent="email_agent",
    result_class="EmailFilter",
    description=_create_filter_desc,
    semantic_keywords=[
        "create email filter",
        "automatically label mail from sender",
        "auto archive newsletters",
        "filter incoming emails rule",
        "mark matching mail as read automatically",
    ],
    parameters=[
        ParameterSchema(
            name="from_sender",
            type="string",
            required=False,
            description="Match mail from this sender (address or domain)",
            semantic_disposition=SemanticDisposition(
                "control",
                "Sender criterion the filter matches: an address or a name, as the mailbox accepts",
            ),
        ),
        ParameterSchema(
            name="subject_contains",
            type="string",
            required=False,
            description="Match mail whose subject contains this text",
            semantic_disposition=SemanticDisposition(
                "control", "Words the filter matches in a subject; never an identifier"
            ),
        ),
        ParameterSchema(
            name="query",
            type="string",
            required=False,
            description="Gmail query criteria (e.g. 'has:attachment larger:5M'), Gmail only",
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="label_name",
            type="string",
            required=False,
            description="Existing label to apply (case-insensitive)",
            semantic_type="email_label",
        ),
        ParameterSchema(
            name="archive",
            type="boolean",
            required=False,
            description="Skip the inbox for matching mail",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="mark_as_read",
            type="boolean",
            required=False,
            description="Mark matching mail as read",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="success", type="boolean", description="Success", semantic_disposition=OUTCOME_FLAG
        ),
        OutputFieldSchema(
            path="filter_id",
            type="string",
            description="Created filter id",
            semantic_type="email_filter_id",
        ),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=80, est_cost_usd=0.005, est_latency_ms=700),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # Draft-based: HITL is handled by draft_critique (preview before
        # writing) — hitl_required MUST stay False (ReAct interrupt only).
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success", "filter_id"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="📥", i18n_key="create_email_filter", visible=True, category="tool"
    ),
)


# ============================================================================
# 4. DELETE EMAIL FILTER (HITL draft)
# ============================================================================
_delete_filter_desc = (
    "**Tool: delete_email_filter_tool** - Delete a Gmail filter or an Outlook rule.\n"
    "\n"
    "**USAGE**:\n"
    "- filter_id comes from get_mailbox_settings_tool (filters[].id): read it first\n"
    "- An id the mailbox does not hold is refused\n"
    "\n"
    "Returns a confirmation draft stating what the filter matches and does. Mail "
    "it already sorted stays where it is; only future mail is no longer sorted."
)

delete_email_filter_catalogue_manifest = ToolManifest(
    name="delete_email_filter_tool",
    tool_category="delete",
    mutation_policy="draft",
    agent="email_agent",
    description=_delete_filter_desc,
    semantic_keywords=[
        "delete email filter",
        "remove gmail filter rule",
        "stop filtering mail from sender",
        "stop auto archiving these emails",
    ],
    parameters=[
        ParameterSchema(
            name="filter_id",
            type="string",
            required=True,
            description="The filter's id, read from get_mailbox_settings_tool",
            semantic_type="email_filter_id",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="success", type="boolean", description="Success", semantic_disposition=OUTCOME_FLAG
        ),
        OutputFieldSchema(
            path="filter_id",
            type="string",
            description="Deleted filter id",
            semantic_disposition=SemanticDisposition(
                "description", "The filter just deleted; it no longer exists to act on"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=120, est_tokens_out=80, est_cost_usd=0.003, est_latency_ms=700),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # Draft-based: HITL is handled by draft_critique (preview before
        # deleting) — hitl_required MUST stay False (ReAct interrupt only).
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success", "filter_id"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🗑️", i18n_key="delete_email_filter", visible=True, category="tool"
    ),
)


# Mailbox settings family (lot I) — loop-registered by the catalogue loader.
GMAIL_SETTINGS_TOOL_MANIFESTS: tuple[ToolManifest, ...] = (
    get_mailbox_settings_catalogue_manifest,
    set_vacation_responder_catalogue_manifest,
    create_email_filter_catalogue_manifest,
    delete_email_filter_catalogue_manifest,
)


__all__ = [
    "GMAIL_SETTINGS_TOOL_MANIFESTS",
    "get_mailbox_settings_catalogue_manifest",
    "set_vacation_responder_catalogue_manifest",
    "create_email_filter_catalogue_manifest",
    "delete_email_filter_catalogue_manifest",
]
