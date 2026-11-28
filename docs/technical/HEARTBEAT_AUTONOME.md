# Heartbeat Autonome LLM — Technical Documentation

## Overview

The Heartbeat Autonome (Feature F5 from evolution_INTEGRATION_ROADMAP) enables the LLM to proactively contact users with relevant information — without waiting for a user request. It aggregates multiple context sources (calendar, weather, tasks, emails, interests, memories, personal journals) and lets the LLM decide whether there's something genuinely useful to communicate.

**User-facing name**: "Proactive notifications" (in UI and push notifications).

## Architecture

```
APScheduler (30 min, configurable)
      |
      v (for each opt-in user)
+----------------------------+
| EligibilityChecker         |  <-- Existing infrastructure (reused)
| (heartbeat_enabled,        |
|  dedicated time window,    |
|  cooldowns, activity)      |
+------------+---------------+
             v (if eligible)
+----------------------------+
| HeartbeatProactiveTask     |  <-- New: implements ProactiveTask Protocol
|  select_target() ->        |
|    1. ContextAggregator    |  <-- Parallel fetch (asyncio.gather)
|       [Calendar, Weather,  |
|        Tasks, Emails,      |
|        Interests, Memories, |
|        Activity, Time]     |
|    2. LLM Decision         |  <-- Structured output (configured slot)
|       -> skip | notify     |
|  generate_content() ->     |
|    LLM Message             |  <-- Personality + message_draft input
+------------+---------------+
             v (if action="notify")
+----------------------------+
| NotificationDispatcher     |  <-- Existing (+ conditional push)
| Archive + SSE (always)     |
| FCM + Telegram             |  <-- Follows the global opt-in (v1.27.11)
+----------------------------+
```

### How often LIA speaks

There is no daily quota and no probabilistic pacing (ADR-328): the decision
model judges whether a signal is worth an interruption, and a notification is
never held back because a count was reached. Every tick inside the person's
window reaches the task, and what bounds the rhythm is the window, the global,
cross-type and activity cooldowns, a meeting in progress, the learned rhythm,
the account's usage limits and the instance's daily budget.

## Feature Flag

- **Global**: `HEARTBEAT_ENABLED=true` in `.env` (default: `false`)
- **Per-user**: `heartbeat_enabled` field on User model (opt-in, default: `false`)
- Scheduler job only registers if global flag is enabled
- Router only registers if global flag is enabled

## Configuration (.env)

| Setting | Default | Description |
|---------|---------|-------------|
| `HEARTBEAT_ENABLED` | `false` | Global feature flag |
| `HEARTBEAT_NOTIFICATION_INTERVAL_MINUTES` | `30` | Scheduler interval (10-120) |
| `HEARTBEAT_NOTIFICATION_BATCH_SIZE` | `50` | Users per batch |
| `HEARTBEAT_GLOBAL_COOLDOWN_HOURS` | `1` | Min hours between notifications |
| `HEARTBEAT_ACTIVITY_COOLDOWN_MINUTES` | `15` | Skip if user active recently |
| `HEARTBEAT_INTEREST_SAMPLE_SIZE` | `5` | Varied interests injected into the context (ADR-135) |
| `HEARTBEAT_RECENT_WINDOW_COUNT` | `10` | Anti-redundancy window size (notifications) |
| `HEARTBEAT_RECENT_WINDOW_DAYS` | `7` | Anti-redundancy window age limit |
| `HEARTBEAT_INTEREST_ENRICHMENT_ENABLED` | `true` | Fetch real facts for interest-centered heartbeats |
| `HEARTBEAT_ENRICHMENT_TIMEOUT_SECONDS` | `45` | Enrichment hard timeout (fail-open) |
| `HEARTBEAT_CONTEXT_CALENDAR_HOURS` | `4` | Hours ahead for calendar |
| `HEARTBEAT_CONTEXT_MEMORY_LIMIT` | `5` | Max memories to fetch |
| `HEARTBEAT_CONTEXT_TASKS_DAYS` | `2` | Days ahead for pending tasks (1-7) |
| `HEARTBEAT_WEATHER_RAIN_THRESHOLD_HIGH` | `0.6` | pop above = rain likely |
| `HEARTBEAT_WEATHER_RAIN_THRESHOLD_LOW` | `0.3` | pop below = clearing |
| `HEARTBEAT_WEATHER_TEMP_CHANGE_THRESHOLD` | `5.0` | Degrees C change to flag |
| `HEARTBEAT_WEATHER_WIND_THRESHOLD` | `14.0` | m/s for wind alert |
| `LAST_KNOWN_LOCATION_TTL_HOURS` | `24` | TTL for persisted browser geoloc before fallback to home |
| `LAST_KNOWN_LOCATION_MIN_DISTANCE_KM` | `50.0` | Min distance from home to prefer last-known over home |
| `HEARTBEAT_INACTIVE_SKIP_DAYS` | `7` | Skip if user inactive > N days — inactivity is measured from the later of `last_login` and the last reading presence (app opening or thumb, ADR-214 amendment 2026-09-03), never from a sent notification |

The decision and the message are the `heartbeat_decision` and `heartbeat_message` slots (Settings > Administration > LLM Configuration); no environment variable configures them.

## User Settings

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `heartbeat_enabled` | bool | `false` | Enable proactive notifications |
| `heartbeat_notify_start_hour` | int | `9` | Start hour (0-23) for notification window |
| `heartbeat_notify_end_hour` | int | `22` | End hour (0-23) for notification window |
| `use_last_known_location` | bool | `false` | Opt-in: use the persisted browser geoloc (generalized, ADR-219 — setting lives on the account, `users.use_last_known_location`); the proactive cascade adds its own >50 km / <24 h gates |
| `heartbeat_disabled_sources` | JSONB | `NULL` | Sources the user refuses to be INTERRUPTED from (ADR-197). `NULL` = every source allowed. |

## Context Sources

The `ContextAggregator` fetches all sources in parallel via `asyncio.gather(return_exceptions=True)`:

| Source | Method | Dependency | Fallback |
|--------|--------|------------|----------|
| Calendar | Google/Apple/Microsoft Calendar API | Active connector | None |
| Weather + Changes | Google Weather (provided by the instance) | GOOGLE_API_KEY + home_location | None |
| Tasks | Google Tasks / Microsoft To Do API, EVERY list of the account (`tasks_context.fetch_tasks_context`): the most pressing first, each naming its list, under `HEARTBEAT_CONTEXT_TASKS_MAX`; a list that failed leaves the others to answer, nothing beside a failed list is a failed source | Active connector | None |
| Emails | Gmail / Apple Email / Microsoft Outlook — UNREAD mail only, whichever road brought it (the search, the Gmail delta, a push wake): a delta lists every NEW inbox message, so each is kept only while the mailbox still marks it unread (`core.mail_vocabulary.is_unread`). Unread is not unanswered either: each candidate is situated in its conversation (`heartbeat/mail_context.py`, [reply state](./MAIL_REPLY_STATE.md)), one the person already answered is left out BEFORE the cap, and an answer drafted and never sent is marked on the mail's own line (`[REPLY DRAFTED, NOT SENT]`, explained in the decision prompt) | Active connector | None |
| Interests | InterestRepository + `pick_varied_sample` (ADR-135: one per subject, least-recently-served first) | Active interests | None |
| Memories | LangGraph Store (semantic search, second-pass dynamic query — P8, symmetric with journals) | memory_enabled | None |
| Journals | JournalEntryRepository (semantic search, second-pass dynamic query) | journals_enabled | None |
| User-model portrait | `build_journal_user_model_block(format='brief')` (compiled portrait, ADR-079) | journals_enabled | "" |
| Health signals | `heartbeat/health_context.fetch_health_signals` → `health_metrics/heartbeat_signals.build_heartbeat_health_signals` (summary + baseline deltas + variations, ONE per-day rollup per kind — ADR-148) | health_metrics_enabled + per-user opt-in | None |
| Birthdays | `connectors.birthdays.fetch_upcoming_birthdays` via `context_sources.fetch_birthdays_context` (Redis cache to local midnight, horizon `HEARTBEAT_CONTEXT_BIRTHDAYS_DAYS`) — P7; the active contacts provider's whole book through the shared directory | Active contacts connector (Google, Apple or Microsoft) | None |
| Departure advice | `context_sources.fetch_departure_advice` (2nd pass over fetched calendar events: Routes traffic-aware ETA + leave-by, Redis cache per (user, event), ≤1 call/cycle) — P6, rule 20 | `HEARTBEAT_DEPARTURE_ENABLED` + Google API key | None |
| Open loops | `context_sources.fetch_open_loops_context` (lazy expiry + nudge-worthiness filter + per-loop cooldown; post-notify bump in `proactive_task` when `OPEN_LOOPS` was used) — P5, ADR-139 | `OPEN_LOOPS_ENABLED` | None |
| Habits | `habit_context.fetch_habits_context` — the learned RHYTHM (consumable windows only: a window the person paused, blocked or deleted never reaches the prompt — `habits/consumption.py`) and at most ONE missed-routine OFFER, naming the usual request (`usual_intent`, ADR-214 c) — rule 24 | `HABITS_ENABLED` + the `habits` capability switch + the person's « learn my habits » preference | None |
| Workboard | `context_sources.fetch_workboard_context` (nudge-worthy tickets, D14) — ADR-276 | `WORKBOARD_ENABLED` | None |
| Activity | `conversations/activity_probe.fetch_last_seen_at` — the LAST of the person's last visible human message and their last presence ping (`last_presence_at`): someone who reads without writing is not absent (ADR-214 c) | Always available | None |
| Recent heartbeats | HeartbeatNotification table (10 items / 7 days, CONTENT excerpts — ADR-135) | Always available | [] |
| Recent interest notifications | InterestNotification JOIN | Always available | [] |
| Recent other proactive messages | Archived `proactive_reminder`/`proactive_phone_call` conversation messages + `ScheduledAction.last_executed_at` (extended anti-redundancy window — P10, prompt rule 10c) | Always available | [] |
| Time | Computed from timezone | Always available | Always OK |

Both second-pass sources (journals AND memories) run after the parallel gather
with a dynamic query built from the aggregated context (`_build_second_pass_query`).
The standalone fetchers and the pure weather-transition rules live in
`src/domains/heartbeat/context_sources.py` (extracted — file-size ratchet);
`ContextAggregator` keeps thin delegate methods.

**Which sources an account can produce is one table, complete by
construction** (`heartbeat/source_availability.py`): one probe per source of
`HEARTBEAT_SOURCE_ORDER`, asserted complete at import (ADR-085). The settings
panel used to compute availability for 8 of 13 sources and showed « Not
connected » for ever on habits, workboard, commitments, birthdays and the
leave-by advice (measured 2026-09-11).

**The clock the decision reads is the person's** (`prompts.message_clock`):
`current_datetime` and the psyche block's time are rendered from
`context.user_local_time` in the account's timezone — the message used to
say « il est 9h43 » at 11:43 in Paris.

**The consultation register is fed from the run, not from one step**
(ADR-263): the runner publishes the `treatment_recorder` collector around the
WHOLE per-account pipeline (`_serve_user`), because the aggregator reads the
sources in `select_target` while the collector used to be opened around
`generate_content` — 824 runs over thirty days without a single
`heartbeat:*` row, the regression ADR-263 had already paid for once.

### Per-source permission (ADR-197)

Being **connected** to a service and being **interrupted** by it are two
decisions. Until v1.27.8 they were one: the only documented way to stop
mail-driven nudges was to disconnect the mail connector — which also removes
the tool the user asks with.

`domains/heartbeat/source_policy.py` owns the vocabulary:

- `HEARTBEAT_SOURCE_KEYS` — the thirteen sources a notification can be *about*
  (habits and the workboard joined the eleven of v1.27.8).
  `activity` and the three anti-redundancy windows are deliberately absent:
  they say what was already sent, so gating them would make the assistant
  repeat itself rather than interrupt less.
- `HEARTBEAT_SOURCE_ORDER` — the display order, published by the API so the
  frontend never re-declares a vocabulary it does not enforce (ADR-184).
- `assert_source_registry_complete()` — called at import, checks the two
  declarations **in both directions** (ADR-085 doctrine).

The preference stores the **refusal set**, never the allowlist: `NULL` means
"never expressed", so existing accounts keep their exact behaviour and a source
added later is ON until someone refuses it.

Gating happens in `ContextAggregator.aggregate` **before** the fetch, so a
refused source also stops costing an API call — a side benefit, not the reason.

**Dependencies are declared and published.** `fetch_departure_advice` opens
with `if not calendar_events: return None`: refusing `calendar` leaves the
`departure` switch ON and permanently silent. `HEARTBEAT_SOURCE_DEPENDENCIES`
declares that edge, the boot assert checks both sides of it, and the settings
response carries it as `source_dependencies` so the panel can say "requires
Calendar" instead of leaving a live control that yields nothing. `journals` and
`memories` are deliberately absent from that table: they also consume the first
pass, but through a query that falls back to a generic one — they degrade
rather than go silent.

### Weather Change Detection

Compares current weather (`weather[0].main`) with forecast entries (`pop` values) to detect:
- **rain_start**: Not raining + pop > threshold
- **rain_end**: Raining + pop < threshold
- **temp_drop** / **temp_rise**: Daily average (today vs tomorrow, bucketed by local date) differs by more than `HEARTBEAT_WEATHER_TEMP_CHANGE_THRESHOLD`. Uses 48 h forecast (`cnt=16`) so the comparison is well-defined regardless of the trigger time — and filters out the noisy day/night cycle that plagued the earlier now-vs-forecast-entry algorithm.
- **wind_alert**: Wind speed > threshold m/s

Each change type is detected at most once (dedup via `detected_types` set).

### Location cascade (Phase 3 — ADR-073)

Before fetching weather, `ContextAggregator` resolves the effective location via `UserLocationService.get_effective_location_for_proactive(user)`:

```
last_known (opt-in + fresh + > LAST_KNOWN_LOCATION_MIN_DISTANCE_KM from home) > home
```

If the cascade returns `"last_known"`, the subsequent `get_current_weather` / `get_forecast` / reverse-geocoding all use the traveling user's coordinates. `HeartbeatContext` exposes `weather_location_source` and `weather_location_city` so the decision prompt can mention the city (prompt rule 16). Prometheus counter `heartbeat_weather_location_source_total{source="home|last_known"}` tracks the split.

Privacy: the persisted coordinates are encrypted (Fernet), non-historized (overwritten on each update), auto-wiped on opt-out or home deletion. See `docs/runbooks/LAST_KNOWN_LOCATION.md`.

## Two-Phase LLM Approach

### Phase 1: Decision (structured output)
- Model: the decision slot's, read from `llm_config_overrides` — never a constant (ADR-244)
- Temperature: 0.3 (deterministic)
- Output: `HeartbeatDecision` (action, reason, message_draft, priority, sources_used, `interest_topic`)
- `sources_used` uses the canonical `HeartbeatSourceLabel` enum (ADR-135: free-text labels had drifted, e.g. "USER_MEMORIES" vs "USER MEMORIES")
- `interest_topic` must be copied verbatim from the injected interest sample; anything else is dropped by a runtime guard (fail-open to `None`)
- Includes recent heartbeats (with CONTENT excerpts) + interest notifications for two-level anti-redundancy (source level AND topic/product/activity level, explicitly cross-source)

### Phase 1b: Interest enrichment (ADR-135, only when `interest_topic` is set)
- Fetches real, fresh content through `InterestContentGenerator` (Perplexity → Brave → Wikipedia) under `HEARTBEAT_ENRICHMENT_TIMEOUT_SECONDS`
- Reuses the interest's recent-notification embeddings for content dedup (symmetry with the interest flow)
- Fail-open: disabled flag, timeout, failure or empty result → the message is generated from the plain draft

### Phase 2: Message Generation (if action="notify")
- Model: the message slot's, read the same way
- Temperature: 0.7 (creative)
- Rewrites `message_draft` with user's personality and language
- When facts were fetched, a VERIFIED FACTS block is appended to the system prompt with a strict contract: center the message on 1-2 **named** items, never invent, never paste raw URLs
- Source links are appended deterministically afterwards (`build_sources_block`, ADR-131)
- Output: 2-4 sentences, natural tone

## Anticipated moments (ADR-281)

A THIRD way a decision starts, beside the tick and the push wake — and the one
that answers an **instant** rather than an event or a schedule. A
`proactive_moments` row is one instant for one account: a kind, a source
reference, a due time. Today's only kind is `event_followup` — coming back
after an important meeting has ended, which the periodic tick structurally
cannot do: its calendar window starts at `now` and looks FORWARD, so a finished
meeting is invisible to it, and a tick draws a random batch rather than
targeting a person.

The moment sweep (`MOMENTS_SWEEP_INTERVAL_MINUTES`, jittered, its lock TTL tied
to its own interval through `scheduler_lock.ttl_for_interval` — the wake sweep
sizes its lock the same way since 2026-09-11) detects, claims, revalidates and serves. Like a wake it
runs the SAME `HeartbeatProactiveTask` for that account only, under the SAME
`EligibilityChecker` (no daily quota, no probabilistic pacing — ADR-328), and
skips only the learned rhythm: **an instant does not defer**. It is additionally held back
while the person is IN a meeting (`MOMENTS_BUSY_GUARD_ENABLED`), a verdict
cached in Redis — and a cache hit records no consultation, because Redis
answered and the calendar was never opened (ADR-263).

A moment is **revalidated** before it is served: the meeting may have been
cancelled, the person may already have written about it. One that no longer
holds settles `revalidation_failed` and is never sent.

What the decision sees: `HeartbeatContext.moment` renders a FRESH section
naming the moment and at most two facts. The audit row persists
`trigger = moment`.

Control ships with it: each kind switches off on its own
(`moment_kinds_disabled` on the user), and the whole capability has its
administrator switch (ADR-280).

**Why nothing fired** is the only question an operator asks about this, and it
has a read-only answer: `task moments:preflight` prints, per account with the
heartbeat on, the local hour against their own window, what the calendar really
returned over the detector's window, and why each finished meeting was kept or
dropped (chained, already recorded by LIA, declined, score too low). It uses the
detector directly rather than the sweep's path, so it writes nothing and records
no consultation.

## Push-driven wake (ADR-261)

The periodic tick is no longer the only way a decision starts. When
`PUSH_WAKE_ENABLED` is on, a processed Google push notification (mail,
calendar) queues the user; the wake sweep serves the queue every
`PUSH_WAKE_SWEEP_INTERVAL_SECONDS` (jittered) and runs the SAME
`HeartbeatProactiveTask` for that user only, through the same
`ProactiveTaskRunner` and the same `EligibilityChecker`. The one gate a wake
skips is the learned rhythm (a wake is consumed when served, so « later
today » would mean « lost ») — a wake answers an event; the window and every
cooldown still apply, plus a wake cooldown of its own
(`PUSH_WAKE_COOLDOWN_MINUTES`), and a wake still stands aside for a meeting
in progress: the next tick reads the mail from the anchor the refused wake
did not advance.

### The agenda verdict, and what a tick does with it

`HeartbeatProactiveTask.check_eligibility` reads the calendar ONCE per tick
per account through `moments/busy_gate.agenda_verdict` (cached
`MOMENTS_BUSY_GUARD_CACHE_SECONDS`; a cache hit records no consultation) and
asks it two questions: **busy** — a meeting this person attends is in
progress → the tick stands aside (`heartbeat_ticks_deferred_total{reason=
"in_meeting"}`); **next_start** — the next event of theirs starting within
`MOMENTS_BUSY_GUARD_WINDOW_HOURS` → the learned rhythm must not defer this
tick (`heartbeat_rhythm_escapes_total{reason="imminent_event"}`): a
departure advice for a 15:00 meeting cannot wait for a 20-22h window. The
interest sweep asks the same two questions of the same cached verdict
(ADR-214 c, A11), filing a live read under its own surface, and both counters
carry the `task_type`.

### The learned rhythm (ADR-214)

`habits/tick_scoring.should_defer_tick_for_rhythm` — behind
`HABITS_TICK_SCORING_ENABLED` — defers a tick only when a later same-day tick
can land inside a learned window within the sweep's own bounds
(`TickSurface`, one per sweep, pinned to its `EligibilityChecker`). Fail-open
everywhere; consumable windows only. The prompt sees the rhythm as CONTEXT
(rule 24: prefer those windows, never mention that a rhythm was learned).
The missed-routine OFFER the decision used to declare is retired (ADR-375): it
waited for the same request at the same hour. What LIA learns from use is
proposed in the « Proposals » inbox and under a chat answer instead, decided
there in one click — never through a heartbeat notification.

What the decision sees: the aggregator receives the wake payload — the mail
metadata the pre-filter already fetched (used instead of the delta fast-path,
then the anchor is advanced; only the messages still unread are listed, the
cap applied after that filter) or the changed calendar events (merged into the
upcoming ones) — and `HeartbeatContext.wake_trigger` renders a FRESH line at
the top of the prompt. The audit row persists `trigger = push`, published by
the history API and shown as a badge in the notifications hub.

See `docs/technical/GOOGLE_PUSH_CHANNELS.md` for the queue, the pre-filter
rules and the metrics.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/heartbeat/settings` | Get settings + available_sources |
| PATCH | `/api/v1/heartbeat/settings` | Partial update settings |
| GET | `/api/v1/heartbeat/history` | Paginated notification history |
| PATCH | `/api/v1/heartbeat/notifications/{id}/feedback` | Submit thumbs_up/thumbs_down |

> **Frontend wiring (v1.25.29).** Until then the endpoint had no caller: only
> `proactive_interest` cards rendered feedback buttons, so 914 production
> notifications carried `feedback_enabled: true` with no way to answer them.
> `ProactiveFeedbackButtons` now serves both contracts — two verdicts here (the
> heartbeat schema has no `block`), three for interests — and the route marks the
> archived message via `mark_proactive_feedback_submitted`.
>
> **Presentation (v1.25.31).** The chips are in-flow siblings of the copy chip
> in the bubble's action row, like the thumbs of an ordinary answer — they used
> to sit inside the bubble under an introductory sentence, which made the same
> gesture look like two features. A recorded verdict no longer removes them:
> `mark_proactive_feedback_submitted` persists `feedback_value` alongside
> `feedback_submitted`, and the frontend reads it to show the chosen chip
> **pressed and disabled**. Disabled rather than merely unchanged: a proactive
> verdict is final server-side (a `block` really blocks the subject), unlike a
> response verdict which the user may change at will (ADR-138).

## Database

### User columns (added)
- `heartbeat_enabled` (boolean, default false)
- `heartbeat_notify_start_hour` (integer, default 9) — Start hour (0-23) for notification window
- `heartbeat_notify_end_hour` (integer, default 22) — End hour (0-23) for notification window

### heartbeat_notifications table
- `id` (UUID, PK)
- `created_at` (timestamp)
- `user_id` (FK -> users.id)
- `run_id` (string, unique run identifier)
- `content` (text, message sent)
- `content_hash` (string, SHA256 for dedup)
- `sources_used` (JSON string)
- `decision_reason` (text, nullable)
- `priority` (string: low/medium/high)
- `user_feedback` (string, nullable: thumbs_up/thumbs_down)
- `tokens_in`, `tokens_out` (integer)
- `model_name` (string, nullable)

Index: `ix_heartbeat_notifications_user_created` on (user_id, created_at)

## Infrastructure Modifications

### ProactiveTaskRunner
- `_extract_user_settings()`: Added heartbeat fields
- `_process_user()`: Uses `self.eligibility_checker.interval_minutes` (was hardcoded)
- `_dispatch_notification()`: Added `push_enabled` parameter (generic convention: `getattr(user, f"{task_type}_push_enabled", True)`)

### EligibilityChecker (v1.7.1)
- Added `default_start_hour`, `default_end_hour`, `default_min_per_day`, `default_max_per_day` constructor parameters to support task-specific fallback values instead of hardcoded heartbeat defaults
- All `getattr(user, field, HARDCODED)` calls now use `self.default_*` attributes
- `heartbeat_notification.py` and `interest_notification.py` pass the correct constants from `constants.py`

### NotificationDispatcher
- `dispatch()`: Added `push_enabled: bool = True` parameter
- When `push_enabled=False`: skips FCM and channel push, only archives + SSE

### EligibilityChecker
- Added `interval_minutes: int = 15` parameter (backward-compatible)
- Added cross-type cooldown: `cross_type_models` + `cross_type_cooldown_minutes` params
- New `_check_cross_type_cooldown()` method queries other notification types
- Symmetric: heartbeat checks `InterestNotification`, interest checks `HeartbeatNotification`
- Configurable via `PROACTIVE_CROSS_TYPE_COOLDOWN_MINUTES` (default 30)
- New `EligibilityReason.CROSS_TYPE_COOLDOWN` enum value

### Token Tracking
- Decision phase tokens captured via `_TokenCaptureHandler` (LangChain callback)
- Skip decisions tracked via `_track_skip_tokens()` (calls `track_proactive_tokens()` directly)
- Prevents silent token cost leakage when LLM decides not to notify
- **Per-bubble token display**: `ProactiveTaskRunner` pre-generates `run_id` via `generate_proactive_run_id()` and injects `run_id`, `tokens_in`, `tokens_out`, `tokens_cache`, `cost_eur`, `model_name` into `result.metadata` before dispatch. This ensures:
  - The archived message's `message_metadata` contains `run_id` for the LEFT JOIN in `get_messages_with_token_summaries()` (history load)
  - The SSE payload includes token data for real-time display
  - All proactive types (interest, heartbeat, future) get token display automatically (centralized in runner, DRY)

### ContentSource enum
- Added `HEARTBEAT = "heartbeat"`

## File Inventory

### New files
| File | Description |
|------|-------------|
| `domains/heartbeat/__init__.py` | Package init |
| `domains/heartbeat/models.py` | HeartbeatNotification model |
| `domains/heartbeat/schemas.py` | All schemas (Decision, Context, Target, API) |
| `domains/heartbeat/repository.py` | Repository CRUD + queries |
| `domains/heartbeat/router.py` | API endpoints |
| `domains/heartbeat/context_aggregator.py` | Multi-source parallel aggregator |
| `domains/heartbeat/prompts.py` | LLM prompts (decision + message) |
| `domains/heartbeat/proactive_task.py` | ProactiveTask implementation |
| `infrastructure/scheduler/heartbeat_notification.py` | Scheduler job |
| `alembic/versions/2026_03_03_0002-add_heartbeat_autonome.py` | Migration: user columns + notifications table |
| `alembic/versions/2026_03_03_0003-add_heartbeat_time_window.py` | Migration: dedicated time window columns |

### Modified files
| File | Change |
|------|--------|
| `users/models.py` | +5 user columns (enabled, max_per_day, push_enabled, notify_start_hour, notify_end_hour) |
| `core/constants.py` | +1 scheduler constant |
| `core/config/agents.py` | +heartbeat settings |
| `infrastructure/proactive/base.py` | +HEARTBEAT ContentSource |
| `infrastructure/proactive/eligibility.py` | +interval_minutes param |
| `infrastructure/proactive/runner.py` | +heartbeat fields, generic push_enabled |
| `infrastructure/proactive/notification.py` | +push_enabled, +heartbeat titles |
| `infrastructure/scheduler/interest_notification.py` | +explicit interval_minutes |
| `api/v1/routes.py` | +conditional heartbeat router |
| `main.py` | +conditional scheduler job |

### Frontend
| File | Change |
|------|--------|
| `hooks/useHeartbeatSettings.ts` | New hook |
| `components/settings/HeartbeatSettings.tsx` | New component |
| `app/[lng]/dashboard/settings/page.tsx` | +HeartbeatSettings in features tab |
| `locales/{fr,en,es,de,it,zh}/translation.json` | +heartbeat i18n keys |

### Tests
| File | Tests |
|------|-------|
| `tests/unit/domains/heartbeat/test_schemas.py` | 38 tests |
| `tests/unit/domains/heartbeat/test_context_aggregator.py` | 52 tests |
| `tests/unit/domains/heartbeat/test_proactive_task.py` | 17 tests |
| `tests/unit/infrastructure/proactive/test_eligibility.py` | 7 tests |

## Reused Infrastructure

| Component | Usage |
|-----------|-------|
| ProactiveTask Protocol | HeartbeatProactiveTask implements it |
| EligibilityChecker | Generic checker with heartbeat fields + cross-type cooldown |
| ProactiveTaskRunner | Batch user processing (no structural changes) |
| execute_proactive_task() | Convenience function in scheduler job |
| NotificationDispatcher | Multi-channel dispatch |
| SchedulerLock | Distributed Redis locking |
| get_structured_output() | LLM structured output for decision |
| PersonalityService | Personality instruction for message |
| get_db_context() | Background DB session |
| TokenAccumulator pattern | Multi-phase token tracking |
