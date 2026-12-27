"""Redis key families and their scope (ADR-260).

Every key family LIA writes to Redis is listed here with the scope that decides
who may delete it. The conversation reset used to delete every key matching
``*:{user_id}*`` — which is how the recurrence ledger, the Gmail delta anchor
and the adaptive thresholds were wiped 161 times in 56 days on the primary
production account (measured 2026-09-03). A family now declares what it is:

- ``CONVERSATION``: runtime state; removal additionally requires exact runtime
  ownership and membership in the retirement inventory.
- ``USER_CACHE``: per-account caches with a TTL, shared by every discussion.
  A targeted reset never scans or invalidates them.
- ``USER_LEARNING``: what LIA learned about the user — NEVER purged by a
  reset; purged by account deletion and by the explicit "forget" surfaces.
- ``USER_RUNTIME``: sessions, rate limits, SSE registries, one-time tokens —
  never purged by a reset (deleting a rate-limit key at reset was a bypass).
- ``GLOBAL``: not user-scoped.

The match is longest-prefix on ``:``-separated segments, so
``briefing:v2:lastgood`` wins over ``briefing:v2``. An UNDECLARED family is
never purged by a reset. An unknown runtime inventory member refuses cleanup
and is counted by ``conversation_cleanup_inventory_refusals_total``.
The boot guard (:func:`assert_key_families_complete`) refuses to start when a
``core.constants`` prefix names a family this registry does not know.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any


class KeyScope(str, Enum):
    """Who may delete a key of this family."""

    CONVERSATION = "conversation"
    USER_CACHE = "user_cache"
    USER_LEARNING = "user_learning"
    USER_RUNTIME = "user_runtime"
    GLOBAL = "global"


#: Family prefix (``:``-separated segments, no trailing colon) → scope.
KEY_FAMILIES: dict[str, KeyScope] = {
    "debug:observation": KeyScope.GLOBAL,
    "debug:observation:lease": KeyScope.USER_RUNTIME,
    "debug:observation:feed": KeyScope.USER_RUNTIME,
    "debug:observation:seen": KeyScope.USER_RUNTIME,
    "debug:observation:size": KeyScope.USER_RUNTIME,
    "debug:observation:operation": KeyScope.USER_RUNTIME,
    "debug:observation:rate": KeyScope.USER_RUNTIME,
    "news:image": KeyScope.USER_CACHE,
    "world:runtime": KeyScope.GLOBAL,
    "world:ticket": KeyScope.USER_RUNTIME,
    # Two-sided ephemeral correspondence: native account cleanup invokes the
    # world's selective body purge before generic account-index removal.
    "world:message": KeyScope.USER_RUNTIME,
    "ingestion": KeyScope.USER_RUNTIME,
    # External access (spec 2026-11-29): rate buckets, idempotency claims, last-used marks.
    "external_access": KeyScope.USER_RUNTIME,
    # --- conversation: purged by a reset ---------------------------------
    "hitl_pending": KeyScope.CONVERSATION,
    "hitl:request_ts": KeyScope.CONVERSATION,
    "conversation:inventory": KeyScope.CONVERSATION,
    "chat:run": KeyScope.CONVERSATION,
    "chat:active_run": KeyScope.CONVERSATION,
    "chat:listeners": KeyScope.CONVERSATION,
    "chat:cancel": KeyScope.CONVERSATION,
    "browser:session": KeyScope.CONVERSATION,
    # A worker's word that it let a session's context go, read once by its taker (ADR-059 (i)).
    "browser:handoff": KeyScope.CONVERSATION,
    # A page waiting for its person's hands, and the one-minute ticket of its live view
    # (ADR-403): the discussion's, ended with it.
    "browser:takeover": KeyScope.CONVERSATION,
    "browser:takeover_ticket": KeyScope.CONVERSATION,
    # Shared bounded hash: lifecycle erases only the owner's runtime fields.
    "browser:pool:registry": KeyScope.GLOBAL,
    # A skill written in the chat, waiting for the card's click, and the
    # account's index of them (ADR-327): a question the conversation asked —
    # the reset that removes the card forgets it too.
    "skill_proposal": KeyScope.CONVERSATION,
    "skill_proposals": KeyScope.CONVERSATION,
    # --- per-user caches: purged by a reset ------------------------------
    # Per-message IMAP contents, including legacy and account-scoped IDs.
    "apple_email": KeyScope.USER_CACHE,
    "onedrive:recent": KeyScope.USER_CACHE,
    "contacts_list": KeyScope.USER_CACHE,
    "contacts_search": KeyScope.USER_CACHE,
    "contacts_details": KeyScope.USER_CACHE,
    # The whole address book the recipient suggestions match (clients/contact_directory).
    "contacts_directory": KeyScope.USER_CACHE,
    # Tonight's picks and their reasons, per account and TV day (the Media section, lot H).
    "media:ai:tonight": KeyScope.USER_CACHE,
    "media:ai:result": KeyScope.USER_CACHE,
    "media:stream:search": KeyScope.USER_CACHE,
    "places_search": KeyScope.USER_CACHE,
    "places_nearby": KeyScope.USER_CACHE,
    "gmail:message": KeyScope.USER_CACHE,
    "gmail:search": KeyScope.USER_CACHE,
    "gmail:labels": KeyScope.USER_CACHE,
    # ADR-414: an Outlook message as Graph answered it, for the readers of the same moment.
    "outlook:message": KeyScope.USER_CACHE,
    "email:digest": KeyScope.USER_CACHE,
    # The person's own labels or folders, kept an hour per mailbox for the inbox analysis.
    "mail_analysis:labels": KeyScope.USER_CACHE,
    "content:classification": KeyScope.USER_CACHE,
    "relations:context:v2": KeyScope.USER_CACHE,
    "briefing:v2": KeyScope.USER_CACHE,
    # The feed (ADR-422): the provider answers its last update kept, its update claim and
    # the refresh button's floor — a reading of a moment, rebuilt by the next update.
    "feed:v1": KeyScope.USER_CACHE,
    # The companion's newest present weather (ADR-294, 2026-11-13): an hour at most.
    "companion:weather": KeyScope.USER_CACHE,
    # The sun at the person's place (ADR-294, 2026-12-11): until the last kept day has set.
    "companion:sun": KeyScope.USER_CACHE,
    "heartbeat:birthdays": KeyScope.USER_CACHE,
    "heartbeat:departure": KeyScope.USER_CACHE,
    # A heartbeat notification left within the reply window: whether a message
    # may answer one (``heartbeat/engagement``), for the window's length.
    "heartbeat:replyable": KeyScope.USER_CACHE,
    # The subjects a heartbeat work found nothing worth telling about (``heartbeat/work``),
    # shown to the next decisions for a few hours so a pass does not work them again.
    "heartbeat:worked": KeyScope.USER_CACHE,
    "moments:agenda": KeyScope.USER_CACHE,
    # When an account's calendar is next read to detect moments (``moments/cadence``): a
    # clock, kept through a reset like a rate limit.
    "moments:detected": KeyScope.USER_RUNTIME,
    "user_connectors": KeyScope.USER_CACHE,
    "interest_analysis": KeyScope.USER_CACHE,
    "usage_limit": KeyScope.USER_CACHE,
    "conv:user": KeyScope.USER_CACHE,
    "meetings:start": KeyScope.USER_CACHE,
    "debug:jev": KeyScope.USER_CACHE,
    "skills:url_import": KeyScope.USER_CACHE,
    "rag": KeyScope.USER_CACHE,
    "bm25": KeyScope.USER_CACHE,
    # --- learning: NEVER purged by a reset -------------------------------
    "recurrence": KeyScope.USER_LEARNING,
    "gmail_history_anchor": KeyScope.USER_LEARNING,
    "adaptive": KeyScope.USER_LEARNING,
    "briefing:v2:lastgood": KeyScope.USER_LEARNING,
    "presence": KeyScope.USER_LEARNING,
    "heartbeat:wake": KeyScope.USER_LEARNING,
    "psyche:state": KeyScope.USER_LEARNING,
    # --- runtime: never purged by a reset --------------------------------
    # A closed writer marker must outlive every already-issued opening command.
    # Logical retirement closes it; deleting it is not the cleanup operation.
    "conversation:writer": KeyScope.USER_RUNTIME,
    "recurrence_writer": KeyScope.USER_RUNTIME,
    # A build claim held across uvicorn workers (shared_flight). NEVER purged
    # by a reset: deleting a claim while its holder is still building would
    # let every other worker start the same work again — the opposite of
    # what the claim is for. It expires on its own.
    "shared_flight": KeyScope.USER_RUNTIME,
    "mcp:cooldown": KeyScope.USER_RUNTIME,
    # Point 29: a personal MCP server that failed to connect is paused; the
    # consecutive-failure count and the pause, shared by every worker. A reset
    # must not lift a pause the server earned.
    "mcp:failure": KeyScope.USER_RUNTIME,
    # Spec 2026-10-21 §5.5b: one worker fetches a personal server's read_me (and,
    # from M2, revalidates its catalogue) while the others wait their turn — a
    # claim, expiring on its own; a reset deleting it would let every worker
    # fetch at once.
    "mcp:catalogue": KeyScope.USER_RUNTIME,
    # One contract change told once (domains/user_mcp/contract_notices), named by server.
    "mcp:contract_notice": KeyScope.USER_RUNTIME,
    # Composio (domains/user_mcp/composio): an account's toolkit catalogue, a cache a
    # reset never needs to drop, and a Connect Link's single-use return state.
    "composio:catalogue": KeyScope.USER_CACHE,
    "composio:connect": KeyScope.USER_RUNTIME,
    # ADR-304: consecutive truncated Drive push drains — a circuit breaker's
    # state, not a cache (``rag`` is): a reset must not re-arm the breaker.
    "rag:drive_push": KeyScope.USER_RUNTIME,
    # ADR-395: the one restoration of lost originals running for the instance —
    # a claim named by no account, released by its owner token.
    "rag:originals": KeyScope.GLOBAL,
    # ADR-369: what became of a send or a create the person submitted from the
    # « Tools » section. A reset deleting it would let the same submission be
    # sent a second time — exactly what the key exists to prevent.
    "workbench:idem": KeyScope.USER_RUNTIME,
    # ADR-369: the one attachment download an account has in flight — a claim
    # expiring on its own; a reset deleting it would let two run at once.
    "workbench:download": KeyScope.USER_RUNTIME,
    # ADR-369: a mailbox's cache generation — a counter every write moves, not a
    # cache; the caches it versions (``gmail:*``, ``outlook:message``) are purged by a reset
    # on their own.
    "mail:generation": KeyScope.USER_RUNTIME,
    # ADR-298: the live network sandbox runs and the ruleset writer's claim —
    # keyed by run id, shared by every worker, never a person's data.
    "sandbox_egress": KeyScope.GLOBAL,
    "session": KeyScope.USER_RUNTIME,
    "user": KeyScope.USER_RUNTIME,
    "user_notifications": KeyScope.USER_RUNTIME,
    "sse:connection": KeyScope.USER_RUNTIME,
    "sse:streams": KeyScope.USER_RUNTIME,
    # The refresh door's verdict markers (audit AC-029): what the last attempt on a
    # token ended with, read by the workers waiting for it. Never purged by a
    # reset: a waiter would wait out its budget for a verdict already given.
    "oauth_refresh": KeyScope.USER_RUNTIME,
    "oauth:health:notified": KeyScope.USER_RUNTIME,
    # « Your usage ceiling stood your routines aside », claimed once per window
    # (ADR-265 amendment 2026-11-12): a reset that freed it would re-send it.
    "scheduled_action:quota_notified": KeyScope.USER_RUNTIME,
    "oauth:state": KeyScope.USER_RUNTIME,
    "apikey:user": KeyScope.USER_RUNTIME,
    "ws:audio": KeyScope.USER_RUNTIME,
    "ws_ticket": KeyScope.USER_RUNTIME,
    "usage_limit_ws_ticket": KeyScope.USER_RUNTIME,
    "hitl_rate_limit": KeyScope.USER_RUNTIME,
    # The window every worker shares for a tool's own rate limit (ADR-017 amendment
    # 2026-12-13): a reset that freed it would hand a fresh window.
    "tool_rate_limit": KeyScope.USER_RUNTIME,
    # The account's password-reset e-mail budget (ADR-363): a reset that freed
    # it would hand an attacker a fresh budget.
    "auth:password_reset_account": KeyScope.USER_RUNTIME,
    "health_metrics_ingest": KeyScope.USER_RUNTIME,
    "webauthn:reg": KeyScope.USER_RUNTIME,
    "webauthn:auth": KeyScope.USER_RUNTIME,
    "webauthn:stepup": KeyScope.USER_RUNTIME,
    "mfa:pending": KeyScope.USER_RUNTIME,
    "native:handoff": KeyScope.USER_RUNTIME,
    "jti:used": KeyScope.USER_RUNTIME,
    "apple_rate_limit": KeyScope.USER_RUNTIME,
    "channel": KeyScope.USER_RUNTIME,
    "channel_otp": KeyScope.USER_RUNTIME,
    "channel_otp_attempts": KeyScope.USER_RUNTIME,
    # The parts of a Telegram album meeting their first part (lot 11): named by
    # the chat and the album, not by an account, and gone within a minute.
    "channel_album": KeyScope.GLOBAL,
    # The spoken code of a phone-number verification and its attempt counter
    # (phone-as-a-channel, lot 2): one-time, short-lived, never learning.
    "telephony_verify": KeyScope.USER_RUNTIME,
    "telephony_verify_attempts": KeyScope.USER_RUNTIME,
    "telephony_verify_starts": KeyScope.USER_RUNTIME,
    # How many live lookups one owner call has made (lot 7): bounded to the
    # call's own lifetime, never learning.
    "telephony_live_tool": KeyScope.USER_RUNTIME,
    # The one live session an account may hold (ADR-299): a claim with an owner
    # token and the session record, expiring with the session. Never purged by
    # a reset — deleting a live claim would let a second session open. The
    # mint limiter bucket dies with its window.
    "live:session": KeyScope.USER_RUNTIME,
    "avatar:owner": KeyScope.USER_RUNTIME,
    "live_mint": KeyScope.USER_RUNTIME,
    "live_sample": KeyScope.USER_RUNTIME,
    # The lookup counter of a direct live session (ADR-300 wave 4): a session's own, gone with it.
    "live_tools": KeyScope.USER_RUNTIME,
    # The newest request of a voice session's server-side delegation (ADR-301):
    # the running bridge steps aside for it; expires with the turn's bound.
    "voice_delegation:newest": KeyScope.USER_RUNTIME,
    # A personal radio session (ADR-324): the account's one session, its inbox,
    # its published state and segments, its loop's lease — a session is a
    # runtime, never learning, and a reset must not stop the antenna.
    "radio": KeyScope.USER_RUNTIME,
    "channel_rate": KeyScope.USER_RUNTIME,
    "mcp_oauth_state": KeyScope.USER_RUNTIME,
    # The one install of a skill proposal in flight (ADR-327): an owner-token
    # claim — a reset must never free it under the install that holds it.
    "skill_proposal_claim": KeyScope.USER_RUNTIME,
    # --- global ---------------------------------------------------------------
    "elevenlabs:tts_slots": KeyScope.GLOBAL,
    # The ElevenLabs voices an account offers: a vendor cache (ADR-345 amendment).
    "elevenlabs:voices": KeyScope.GLOBAL,
    # A Fish Audio account's in-flight requests, shared by every surface (ADR-345).
    "fishaudio:capacity": KeyScope.GLOBAL,
    # The Fish Audio voices an account offers (its own, licensed, pinned): a vendor cache.
    "fishaudio:voices": KeyScope.GLOBAL,
    # A pinned voice the vendor no longer serves, per catalogue revision: a vendor fact.
    "fishaudio:pin_gone": KeyScope.GLOBAL,
    # The voices a speech model of the instance's Ollama server names: a server cache.
    "ollama:voices": KeyScope.GLOBAL,
    # Designed voices waiting to be saved into the instance's library (ADR-345).
    "fishaudio:design": KeyScope.GLOBAL,
    "avatar:lease": KeyScope.GLOBAL,
    "llm_cache": KeyScope.GLOBAL,
    "web_search": KeyScope.GLOBAL,
    "web_fetch": KeyScope.GLOBAL,
    # Public portal answers and repository listings, shared by every account (ADR-327).
    "skill_library": KeyScope.GLOBAL,
    "push:debounce": KeyScope.GLOBAL,
    "scheduler": KeyScope.GLOBAL,
    "scheduler_lock": KeyScope.GLOBAL,
    "diagnostics": KeyScope.GLOBAL,
    "system": KeyScope.GLOBAL,
    "http": KeyScope.GLOBAL,
    "ratelimit": KeyScope.GLOBAL,
    # A routine address's call window and a client's (ADR-386): named by a
    # routine or an IP, never a person, and never a reset's to clear.
    "routine_webhook": KeyScope.GLOBAL,
    "product": KeyScope.GLOBAL,
    "pricing": KeyScope.GLOBAL,
    "plan:patterns": KeyScope.GLOBAL,
    "heartbeat:geocode": KeyScope.GLOBAL,
    # Google Weather's and Environment's public answers per point and language
    # (daily summaries, official alerts, air quality and pollen): no account in
    # the key, the same answer for whoever stands there.
    "weather:days": KeyScope.GLOBAL,
    "weather:alerts": KeyScope.GLOBAL,
    "weather:environment": KeyScope.GLOBAL,
    # TMDB's public answers for the Media section's cinema, per endpoint, language,
    # region and parameters: no account in the key, the same answer for everyone.
    "media:tmdb": KeyScope.GLOBAL,
    # What the Media section's AI wrote about a work or a text, per language (lot H):
    # public facts only, one answer for the instance.
    "media:ai:why": KeyScope.GLOBAL,
    "media:ai:translation": KeyScope.GLOBAL,
    "telegram_update": KeyScope.GLOBAL,
    "channel_msg_lock": KeyScope.GLOBAL,
    # Sorted set of live sessions open across workers — the instance cap (ADR-299).
    "live:active": KeyScope.GLOBAL,
    # Sorted set of radio sessions live across workers — the instance cap and
    # the audio sweep's keep-list (ADR-324).
    "radio:active": KeyScope.GLOBAL,
    # A radio article's translation, per story and language: a public article's
    # text, shared by every listener who opens it (ADR-324).
    "radio:article": KeyScope.GLOBAL,
    # A headline's meaning (its embedding), shared by every listener whose desk
    # reads it: a public headline, never a person's (ADR-324 decision 34).
    "radio:headline": KeyScope.GLOBAL,
}

#: Families whose keys carry no ``:`` separator after the prefix
#: (``async_model_price_gpt-4o``). Matched by ``startswith`` only.
BARE_PREFIX_FAMILIES: dict[str, KeyScope] = {
    "async_model_price_": KeyScope.GLOBAL,
    "async_currency_rate_": KeyScope.GLOBAL,
}

_RESET_PURGED: frozenset[KeyScope] = frozenset({KeyScope.CONVERSATION})
_USER_SCOPED: frozenset[KeyScope] = frozenset(
    {
        KeyScope.CONVERSATION,
        KeyScope.USER_CACHE,
        KeyScope.USER_LEARNING,
        KeyScope.USER_RUNTIME,
    }
)

#: Constant names in ``core.constants`` that declare a Redis key prefix.
_PREFIX_CONSTANT_NAME = re.compile(
    r"^(REDIS_KEY_.*_PREFIX|.*_REDIS_PREFIX|.*_KEY_PREFIX|.*_CACHE_PREFIX)$"
)


def _as_str(key: str | bytes) -> str:
    return key.decode() if isinstance(key, bytes) else key


def family_of(key: str | bytes) -> str | None:
    """Longest declared family prefix of ``key`` on ``:`` boundaries.

    Args:
        key: A full Redis key (str or bytes).

    Returns:
        The declared family prefix, or None when no family claims the key.
    """
    name = _as_str(key)
    parts = name.split(":")
    for length in range(len(parts), 0, -1):
        candidate = ":".join(parts[:length])
        if candidate in KEY_FAMILIES:
            return candidate
    for bare in BARE_PREFIX_FAMILIES:
        if name.startswith(bare):
            return bare
    return None


def scope_of(key: str | bytes) -> KeyScope | None:
    """Declared scope of ``key``'s family, or None when undeclared."""
    family = family_of(key)
    if family is None:
        return None
    return KEY_FAMILIES.get(family) or BARE_PREFIX_FAMILIES[family]


def is_reset_purgeable(key: str | bytes) -> bool:
    """Whether a conversation reset may delete this key.

    Only ``CONVERSATION`` qualifies. This is a necessary scope check, never
    authorization by itself: the exact runtime and inventory must match too.
    Shared account caches and undeclared families always answer False.
    """
    return scope_of(key) in _RESET_PURGED


def is_user_scoped(key: str | bytes) -> bool:
    """Whether account deletion must delete this key (any user-scoped family)."""
    return scope_of(key) in _USER_SCOPED


def scan_patterns_for(*identifiers: str) -> list[str]:
    """The SCAN globs that reach every key carrying one of ``identifiers``.

    Three shapes per identifier (``*:{id}:*``, ``*:{id}``, ``{id}:*``) — the
    historical reset patterns, kept verbatim so no key that used to be matched
    escapes the scan; the registry decides what happens to a match.

    Args:
        identifiers: User / conversation ids (string form); duplicates are
            collapsed (conversation.id == user.id in production).

    Returns:
        Ordered, de-duplicated glob patterns.
    """
    patterns: list[str] = []
    for identifier in identifiers:
        patterns.extend((f"*:{identifier}:*", f"*:{identifier}", f"{identifier}:*"))
    return list(dict.fromkeys(patterns))


async def scan_keys(redis: Any, patterns: list[str], *, count: int = 100) -> set[str]:
    """Every key matching any of ``patterns`` (SCAN, never KEYS).

    Args:
        redis: Async Redis client exposing ``scan(cursor, match=, count=)``.
        patterns: Glob patterns from :func:`scan_patterns_for`.
        count: SCAN hint per round-trip.

    Returns:
        The matched keys, decoded, de-duplicated across patterns.
    """
    matched: set[str] = set()
    for pattern in patterns:
        cursor = 0
        while True:
            cursor, keys = await redis.scan(cursor, match=pattern, count=count)
            matched.update(_as_str(key) for key in keys)
            if cursor == 0:
                break
    return matched


def assert_key_families_complete() -> None:
    """Boot-time guard (ADR-085 doctrine): every Redis prefix constant of
    ``core.constants`` names a family this registry declares, and no family
    is declared twice across the two tables.

    Raises:
        RuntimeError: On any undeclared prefix or duplicate family.
    """
    from src.core import constants as c

    duplicates = sorted(set(KEY_FAMILIES) & set(BARE_PREFIX_FAMILIES))
    if duplicates:
        raise RuntimeError(f"Redis key families declared twice: {duplicates}")

    missing: list[str] = []
    for attr in dir(c):
        if not _PREFIX_CONSTANT_NAME.match(attr):
            continue
        value = getattr(c, attr)
        if not isinstance(value, str) or not value:
            continue
        # A prefix constant may or may not carry its trailing separator
        # ("session:" vs "sse:connection"): probe the key a writer would build.
        probe = value + "x" if value.endswith((":", "_")) else value + ":x"
        if family_of(probe) is None:
            missing.append(f"{attr}={value!r}")
    if missing:
        raise RuntimeError(
            "Redis key prefixes without a declared scope in "
            f"infrastructure/cache/key_families.py: {sorted(missing)}"
        )
