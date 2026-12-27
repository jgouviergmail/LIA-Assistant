"""
Catalogue manifests for Reminder tools.

Defines agent and tool manifests for the reminder system.
These are internal tools (no OAuth required).
"""

from datetime import UTC, datetime

from src.core.config import settings
from src.core.constants import RECURRENCE_REMINDER_LIMITS
from src.core.date_contract import ISO_MOMENT_DESCRIPTION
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
from src.domains.agents.registry.recurrence_parameters import recurrence_parameters
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    CONFIRMATION_ENVELOPE,
    RESULT_COLLECTION,
)

# =============================================================================
# Agent Manifest: reminder_agent
# =============================================================================

REMINDER_AGENT_MANIFEST = AgentManifest(
    name="reminder_agent",
    description=(
        "Agent specialized in reminder management. "
        "Create, list and cancel reminders. "
        "Reminders are sent via push notification (FCM) at the scheduled time. "
        "Supports natural temporal references ('in 5 minutes', 'tomorrow at noon')."
    ),
    tools=[
        "create_reminder_tool",
        "list_reminders_tool",
        "cancel_reminder_tool",
    ],
    max_parallel_runs=1,
    default_timeout_ms=settings.default_tool_timeout_ms,
    prompt_version="v1",
    owner_team="Team AI",
    version="1.0.0",
    updated_at=datetime.now(UTC),
    display=DisplayMetadata(
        emoji="🔔",
        i18n_key="reminder_agent",
        visible=True,
        category="agent",
    ),
)


# =============================================================================
# Tool Manifest: create_reminder_tool
# =============================================================================

#: What the planner (manifest) and the ReAct loop (``@tool`` schema) are told of the instant.
#: The format alone. Measured 2026-12-25: a planner copies the YEAR of an example, and a warning
#: about the year a request names for something else draws it there more often than silence.
TRIGGER_DATETIME_DESCRIPTION = (
    "ISO date/time of the reminder in user's LOCAL time (YYYY-MM-DDTHH:MM:SS). "
    "Use for FIXED time reminders. Mutually exclusive with relative_trigger and repeat."
)

create_reminder_catalogue_manifest = ToolManifest(
    name="create_reminder_tool",
    # Compatibility temporal parsing produces the same exact native HITL draft.
    mutation_policy="draft",
    agent="reminder_agent",
    description=(
        "Prepares exact human confirmation to create a reminder. No reminder is written before approval. "
        "The reminder will be sent as a push notification (FCM) "
        "and recorded in conversation history at the scheduled time. "
        "Use trigger_datetime for fixed times, or relative_trigger for FOR_EACH "
        "(e.g., 'day before each event at 19:00')."
    ),
    parameters=[
        ParameterSchema(
            name="content",
            type="string",
            required=True,
            description=(
                "What the user wants to be reminded about. "
                "For FOR_EACH: MUST reference item data (e.g., $item.summary, $item.name) "
                "to make each reminder identifiable. Static text = all reminders identical."
            ),
            constraints=[
                ParameterConstraint(kind="min_length", value=1),
                ParameterConstraint(kind="max_length", value=500),
            ],
            semantic_type="Text",
        ),
        ParameterSchema(
            name="trigger_datetime",
            type="string",
            required=False,
            description=TRIGGER_DATETIME_DESCRIPTION,
            constraints=[
                ParameterConstraint(
                    kind="pattern", value=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$"
                ),
            ],
            semantic_type="trigger_datetime",
        ),
        ParameterSchema(
            name="relative_trigger",
            type="string",
            required=False,
            description=(
                "Relative trigger for FOR_EACH: 'ISO_DATETIME|OFFSET|@TIME'. "
                "Use when reminder is RELATIVE to an event datetime. "
                "Examples: '$item.start.dateTime|-1d|@19:00' (day before at 19h), "
                "'$item.start.dateTime|-2h' (2h before). "
                "Offsets: -1d (days), -2h (hours), -30m (minutes). "
                "Mutually exclusive with trigger_datetime."
            ),
            constraints=[
                ParameterConstraint(
                    kind="pattern",
                    value=r"^.+\|[+-]?\d+[dhm](\|@?\d{2}:\d{2})?$",  # @TIME prefix optional
                ),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "A trigger relative to another item's instant, read by the tool"
            ),
        ),
        ParameterSchema(
            name="original_message",
            type="string",
            required=True,
            description="User's complete original message (for context)",
            constraints=[
                ParameterConstraint(kind="min_length", value=1),
            ],
            semantic_type="Text",
        ),
        # The spoken recurrence vocabulary, bounded by what a REMINDER allows
        # (48 firings a day where a routine gets 12). `repeat` is optional
        # here: a reminder may also be a single instant, or a FOR_EACH
        # expression — and the tool refuses two of the three together.
        *recurrence_parameters(RECURRENCE_REMINDER_LIMITS, repeat_required=False),
    ],
    outputs=[
        OutputFieldSchema(
            path="draft",
            type="object",
            description="Pending exact creation confirmation",
            semantic_disposition=CONFIRMATION_ENVELOPE,
        )
    ],
    cost=CostProfile(
        est_tokens_in=50,
        est_tokens_out=100,
        est_cost_usd=0.0001,
        est_latency_ms=200,
    ),
    permissions=PermissionProfile(
        required_scopes=[],  # Internal tool, no OAuth
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    # Discriminant phrases - Reminder creation
    semantic_keywords=[
        # Create time-based reminder
        "remind me to do something at specific time",
        "set a reminder for tomorrow morning notification",
        "alert me with a reminder in X minutes with push notification",
        "create a reminder to not forget something",
        # Schedule notification
        "schedule a reminder for later time",
        "set a reminder at specific hour",
        "reminder me about something at future time",
        "don't let me forget to do this",
    ],
    reference_examples=["draft.id", "draft.type"],
    display=DisplayMetadata(
        emoji="➕",
        i18n_key="create_reminder",
        visible=True,
        category="tool",
    ),
    tool_category="create",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


# =============================================================================
# Tool Manifest: list_reminders_tool
# =============================================================================

#: ONE text for the planner's manifest and the ReAct ``@tool`` schema (ADR-310).
#: « That day » of a deadline a plan read: the instant stands for its local day.
#: ONE day, never a span cut into days: measured 2026-11-15 (E05), « the next three
#: days » became one call per day, today and the two following, and the reminder
#: three days ahead was never read; the soonest-first page reads a span whole.
ON_DAY_DESCRIPTION = (
    "Only the reminders that fire on ONE day, in the user's timezone. "
    f"{ISO_MOMENT_DESCRIPTION} An instant (a ticket's due_at, an event's start) stands "
    "for the local day it falls on. Leave it out for a span of several days: the "
    "pending reminders come soonest first."
)

list_reminders_catalogue_manifest = ToolManifest(
    name="list_reminders_tool",
    agent="reminder_agent",
    description=(
        "Lists a compact, source-bounded page of the user's pending reminders, "
        "sorted by trigger time ascending, or every pending reminder that fires on "
        "one day (`on_day`). This page is not notification history "
        "and must not be called exhaustive. For full management settings and "
        "continuation use get_lia_reminders_tool."
    ),
    parameters=[
        ParameterSchema(
            name="on_day",
            type="string",
            required=False,
            description=ON_DAY_DESCRIPTION,
            semantic_type="datetime",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="reminders",
            type="array",
            description="List of pending reminders",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="reminders[].id",
            type="string",
            description="Reminder UUID",
            semantic_type="reminder_id",
        ),
        OutputFieldSchema(
            path="reminders[].content",
            type="string",
            description="Reminder content",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="reminders[].trigger_at_formatted",
            type="string",
            description="Formatted date/time",
            semantic_type="formatted_time",
        ),
        OutputFieldSchema(
            path="reminders[].trigger_at",
            type="string",
            description="Scheduled trigger instant (ISO 8601)",
            semantic_type="trigger_datetime",
        ),
        OutputFieldSchema(
            path="reminders[].created_at",
            type="string",
            description="Creation instant (ISO 8601)",
            semantic_type="datetime",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=30,
        est_tokens_out=200,
        est_cost_usd=0.0001,
        est_latency_ms=150,
    ),
    permissions=PermissionProfile(
        required_scopes=[],  # Internal tool, no OAuth
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    # Discriminant phrases - Reminder listing
    semantic_keywords=[
        "show all my pending reminders list",
        "what reminders do I have scheduled",
        "list upcoming notifications and alerts",
        "display my active reminder items",
        "check if I have any reminders set",
    ],
    reference_examples=[
        "reminders[0].id",
        "reminders[*].content",
    ],
    display=DisplayMetadata(
        emoji="📋",
        i18n_key="list_reminders",
        visible=True,
        category="tool",
    ),
    tool_category="search",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


# =============================================================================
# Tool Manifest: cancel_reminder_tool
# =============================================================================

cancel_reminder_catalogue_manifest = ToolManifest(
    name="cancel_reminder_tool",
    mutation_policy="draft",
    agent="reminder_agent",
    description=(
        "Prepares exact human confirmation to delete a pending reminder and all remaining occurrences. "
        "Can identify reminder by direct UUID or natural reference "
        "('next', 'the next one')."
    ),
    parameters=[
        ParameterSchema(
            name="reminder_identifier",
            type="string",
            required=True,
            description=(
                "Reminder ID (UUID) or natural reference "
                "('next' for the next scheduled reminder)"
            ),
            constraints=[
                ParameterConstraint(kind="min_length", value=1),
            ],
            semantic_disposition=SemanticDisposition(
                "control",
                "A reminder by its id or a natural reference ('next'), resolved by the tool",
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="draft",
            type="object",
            description="Pending exact deletion confirmation",
            semantic_disposition=CONFIRMATION_ENVELOPE,
        )
    ],
    cost=CostProfile(
        est_tokens_in=40,
        est_tokens_out=80,
        est_cost_usd=0.0001,
        est_latency_ms=150,
    ),
    permissions=PermissionProfile(
        required_scopes=[],  # Internal tool, no OAuth
        data_classification="CONFIDENTIAL",
        # Draft-based: cancel_reminder_tool returns requires_confirmation=True
        # (application_action draft) → draft_critique.
        # hitl_required stays False (see test_hitl_required_consistency.py): the flag
        # only drives ReAct's pre-execution interrupt, redundant AND unrendered for a
        # draft tool (silent hang).
        hitl_required=False,
    ),
    # Discriminant phrases - Reminder cancellation
    semantic_keywords=[
        "cancel scheduled reminder notification",
        "delete pending reminder from list",
        "remove this reminder don't notify me",
        "stop upcoming reminder alert",
        "dismiss reminder I don't need it",
    ],
    reference_examples=["draft.id", "draft.type"],
    display=DisplayMetadata(
        emoji="❌",
        i18n_key="cancel_reminder",
        visible=True,
        category="tool",
    ),
    tool_category="delete",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


__all__ = [
    "REMINDER_AGENT_MANIFEST",
    "cancel_reminder_catalogue_manifest",
    "create_reminder_catalogue_manifest",
    "list_reminders_catalogue_manifest",
]
