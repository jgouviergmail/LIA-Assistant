"""
Pydantic schemas for Memories API.

Defines request/response models for the memories management endpoints.
Supports GDPR compliance (export, delete all) and emotional profiling.
"""

from datetime import datetime
from typing import Any, Final, Literal, get_args

from pydantic import (
    BaseModel,
    Field,
    JsonValue,
    StrictInt,
    field_validator,
    model_validator,
)

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
    MEMORY_CONTENT_MIN_CHARS,
    MEMORY_PASSING_RETENTION_DAYS_MAX,
    MEMORY_PASSING_RETENTION_DAYS_MIN,
    MEMORY_TRIGGER_TOPIC_MAX_CHARS,
    MEMORY_USAGE_NUANCE_MAX_CHARS,
)
from src.domains.conversations.exchange_history_schemas import ExchangeListItem
from src.domains.journals.schemas import JournalEntryResponse

# DERIVED from the enum the database column stores — never restated. Two hand
# written copies drifted when ADR-236 added `procedural`, and the drift was
# silent in both directions: the extractor dropped every procedural memory the
# prompt asked for, and a single stored row would have failed response
# validation for the whole list. `MemoryCategory` is the vocabulary; this is
# only its typing face (guard: tests/unit/domains/memories/
# test_category_vocabulary_guard.py).
MemoryCategoryType = Literal[
    "preference",
    "personal",
    "relationship",
    "event",
    "pattern",
    "sensitivity",
    "procedural",
]

#: How long a fact stays worth knowing, as the extraction states it (ADR-415).
MemoryLifetimeType = Literal["lasting", "passing"]


def assert_category_vocabulary_completeness(
    declared_values: tuple[str, ...] | None = None,
    surface: str = "the Literal",
) -> None:
    """Refuse to boot when a restatement and the stored enum disagree.

    ``MemoryCategory`` is the vocabulary; three surfaces restate it because
    none of them can be derived. MyPy needs LITERAL values — a
    ``Literal[*tuple(...)]`` built from the enum degrades to ``Any`` (measured
    2026-08-28), which would trade a compile-time typo check for a runtime
    surprise — and the published catalogue carries prose no enum holds. So the
    lists stay explicit and this assert makes the duplication safe, the ADR-085
    way: one predicate, called once per surface.

    Args:
        declared_values: The surface's values; defaults to this module's Literal.
        surface: What is being checked, for the failure message.

    Raises:
        AssertionError: A category exists on one side and not the other.
    """
    from src.domains.memories.models import MemoryCategory

    declared = set(declared_values if declared_values is not None else get_args(MemoryCategoryType))
    stored = {member.value for member in MemoryCategory}
    missing = stored - declared
    extra = declared - stored
    assert not missing, f"category vocabulary drift — {surface} is missing {sorted(missing)}"
    assert not extra, f"category vocabulary drift — {surface} invents {sorted(extra)}"


#: Census metadata the agents' semantic inventory reads of the assistant's memory
#: reads (``get_lia_memories_tool``); no model ever reads it. A date names no object.
_FADES_AT: Final[dict[str, JsonValue]] = {
    "x-semantic-disposition": {
        "category": "description",
        "reason": "The instant a passing memory fades unless something recalls it before",
    }
}


class MemoryBase(BaseModel):
    """Base memory fields shared between create/update."""

    content: str = Field(
        ...,
        description="The fact or piece of information, in one concise sentence",
        min_length=MEMORY_CONTENT_MIN_CHARS,
        max_length=settings.memory_content_max_chars,
    )
    category: MemoryCategoryType = Field(
        ...,
        description="Category of the memory",
    )
    emotional_weight: int = Field(
        default=0,
        ge=-10,
        le=10,
        description="Emotional weight, from -10 (trauma) to +10 (joy)",
    )
    trigger_topic: str = Field(
        default="",
        description="Trigger keyword",
        max_length=MEMORY_TRIGGER_TOPIC_MAX_CHARS,
    )
    usage_nuance: str = Field(
        default="",
        description="How to use this information",
        max_length=MEMORY_USAGE_NUANCE_MAX_CHARS,
    )
    importance: float = Field(
        default=0.7,
        ge=0.0,
        le=1.0,
        description="Importance score (0.0-1.0)",
    )


class MemoryCreate(MemoryBase):
    """Schema for creating a new memory."""

    pass


class MemoryUpdate(BaseModel):
    """Schema for updating an existing memory (partial)."""

    content: str | None = Field(
        default=None,
        min_length=MEMORY_CONTENT_MIN_CHARS,
        max_length=settings.memory_content_max_chars,
    )
    category: MemoryCategoryType | None = None
    emotional_weight: int | None = Field(
        default=None,
        ge=-10,
        le=10,
    )
    trigger_topic: str | None = Field(
        default=None,
        max_length=MEMORY_TRIGGER_TOPIC_MAX_CHARS,
    )
    usage_nuance: str | None = Field(
        default=None,
        max_length=MEMORY_USAGE_NUANCE_MAX_CHARS,
    )
    importance: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
    )


class MemoryStored(MemoryBase):
    """A memory's fields as the database holds them: what every read projects.

    ``content`` is declared again to shed the write bounds it inherits. A write bound
    never refuses a read: this shape carries every row of the list, of the export and
    of the assistant's previews, so one refused row is a screen nobody can open and a
    memory nobody can correct. It is the one text no column bounds, and a lowered
    ``MEMORY_CONTENT_MAX_CHARS`` leaves longer rows behind.
    """

    content: str = Field(description="The fact or piece of information, as stored")


class MemoryResponse(MemoryStored):
    """Schema for memory in API responses."""

    id: str = Field(description="Unique memory identifier")
    created_at: datetime | None = Field(
        default=None,
        description="When the memory was created",
    )
    updated_at: datetime | None = Field(
        default=None,
        description="When the memory was last updated",
    )
    pinned: bool = Field(
        default=False,
        description="If True, the memory lasts: it never fades (always True for a directive)",
    )
    usage_count: int = Field(
        default=0,
        ge=0,
        description="Number of times this memory was recalled (given to the model by a search)",
    )
    last_accessed_at: datetime | None = Field(
        default=None,
        description="The instant its count of days starts from: its last recall, or a restore",
    )
    context_biometric: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional Health Metrics snapshot captured at extraction time "
            "(baseline deltas, trends, events — never raw values)."
        ),
    )
    fades_at: datetime | None = Field(
        default=None,
        description=(
            "When this passing fact fades unless something recalls it before (read-only, "
            "computed from its last recall and its owner's count of days); null for a "
            "memory that lasts (a pinned one, or a directive), and for every memory while "
            "its owner keeps memory switched off: nothing fades then."
        ),
        json_schema_extra=_FADES_AT,
    )


class MemoryLimits(BaseModel):
    """The bounds a memory's text is held to, published to the form that fills it (ADR-184).

    Counted in characters as Pydantic counts them, one per code point, which is what the
    form must count too: an emoji is two units of a JavaScript `String.length`.
    """

    content_min_chars: int = Field(
        default=MEMORY_CONTENT_MIN_CHARS,
        description="Shortest accepted content",
    )
    content_max_chars: int = Field(
        default=settings.memory_content_max_chars,
        description="Longest accepted content",
    )
    trigger_topic_max_chars: int = Field(
        default=MEMORY_TRIGGER_TOPIC_MAX_CHARS,
        description="Longest accepted trigger topic",
    )
    usage_nuance_max_chars: int = Field(
        default=MEMORY_USAGE_NUANCE_MAX_CHARS,
        description="Longest accepted usage nuance",
    )
    import_max_memories: int = Field(
        default=settings.memory_import_max_memories,
        description="Most memories one import of an export takes",
    )
    import_max_file_kb: int = Field(
        default=settings.memory_import_max_file_kb,
        description="Largest export file one import reads, in kilobytes",
    )


class MemoryPartCounts(BaseModel):
    """The exact size of each part of the memory screen (ADR-185, ADR-415)."""

    directives: int = Field(default=0, description="The person's rules and directives")
    lasting: int = Field(default=0, description="The facts that last (pinned), directives apart")
    passing: int = Field(default=0, description="The facts that pass (unpinned)")


class MemoryListResponse(BaseModel):
    """The memories a screen lists, with the exact counts of the whole set beside them.

    ``items`` is a page of at most ``MEMORY_LIST_MAX_ITEMS`` memories, the strongest
    first: the directives, the facts that last, then the passing ones, each newest
    first. Every count is an aggregate over the whole set, so a page shorter than its
    total states its own cut (ADR-185), and that cut falls on the oldest passing facts.
    """

    items: list[MemoryResponse] = Field(
        default_factory=list,
        description="A page of the memories, the strongest first, each part newest first",
    )
    total: int = Field(
        default=0,
        description="The exact number of memories the list reads from, whatever the page",
    )
    by_category: dict[str, int] = Field(
        default_factory=dict,
        description="The exact count of each category of the account",
    )
    parts: MemoryPartCounts = Field(
        default_factory=MemoryPartCounts,
        description="The exact size of each part of the memory screen",
    )
    limits: MemoryLimits = Field(
        default_factory=MemoryLimits,
        description="The bounds a memory's text is held to on every write",
    )
    search_min_chars: int = Field(
        default=CONVERSATION_SEARCH_MIN_LENGTH,
        description="The fewest characters the search over every memory reads",
    )
    search_max_chars: int = Field(
        default=CONVERSATION_SEARCH_MAX_LENGTH,
        description="The most characters the search over every memory reads",
    )


class MemorySearchMemories(BaseModel):
    """One memory part found by a search: a page of its matches and the exact count."""

    items: list[MemoryResponse] = Field(description="A page of matches, the newest first")
    total: int = Field(ge=0, description="The exact count of the part's matches")


class MemorySearchExchanges(BaseModel):
    """The exchanges found by a search: a page of them and the exact count."""

    items: list[ExchangeListItem] = Field(
        description="A page of matches, the newest first, a long text by its piece"
    )
    total: int = Field(ge=0, description="The exact count of the exchanges that match")


class MemorySearchJournal(BaseModel):
    """LIA's journal entries found by a search: a page of them and the exact count."""

    items: list[JournalEntryResponse] = Field(description="A page of matches, the newest first")
    total: int = Field(ge=0, description="The exact count of the entries that match")


class MemorySearchResponse(BaseModel):
    """One search over every memory, from the strongest to the weakest, then the journal."""

    query: str = Field(description="The words searched, as read")
    directives: MemorySearchMemories = Field(description="The person's rules and directives")
    lasting: MemorySearchMemories = Field(description="The facts that last")
    passing: MemorySearchMemories = Field(description="The facts that pass")
    exchanges: MemorySearchExchanges = Field(description="What was said, kept in the history")
    journal: MemorySearchJournal = Field(description="LIA's journal entries")


class MemoryImportResponse(BaseModel):
    """What became of every entry of an imported export: the counts are exact."""

    total: int = Field(ge=0, description="Every entry the file held")
    imported: int = Field(ge=0, description="Memories created")
    already_present: int = Field(ge=0, description="Entries whose content the account already held")
    duplicates: int = Field(ge=0, description="Entries whose content the file already held")
    invalid: int = Field(ge=0, description="Entries the write bounds refuse")


class MemoryExportResponse(BaseModel):
    """GDPR export response with all user memories."""

    user_id: str = Field(description="User ID")
    exported_at: datetime = Field(description="Export timestamp")
    total_memories: int = Field(description="Total memories exported")
    memories: list[MemoryResponse] = Field(
        default_factory=list,
        description="All user memories",
    )


class MemoryDeleteAllResponse(BaseModel):
    """Response for bulk delete operation."""

    deleted_count: int = Field(description="Number of memories deleted")
    message: str = Field(default="All memories deleted successfully")


class MemoryCategoryInfo(BaseModel):
    """Information about a memory category."""

    name: str = Field(description="Category identifier")
    label: str = Field(description="Human-readable label")
    description: str = Field(description="Category description")
    icon: str = Field(description="Icon identifier for UI")


class MemoryCategoriesResponse(BaseModel):
    """Response with all available categories."""

    categories: list[MemoryCategoryInfo] = Field(
        default_factory=list,
        description="Available memory categories",
    )


class MemoryPinRequest(BaseModel):
    """Request body for pin/unpin operation."""

    pinned: bool = Field(
        ...,
        description="True to pin (the fact lasts), False to unpin (it may fade)",
    )


class MemoryPinResponse(BaseModel):
    """Response for pin/unpin operation."""

    id: str = Field(description="Memory identifier")
    pinned: bool = Field(description="New pinned state")
    fades_at: datetime | None = Field(
        default=None,
        description=(
            "When the fact now fades unless recalled before; null once it is pinned, and "
            "while its owner keeps memory switched off"
        ),
    )


# =============================================================================
# Lifetimes (ADR-415): the person's count of days, their directives, the trail
# =============================================================================


class DirectivesState(BaseModel):
    """How the person's directives are read: whole at every turn, or chosen by relevance."""

    count: int = Field(ge=0, description="Exact number of active directives")
    total_chars: int = Field(ge=0, description="Exact number of characters their texts total")
    max_chars: int = Field(ge=0, description="The size under which they are all read at each turn")
    read_whole: bool = Field(
        description="True when every directive is read at every turn; False past the size"
    )


class MemorySettingsResponse(BaseModel):
    """What the memory screen says of lifetimes, with every bound it enforces (ADR-184)."""

    passing_retention_days: int = Field(
        description="Days without a recall after which the person's passing facts fade"
    )
    passing_retention_days_min: int = Field(
        default=MEMORY_PASSING_RETENTION_DAYS_MIN, description="Smallest accepted count"
    )
    passing_retention_days_max: int = Field(
        default=MEMORY_PASSING_RETENTION_DAYS_MAX, description="Largest accepted count"
    )
    forgotten_retention_days: int = Field(
        description="Days a faded fact stays restorable before it is deleted for good"
    )
    directives: DirectivesState = Field(description="How the person's directives are read")


class MemorySettingsUpdate(BaseModel):
    """The person's own count of days."""

    passing_retention_days: StrictInt = Field(
        ge=MEMORY_PASSING_RETENTION_DAYS_MIN,
        le=MEMORY_PASSING_RETENTION_DAYS_MAX,
        description="Days without a recall after which a passing fact fades",
    )


class ForgottenMemory(BaseModel):
    """A fact that faded and can still be restored."""

    id: str = Field(description="Memory identifier")
    content: str = Field(description="The fact, as stored")
    category: MemoryCategoryType = Field(description="Category of the memory")
    forgotten_at: datetime = Field(description="When it faded")
    restorable_until: datetime = Field(description="When it is deleted for good")


class ForgottenMemoriesResponse(BaseModel):
    """A page of the faded facts, the most recently faded first, and their exact total."""

    items: list[ForgottenMemory] = Field(default_factory=list, description="The page")
    total: int = Field(ge=0, description="Exact number of faded facts still restorable")


# =============================================================================
# Extraction Schemas (LLM output parsing)
# =============================================================================


class ExtractedMemory(BaseModel):
    """Schema for a single memory action extracted by the LLM.

    Supports create, update, and delete actions. Backward-compatible:
    if no 'action' field is present, defaults to 'create'.

    Used by memory_extractor.py to parse LLM output into typed objects
    before applying via MemoryService.
    """

    @model_validator(mode="before")
    @classmethod
    def _drop_text_nothing_will_store(cls, data: object) -> object:
        """Let only a text that would be stored refuse an action.

        A ``delete`` reads its id alone, and an ``update`` with a blank content keeps
        the text it has: that one used to write an EMPTY successor, the fact gone.
        Neither is a defect to refuse, whatever the model echoed there.
        """
        if not isinstance(data, dict):
            return data
        content = data.get("content")
        blank = isinstance(content, str) and not content.strip()
        if data.get("action") == "delete" or (data.get("action") == "update" and blank):
            return {**data, "content": None}
        return data

    @field_validator("lifetime", mode="before")
    @classmethod
    def _read_no_other_word(cls, value: object) -> str | None:
        """Read a word outside the vocabulary as no statement.

        The lifetime is a secondary field: a fact worth keeping is not lost because the
        model described how long it lasts in words of its own.
        """
        word = value.strip().lower() if isinstance(value, str) else None
        return word if word in get_args(MemoryLifetimeType) else None

    action: Literal["create", "update", "delete"] = Field(
        default="create",
        description="Action type: create new, update existing, or delete existing.",
    )
    memory_id: str | None = Field(
        default=None,
        description="UUID of existing memory (required for update/delete, null for create).",
    )
    content: str | None = Field(
        default=None,
        min_length=MEMORY_CONTENT_MIN_CHARS,
        max_length=settings.memory_content_max_chars,
        description="Memory content in first person (required for create, optional for update).",
    )
    category: MemoryCategoryType | None = Field(
        default=None,
        description="Memory category (required for create, optional for update).",
    )
    lifetime: MemoryLifetimeType | None = Field(
        default=None,
        description=(
            "How long the fact stays worth knowing, as the extraction reads it: 'lasting' "
            "or 'passing'. Read where the native judgement decided nothing (ADR-415)."
        ),
    )
    emotional_weight: int | None = Field(
        default=None,
        ge=-10,
        le=10,
        description="Emotional weight from -10 (trauma) to +10 (joy).",
    )
    trigger_topic: str | None = Field(
        default=None,
        max_length=MEMORY_TRIGGER_TOPIC_MAX_CHARS,
        description="Trigger keyword for this memory.",
    )
    usage_nuance: str | None = Field(
        default=None,
        max_length=MEMORY_USAGE_NUANCE_MAX_CHARS,
        description="How the assistant should use this information.",
    )
    importance: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Importance score from 0.0 to 1.0.",
    )
    context_biometric: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional Health Metrics snapshot captured at extraction time "
            "(baseline deltas, trends, events — never raw values). "
            "Only populated when the user has opted into Health Metrics "
            "assistant integrations AND the memory carries a significant "
            "emotional weight."
        ),
    )
