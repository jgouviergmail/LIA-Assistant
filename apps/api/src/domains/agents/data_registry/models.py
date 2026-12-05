"""
Data Registry Models.

Defines the data structures for items stored in the Data Registry.
These items are sent via SSE (registry_update event) before LLM response,
enabling the frontend to render rich components.

Architecture:
- RegistryItem: A single item in the registry (contact, email, event, etc.)
- RegistryItemMeta: Metadata about the item (source, timestamp, domain)
- Registry is keyed by item ID (e.g., "contact_abc123")

Best Practices:
- Items are immutable once created (Pydantic frozen=False for serialization flexibility)
- IDs are deterministic based on source system identifiers
- Metadata tracks provenance for debugging and cache management
- TTL support for automatic expiration

Usage:
    item = RegistryItem(
        id="contact_abc123",
        type=RegistryItemType.CONTACT,
        payload={"name": "John Doe", "email": "john@example.com"},
        meta=RegistryItemMeta(source="google_contacts", domain="contacts"),
    )

Created: 2025-11-27
"""

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Self

from pydantic import BaseModel, Field, model_validator

from src.core.field_names import FIELD_DISPLAY_ONLY


class RegistryItemType(str, Enum):
    """
    Types of items that can be stored in the Data Registry.

    Each type corresponds to a frontend component for rendering.
    Extensible for future domain integrations.

    Naming Convention:
    - Use singular form (CONTACT, not CONTACTS)
    - Use SCREAMING_SNAKE_CASE
    - Group by domain/category
    """

    # Google Workspace domain types
    CONTACT = "CONTACT"
    EMAIL = "EMAIL"
    SMS = "SMS"
    EVENT = "EVENT"
    TASK = "TASK"
    FILE = "FILE"  # Google Drive files
    CALENDAR = "CALENDAR"  # Google Calendar (calendar list item)

    # External API domain types
    PLACE = "PLACE"  # Google Places
    LOCATION = "LOCATION"  # Reverse geocoding result (current position)
    ROUTE = "ROUTE"  # Google Routes (directions/itinerary)
    WEATHER = "WEATHER"  # Google Weather
    WIKIPEDIA_ARTICLE = "WIKIPEDIA_ARTICLE"  # Wikipedia
    SEARCH_RESULT = "SEARCH_RESULT"  # Perplexity search
    WEB_SEARCH = "WEB_SEARCH"  # Unified web search (Perplexity + Brave + Wikipedia)

    # Smart Home types
    HUE_LIGHT = "HUE_LIGHT"  # Philips Hue smart light

    # HITL/Draft types (confirmation flow)
    DRAFT = "DRAFT"

    # Visualization types
    CHART = "CHART"

    # Internal domain types (no OAuth)
    REMINDER = "REMINDER"  # User reminders (internal)
    WEB_PAGE = "WEB_PAGE"  # Fetched web page content (evolution F1)
    MCP_RESULT = "MCP_RESULT"  # MCP tool result (evolution F2.3)
    MCP_APP = "MCP_APP"  # MCP Apps interactive widget (evolution F2.5)
    SKILL_APP = "SKILL_APP"  # Skill rich output (frame/image) interactive widget
    PAGE_APP = "PAGE_APP"  # Interactive page the model wrote (ADR-370)
    BROWSER_PAGE = "BROWSER_PAGE"  # Browser page snapshot (evolution F7)

    # Generic/utility types
    NOTE = "NOTE"
    CALENDAR_SLOT = "CALENDAR_SLOT"
    TICKET = "TICKET"  # Workboard ticket (ADR-276): the person's own, or one a peer handed over

    # Media section types (the TV guide, the cinema)
    BROADCAST = "BROADCAST"  # One broadcast of a channel's guide
    NEWS_ARTICLE = "NEWS_ARTICLE"  # Owned prepared News revision or retained copy
    FILM = "FILM"  # A film TMDB knows (at the cinema, or matched to a broadcast)
    SERIES = "SERIES"  # Television series, a separate TMDB identifier namespace


# Interactive widget registry types.
#
# These types represent standalone interactive widgets explicitly produced
# by a user action (a skill emitting a frame or image, an MCP App being
# invoked, a draft awaiting confirmation). Unlike data-oriented types
# (EMAIL, EVENT, CONTACT, ...) whose rich cards are a *display mode*
# choice, interactive widgets are **features the user asked for** — the
# LLM cannot reproduce them in plain markdown or HTML because they rely
# on a React host-side component (iframe sandbox, draft UI, etc.).
#
# Consequence: they MUST be rendered post-LLM regardless of the user's
# ``user_display_mode`` preference. ``response_node`` uses this set to
# keep the widget rendering path active even when the data-card path is
# disabled by the display-mode setting.
INTERACTIVE_WIDGET_TYPES: frozenset[RegistryItemType] = frozenset(
    {
        RegistryItemType.SKILL_APP,
        RegistryItemType.MCP_APP,
        RegistryItemType.PAGE_APP,
        RegistryItemType.DRAFT,
    }
)

# --- Reading types ---
#
# What a tool READ, the very thing the person asked for — never a candidate the
# answer picks among. Search results are drawn as cards only when the answer
# declared it retained them; a reading is also drawn when the answer declared
# nothing at all (ADR-332 amendment 2026-11-25). A declaration is always obeyed.
READING_TYPES: frozenset[RegistryItemType] = frozenset({RegistryItemType.WEATHER})


class CardReading(BaseModel):
    """A richer reading of an item, kept for its card when a narrower one followed.

    Settled by the one merge door (``data_registry/merge.py``, ADR-022 amendment
    2026-12-04): the payload stays the newest reading, read by the model and its
    proofs; the card draws this one, made earlier in the same turn and the same
    effect epoch, over a strictly wider set of provider fields.
    """

    coverage: list[str] = Field(
        ...,
        description="Provider fields the kept reading fetched (sorted)",
    )
    view: dict[str, Any] = Field(
        ...,
        description="What the card draws of the kept reading: its payload and display fields",
    )


class RegistryItemMeta(BaseModel):
    """
    Metadata for a registry item.

    Contains information about the item's origin, lifecycle, and caching.
    Essential for debugging, metrics, and cache invalidation.

    Attributes:
        source: Source system identifier (e.g., 'google_contacts', 'gmail')
        domain: Domain context for routing (e.g., 'contacts', 'emails', 'calendar')
        timestamp: UTC timestamp when added to registry
        tool_name: Tool that created this item (for tracing)
        step_id: Execution plan step ID (for correlation)
        ttl_seconds: Time-to-live for cache expiration (None = no expiry)
    """

    source: str = Field(
        ...,
        description="Source system (e.g., 'google_contacts', 'gmail', 'google_calendar')",
    )
    domain: str | None = Field(
        default=None,
        description="Domain context (e.g., 'contacts', 'emails', 'calendar')",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="When the item was added to registry (UTC)",
    )
    tool_name: str | None = Field(
        default=None,
        description="Tool that created this item (e.g., 'search_contacts_tool')",
    )
    step_id: str | None = Field(
        default=None,
        description="Execution plan step ID that produced this item",
    )
    ttl_seconds: int | None = Field(
        default=None,
        description="Time-to-live in seconds (None = no expiry)",
    )
    turn_id: int | None = Field(
        default=None,
        description="Turn ID when this item was created (for context resolution filtering)",
    )
    correlated_to: str | None = Field(
        default=None,
        description="Registry ID of parent item for correlated display (e.g., Route correlated to Event)",
    )
    display: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Payload fields a tool withheld from the model but the card still draws "
            "(e.g. an e-mail body under detail=metadata). Card renderers merge them "
            "over the payload (card_payload); no model projection reads meta."
        ),
    )
    coverage: list[str] | None = Field(
        default=None,
        description=(
            "Provider fields this reading fetched, declared by its producer (sorted); "
            "None = undeclared, and a later reading of the item replaces it whole"
        ),
    )
    read_epoch: str | None = Field(
        default=None,
        description=(
            "Effect epoch of a clean reading, filed beside its read proof: the cutoff "
            "of the last admitted effect, or 'origin' before any. None = the reading "
            "overlapped an effect, failed, or ran outside a proof window"
        ),
    )
    card_reading: CardReading | None = Field(
        default=None,
        description=(
            "A richer reading of this item from the same turn and effect epoch, which "
            "the card draws instead of the payload (data_registry/merge.py)"
        ),
    )


class RegistryItem(BaseModel):
    """
    A single item in the Data Registry.

    Represents any data entity that can be rendered as a rich component
    in the frontend. The LLM references items by ID in responses.

    Attributes:
        id: Unique identifier (e.g., "contact_abc123", "email_xyz789")
        type: Type of item (determines frontend component)
        payload: Complete data for the item (domain-specific structure)
        meta: Metadata about the item's origin and lifecycle

    Example - Contact:
        RegistryItem(
            id="contact_abc123",
            type=RegistryItemType.CONTACT,
            payload={
                "resourceName": "people/c123",
                "names": [{"displayName": "John Doe"}],
                "emailAddresses": [{"value": "john@example.com"}],
                "phoneNumbers": [{"value": "+1234567890"}],
            },
            meta=RegistryItemMeta(source="google_contacts", domain="contacts"),
        )

    Example - Email:
        RegistryItem(
            id="email_xyz789",
            type=RegistryItemType.EMAIL,
            payload={
                "id": "msg123",
                "threadId": "thread456",
                "subject": "Meeting tomorrow",
                "from": "jane@example.com",
                "snippet": "Hi, let's meet tomorrow...",
            },
            meta=RegistryItemMeta(source="gmail", domain="emails"),
        )
    """

    id: str = Field(
        ...,
        description="Unique identifier for this item (e.g., 'contact_abc123')",
    )
    type: RegistryItemType = Field(
        ...,
        description="Type of item (determines frontend component)",
    )
    payload: dict[str, Any] = Field(
        ...,
        description="Complete data for the item (domain-specific structure)",
    )
    meta: RegistryItemMeta = Field(
        ...,
        description="Metadata about the item's origin and lifecycle",
    )

    model_config = {}  # datetime serializes to ISO format by default in Pydantic v2

    @model_validator(mode="after")
    def _hold_display_fields_in_meta(self) -> Self:
        """No payload carries display-only fields, whoever built the item.

        Model projections read payloads, never ``meta`` (ADR-287 amendment).
        The input dict is never mutated: a resolved reference in graph state
        keeps its display fields for the card of a later turn.
        """
        display = self.payload.get(FIELD_DISPLAY_ONLY)
        if display is None:
            return self
        self.payload = {k: v for k, v in self.payload.items() if k != FIELD_DISPLAY_ONLY}
        if isinstance(display, dict):
            self.meta.display = {**self.meta.display, **display}
        return self


def generate_registry_id(item_type: RegistryItemType, unique_key: str) -> str:
    """
    Generate a deterministic registry ID from type and unique key.

    The ID format is: "{type_lowercase}_{hash_suffix}"

    Uses SHA-256 for collision resistance while keeping IDs short.
    The same unique_key always produces the same ID (deterministic).

    Args:
        item_type: Type of the item (determines prefix)
        unique_key: Unique identifier from the source system
            (e.g., resourceName for contacts, message_id for emails)

    Returns:
        Registry ID string (e.g., "contact_7f8a9b")

    Example:
        >>> generate_registry_id(RegistryItemType.CONTACT, "people/c123456789")
        "contact_7f8a9b"
        >>> generate_registry_id(RegistryItemType.EMAIL, "msg_abc123")
        "email_a1b2c3"
    """
    import hashlib

    # Create a short hash from the unique key
    hash_bytes = hashlib.sha256(unique_key.encode()).digest()
    hash_suffix = hash_bytes[:6].hex()[:6]  # 6 hex chars = 16M+ unique IDs

    type_prefix = item_type.value.lower()
    return f"{type_prefix}_{hash_suffix}"
