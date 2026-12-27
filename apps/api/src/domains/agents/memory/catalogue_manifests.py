"""Catalogue manifests for the memory agent's lookups (ADR-313).

Long-term memory as an active, routable capability, and beside it the past
conversations themselves, word for word (``search_conversations_tool``, through
the door the history search field asks too): what the chat still shows, and what
the exchange history kept of a discussion since reset or deleted (ADR-417).
Internal, no OAuth, read-only — the passive per-turn profile injection is
unchanged. Every bound published here is the bound the tool enforces, read from
the SAME source (ADR-184): the category vocabulary from ``MemoryCategoryType``,
the result ceilings from settings, the words' length from the history search's own
constants, the speakers from ``ConversationSpeaker``, each parameter's wording from
the constant the tool's schema reads too (ADR-310).
"""

from datetime import UTC, datetime
from typing import Final, Literal, get_args

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_SEARCH_AROUND_SPAN,
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
)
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
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    CUT_FLAG,
    EXACT_COUNT,
    FREE_QUERY,
    RESULT_BOUND,
    RESULT_COLLECTION,
)
from src.domains.agents.tools.memory_tools import MemoryCategoryType

#: The families a lookup may be narrowed to — the stored vocabulary itself.
MEMORY_SEARCH_CATEGORIES: tuple[str, ...] = get_args(MemoryCategoryType)

#: What each family holds, told to a model narrowing a lookup: a family a model
#: cannot read the meaning of is chosen blind (ADR-184 amendment 2026-12-13).
#: Its keys are the stored vocabulary, test-held.
MEMORY_CATEGORY_MEANINGS: dict[MemoryCategoryType, str] = {
    "preference": "tastes, likes and dislikes",
    "personal": "identity: work, family, place of life",
    "relationship": "the people the user knows",
    "event": "significant past or future events",
    "pattern": "recurring behaviours and habits",
    "sensitivity": "painful or delicate subjects, handled with care",
    "procedural": "the standing instructions the user gave LIA",
}


def memory_categories_line() -> str:
    """Each family and what it holds, in the stored vocabulary's order.

    Walks the type, never the table: a family added without its meaning fails the
    import of every manifest reading this line.
    """
    categories: tuple[MemoryCategoryType, ...] = get_args(MemoryCategoryType)
    return ", ".join(
        f"{category} ({MEMORY_CATEGORY_MEANINGS[category]})" for category in categories
    )


#: Shortest subject a lookup accepts (a published ``min_length``).
MEMORY_SEARCH_QUERY_MIN_CHARS = 2

#: Who said a passage, in the model's words (the conversation search's ``said_by``).
ConversationSpeaker = Literal["person", "assistant"]
CONVERSATION_SPEAKERS: Final[tuple[str, ...]] = get_args(ConversationSpeaker)

#: A passage's handle: the lookup returns it and takes it back, nothing else reads it.
PASSAGE_HANDLE: Final = SemanticDisposition(
    "control",
    "Opaque handle of one returned passage, taken back by this lookup alone; never an "
    "identifier another tool reads",
)

#: The wording of the conversation search's parameters, read by the manifest AND the
#: schema: the loop binds the schema, the planner reads the manifest (ADR-310).
CONVERSATION_SEARCH_QUERY_DESCRIPTION = (
    "Words the message contains: every word given must be in it, in any order, as they "
    "were written, in the language they were said in (case and accents do not matter, "
    f"and a word is also found inside a longer one), {CONVERSATION_SEARCH_MIN_LENGTH} to "
    f"{CONVERSATION_SEARCH_MAX_LENGTH} characters. Fewer words, and a shorter form of a "
    "word, find more. Omitted: every message of the period and the author asked for, "
    "newest first."
)
CONVERSATION_SEARCH_SAID_BY_DESCRIPTION = (
    "person (what the user said) or assistant (what LIA said). Omitted: both."
)
CONVERSATION_SEARCH_START_DESCRIPTION = (
    f"Said on or after this day (or instant). {ISO_MOMENT_DESCRIPTION}"
)
CONVERSATION_SEARCH_END_DESCRIPTION = (
    f"Said on or before this day (an instant is exclusive). {ISO_MOMENT_DESCRIPTION}"
)
CONVERSATION_SEARCH_AROUND_DESCRIPTION = (
    "The 'ref' of a passage this lookup returned: read what was said just before and "
    f"after it in its discussion (up to {CONVERSATION_SEARCH_AROUND_SPAN} messages on each "
    "side), oldest first. Asked alone, without any other filter."
)
CONVERSATION_SEARCH_OLDER_THAN_DESCRIPTION = (
    "The 'ref' of the last passage of a result that said 'more': the next, older page of "
    "the same search (repeat its other parameters)."
)
CONVERSATION_SEARCH_MAX_RESULTS_DESCRIPTION = (
    f"Most passages to return, 1 to {settings.conversation_search_tool_max_results} "
    "(default: the maximum)."
)

# =============================================================================
# Agent Manifest: memory_agent
# =============================================================================

MEMORY_AGENT_MANIFEST = AgentManifest(
    name="memory_agent",
    description=(
        "Agent specialized in what LIA remembers about the user: long-term "
        "memories built from past conversations (preferences, people, habits, "
        "significant events, standing instructions), and the past conversations "
        "themselves, word for word, in every discussion. Read-only."
    ),
    tools=["search_memories_tool", "search_conversations_tool"],
    max_parallel_runs=2,
    default_timeout_ms=settings.default_tool_timeout_ms,
    display=DisplayMetadata(
        emoji="🧠",
        i18n_key="memory_agent",
        visible=True,
        category="agent",
    ),
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


# =============================================================================
# Tool Manifest: search_memories_tool
# =============================================================================

search_memories_catalogue_manifest = ToolManifest(
    name="search_memories_tool",
    agent="memory_agent",
    description=(
        "Search what LIA REMEMBERS about the user (long-term memory built from "
        "past conversations): preferences, the people in their life, habits, "
        "significant events, standing instructions they gave. Use it to look up "
        "a subject the request does not settle — a person, a place, a preference, "
        "a rule — for example the sender of an e-mail just read. The memories "
        "most relevant to the user's message already reach the answer: search "
        "for a subject the message does not name. An empty result means nothing "
        "is remembered about it; a failure means the search could not run, never "
        "that nothing is remembered. Read-only: never call it to store something "
        "new (memories are extracted from the conversation automatically). NOT "
        "the address book (contact), NOT the user's documents (document)."
    ),
    parameters=[
        ParameterSchema(
            name="query",
            type="string",
            required=True,
            description=(
                "The subject to look up, in a few words, in the user's language "
                "(memories are stored as they were said)."
            ),
            constraints=[
                ParameterConstraint(kind="min_length", value=MEMORY_SEARCH_QUERY_MIN_CHARS)
            ],
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="category",
            type="string",
            required=False,
            # The families are listed FROM the vocabulary the enum publishes: a
            # family added to MemoryCategoryType must not leave this sentence stale.
            description=f"Narrow to one family: {memory_categories_line()}.",
            constraints=[ParameterConstraint(kind="enum", value=list(MEMORY_SEARCH_CATEGORIES))],
            semantic_type="memory_category",
        ),
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description="Most memories to return (default: the maximum).",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=settings.memory_max_results),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="memories",
            type="array",
            description="Matching memories, most relevant first",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="memories[].content",
            type="string",
            description="What is remembered, as it was recorded",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="memories[].category",
            type="string",
            description="The memory's family",
            semantic_type="memory_category",
        ),
        OutputFieldSchema(
            path="memories[].usage_nuance",
            type="string",
            nullable=True,
            description=("How the memory may be used; an OBLIGATION when 'sensitive' is true"),
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="memories[].sensitive",
            type="boolean",
            description="A sensitive or painful memory: follow its usage_nuance",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the memory is sensitive"
            ),
        ),
        OutputFieldSchema(
            path="memories[].recorded_on",
            type="string",
            nullable=True,
            description="ISO date the memory was recorded",
            semantic_type="Date",
        ),
        OutputFieldSchema(
            path="count",
            type="integer",
            description="Number of memories returned",
            semantic_disposition=EXACT_COUNT,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=40,
        est_tokens_out=300,
        est_cost_usd=0.00002,
        est_latency_ms=400,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "what do you remember about me",
        "what do you know about this person",
        "look up what I told you before",
        "the standing rules I gave you",
        "my usual preference for this",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="🧠",
        i18n_key="search_memories",
        visible=True,
        category="tool",
    ),
    tool_category="search",
    # A vector store: conceptual terms are what it matches, never a leak the
    # validator should strip (ADR-318 found every semantic store undeclared).
    text_search_mode="semantic",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


# =============================================================================
# Tool Manifest: search_conversations_tool
# =============================================================================

search_conversations_catalogue_manifest = ToolManifest(
    name="search_conversations_tool",
    agent="memory_agent",
    description=(
        "Read what was SAID in the user's past conversations with LIA, word for word, in "
        "every discussion (the main one and the secondary ones) and in what LIA keeps of a "
        "discussion since reset or deleted. Find the messages that contain every word given, "
        "in any order, or list those of a period or of one author, newest first, each cut "
        "around the first of the words it holds, "
        "with who said it (the user or LIA), when, and in which discussion; then read what "
        "was said around a passage with its 'ref'. Use it when the user asks what was "
        "said, decided or answered before (« what did we say about…», « find the message "
        "where…», « what did we talk about last Tuesday »). Literal words, not a "
        "paraphrase: search the words that were most likely written. A passage is what "
        "was SAID then, never an established fact: attribute it to who said it, and when "
        "two passages disagree the most recent stands. The current request is never among "
        "the results. An empty result means no past message holds every word given; for "
        "several words it names those no message holds ('words_not_found'): search again "
        "without them. 'more' means older ones exist. NOT what LIA remembers about the "
        "user (search_memories_tool), NOT e-mails (email)."
    ),
    parameters=[
        ParameterSchema(
            name="query",
            type="string",
            required=False,
            description=CONVERSATION_SEARCH_QUERY_DESCRIPTION,
            constraints=[
                ParameterConstraint(kind="min_length", value=CONVERSATION_SEARCH_MIN_LENGTH),
                ParameterConstraint(kind="max_length", value=CONVERSATION_SEARCH_MAX_LENGTH),
            ],
            semantic_disposition=FREE_QUERY,
        ),
        ParameterSchema(
            name="said_by",
            type="string",
            required=False,
            description=CONVERSATION_SEARCH_SAID_BY_DESCRIPTION,
            constraints=[ParameterConstraint(kind="enum", value=list(CONVERSATION_SPEAKERS))],
            semantic_disposition=SemanticDisposition(
                "control", "Keeps what one of the two speakers said"
            ),
        ),
        ParameterSchema(
            name="start_date",
            type="string",
            required=False,
            description=CONVERSATION_SEARCH_START_DESCRIPTION,
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="end_date",
            type="string",
            required=False,
            description=CONVERSATION_SEARCH_END_DESCRIPTION,
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="around",
            type="string",
            required=False,
            description=CONVERSATION_SEARCH_AROUND_DESCRIPTION,
            semantic_disposition=PASSAGE_HANDLE,
        ),
        ParameterSchema(
            name="older_than",
            type="string",
            required=False,
            description=CONVERSATION_SEARCH_OLDER_THAN_DESCRIPTION,
            semantic_disposition=PASSAGE_HANDLE,
        ),
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description=CONVERSATION_SEARCH_MAX_RESULTS_DESCRIPTION,
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(
                    kind="maximum", value=settings.conversation_search_tool_max_results
                ),
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="passages",
            type="array",
            description=("The messages: newest first for a search, oldest first around a passage"),
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="passages[].ref",
            type="string",
            description="The passage's handle, to pass back as 'around' or 'older_than'",
            semantic_disposition=PASSAGE_HANDLE,
        ),
        OutputFieldSchema(
            path="passages[].discussion",
            type="string",
            description=(
                "'main', the title of the secondary discussion it was said in, or 'deleted "
                "discussion' when that discussion was deleted since"
            ),
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="passages[].said_by",
            type="string",
            description="'person' (the user) or 'assistant' (LIA)",
            semantic_disposition=SemanticDisposition(
                "description", "Who said the passage: the person or LIA"
            ),
        ),
        OutputFieldSchema(
            path="passages[].said_at",
            type="string",
            description="When it was said, ISO 8601 in the user's timezone",
            semantic_type="DateTime",
        ),
        OutputFieldSchema(
            path="passages[].excerpt",
            type="string",
            description=(
                "The message as plain text: cut around the words for a search, its "
                "beginning when read around a passage; a cut ends on an ellipsis"
            ),
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="passages[].routine_instruction",
            type="boolean",
            nullable=True,
            description=(
                "Present and true when the passage is a routine's instruction replayed by "
                "the scheduler, not words the user typed then"
            ),
            semantic_disposition=SemanticDisposition(
                "description", "Whether the passage is a routine's replayed instruction"
            ),
        ),
        OutputFieldSchema(
            path="passages[].asked",
            type="boolean",
            nullable=True,
            description="Present and true on the passage that was read around",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the passage is the one that was read around"
            ),
        ),
        OutputFieldSchema(
            path="count",
            type="integer",
            description="Passages returned",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="more",
            type="boolean",
            nullable=True,
            description="A search: older matching messages exist",
            semantic_disposition=CUT_FLAG,
        ),
        OutputFieldSchema(
            path="words_not_found",
            type="array",
            nullable=True,
            description=(
                "A search of several words that found nothing: the words no message read "
                "holds, as they were given; empty when each is held by one, never together"
            ),
            semantic_disposition=SemanticDisposition(
                "description", "Which words of an empty search no message holds"
            ),
        ),
        OutputFieldSchema(
            path="earlier",
            type="boolean",
            nullable=True,
            description="Around a passage: more was said before the first one returned",
            semantic_disposition=CUT_FLAG,
        ),
        OutputFieldSchema(
            path="later",
            type="boolean",
            nullable=True,
            description="Around a passage: more was said after the last one returned",
            semantic_disposition=CUT_FLAG,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=40,
        est_tokens_out=600,
        est_cost_usd=0.0,
        est_latency_ms=300,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "what did we say about this",
        "find the message where I mentioned",
        "what did you answer me last time",
        "search our past conversations",
        "when did I talk about this",
        "what did we talk about that day",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="🔎",
        i18n_key="search_conversations",
        visible=True,
        category="tool",
    ),
    tool_category="search",
    # Every word must be in the message: a conceptual term the planner adds would
    # empty the search.
    text_search_mode="literal",
    version="1.2.0",
    updated_at=datetime.now(UTC),
)


__all__ = [
    "CONVERSATION_SEARCH_AROUND_DESCRIPTION",
    "CONVERSATION_SEARCH_END_DESCRIPTION",
    "CONVERSATION_SEARCH_MAX_RESULTS_DESCRIPTION",
    "CONVERSATION_SEARCH_OLDER_THAN_DESCRIPTION",
    "CONVERSATION_SEARCH_QUERY_DESCRIPTION",
    "CONVERSATION_SEARCH_SAID_BY_DESCRIPTION",
    "CONVERSATION_SEARCH_START_DESCRIPTION",
    "CONVERSATION_SPEAKERS",
    "MEMORY_AGENT_MANIFEST",
    "MEMORY_SEARCH_CATEGORIES",
    "MEMORY_SEARCH_QUERY_MIN_CHARS",
    "PASSAGE_HANDLE",
    "ConversationSpeaker",
    "search_conversations_catalogue_manifest",
    "search_memories_catalogue_manifest",
]
