/**
 * Centralized constants for the web application.
 *
 * Following backend pattern (src/core/constants.py) for DRY compliance.
 * All magic numbers, default values, and configuration should be defined here.
 */

// ============================================================================
// PAGINATION DEFAULTS
// ============================================================================
// Must align with backend values in apps/api/src/core/pagination_helpers.py

/**
 * Default page size for standard list views.
 * Used for general user-facing lists.
 */
export const DEFAULT_PAGE_SIZE = 10;

/**
 * Default page size for admin sections.
 * Admin views typically display more items per page for efficiency.
 * Maximum value allowed by backend is 100 (MAX_PAGE_SIZE in pagination_helpers.py).
 */
export const ADMIN_DEFAULT_PAGE_SIZE = DEFAULT_PAGE_SIZE;

/**
 * Maximum page size allowed by the backend.
 * Requests exceeding this will be clamped to this value.
 */
export const MAX_PAGE_SIZE = 100;

/**
 * Minimum page size allowed.
 */
export const MIN_PAGE_SIZE = 1;

// ============================================================================
// ADMIN SECTION SPECIFIC
// ============================================================================

/**
 * Page size for LLM pricing administration.
 */
export const ADMIN_LLM_PRICING_PAGE_SIZE = DEFAULT_PAGE_SIZE;

/**
 * Page size for user administration.
 */
export const ADMIN_USERS_PAGE_SIZE = DEFAULT_PAGE_SIZE;

/**
 * Page size for Google API pricing administration.
 */
export const ADMIN_GOOGLE_API_PRICING_PAGE_SIZE = DEFAULT_PAGE_SIZE;

// ============================================================================
// DEBOUNCE DELAYS (milliseconds)
// ============================================================================

/**
 * Default debounce delay for search inputs.
 */
export const SEARCH_DEBOUNCE_MS = 300;
/** Mirrors the API's literal metadata-search bound. */
export const DISPLAY_SEARCH_MAX_LENGTH = 256;

/**
 * Debounce delay for expensive operations.
 */
export const EXPENSIVE_DEBOUNCE_MS = 500;

/**
 * Page size for the chat history server search (QW-2). Kept small: results
 * render as a dated excerpt list, and keyset pagination fetches more on demand.
 */
export const CHAT_SEARCH_RESULTS_PAGE_SIZE = 20;

/**
 * Minimum characters before the server-side history search is offered —
 * mirrors the backend `CONVERSATION_SEARCH_MIN_LENGTH` constraint.
 */
export const CHAT_SEARCH_MIN_CHARS = 2;

/**
 * How long a jump to a message of another discussion waits for that discussion
 * to open (`lib/discussion-jump.ts`): a jump whose discussion never opened is
 * never replayed later.
 */
export const DISCUSSION_JUMP_TTL_MS = 15_000;

// ============================================================================
// PORTRAIT DISCOVERABILITY (QW-10)
// ============================================================================

/**
 * A portrait recompiled within this window counts as "recent" for the
 * dashboard "I refined my understanding of you" hint.
 */
export const PORTRAIT_HINT_RECENT_DAYS = 7;

/**
 * localStorage key remembering the last `compiled_at` the user has seen or
 * dismissed — the hint reappears only after a NEWER compilation.
 */
export const PORTRAIT_HINT_STORAGE_KEY = 'lia.portraitHint.seenCompiledAt';

/**
 * Max length of the 👎 "what went wrong" correction (QW-5) — mirrors the
 * backend `RESPONSE_FEEDBACK_COMMENT_MAX_LENGTH` request constraint.
 */
export const RESPONSE_FEEDBACK_COMMENT_MAX_LENGTH = 500;

/**
 * Hard cap of the chat input (UXR Lot 2, A7) — mirror of the backend request
 * constraint `ChatRequest.message` max_length=10000
 * (`apps/api/src/domains/agents/api/schemas.py`). Enforced on the textarea
 * (`maxLength`) and on the persisted draft clamp.
 */
export const CHAT_INPUT_MAX_LENGTH = 10_000;

/**
 * Height cap of the auto-resizing chat textarea, in pixels (UX P2). Below the
 * cap the composer grows and the vertical scrollbar stays suppressed; at the
 * cap the height freezes and the scrollbar takes over. One constant for the
 * three coupled sites (auto-resize clamp, overflow toggle, `maxHeight` style).
 */
export const CHAT_INPUT_MAX_HEIGHT_PX = 200;

/**
 * Fallback release of the send-button takeoff state (UX P2), in ms. The
 * nominal release is the icon's `animationend` (keyframe `send-takeoff`,
 * 500 ms in `globals.css`); this timer covers every environment where the
 * keyframe never runs (hidden tab, motion preference flipped mid-flight) so
 * the send icon can never stay stuck in place of the microphone.
 */
export const SEND_TAKEOFF_RELEASE_MS = 700;

/**
 * Duration of the one-shot push-to-talk spotlight (N-13), in ms: how long the
 * composer button pulses after a `?voice=1` PWA-shortcut landing. Purely a
 * visual cue — recording NEVER starts without the user's own hold gesture.
 */
/**
 * User-defined slash shortcut shape limits (SLASH admin lot) — MIRROR of the
 * backend constants in apps/api/src/core/constants.py; the server remains
 * the enforcing side, these only make the form refuse before the round-trip.
 */
export const CHAT_SHORTCUT_ID_MAX_LENGTH = 32;
export const CHAT_SHORTCUT_TEXT_MAX_LENGTH = 500;

/**
 * Mirror of `ScheduledActionCreate.title` (`max_length=200`).
 *
 * Duplicating a routine appends a suffix to its title; without this bound the
 * copy of an already-long title would be refused by the API after the form
 * looked perfectly valid.
 */
export const SCHEDULED_ACTION_TITLE_MAX_LENGTH = 200;

/**
 * localStorage key prefix of the per-user chat input draft (UXR Lot 2, A7).
 * Full key: `${CHAT_DRAFT_STORAGE_KEY_PREFIX}${userId}` — purged on logout.
 */
export const CHAT_DRAFT_STORAGE_KEY_PREFIX = 'lia.chatDraft.';

/**
 * How many past sent messages the ↑/↓ input recall can walk through
 * (QA feedback 2026-07-23 extending UXR Lot 2 / A7). Session-scoped:
 * derived from the loaded conversation, never persisted separately.
 */
export const CHAT_SENT_HISTORY_MAX = 10;

/** PWA install hint (UXR Lot 9, A6): visit counter + forever-dismissal. */
export const PWA_INSTALL_HINT_VISITS_KEY = 'lia.installHint.visits';
export const PWA_INSTALL_HINT_DISMISSED_KEY = 'lia.installHint.dismissed';
export const PWA_INSTALL_HINT_MIN_VISITS = 3;

// ============================================================================
// API TIMEOUTS (milliseconds)
// ============================================================================

/**
 * Default API request timeout.
 */
export const API_TIMEOUT_DEFAULT = 30000;

/**
 * How long the radio page waits for an article (ADR-324). Its translation is a
 * model call the server bounds itself — the `radio_translator` slot's timeout,
 * 90 s by default, set in the LLM admin — and a refused or timed-out
 * translation still answers with the original. The page waits past that
 * bound, so the server's verdict always arrives first.
 */
export const RADIO_ARTICLE_TIMEOUT_MS = 120_000;

/**
 * Timeout for long-running operations (file uploads, etc.).
 */
export const API_TIMEOUT_LONG = 60000;

/**
 * Timeout for the manual journal consolidation endpoints
 * (`POST /journals/consolidate` and `POST /journals/portrait/feedback`).
 *
 * The consolidation runs one model call with reasoning (ADR-343 removed the
 * review) under the server bound `JOURNAL_CONSOLIDATION_TIMEOUT_SECONDS`
 * (default 300 s). The client must allow more time than the
 * server so the response always reaches the UI before any client-side cut-off.
 * Override via the env var `NEXT_PUBLIC_JOURNAL_CONSOLIDATION_TIMEOUT_MS`.
 */
export const JOURNAL_CONSOLIDATION_TIMEOUT_MS = (() => {
  const raw = process.env.NEXT_PUBLIC_JOURNAL_CONSOLIDATION_TIMEOUT_MS;
  const parsed = raw ? Number.parseInt(raw, 10) : NaN;
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 330_000;
})();

/**
 * Timeout for Server Actions.
 */
export const SERVER_ACTION_TIMEOUT = 10000;

/**
 * How long a chat SSE stream may stay completely silent before the client
 * declares it dead.
 *
 * `reader.read()` on a fetch body has no timeout of its own: when a mobile OS
 * freezes a backgrounded tab, the promise neither resolves nor rejects. The
 * reducer then stays in `status: 'streaming'` forever, which keeps `isTyping`
 * true — and the visibility handler that would call `checkAndResumeActiveRun()`
 * returns early on exactly that flag. Measured in production on 2026-07-27:
 * four runs finished server-side while the phone still showed
 * "Génération de la réponse…", with zero `/runs/active` calls.
 *
 * The server emits a keepalive every `SSE_HEARTBEAT_INTERVAL` seconds (15s in
 * production), so this budget is six missed heartbeats — long enough never to
 * fire on a merely slow turn, short enough that a frozen tab unblocks as soon
 * as its timers resume. Override via `NEXT_PUBLIC_CHAT_SSE_STALL_TIMEOUT_MS`.
 */
export const CHAT_SSE_STALL_TIMEOUT_MS = (() => {
  const raw = process.env.NEXT_PUBLIC_CHAT_SSE_STALL_TIMEOUT_MS;
  const parsed = raw ? Number.parseInt(raw, 10) : NaN;
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 90_000;
})();

// ============================================================================
// INTERACTIVE WIDGETS (skill frames, MCP apps)
// ============================================================================

/**
 * How long a widget iframe may stay blank before the UI declares it failed.
 *
 * Generous on purpose: the frames it guards load over the network (a skill's
 * `frame.url`, the MCP airlock shell and the third-party runtime it then
 * fetches) on devices that are often on mobile data. Too short and a slow but
 * healthy widget is replaced by an error; too long and a dead frame stays a
 * blank rectangle. Override via `NEXT_PUBLIC_WIDGET_FRAME_TIMEOUT_MS`.
 */
export const WIDGET_FRAME_LOAD_TIMEOUT_MS = (() => {
  const raw = process.env.NEXT_PUBLIC_WIDGET_FRAME_TIMEOUT_MS;
  const parsed = raw ? Number.parseInt(raw, 10) : NaN;
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 15_000;
})();

// ============================================================================
// UI INTERACTIONS
// ============================================================================

/**
 * Minimum swipe distance in pixels to trigger carousel navigation.
 * Used by InlinePlaceCarousel for touch gesture detection.
 */
export const CAROUSEL_SWIPE_THRESHOLD_PX = 50;

// ============================================================================
// DEBUG PANEL
// ============================================================================

/**
 * Total width taken by the debug panel including gap.
 * Debug panel: 400px + gap-4 (16px) = 416px, rounded to 420px.
 * Used to calculate effective viewport width for responsive rendering.
 */
export const DEBUG_PANEL_TOTAL_WIDTH_PX = 420;

// ============================================================================
// OAUTH CONNECTOR HEALTH
// ============================================================================
// SIMPLIFIED DESIGN: Only shows modal for status=ERROR (refresh failed).
// Normal token expiration is handled silently by proactive refresh job.
// Settings fetched from backend via GET /connectors/health/settings.

/**
 * Polling interval for connector health checks (milliseconds).
 * FALLBACK ONLY - actual value comes from backend settings.
 */
export const OAUTH_HEALTH_POLLING_INTERVAL_MS = 5 * 60 * 1000;

/**
 * LocalStorage key for modal deduplication across tabs.
 */
export const OAUTH_HEALTH_TOAST_DEDUP_KEY = 'oauth_health_modal_shown';

/**
 * SessionStorage key for tracking pending OAuth reconnection.
 * Used to trigger refetch after OAuth flow completes.
 */
export const OAUTH_HEALTH_RECONNECT_PENDING_KEY = 'oauth_health_reconnect_pending';

// ============================================================================
// ONBOARDING
// ============================================================================
// Configuration for the onboarding tutorial displayed to new users.
// Must align with backend constant ONBOARDING_TOTAL_PAGES in apps/api/src/core/constants.py

/**
 * Total number of pages in the onboarding tutorial.
 * Pages: Welcome, Connectors, Personality, Memory, Interests, Notifications, Examples
 */
export const ONBOARDING_TOTAL_PAGES = 7;

/**
 * Scroll behavior for content reset on page change.
 */
export const ONBOARDING_SCROLL_BEHAVIOR = 'smooth' as const;

// ============================================================================
// VOICE INPUT (STT - Speech-to-Text)
// ============================================================================
// Configuration for WebSocket audio streaming and transcription.
// Must align with backend values in apps/api/src/core/config/voice.py

/**
 * WebSocket reconnection delays with exponential backoff (milliseconds).
 * After exhausting all delays, connection attempts stop.
 */
export const VOICE_INPUT_WS_RECONNECT_DELAYS = [1000, 2000, 4000, 8000, 16000];

/**
 * Heartbeat interval for WebSocket keepalive (milliseconds).
 * Sends PING every 30 seconds to prevent idle timeout.
 */
export const VOICE_INPUT_HEARTBEAT_INTERVAL_MS = 30000;

/**
 * Audio recording sample rate in Hz.
 * Must match backend STT service expectation (Sherpa-onnx requires 16kHz).
 */
export const VOICE_INPUT_SAMPLE_RATE = 16000;

/**
 * Audio chunk size for streaming (samples per chunk).
 * 4096 samples at 16kHz = 256ms chunks.
 */
export const VOICE_INPUT_CHUNK_SIZE = 4096;

// ============================================================================
// LIVE MODE (ADR-299) — duplex voice on the person's own provider key
// ============================================================================

/**
 * The last stretch of the idle countdown the banner shows before a session
 * ends on silence (the whole silence is `LIVE_IDLE_TIMEOUT_SECONDS`, published
 * by the API).
 */
export const LIVE_IDLE_COUNTDOWN_MS = 5000;

/** Captions kept in the banner (older ones are in the chat thread anyway). */
export const LIVE_CAPTIONS_MAX = 60;

/** Reconnections attempted with the resumption handle before giving up. */
export const LIVE_RECONNECT_ATTEMPTS = 3;

/** Reconnect this long BEFORE the provider's announced disconnection. */
export const LIVE_GO_AWAY_MARGIN_MS = 1500;

/** Silence after a voice-only exchange before it is archived as one turn. */
export const LIVE_TURN_SETTLE_MS = 400;

// ============================================================================
// VOICE MODE (Talk Mode)
// ============================================================================
// Voice Activity Detection and recording bounds. The wake word's phrase and
// detection policy belong to its model (lib/audio/wake-word, ADR-329).

/**
 * Voice Activity Detection silence threshold (milliseconds).
 * Duration of silence to detect end of speech.
 * 750ms balances responsiveness with avoiding mid-sentence cuts.
 */
export const VOICE_MODE_VAD_SILENCE_MS = 750;

/**
 * VAD energy threshold for speech detection.
 * Audio energy below this is considered silence.
 * Typical values: 0.01 (very sensitive) to 0.05 (less sensitive)
 * If recording never stops, increase this value.
 */
export const VOICE_MODE_VAD_ENERGY_THRESHOLD = 0.02;

/**
 * Minimum speech duration to consider valid (milliseconds).
 * Prevents very short sounds from triggering transcription.
 */
export const VOICE_MODE_MIN_SPEECH_MS = 500;

/**
 * Maximum recording duration in voice mode (seconds).
 * Prevents runaway recordings.
 */
export const VOICE_MODE_MAX_RECORDING_SECONDS = 60;

/**
 * LocalStorage key for voice mode enabled preference.
 */
export const VOICE_MODE_ENABLED_KEY = 'voice_mode_enabled';

// ============================================================================
// MEETING RECORDING & MINUTES (ADR-258)
// ============================================================================

/**
 * LocalStorage key of the recorder's persisted state (meeting id, format,
 * next sequence) so a reload can offer Resume / Finalize / Discard. It names
 * an account's meeting, hence its place in the SEC-035 purge registry.
 */
export const MEETING_RECORDER_STATE_KEY = 'lia_meeting_recorder';
/**
 * LocalStorage prefix of the feed the page last showed, one entry per account
 * (`<prefix><user id>`), so the next visit shows it at once (ADR-422 amendment
 * 2026-12-19). It names its account: it leaves at logout, when the session
 * ends and when another account signs in (`OWNED_LOCAL_STORAGE_PREFIXES`).
 */
export const FEED_KEPT_STORAGE_PREFIX = 'lia_feed_kept:';
/** News command identities only; no article or question text is stored in the browser. */
export const NEWS_COMMANDS_STORAGE_KEY = 'lia_news_commands';
export const NEWS_COMMANDS_MAX = 512;
export const NEWS_JOB_POLL_MS = 2500;
export const NEWS_JOB_POLL_LIMIT = 48;
/** A burst of hints is one look at the feed: the page waits this long after the last one. */
export const NEWS_FEED_SETTLE_MS = 600;
/**
 * The News records a page shows are read again at most once in this span, however many
 * hints arrive (ADR-402 amendment (k)): the first hint of a quiet moment is read at once,
 * the others make one read at the span's end. Each re-read asks four or five records, and
 * the account's read budget is shared by every tab and by the person's own reads: at this
 * span, two open News pages re-reading through a source's whole backlog use less than half
 * of it.
 */
export const NEWS_SIGNAL_SPACING_MS = 10_000;

/**
 * Segment upload retry delays (ms). The LAST value repeats for as long as the
 * recording lasts: a flaky connection delays segments, it never drops them.
 */
export const MEETING_SEGMENT_RETRY_DELAYS_MS: readonly number[] = [1000, 2000, 4000, 8000, 16000];

/** RMS level under which the silence watchdog counts a reading as silence. */
export const MEETING_SILENCE_RMS_THRESHOLD = 0.01;

/** How often the meeting page re-reads a processing meeting. */
export const MEETING_STATUS_POLL_MS = 5000;

/** Longest wait for the microphone + server handshake before giving up a start. */
export const MEETING_RECORDING_SETUP_TIMEOUT_MS = 15000;

/**
 * Fallbacks when the server's `limits` are unknown (a meeting adopted from
 * another device): mirror `MEETINGS_SEGMENT_SECONDS_DEFAULT` and
 * `MEETINGS_SILENCE_PROMPT_MINUTES_DEFAULT` in `apps/api/src/core/constants.py`.
 */
export const MEETING_DEFAULT_SEGMENT_SECONDS = 30;
export const MEETING_DEFAULT_SILENCE_PROMPT_MINUTES = 10;

/**
 * LocalStorage key persisting the expressive-eyes widget display preferences
 * (visibility, size preset, position as viewport percentages).
 *
 * Deliberately NOT in the SEC-035 purge registry: the value is a pure display
 * preference of the device — no personal data, no consent record, nothing an
 * account inherits harmfully on a shared browser profile.
 */
export const EYES_WIDGET_PREFS_KEY = 'lia_eyes_widget_prefs';

/** Shared by browser preferences and the demonstrator's first-visit default. */
export const LIA_GENDER_COOKIE = 'lia_gender';

/**
 * LocalStorage key persisting the shortcuts dock's display preferences
 * (position as viewport percentages, folded state) — ADR-277.
 *
 * Outside the SEC-035 purge registry for the eyes' reason: a display
 * preference of the device. WHAT is pinned is on the account, not here.
 */
export const SHORTCUTS_DOCK_PREFS_KEY = 'lia_shortcuts_dock_prefs';

/**
 * LocalStorage key persisting which lanes of the workboard this device folded,
 * and whether it unfolded the board's figures (ADR-276).
 *
 * Outside the SEC-035 purge registry for the eyes' reason: a display
 * preference of the device, holding lane keys — opaque category ids — a
 * boolean, and no name. WHICH categories exist, and what they are called, is
 * on the account.
 */
export const WORKBOARD_LANES_PREFS_KEY = 'lia_workboard_lanes_prefs';

/**
 * LocalStorage key persisting the debug panel's width, as the person dragged it.
 *
 * Outside the SEC-035 purge registry for the eyes' reason: a display preference
 * of the device, holding one number and nothing an account inherits harmfully.
 */
export const DEBUG_PANEL_PREFS_KEY = 'lia_debug_panel_prefs';

/**
 * LocalStorage key persisting the « Tools » panes' widths, as the person dragged
 * them (owner request 2026-10-31).
 *
 * Outside the SEC-035 purge registry for the eyes' reason: a display preference
 * of the device, holding a few numbers and nothing an account inherits harmfully.
 */
export const WORKBENCH_PANES_PREFS_KEY = 'lia_workbench_panes';

/**
 * SessionStorage key holding the debug metrics history (SEC-035).
 *
 * The entries carry the user's own request text plus execution details, and the
 * key is global — not namespaced per account — so on a shared browser profile
 * account B could read what account A ran. Listed in
 * `SENSITIVE_CLIENT_STORAGE_KEYS` so logout purges it.
 */
export const DEBUG_METRICS_HISTORY_KEY = 'lia_debug_metrics_history';

/**
 * LocalStorage key holding the last known GPS coordinates (SEC-034).
 *
 * Latitude and longitude are personal data of the most direct kind, and the key
 * is global — nothing ties it to the account that produced it. On a shared
 * browser profile, signing out of A and into B leaves A's position readable by
 * B, and usable: the value feeds weather and place lookups, so B's assistant
 * would silently answer about where A was. Purged on logout and on account
 * change via `SENSITIVE_LOCAL_STORAGE_KEYS`.
 */
export const GEOLOCATION_CACHE_KEY = 'geolocation_cache';

/**
 * LocalStorage key recording whether the user turned geolocation on (SEC-034).
 *
 * Purged with the cache, and for a stronger reason than confidentiality: this
 * flag is a CONSENT record. Left behind, account B inherits account A's
 * decision and the browser starts collecting B's position without B ever having
 * agreed to it.
 */
export const GEOLOCATION_ENABLED_KEY = 'geolocation_enabled';

/**
 * LocalStorage key stamping the last successful push of the browser position
 * to PUT /auth/me/last-location (generalized last-known location,
 * 2026-08-16). Not coordinates, but an account-linked marker written under a
 * global key — purged with the geolocation keys on logout/account change.
 */
export const LAST_LOCATION_PUSH_TS_KEY = 'lia_last_location_push_ms';

/**
 * SessionStorage key recording that the user dismissed the proactive
 * geolocation-reactivation banner for this session (2026-08-16). Session
 * scope on purpose: the permission drop it reacts to is per-session too
 * (iOS standalone), so the offer legitimately returns next session.
 */
export const GEOLOCATION_REACTIVATION_DISMISSED_KEY = 'geolocation_reactivation_dismissed';

/**
 * Client-side floor between two last-location pushes. The server enforces
 * its own 30-minute throttle (LAST_KNOWN_LOCATION_UPDATE_THROTTLE_MINUTES);
 * this one just avoids pointless network calls it would reject anyway.
 */
export const LAST_LOCATION_PUSH_THROTTLE_MS = 30 * 60 * 1000;

/**
 * The decimals of the position the weather page sends with its read (owner 2026-12-14): two,
 * about a kilometre — the weather of a place, never of a doorstep. The page reads again only
 * when that point changes, so a GPS that wanders by a few metres costs no new reading, and the
 * server never receives more of the person's position than its weather needs.
 */
export const WEATHER_LIVE_POSITION_DECIMALS = 2;

/**
 * Touch padding tolerance (px) for push-to-talk touch move cancellation.
 * Allows small finger movements without accidentally stopping the recording.
 */
export const VOICE_PTT_TOUCH_PADDING_PX = 20;

/**
 * Timeout (ms) for voice recording setup (getUserMedia + WebSocket connect).
 * If setup takes longer than this, abort with an error to avoid blocking the user.
 * Covers slow mobile networks, permission dialog left open, etc.
 */
export const VOICE_RECORDING_SETUP_TIMEOUT_MS = 10000;

/**
 * Header a native shell sets on every request to its own server.
 *
 * Its value is checked by `core/native_client.py`; the two must agree, and the
 * backend allows it explicitly in its CORS policy.
 */
export const NATIVE_CLIENT_HEADER = 'X-LIA-Native';

/** Unreviewed cross-page form proposals are private, transient data. */
export const APPLICATION_HANDOFF_TTL_MS = 10 * 60 * 1000;
