"""Prometheus metrics for the live voice mode (ADR-299).

Counts and durations only — never a token of the provider (owner directive
2026-09-16). Every metric here is drawn on dashboard ``30-live.json``; the
coverage ratchet refuses a blind one.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

live_mint_total = Counter(
    "live_mint_total",
    "Ephemeral-credential mints, by outcome (a reconnection mints one too).",
    ["provider", "outcome"],
    # outcome: ok | connector_missing | session_in_progress | instance_busy |
    #          rate_limited | provider_error | agent_not_ready
)

live_sessions_total = Counter(
    "live_sessions_total",
    "Live sessions that ended, by outcome (the client's own statement).",
    ["provider", "outcome"],
)

live_tool_calls_total = Counter(
    "live_tool_calls_total",
    "Lookups a DIRECT live session asked the API for (ADR-300 wave 4), by provider and outcome: "
    "ok, refused_mode (not a direct session), refused_tool (not declared or switched off), "
    "budget_exceeded.",
    ["provider", "outcome"],
)

live_sessions_active = Gauge(
    "live_sessions_active",
    "Live sessions currently claimed on this instance (pruned sorted set).",
)

# A DIRECT session's words relayed into the chat at its end (ADR-301), by
# outcome — the phone's ``telephony_relay_total`` vocabulary, on the browser.
live_direct_relay_total = Counter(
    "live_direct_relay_total",
    "Direct live sessions relayed into the chat as the person's own turn, by outcome (ADR-301).",
    ["outcome"],
)

live_session_duration_seconds = Histogram(
    "live_session_duration_seconds",
    "Duration of an ended live session.",
    buckets=(30.0, 60.0, 120.0, 300.0, 600.0, 1200.0, 1800.0, 3600.0),
)

# What an opening costs before the person can speak (latency lot 0, 2026-12-16):
# the server's phases of a start, a wake or a reconnection — a refused opening
# is logged, never observed — and the browser's stages from the start click,
# reported once the session ends.
live_opening_phase_seconds = Histogram(
    "live_opening_phase_seconds",
    "Server-side duration of one phase of a live opening that succeeded, by provider, mode, "
    "path (start, wake, reconnect, offer) and phase (`total` spans the whole opening).",
    ["provider", "mode", "path", "phase"],
    buckets=(0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0),
)

live_client_opening_seconds = Histogram(
    "live_client_opening_seconds",
    "Browser-side delay from the start click to each opening stage (minted, media, "
    "connected), as the client reported it when the session ended.",
    ["provider", "mode", "stage"],
    buckets=(0.25, 0.5, 1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 20.0),
)

live_session_extensions_total = Counter(
    "live_session_extensions_total",
    "Extensions of a live session past its cap: `explicit` on the person's word, "
    "`rolling` when a model with no cap renews its slice in silence (owner decisions 2026-09-19).",
    ["provider", "kind"],
)

live_voice_samples_total = Counter(
    "live_voice_samples_total",
    "Voice samples synthesised on the person's own key, by outcome (never a token counted).",
    ["provider", "outcome"],
    # outcome: ok | voice_unknown | connector_missing | rate_limited | provider_error
)

live_offer_exchanges_total = Counter(
    "live_offer_exchanges_total",
    "SDP offers exchanged on the person's key for an offer connection (GPT-Live), by outcome.",
    ["provider", "outcome"],
    # outcome: ok | refused (bad or used nonce, not an offer provider) | provider_error
)

live_turns_archived_total = Counter(
    "live_turns_archived_total",
    "Voice-only exchanges archived into the conversation, by role.",
    ["role"],
)

# The standby (ADR-329): no provider connection, nothing billed.
live_session_standby_total = Counter(
    "live_session_standby_total",
    "Live sessions put on standby, by provider and reason: idle (the silence clock), "
    "manual (the person's button), hidden (a page hidden past its grace), wake_failed (a wake "
    "the provider refused twice, put back to sleep).",
    ["provider", "reason"],
)

live_session_wakes_total = Counter(
    "live_session_wakes_total",
    "Wakes of a live session on standby, by provider, reason (wake_word, manual) and outcome: "
    "ok, session_awake, session_expired, rate_limited, instance_busy, provider_error.",
    ["provider", "reason", "outcome"],
)

live_sessions_standby = Gauge(
    "live_sessions_standby",
    "Live sessions currently on standby on this instance (pruned sorted set).",
)

# The person's ElevenLabs agent (ADR-373): its voice is the personality's, its
# tools are LIA's referential.
live_cue_palette_synced_total = Counter(
    "live_cue_palette_synced_total",
    "Cue palettes LIA wrote on a person's ElevenLabs agent (ADR-373), by surface (live: a "
    "session's start or wake; phone: before a dial) and outcome: written, refused (the vendor "
    "refused the write; the agent keeps the palette it held), unanswered (the write got no "
    "answer; what the agent holds is unknown).",
    ["surface", "outcome"],
)

live_agent_tools_swept_total = Counter(
    "live_agent_tools_swept_total",
    "Tools LIA left on a person's agent, released from the workspace WITHOUT force once "
    "detached (ADR-373), by outcome: freed (deleted), in_use (another agent still uses it, "
    "kept), refused (any other vendor answer, kept).",
    ["outcome"],
)

live_agent_tools_repaired_total = Counter(
    "live_agent_tools_repaired_total",
    "Tools of LIA's found wrong in the person's ElevenLabs workspace when a voice "
    "conversation was about to open on their agent, and repaired before it did (ADR-373 "
    "amendment 2026-11-11), by surface (live, phone) and reason: drifted (rewritten in "
    "place) or lost (re-created).",
    ["surface", "reason"],
)

# What a `cues` session's voice wrote inside its words (ADR-373), measured where
# its turns are archived: nothing in LIA bounds the cues of a voice that speaks
# straight to its engine, so an abuse is seen rather than guessed.
live_voice_cues_per_turn = Histogram(
    "live_voice_cues_per_turn",
    "Cues an assistant turn of a `cues` live session carried, removed before it was archived "
    "(ADR-373).",
    buckets=(0.0, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0),
)

live_voice_cues_invented_total = Counter(
    "live_voice_cues_invented_total",
    "Cues a `cues` live session's voice wrote outside the palette LIA offered (ADR-373), "
    "removed like every other.",
)
