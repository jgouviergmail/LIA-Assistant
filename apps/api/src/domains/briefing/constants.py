"""Briefing domain constants — TTLs, item limits, cache prefix, error codes.

Single source of truth for every magic value used by the briefing service,
fetchers, and LLM helpers. Adjusting cache TTL or item limits is a one-line
edit here.
"""

from typing import Final, Literal

# =============================================================================
# Cache TTLs (seconds) — match the natural change rate of each source.
# =============================================================================

# Bumped to v2 when WeatherData.forecast_alert switched from str to a
# structured object — old cached payloads would otherwise raise a Pydantic
# ValidationError on read until their TTL elapses.
BRIEFING_CACHE_PREFIX = "briefing:v2"

SECTION_WEATHER_TTL_SECONDS = 3600  # 1 h — slow variations + free-tier API
SECTION_AGENDA_TTL_SECONDS = 600  # 10 min — occasional event edits
SECTION_MAILS_TTL_SECONDS = 300  # 5 min — important but Gmail-quota friendly
EDITORIAL_MAIL_SCAN_MAX: Final[int] = 100
# Birthdays have NO constant TTL: the payload pre-computes `days_until`, so it
# must expire at the reader's local midnight or day N's "in 1 day" is still on
# screen on day N+1. `seconds_to_next_local_midnight` computes it per account
# and caps it at 24 h. A `SECTION_BIRTHDAYS_TTL_SECONDS = 604800` constant used
# to sit here saying "7 days"; nothing ever applied it, and the documentation
# quoted it as though it were the rule.

# The reminders CARD is always live: the service passes force=True, so this
# TTL never serves a card. It exists so the section is WRITTEN, and therefore
# visible to the readers that only read the cache — the briefing synthesis
# above all. At 0 the section was never written, so `read_cached_cards` always
# returned a NOT_CONFIGURED placeholder for it: `_summarize_cards_for_llm` has
# always had a reminders branch, and no ordinary page load could reach it. Only
# "refresh all" ever fed it, so the same dashboard produced two different texts
# depending on how it was asked. 60 s is deliberately the SHORTEST TTL of the
# grid (shared with the other always-live card, the workboard), so a bundle older than a minute is rebuilt rather than summarised from
# a stale reminder list.
SECTION_REMINDERS_TTL_SECONDS = 60
SECTION_HEALTH_TTL_SECONDS = 900  # 15 min — Shortcuts ingest cadence
SECTION_FOR_YOU_TTL_SECONDS = 300  # 5 min — open loops / automation runs move
SECTION_TASKS_TTL_SECONDS = 600  # 10 min — same natural change rate as agenda
# The tasks card reads each list's window page after page (a reader of a window drains its
# pages, ADR-185 amendment 2026-11-15), each page as large as a client allows: a list holding
# more than this many pages is said cut (the card's « partial »), never passed over.
BRIEFING_TASKS_PAGES_MAX: Final[int] = 5
SECTION_DOCUMENTS_TTL_SECONDS = 600  # 10 min — Drive activity cadence
# The workboard card is always live, for the reminders card's reason: a ticket
# answered a moment ago must stop reading « waits on you » now, and the read is
# a handful of indexed aggregates on a local table. The TTL only makes the
# section readable by the cache-only readers; it never serves the card.
SECTION_WORKBOARD_TTL_SECONDS = 60
# The Media card (lot I) reads the guide and the person's list locally, but the cinema's best
# rated through TMDB: a slow source the progressive load never waits for, so the card is
# cache-eligible. Briefly, for nothing invalidates it: a change made on the Media page (a film
# kept, another country), the operator's switch turned back on, a pick that ended and tonight
# turning at 01:00 all show within two minutes. A re-read costs the guide's local reads, TMDB's
# lists coming from their own cache; a switch turned OFF hides the card at once, the page
# reading the one verdict the header and the Media page share.
SECTION_MEDIA_TTL_SECONDS = 120
# News always reads its local snapshot. A positive TTL serves cache-only readers.
SECTION_NEWS_TTL_SECONDS = 60

# =============================================================================
# Per-widget content limits (agenda/mails/birthdays/reminders item caps, agenda
# lookahead, birthdays horizon, health window, weather forecast days) are
# env-overridable: their defaults live in src/core/constants.py
# (``BRIEFING_*_DEFAULT``) and are exposed via ``BriefingSettings``. Read them
# through ``settings.briefing_*`` — never inline constants here — so env
# overrides take effect. (They live in core, not this domain module, to avoid a
# config↔briefing-domain circular import.)
# =============================================================================

# Birthday lookup: the active contacts provider's whole book, through the shared
# directory (`connectors/clients/contact_directory`), up to
# `CONTACTS_BIRTHDAYS_DIRECTORY_MAX` — never the agents' item ceiling, under which
# birthdays past the first page would never be seen (`connectors/birthdays.py`).

# How far ahead the card's forecast alert looks — its documented contract,
# « the next notable change in the next 24 h ». The alert shows an HOUR with no
# day: read over the whole 5-day list, it announced a rain four days away as
# « Rain at 15:00 », today.
BRIEFING_FORECAST_ALERT_HORIZON_HOURS = 24

# How long a section's push generation lives (seconds). It fences a read IN
# FLIGHT, which lasts seconds; an expired generation reads as 0 and only ever
# refuses a write (the next read is live), never lets a stale one through.
SECTION_GENERATION_TTL_SECONDS = 3600

# =============================================================================
# Section names (Literal alignment for RefreshRequest schema).
# =============================================================================

SECTION_WEATHER = "weather"
SECTION_AGENDA = "agenda"
SECTION_MAILS = "mails"
SECTION_BIRTHDAYS = "birthdays"
SECTION_REMINDERS = "reminders"
SECTION_HEALTH = "health"
SECTION_FOR_YOU = "for_you"
SECTION_TASKS = "tasks"
SECTION_DOCUMENTS = "documents"
SECTION_WORKBOARD = "workboard"
SECTION_SMS = "sms"
SECTION_MEDIA = "media"
SECTION_NEWS = "news"

SECTION_NAMES: tuple[str, ...] = (
    SECTION_WEATHER,
    SECTION_AGENDA,
    SECTION_MAILS,
    SECTION_BIRTHDAYS,
    SECTION_REMINDERS,
    SECTION_HEALTH,
    SECTION_SMS,
    SECTION_FOR_YOU,
    SECTION_TASKS,
    SECTION_DOCUMENTS,
    SECTION_WORKBOARD,
    SECTION_MEDIA,
    SECTION_NEWS,
)

# Sections the LLM greeting and synthesis never read. The threshold deciding
# whether a synthesis is worth generating counts the cards the prompt actually
# summarises: counting one it never sees would let a synthesis run on a single
# summarised card. The workboard card is the person's own board, shown as
# exact counts and links; the synthesis was deliberately not extended to it.
# The Media card is tonight's picks as the section chose them: nothing to summarise.
SECTIONS_NOT_SUMMARISED: tuple[str, ...] = (
    SECTION_WORKBOARD,
    SECTION_SMS,
    SECTION_MEDIA,
    SECTION_NEWS,
)

# A failed owned-record read cannot prove that cached content is still authorized.
SECTIONS_REQUIRING_CURRENT_OWNERSHIP: tuple[str, ...] = (SECTION_NEWS,)

# Default DISPLAY order of the grid (UXR Lot 5, B4) — mirrors the historical
# TodayBriefing layout so users without stored preferences keep the exact
# grid they know. Preference sanitizing completes missing sections in THIS
# order, not in SECTION_NAMES order.
SECTION_DISPLAY_ORDER_DEFAULT: tuple[str, ...] = (
    SECTION_WEATHER,
    SECTION_BIRTHDAYS,
    SECTION_REMINDERS,
    SECTION_HEALTH,
    SECTION_SMS,
    SECTION_AGENDA,
    SECTION_MAILS,
    SECTION_FOR_YOU,
    SECTION_TASKS,
    SECTION_DOCUMENTS,
    SECTION_WORKBOARD,
    SECTION_MEDIA,
    SECTION_NEWS,
)

# The only card a brand-new account sees (owner decision 2026-10-22): every
# other one starts hidden — never fetched — and is switched back on in the
# grid settings. The weather needs nothing but the person's address, which
# the getting-started checklist asks for first. Existing accounts keep theirs.
NEW_ACCOUNT_VISIBLE_SECTIONS: tuple[str, ...] = (SECTION_WEATHER,)

# =============================================================================
# LLM prompt names (must match files in agents/prompts/v1/) and tracking labels.
# =============================================================================

BRIEFING_GREETING_PROMPT_NAME = "briefing_greeting_prompt"
BRIEFING_SYNTHESIS_PROMPT_NAME = "briefing_synthesis_prompt"

# Slot in LLM_TYPES_REGISTRY / LLM_DEFAULTS (see llm_config/constants.py).
# Annotated as Literal["briefing"] so callers like get_llm() (which expects
# the LLMType Literal) accept it without an explicit cast.
BRIEFING_LLM_TYPE: Final[Literal["briefing"]] = "briefing"

# Synthesis is generated only if at least N cards have actual data
# (avoids empty/forced LLM noise on a near-empty dashboard).
BRIEFING_SYNTHESIS_MIN_CARDS_WITH_DATA = 2

# Token tracking labels (consumed by track_proactive_tokens for analytics dedup).
BRIEFING_TASK_TYPE = "briefing"
BRIEFING_GREETING_TARGET_PREFIX = "greeting"
BRIEFING_SYNTHESIS_TARGET_PREFIX = "synthesis"

# =============================================================================
# Error codes (stable identifiers — frontend uses these to pick localized CTAs).
# =============================================================================

ERROR_CODE_CONNECTOR_NOT_CONFIGURED = "connector_not_configured"
ERROR_CODE_NEWS_SOURCES_NOT_CONFIGURED = "news_sources_not_configured"
# The source is there, the person's ADDRESS is not (weather): the frontend sends
# them to their location settings rather than to the connectors.
ERROR_CODE_LOCATION_NOT_CONFIGURED = "location_not_configured"
ERROR_CODE_CONNECTOR_OAUTH_EXPIRED = "connector_oauth_expired"
ERROR_CODE_CONNECTOR_NETWORK = "connector_network"
ERROR_CODE_CONNECTOR_RATE_LIMIT = "connector_rate_limit"
ERROR_CODE_INTERNAL = "internal"

# =============================================================================
# Time-of-day buckets (for prompt context — labels match the prompt placeholders).
# =============================================================================

TIME_OF_DAY_NIGHT = "night"
TIME_OF_DAY_MORNING = "morning"
TIME_OF_DAY_AFTERNOON = "afternoon"
TIME_OF_DAY_EVENING = "evening"
