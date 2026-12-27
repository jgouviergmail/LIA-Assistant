"""
Constants for the Journals domain.

Centralizes default values and configuration constants
used across journal services, repository, and router.
"""

# =========================================================================
# Entry limits
# =========================================================================

JOURNAL_ENTRY_TITLE_MAX_LENGTH = 200
JOURNAL_ENTRY_CONTENT_MAX_LENGTH = 800
JOURNAL_ENTRY_CONTENT_ABSOLUTE_MAX_LENGTH = 2000

# Changing the compilation doctrine makes every stored portrait eligible for a recompilation.
JOURNAL_PORTRAIT_POLICY_VERSION = "analytical_reading_v5"

# The offline proxy every budget of the consolidation's prompt is counted with: one
# counter for the shares of the slot's window (the portrait sources, the exchange
# history) and for the portrait's published sizes — an estimate that needs no provider.
JOURNAL_TOKEN_PROXY_MODEL = "gpt-4o"

# Recurrence (J7, ADR-079 amendment 2026-12-10): the most exchanges one update of the
# consolidation may cite as what the person said again. Published in the prompt; the
# tail past it is cut, never the action refused. Two distinct exchanges already carry a
# rule to « high ».
JOURNAL_RECURRENCE_REFS_MAX = 10
# The key a recurrence is recorded under, one per exchange and rule version: an exchange
# counts once for a version of a rule, whichever pass cites it.
JOURNAL_RECURRENCE_EVENT_PREFIX = "exchange:"

# Confidence (ADR-079 amendment 2026-12-22): how many certified confirmations of its
# current words carry an observation or a directive to « high ». ONE figure, for the
# clamp of a confidence somebody asks for and for the confidence an update's own
# evidence carries when nobody asks.
JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN = 2

# Cold review (ADR-079 amendment 2026-12-22): the most lines of the person one
# observation of the consolidation may cite. Published in the prompt; the tail past it is
# cut, never the action refused.
JOURNAL_COLD_REVIEW_REFS_MAX = 10

# Promotion (ADR-079 amendment 2026-12-22 b): how many certified confirmations of its
# current words an observation holds before the consolidation may promote it to a
# directive. Published in the prompt; a promotion it does not carry is held, level and
# words kept.
JOURNAL_PROMOTION_EVIDENCE_MIN = 1

# J4 (ADR-088 amendment 2026-12-10): the most patterns (L2) a turn reads whatever its
# message, beside the directives chosen by relevance. The journal holds a handful (two in
# production on 2026-12-10); the bound keeps a turn's prompt bounded if that grows. The
# most trusted, then the newest, are read first; the character budget applies to all.
JOURNAL_CONTEXT_PATTERNS_MAX = 5

# =========================================================================
# Extraction defaults
# =========================================================================

# Number of context messages around last user message (same pattern as memory_extractor)
JOURNAL_EXTRACTION_CONTEXT_MESSAGES = 4

# Max characters per message in extraction context (truncation)
JOURNAL_EXTRACTION_MESSAGE_MAX_CHARS = 1000

# Semantic pre-filter for extraction (replaces get_all_active)
JOURNAL_EXTRACTION_SEMANTIC_LIMIT = 10  # Top N entries semantically close to user message
JOURNAL_EXTRACTION_RECENT_LIMIT = 3  # K most recent entries (temporal continuity)
JOURNAL_EXTRACTION_DEDUP_MIN_SCORE = 0.4  # Min similarity for pre-filter

# =========================================================================
# Operational injection — level routing
# =========================================================================

# Levels NEVER injected into operational prompts (response/planner/heartbeat/
# reminder/react). L0 = private raw feedstock managed by consolidation only;
# L3 = portrait facets already carried by the compiled portrait
# (build_journal_user_model_block). Only L1/L2 behavioural directives are
# injected operationally. Extraction/consolidation still see ALL levels
# (they call the repository directly, without this exclusion).
JOURNAL_OPERATIONAL_INJECTION_EXCLUDE_LEVELS: list[str] = ["L0", "L3"]

# =========================================================================
# User-correction feedstock themes
# =========================================================================

# Both feedback levers land an L0 entry that the next consolidation reviews.
# The theme is picked with the introspection prompt's ordered ladder, by
# SUBJECT: feedback on a RESPONSE is a lesson about what the assistant did
# (`learnings`); feedback on the PORTRAIT corrects the model of the user
# (`user_observations`).
#
# Neither is `self_reflection`. That theme is reserved for the assistant's own
# tone/posture and requires a visible user reaction to it — labelling arbitrary
# user feedback `self_reflection` both mislabels it and made the theme's only
# live producer the one path that should never use it.
# Plain literals, not JournalTheme members: models.py imports this module, so
# importing it back would create a cycle.
JOURNAL_RESPONSE_FEEDBACK_THEME = "learnings"
JOURNAL_PORTRAIT_FEEDBACK_THEME = "user_observations"

# =========================================================================
# Embedding
# =========================================================================

# Gemini gemini-embedding-001 dimensions (pgvector Vector column)
JOURNAL_EMBEDDING_DIMENSIONS = 1536

# =========================================================================
# Mood emoji mapping (for context injection formatting)
# =========================================================================

JOURNAL_MOOD_EMOJI: dict[str, str] = {
    "reflective": "\U0001f60c",  # 😌
    "curious": "\U0001f50d",  # 🔍
    "satisfied": "\u2705",  # ✅
    "concerned": "\u26a0\ufe0f",  # ⚠️
    "inspired": "\U0001f4a1",  # 💡
}

# =========================================================================
# Source emoji mapping (for frontend display)
# =========================================================================

JOURNAL_SOURCE_EMOJI: dict[str, str] = {
    "conversation": "\U0001f4ac",  # 💬
    "consolidation": "\U0001f504",  # 🔄
    "manual": "\u270f\ufe0f",  # ✏️
}
