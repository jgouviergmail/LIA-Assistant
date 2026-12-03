"""
Catalogue manifests for Google Calendar tools.
Refined & Optimized for orchestration efficiency.

Architecture Simplification (2026-01):
- get_events_tool replaces search_events_tool + get_event_details_tool
- Always returns full event content (description, attendees, conference link)
- Supports query mode (search) OR ID mode (direct fetch)
"""

from src.core.config import settings
from src.core.constants import GOOGLE_CALENDAR_SCOPES
from src.core.field_names import FIELD_EVENT_LOCATION_ADDRESS
from src.domains.agents.calendar._catalogue_parameters import _CALENDAR_ID_PARAM

# Re-export: the loader imports the whole calendar family from this module.
from src.domains.agents.calendar.availability_manifest import (
    find_availability_catalogue_manifest,
)
from src.domains.agents.calendar.calendars_manifest import (
    list_calendars_catalogue_manifest,
)
from src.domains.agents.calendar.event_options import (
    ADD_CONFERENCE_UPDATE_DESCRIPTION,
    EVENT_OPTION_PARAMETERS,
    all_day_parameter,
    conference_parameter,
)
from src.domains.agents.calendar.event_search import QUERY_CONTRACT
from src.domains.agents.calendar.event_series import (
    EVENT_REPEAT_PARAMETERS,
    EVENT_SCOPE_PARAMETER,
)
from src.domains.agents.calendar.event_times import (
    ALL_DAY_DESCRIPTION,
    ALL_DAY_UPDATE_DESCRIPTION,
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
    collection_output,
    count_output,
    outcome_output,
)
from src.domains.agents.registry.read_reuse import READ_REFRESH_DESCRIPTION
from src.domains.agents.registry.value_contracts import SemanticDisposition, SemanticFieldRole
from src.domains.agents.registry.value_dispositions import (
    FREE_QUERY,
    RESULT_BOUND,
)

EVENT_DAYS_AHEAD_DESCRIPTION = (
    "Relative window from now in days (e.g. 2 = today + tomorrow); "
    "takes precedence over time_max when both are given. Must resolve to a representable date"
)

EVENT_DAYS_AHEAD_DISPOSITION = SemanticDisposition(
    "control", "Relative search window length measured in days"
)

# ============================================================================
# Shared Constraints & Micro-optimizations
# ============================================================================

# Note: Backend handles name-to-ID resolution.

# ============================================================================
# 1. GET EVENTS (Unified - replaces search + details)
# ============================================================================
_get_events_desc = (
    "**Tool: get_events_tool** - Get calendar events with full details.\n"
    "\n"
    "**USAGE**:\n"
    "- Search: use `query` parameter (optionally with `time_min`/`time_max`)\n"
    "- Fetch by ID (from $steps or CONTEXT only): use `event_id` or `event_ids`\n"
    "- List by range: use `time_min`/`time_max` without query\n"
    "\n"
    "**QUERY PARAMETER — words found in the title, location, organizer or attendees**:\n"
    "- The tool reads the time window and keeps the events containing EVERY word,\n"
    "  case and accents ignored: a person's name, a subject word, a place.\n"
    "  → get_events_tool(query='Alex', time_min=..., time_max=...)\n"
    "- For a theme / category / quality ('medical', 'important'): OMIT query and\n"
    "  filter the listed events when answering.\n"
    "- Generic listing (next N events): OMIT query, set max_results.\n"
    "\n"
    "**COMMON USE CASES**:\n"
    "- 'my next 2 appointments/events' → NO query, just max_results=2\n"
    "- 'what is on my calendar today' → NO query, time_min=today_start, time_max=today_end\n"
    "- 'my upcoming events' → NO query, default time range applies\n"
    "- 'meeting with John' → query='John' (attendee, organizer or title)\n"
    "- 'lunch on the terrace' → query='lunch' or query='terrace'\n"
    "- 'doctor / medical appointment' → NO query (list + filter the concept)\n"
    "- 'show this event details' → event_id=ID from $steps or CONTEXT\n"
    "\n"
    "**Time Format**: ISO 8601 (e.g., '2025-01-15T00:00:00+01:00').\n"
    "**RETURNS**: Full event info (description, attendees, conference link, etc.)."
)

get_events_catalogue_manifest = ToolManifest(
    name="get_events_tool",
    tool_category="search",
    concurrency_safe=True,
    result_reuse_ttl_seconds=30,
    agent="event_agent",
    description=_get_events_desc,
    # Discriminant phrases - Calendar event operations
    semantic_keywords=[
        # Calendar event retrieval
        "show scheduled events",
        "what meetings today",
        "list appointments for tomorrow",
        "show scheduled events on my calendar",
        "what meetings are on my agenda today",
        "list appointments for tomorrow on calendar",
        "upcoming events this week in schedule",
        # Appointment lookup (read-only queries)
        "which appointment do I have on Saturday",
        "what appointments this week",
        "do I have any appointments on that day",
        "what is on my calendar this weekend",
        "any events planned for Saturday",
        # Calendar availability
        "when am I free on my calendar",
        "check availability in my schedule",
        "busy time slots on calendar",
        "find free time in my agenda",
        # Event details
        "show meeting attendees and location",
        "event description and conference link",
        "who is attending this calendar event",
        "video call link for scheduled meeting",
        # Calendar search
        "find specific event on my calendar",
        "search meetings by topic in schedule",
        "calendar entries for date range",
    ],
    parameters=[
        # Query mode parameters
        ParameterSchema(
            name="query",
            type="string",
            required=False,
            description=QUERY_CONTRACT,
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="time_min",
            type="string",
            required=False,
            description="Start of search window (ISO format; default: now)",
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="time_max",
            type="string",
            required=False,
            description=(
                "End of search window (ISO format; default: now + "
                f"{settings.calendar_tool_default_days_ahead} days)"
            ),
            # Emptied by the validator for open/relative queries with no user
            # temporal reference, so the tool's default window applies instead of
            # a planner-hallucinated narrow bound (e.g. "my next medical appts").
            search_role="range_end",
            semantic_type="datetime",
        ),
        # ID mode parameters
        ParameterSchema(
            name="days_ahead",
            type="integer",
            required=False,
            description=EVENT_DAYS_AHEAD_DESCRIPTION,
            semantic_disposition=EVENT_DAYS_AHEAD_DISPOSITION,
        ),
        ParameterSchema(
            name="event_id",
            type="string",
            required=False,
            description="Single event ID for direct fetch.",
            semantic_type="event_id",
        ),
        ParameterSchema(
            name="event_ids",
            schema={"type": "array", "items": {"type": "string", "x-semantic-type": "event_id"}},
            type="array",
            required=False,
            description="Multiple event IDs for batch fetch.",
            semantic_type="event_id",
        ),
        # Common options
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description=f"Max return (default and max: {settings.calendar_tool_default_max_results})",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(
                    kind="maximum", value=settings.calendar_tool_default_max_results
                ),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
        _CALENDAR_ID_PARAM,
        ParameterSchema(
            name="force_refresh",
            type="boolean",
            required=False,
            description=READ_REFRESH_DESCRIPTION,
            semantic_disposition=SemanticDisposition(
                "control", "Bypass reuse of earlier reads within this ReAct turn"
            ),
        ),
    ],
    outputs=[
        # Full event outputs (merged from search + details)
        OutputFieldSchema(
            path="events",
            type="array",
            description="List of events with full details",
            semantic_type="CalendarEvent",
        ),
        OutputFieldSchema(
            path="events[].id", type="string", description="Event ID", semantic_type="event_id"
        ),
        OutputFieldSchema(
            path="events[].summary", type="string", description="Title", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="events[].description",
            type="string",
            nullable=True,
            description="Description",
            semantic_type="Text",
        ),
        collection_output("events[].start", "Start time object", kind="object"),
        OutputFieldSchema(
            path="events[].start.dateTime",
            type="string",
            nullable=True,
            description="Start instant (ISO 8601)",
            semantic_type="event_start_datetime",
        ),
        OutputFieldSchema(
            path="events[].date",
            type="string",
            description="Start datetime ISO 8601 (alias for weather.date, routes.arrival_time)",
            semantic_type="event_start_datetime",  # Cross-domain binding by name match
        ),
        collection_output("events[].end", "End time object", kind="object"),
        OutputFieldSchema(
            path="events[].end.dateTime",
            type="string",
            nullable=True,
            description="End instant (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="events[].location",
            type="string",
            nullable=True,
            description="Free location label: may name a room or meeting link; resolve it before geographic use",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path=f"events[].{FIELD_EVENT_LOCATION_ADDRESS}",
            type="string",
            nullable=True,
            description="Unique structured physical address supplied by the calendar; absent when only a label or several destinations are known",
            semantic_type="physical_address",
            semantic_role=SemanticFieldRole(
                role="location", entity_types=("CalendarEvent",), predicates=("location",)
            ),
        ),
        collection_output("events[].attendees", "Attendees list"),
        OutputFieldSchema(
            path="events[].attendees[].email",
            type="string",
            description="Attendee email address (Google API format)",
            semantic_type="email_address",  # Cross-domain: "email the attendees of this meeting"
        ),
        OutputFieldSchema(
            path="events[].conferenceData",
            type="object",
            nullable=True,
            description="Video link",
            semantic_disposition=SemanticDisposition(
                "description", "The event's video-call details, as its provider gives them"
            ),
        ),
        OutputFieldSchema(
            path="events[].calendar_id",
            type="string",
            description="Calendar ID where event is stored",
            semantic_type="calendar_id",
        ),
        count_output("count", "Count"),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=800, est_cost_usd=0.002, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CALENDAR_SCOPES,
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    context_key="events",
    # context_save_mode set dynamically by tool (LIST for search, DETAILS for ID fetch)
    reference_examples=[
        "events[0].id",
        "events[0].start.dateTime",
        "events[0].location",
        "events[0].description",
        "events[0].calendar_id",
        "count",
    ],
    version="2.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="📅", i18n_key="get_events", visible=True, category="tool"),
)


# ============================================================================
# 2. CREATE EVENT
# ============================================================================
_create_desc = (
    "**Tool: create_event_tool** - Create new calendar event. **REQUIRES HITL**.\n"
    "**Inputs**: 'start_datetime'/'end_datetime' specify the event timing.\n"
    "**Timezone**: If ISO includes offset (+02:00), 'timezone' param is IGNORED.\n"
    "**Video call**: set add_conference=true when the user asks for a visio/"
    "video call/online meeting — a Meet or Teams link is attached at creation "
    "(not supported on Apple calendars: event created without a link)."
)

create_event_catalogue_manifest = ToolManifest(
    name="create_event_tool",
    tool_category="create",
    mutation_policy="draft",
    agent="event_agent",
    description=_create_desc,
    # Discriminant phrases - Calendar event creation
    semantic_keywords=[
        # Create new calendar event
        "schedule new event on my calendar",
        "planify new event on my calendar",
        "create new event on my calendar",
        "add meeting to my schedule",
        "schedule appointment on calendar",
        "book time slot in my agenda",
        # Plan and organize meetings
        "set up video call with attendees",
        "arrange meeting with colleagues",
        "plan recurring event on calendar",
        "block time for focus work",
        # Invite and location
        "invite people to calendar event",
        "add attendees to scheduled meeting",
        "set meeting location and time",
        "reserve conference room for event",
    ],
    parameters=[
        ParameterSchema(
            name="summary",
            type="string",
            required=True,
            description="Title",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_type="Text",
        ),
        ParameterSchema(
            name="start_datetime",
            type="string",
            required=True,
            description="Start in LOCAL time (user timezone), ISO WITHOUT offset e.g. '2025-01-15T19:00:00'. NEVER convert to UTC.",
            semantic_type="event_start_datetime",
        ),
        ParameterSchema(
            name="end_datetime",
            type="string",
            required=True,
            description="End in LOCAL time (user timezone), ISO WITHOUT offset e.g. '2025-01-15T20:00:00'. NEVER convert to UTC.",
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="timezone",
            type="string",
            required=False,
            description="IANA Timezone (e.g. 'Europe/Paris'). Ignored if dates have offsets.",
            semantic_type="timezone",
        ),
        _CALENDAR_ID_PARAM,
        ParameterSchema(
            name="description",
            type="string",
            required=False,
            description="Description",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="location",
            type="string",
            required=False,
            description="Location",
            semantic_type="physical_address",  # Cross-domain: can use contacts[].addresses[].formattedValue
        ),
        ParameterSchema(
            name="attendees",
            schema={
                "type": "array",
                "items": {"type": "string", "x-semantic-type": "email_address"},
            },
            type="array",
            required=False,
            description="List of attendee email addresses. MUST be emails, NOT person names. To invite a person, first get their email from contacts.",
            semantic_type="email_address",  # Cross-domain: can use contacts[].emails[].value
        ),
        conference_parameter(
            "Attach a video-conference link (Meet/Teams by provider). Set true "
            "when the user asks for a visio/video call/online meeting. "
            "Unsupported on Apple calendars (event created without a link)."
        ),
        all_day_parameter(ALL_DAY_DESCRIPTION),
        *EVENT_OPTION_PARAMETERS,
        *EVENT_REPEAT_PARAMETERS,
    ],
    outputs=[
        OutputFieldSchema(
            path="event_id", type="string", description="Created ID", semantic_type="event_id"
        ),
        OutputFieldSchema(path="html_link", type="string", description="Link", semantic_type="URL"),
        OutputFieldSchema(path="summary", type="string", description="Title", semantic_type="Text"),
        OutputFieldSchema(
            path="conference_link",
            type="string",
            nullable=True,
            description="Video join URL, only when the provider actually created one",
            semantic_type="URL",
        ),
    ],
    cost=CostProfile(est_tokens_in=200, est_tokens_out=100, est_cost_usd=0.01, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CALENDAR_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before creation)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    reference_examples=["event_id", "html_link", "summary"],
    version="1.2.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="➕", i18n_key="create_event", visible=True, category="tool"),
)

# ============================================================================
# 4. UPDATE EVENT
# ============================================================================
_update_desc = (
    "**Tool: update_event_tool** - Modify existing event. **REQUIRES HITL**.\n"
    "**Behavior**: Only provided fields are updated. Omitted fields unchanged."
)

update_event_catalogue_manifest = ToolManifest(
    name="update_event_tool",
    tool_category="update",
    mutation_policy="draft",
    agent="event_agent",
    description=_update_desc,
    # Discriminant phrases - Calendar event modification
    semantic_keywords=[
        # Reschedule calendar event
        "reschedule meeting to different time",
        "move calendar event to another date",
        "change appointment time on schedule",
        "postpone event to later date",
        # Modify event details
        "update meeting location on calendar",
        "change event attendees list",
        "edit calendar event description",
        "modify meeting duration or time",
        # Extend or adjust
        "extend scheduled meeting time",
        "shorten calendar event duration",
        "add more attendees to event",
        "change conference room for meeting",
        # What an event says beyond its time
        "add a video call to this meeting",
        "mark this event as free",
        "make this event private",
    ],
    parameters=[
        ParameterSchema(
            name="event_id",
            type="string",
            required=True,
            description="ID to update",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_type="event_id",
        ),
        ParameterSchema(
            name="summary",
            type="string",
            required=False,
            description="New title",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="start_datetime",
            type="string",
            required=False,
            description="New start in LOCAL time (user timezone), ISO WITHOUT offset. NEVER convert to UTC.",
            semantic_type="event_start_datetime",
        ),
        ParameterSchema(
            name="end_datetime",
            type="string",
            required=False,
            description="New end in LOCAL time (user timezone), ISO WITHOUT offset. NEVER convert to UTC.",
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="timezone",
            type="string",
            required=False,
            description="New timezone (if shifting zones)",
            semantic_type="timezone",
        ),
        ParameterSchema(
            name="description",
            type="string",
            required=False,
            description="New description",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="location",
            type="string",
            required=False,
            description="New location",
            semantic_type="physical_address",  # Cross-domain: can use contacts[].addresses[].formattedValue
        ),
        ParameterSchema(
            name="attendees",
            schema={
                "type": "array",
                "items": {"type": "string", "x-semantic-type": "email_address"},
            },
            type="array",
            required=False,
            description="New list of attendee email addresses (replaces old). MUST be emails, NOT person names. To invite a person, first get their email from contacts.",
            semantic_type="email_address",  # Cross-domain: can use contacts[].emails[].value
        ),
        _CALENDAR_ID_PARAM,
        all_day_parameter(ALL_DAY_UPDATE_DESCRIPTION),
        *EVENT_OPTION_PARAMETERS,
        EVENT_SCOPE_PARAMETER,
        conference_parameter(ADD_CONFERENCE_UPDATE_DESCRIPTION),
    ],
    outputs=[
        OutputFieldSchema(
            path="event_id", type="string", description="Updated ID", semantic_type="event_id"
        ),
        OutputFieldSchema(path="html_link", type="string", description="Link", semantic_type="URL"),
        OutputFieldSchema(path="summary", type="string", description="Title", semantic_type="Text"),
    ],
    cost=CostProfile(est_tokens_in=200, est_tokens_out=100, est_cost_usd=0.01, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CALENDAR_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before modification)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    reference_examples=["event_id", "html_link", "summary"],
    version="1.1.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="✏️", i18n_key="update_event", visible=True, category="tool"),
)

# ============================================================================
# 5. DELETE EVENT
# ============================================================================
_delete_desc = (
    "**Tool: delete_event_tool** - Delete calendar event. **REQUIRES HITL**. Destructive."
)

delete_event_catalogue_manifest = ToolManifest(
    name="delete_event_tool",
    tool_category="delete",
    mutation_policy="draft",
    agent="event_agent",
    description=_delete_desc,
    # Discriminant phrases - Calendar event deletion
    semantic_keywords=[
        # Cancel calendar event
        "cancel scheduled meeting on calendar",
        "delete event from my schedule",
        "remove appointment from calendar",
        "cancel upcoming calendar event",
        # Free up time
        "clear time slot on my calendar",
        "free up blocked time in schedule",
        "unschedule planned meeting",
        "remove calendar block",
    ],
    parameters=[
        ParameterSchema(
            name="event_id",
            type="string",
            required=True,
            description="ID to delete",
            semantic_type="event_id",
        ),
        ParameterSchema(
            name="send_updates",
            type="string",
            required=False,
            description="'all' (def), 'externalOnly', 'none'",
            semantic_type="send_updates_option",
        ),
        _CALENDAR_ID_PARAM,
        EVENT_SCOPE_PARAMETER,
    ],
    outputs=[
        outcome_output("Success status"),
        OutputFieldSchema(
            path="event_id", type="string", description="Deleted ID", semantic_type="event_id"
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=50, est_cost_usd=0.01, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CALENDAR_SCOPES,
        # Draft-based: delete_event_tool returns requires_confirmation=True
        # (event_delete draft) → confirmed post-execution via draft_critique, exactly
        # like create/update and like delete_contact/delete_task. hitl_required MUST
        # stay False: the flag only drives ReAct's pre-execution interrupt, which for
        # a draft tool is redundant AND currently unrendered (silent hang).
        # Enforced by test_hitl_required_consistency.py.
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success", "event_id"],
    version="1.1.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🗑️", i18n_key="delete_event", visible=True, category="tool"),
)

# Registration collection for the catalogue loader (whole calendar family)
CALENDAR_TOOL_MANIFESTS: tuple[ToolManifest, ...] = (
    get_events_catalogue_manifest,
    find_availability_catalogue_manifest,
    create_event_catalogue_manifest,
    update_event_catalogue_manifest,
    delete_event_catalogue_manifest,
    list_calendars_catalogue_manifest,
)

__all__ = [
    # Unified tool (v2.0 - replaces search + details)
    "get_events_catalogue_manifest",
    # Availability (lot B)
    "find_availability_catalogue_manifest",
    # Action tools
    "create_event_catalogue_manifest",
    "update_event_catalogue_manifest",
    "delete_event_catalogue_manifest",
    # Metadata tools (list containers, not items)
    "list_calendars_catalogue_manifest",
    # Loader collection
    "CALENDAR_TOOL_MANIFESTS",
]
