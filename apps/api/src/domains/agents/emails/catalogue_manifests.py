"""
Catalogue manifests for Gmail tools.
Optimized for orchestration efficiency.

Architecture Simplification (2026-01):
- get_emails_tool replaces search_emails_tool + get_email_details_tool
- Supports query mode (search) OR ID mode (direct fetch)

ADR-287: one tool, three detail levels. What the manifest publishes is what
the tool enforces (ADR-184): the default and the maximum page size, the
three levels, the paging token, the body pagination.
"""

from src.core.constants import GOOGLE_GMAIL_SCOPES
from src.domains.agents.emails.attachment_manifest import (
    get_email_attachment_catalogue_manifest,
)
from src.domains.agents.emails.get_emails_manifest import get_emails_catalogue_manifest
from src.domains.agents.emails.label_manifests import (
    apply_labels_catalogue_manifest,
    create_label_catalogue_manifest,
    delete_label_catalogue_manifest,
    list_labels_catalogue_manifest,
    remove_labels_catalogue_manifest,
    update_label_catalogue_manifest,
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
from src.domains.agents.registry.consumer_roles import CHAIN_AN_EMAIL, EMAIL
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    OUTCOME_FLAG,
)

# ============================================================================
# WHO WRITES AN E-MAIL'S WORDS (ADR-383, ``emails/authorship``)
# ============================================================================
#: The words a writing tool sends as they stand: the person's own, MARKED by them. Every
#: other text is what the e-mail must say, and LIA's writer writes it in their voice — the
#: tools enforce it whatever a model passes. One sentence per field, read by the manifests
#: (the planner) AND the schemas (the ReAct loop): both modes are told the same.
DICTATED_WORDS = "the user's own words, dictated in quotes or after a colon"
NEW_MAIL_BODY_DESCRIPTION = (
    f"The text ONLY when it is {DICTATED_WORDS}; otherwise leave it out and give "
    "content_instruction: LIA writes the e-mail, in the user's own voice"
)
NEW_MAIL_INSTRUCTION_DESCRIPTION = (
    "What the e-mail must say when the user did not dictate its words: their request, with "
    "every fact and data to convey (e.g. 'tell Paul I will be late tomorrow')"
)
SEND_SUBJECT_DESCRIPTION = "The subject, when the user gave it; otherwise LIA writes it"
REPLY_BODY_DESCRIPTION = (
    f"The reply's text ONLY when it is {DICTATED_WORDS}; otherwise leave it out: LIA writes "
    "the reply from the received e-mail, in the user's own voice"
)
REPLY_INSTRUCTION_DESCRIPTION = (
    "What the reply must say when the user did not dictate its words "
    "(e.g. 'accept Friday 10am', 'decline politely')"
)
UPDATE_BODY_DESCRIPTION = (
    f"The new text ONLY when it is {DICTATED_WORDS}; to change what the draft says, give "
    "instructions"
)
UPDATE_INSTRUCTIONS_DESCRIPTION = "A change to apply ('make it shorter', 'add that I am late')"

# ============================================================================
# 2. SEND EMAIL
# ============================================================================
_send_desc = (
    "**Tool: send_email_tool** - Send a new e-mail to someone. **REQUIRES HITL**. Irreversible.\n"
    f"- `body` holds {DICTATED_WORDS}, exactly as given; otherwise give `content_instruction` "
    "and LIA's writer writes the e-mail in the user's own voice\n"
    "- An e-mail to the user themselves goes through send_email_to_me_tool"
)

#: What an e-mail may carry: read by the three writing tools' manifests and schemas alike.
MAIL_FILE_NAMES_DESCRIPTION = "Files LIA holds (generated or uploaded), by name, to attach"
MAIL_DRIVE_FILES_DESCRIPTION = "Files of the person's drive, by id, to attach"
MAIL_FILE_PARAMETERS = [
    ParameterSchema(
        name="file_names",
        schema={"type": "array", "items": {"type": "string", "x-semantic-type": "file_name"}},
        type="array",
        required=False,
        description=MAIL_FILE_NAMES_DESCRIPTION,
        semantic_type="file_name",
    ),
    ParameterSchema(
        name="drive_file_ids",
        schema={"type": "array", "items": {"type": "string", "x-semantic-type": "file_id"}},
        type="array",
        required=False,
        description=MAIL_DRIVE_FILES_DESCRIPTION,
        semantic_type="file_id",
    ),
]

send_email_catalogue_manifest = ToolManifest(
    name="send_email_tool",
    result_class="EmailMessage",
    tool_category="send",
    mutation_policy="draft",
    agent="email_agent",
    description=_send_desc,
    semantic_keywords=[
        "send email",
        "write email",
        "send message",
        "write message",
        "email someone",
        "create new email",
    ],
    parameters=[
        ParameterSchema(
            name="to",
            type="string",
            required=True,
            description=f"Recipient(s). {CHAIN_AN_EMAIL}",
            constraints=[ParameterConstraint(kind="min_length", value=3)],
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        ParameterSchema(
            name="subject",
            type="string",
            required=False,
            description=SEND_SUBJECT_DESCRIPTION,
            semantic_type="Text",
        ),
        ParameterSchema(
            name="body",
            type="string",
            required=False,
            description=NEW_MAIL_BODY_DESCRIPTION,
            semantic_type="Text",
        ),
        # Who writes the e-mail: LIA's writer, from what the e-mail must say (ADR-383).
        ParameterSchema(
            name="content_instruction",
            type="string",
            required=False,
            description=NEW_MAIL_INSTRUCTION_DESCRIPTION,
            semantic_type="Text",
        ),
        ParameterSchema(
            name="cc",
            type="string",
            required=False,
            description=f"CC. {CHAIN_AN_EMAIL}",
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        ParameterSchema(
            name="bcc",
            type="string",
            required=False,
            description=f"BCC. {CHAIN_AN_EMAIL}",
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        ParameterSchema(
            name="is_html",
            type="boolean",
            required=False,
            description="Is HTML body",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        *MAIL_FILE_PARAMETERS,
    ],
    outputs=[
        OutputFieldSchema(
            path="message_id", type="string", description="Sent ID", semantic_type="message_id"
        ),
        OutputFieldSchema(
            path="to", type="string", description="Recipient", semantic_type="email_address"
        ),
    ],
    cost=CostProfile(est_tokens_in=200, est_tokens_out=100, est_cost_usd=0.01, est_latency_ms=800),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before sending)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        # draft_critique allows the user to view/modify the exact content before sending
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["message_id", "to"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="✉️", i18n_key="send_email", visible=True, category="tool"),
)

# ============================================================================
# 4. REPLY EMAIL
# ============================================================================
_reply_desc = (
    "**Tool: reply_email_tool** - Reply to existing email. **REQUIRES HITL**.\n"
    f"Auto-fills recipient and subject. `body` holds {DICTATED_WORDS}, exactly as given; "
    "otherwise give `content_instruction` and LIA writes the reply in the user's own voice."
)

reply_email_catalogue_manifest = ToolManifest(
    name="reply_email_tool",
    result_class="EmailMessage",
    tool_category="send",
    mutation_policy="draft",
    agent="email_agent",
    description=_reply_desc,
    semantic_keywords=[
        "reply to this email message",
        "respond to sender of email",
        "answer back to received message",
        "reply all to email recipients",
    ],
    parameters=[
        ParameterSchema(
            name="message_id",
            type="string",
            required=True,
            description="Original Msg ID",
            semantic_type="message_id",
        ),
        ParameterSchema(
            name="body",
            type="string",
            required=False,
            description=REPLY_BODY_DESCRIPTION,
            semantic_type="Text",
        ),
        ParameterSchema(
            name="content_instruction",
            type="string",
            required=False,
            description=REPLY_INSTRUCTION_DESCRIPTION,
            semantic_type="Text",
        ),
        ParameterSchema(
            name="reply_all",
            type="boolean",
            required=False,
            description="Reply All (def: false)",
            semantic_type="reply_all_flag",
        ),
        *MAIL_FILE_PARAMETERS,
    ],
    outputs=[
        OutputFieldSchema(
            path="message_id", type="string", description="Sent ID", semantic_type="message_id"
        ),
        OutputFieldSchema(
            path="thread_id", type="string", description="Thread ID", semantic_type="thread_id"
        ),
    ],
    cost=CostProfile(est_tokens_in=200, est_tokens_out=100, est_cost_usd=0.01, est_latency_ms=800),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before sending)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["message_id", "thread_id"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="↩️", i18n_key="reply_email", visible=True, category="tool"),
)

# ============================================================================
# 5. FORWARD EMAIL
# ============================================================================
_fwd_desc = "**Tool: forward_email_tool** - Forward email to new recipient. **REQUIRES HITL**."

forward_email_catalogue_manifest = ToolManifest(
    name="forward_email_tool",
    result_class="EmailMessage",
    tool_category="send",
    mutation_policy="draft",
    agent="email_agent",
    description=_fwd_desc,
    semantic_keywords=[
        "forward email",
        "transfer email",
        "share email",
        "transfer message",
    ],
    parameters=[
        ParameterSchema(
            name="message_id",
            type="string",
            required=True,
            description="Original Msg ID",
            semantic_type="message_id",
        ),
        ParameterSchema(
            name="to",
            type="string",
            required=True,
            description=f"New Recipient. {CHAIN_AN_EMAIL}",
            constraints=[ParameterConstraint(kind="min_length", value=3)],
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        ParameterSchema(
            name="body",
            type="string",
            required=False,
            description="Intro note",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="cc",
            type="string",
            required=False,
            description=f"CC. {CHAIN_AN_EMAIL}",
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        *MAIL_FILE_PARAMETERS,
    ],
    outputs=[
        OutputFieldSchema(
            path="message_id", type="string", description="Sent ID", semantic_type="message_id"
        ),
        OutputFieldSchema(
            path="to", type="string", description="Recipient", semantic_type="email_address"
        ),
    ],
    cost=CostProfile(est_tokens_in=250, est_tokens_out=100, est_cost_usd=0.01, est_latency_ms=900),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before sending)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["message_id", "to"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="➡️", i18n_key="forward_email", visible=True, category="tool"),
)

# ============================================================================
# 6. DELETE EMAIL
# ============================================================================
_del_desc = "**Tool: delete_email_tool** - Move email to trash. **REQUIRES HITL**. Recovery depends on the mailbox provider; no fixed retention period is guaranteed."

delete_email_catalogue_manifest = ToolManifest(
    name="delete_email_tool",
    result_class="EmailMessage",
    tool_category="delete",
    mutation_policy="draft",
    agent="email_agent",
    description=_del_desc,
    semantic_keywords=[
        "delete email message from inbox",
        "move email to trash folder",
        "remove message from mailbox",
        "move unwanted email to trash",
    ],
    parameters=[
        ParameterSchema(
            name="message_id",
            type="string",
            required=True,
            description="Msg ID to delete",
            semantic_type="message_id",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="success", type="boolean", description="Success", semantic_disposition=OUTCOME_FLAG
        ),
        OutputFieldSchema(
            path="message_id", type="string", description="Deleted ID", semantic_type="message_id"
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=50, est_cost_usd=0.005, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_GMAIL_SCOPES,
        # Draft-based: delete_email_tool returns requires_confirmation=True
        # (email_delete draft) → confirmed post-execution via draft_critique, exactly
        # like send/create/update and like delete_contact/delete_task. hitl_required
        # MUST stay False: the flag only drives ReAct's pre-execution interrupt, which
        # for a draft tool is redundant AND currently unrendered (silent hang).
        # Enforced by test_hitl_required_consistency.py.
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success", "message_id"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🗑️", i18n_key="delete_email", visible=True, category="tool"),
)


__all__ = [
    # Unified tool (v2.0 - replaces search + details)
    "get_emails_catalogue_manifest",
    # One attachment of a message, read
    "get_email_attachment_catalogue_manifest",
    # Action tools
    "send_email_catalogue_manifest",
    "reply_email_catalogue_manifest",
    "forward_email_catalogue_manifest",
    "delete_email_catalogue_manifest",
    # Label management tools
    "list_labels_catalogue_manifest",
    "create_label_catalogue_manifest",
    "update_label_catalogue_manifest",
    "delete_label_catalogue_manifest",
    "apply_labels_catalogue_manifest",
    "remove_labels_catalogue_manifest",
]
