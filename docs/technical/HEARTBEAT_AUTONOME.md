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
the account's usage limits and the instance's daily budget. One thing alone
passes the activity cooldown: a departure advice that is due (see the
departure advice below).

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
| `HEARTBEAT_OPENING_EXCHANGES` | `6` | Last exchanges a notification that is not urgent opens from (0-20; 0 = none read nor filed) |
| `HEARTBEAT_OPENING_EXCHANGE_CHARS` | `300` | Characters each of those exchanges keeps (80-2000) |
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
| `HEARTBEAT_WORK_ENABLED` | `false` | Work what the decision retained before telling it (§ The work, ADR-431) |
| `HEARTBEAT_WORK_AHEAD_DAYS` | `7` | Days of agenda the decision sees ahead, to prepare for, while the work is on (1-14) |
| `HEARTBEAT_WORK_MAX_ROUNDS` | `8` | Rounds of tool calls a work may make before it writes (1-20) |
| `HEARTBEAT_WORK_TIMEOUT_SECONDS` | `180` | The longest a work may last; the slot lifts it when one of its calls needs longer (30-900) |
| `HEARTBEAT_WORKED_MEMORY_HOURS` | `12` | How long a subject worked for nothing is shown to the next decisions as looked into (1-72) |

The decision and the message are the `heartbeat_decision` and `heartbeat_message` slots (Settings > Administration > LLM Configuration); no environment variable configures them. The message slot is « Heartbeat Message (ReAct) »: with the work on, it runs the loop that works and writes, so its model must call tools.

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
| Calendar | Google/Apple/Microsoft Calendar API — `HEARTBEAT_CONTEXT_CALENDAR_HOURS` ahead, or through the pause when that horizon reaches the person's window close (`heartbeat/quiet_band.py`, see below) | Active connector | None |
| Weather + Changes | Google Weather (provided by the instance) | GOOGLE_API_KEY + home_location | None |
| Tasks | Google Tasks / Microsoft To Do API, EVERY list of the account (`tasks_context.fetch_tasks_context`): the most pressing first, each naming its list, under `HEARTBEAT_CONTEXT_TASKS_MAX`; a list that failed leaves the others to answer, nothing beside a failed list is a failed source | Active connector | None |
| Emails | Gmail / Apple Email / Microsoft Outlook — the UNREAD mail of the INBOX only, whichever road brought it (the search, the Gmail delta, a push wake): a delta lists every NEW message, so each is kept only while the mailbox still marks it unread, in the inbox (`core.mail_vocabulary.is_unread`, `is_in_inbox`). Mail archived, filed, trashed or reported as spam without being opened is never announced and takes no place; the wake still shows it to the mail watches, whose own check then reads the inbox alone (ADR-261 amendment 2026-12-27 (b)). Unread is not unanswered either: each candidate is situated in its conversation (`heartbeat/mail_context.py`, [reply state](./MAIL_REPLY_STATE.md)), one the person already answered is left out BEFORE the cap, and an answer drafted and never sent is marked on the mail's own line (`[REPLY DRAFTED, NOT SENT]`, explained in the decision prompt) | Active connector | None |
| Interests | InterestRepository + `pick_varied_sample` (ADR-135: one per subject, least-recently-served first) | Active interests | None |
| Memories | `memories` table (semantic search, second-pass dynamic query — P8, symmetric with journals) | memory_enabled | None |
| Journals | JournalEntryRepository (semantic search, second-pass dynamic query) | journals_enabled | None |
| User-model portrait | `build_journal_user_model_block(format='brief')` (compiled portrait, ADR-079) | journals_enabled | "" |
| Health signals | `heartbeat/health_context.fetch_health_signals` → `health_metrics/heartbeat_signals.build_heartbeat_health_signals` (summary + baseline deltas + variations, ONE per-day rollup per kind — ADR-148) | health_metrics_enabled + per-user opt-in | None |
| Birthdays | `connectors.birthdays.fetch_upcoming_birthdays` via `context_sources.fetch_birthdays_context` (Redis cache to local midnight, horizon `HEARTBEAT_CONTEXT_BIRTHDAYS_DAYS`) — P7; the active contacts provider's whole book through the shared directory | Active contacts connector (Google, Apple or Microsoft) | None |
| Departure advice | `heartbeat/departure.fetch_departure_advice` (2nd pass over fetched calendar events: a travel-time PLAN kept until the event starts, shown only inside its window, said once — see below) — P6 | `HEARTBEAT_DEPARTURE_ENABLED` + Google API key | None |
| Open loops | `context_sources.fetch_open_loops_context` (lazy expiry + nudge-worthiness filter + per-loop cooldown; post-notify bump in `proactive_task` when `OPEN_LOOPS` was used) — P5, ADR-139 | `OPEN_LOOPS_ENABLED` | None |
| Habits | `habit_context.fetch_habits_context` — the learned RHYTHM (consumable windows only: a window the person paused, blocked or deleted never reaches the prompt — `habits/consumption.py`) and at most ONE missed-routine OFFER, naming the usual request (`usual_intent`, ADR-214 c) — the LEARNED RHYTHM rule of the decision prompt | `HABITS_ENABLED` + the `habits` capability switch + the person's « learn my habits » preference | None |
| Workboard | `context_sources.fetch_workboard_context` (nudge-worthy tickets, D14) — ADR-276 | `WORKBOARD_ENABLED` | None |
| Activity | `conversations/activity_probe.fetch_last_seen_at` — the LAST of the person's last visible human message and their last presence ping (`last_presence_at`): someone who reads without writing is not absent (ADR-214 c) | Always available | None |
| Recent heartbeats | HeartbeatNotification table (10 items / 7 days, CONTENT excerpts — ADR-135), each with the person's reaction when they gave one (`engagement.reaction_of`: `liked`, `disliked`, or `answered` within `HEARTBEAT_REPLY_WINDOW_MINUTES`) | Always available | [] |
| Recent interest notifications | InterestNotification JOIN | Always available | [] |
| Tonight on screens | `heartbeat/media_context.fetch_media_context` — tonight's picks of the Media section (TV, cinema, Stream) through the section's door for one person (`media/person_tonight.read_person_tonight`); titles, a channel and a start on the PERSON's clock; never a kept film's airing, which is the airing alert's to tell (ADR-401) — the airings door is not asked, so no read of the guide is noted (ADR-423) | `MEDIA_ENABLED` + the operator's switch, read at call time | None — a BACKGROUND source (see below) |
| News feed | `heartbeat/news_context.fetch_news_context` — the unread articles the person's sources published in the last `HEARTBEAT_CONTEXT_NEWS_HOURS` hours, `HEARTBEAT_CONTEXT_NEWS_MAX` titles beside the window's exact count, through News' own window (`news/window.read_window`, shared with the feed: the person's curation and favourite categories) — ADR-423 | `NEWS_ENABLED` + the operator's switch, and a followed source | None — a BACKGROUND source (see below) |
| Recent other proactive messages | The archived messages of every notification EVENT the window reads (`heartbeat/other_surfaces.py`: a fired reminder under the scheduler's own stamp, a discussion LIA opened, a weather alert, an airing alert, a call report, a board or meeting notice) + `ScheduledAction.last_executed_at` (extended anti-redundancy window — P10, the SURFACE OVERLAP rule of the decision prompt). Decided by event, complete against `NotificationEvent` at boot: read under its own name, or left out for a written reason (the heartbeats and the interests have their own windows, a peer's or an SMS's words are a third party's, an administration notice is out by the registry's own group, or because it declares itself one: another account's Workboard report, told to an administrator) — ADR-423 | Always available | [] |
| Time | Computed from timezone | Always available | Always OK |

Both second-pass sources (journals AND memories) run after the parallel gather
with a dynamic query built from the aggregated context (`_build_second_pass_query`).
The standalone fetchers and the pure weather-transition rules live in
`src/domains/heartbeat/context_sources.py` (extracted — file-size ratchet), the
departure advice in `heartbeat/departure.py`; `ContextAggregator` keeps thin
delegate methods.

**A background source is never alone a reason to interrupt** (ADR-197 amendment
2026-12-15, ADR-423). What the person did in Focus and in the Theatre this week,
tonight's picks, the day's unread articles: there is some for everyone, every day.
One declaration, `BACKGROUND_SOURCE_LABELS` (`heartbeat/schemas.py`), holds the rule
at both levels: none of them makes a context « meaningful »
(`HeartbeatContext.has_meaningful_context`), so alone none buys a decision call; and
a notification whose `sources_used` holds nothing else, and whose `interest_topic`
names none of the interests the decision was shown, is withheld
(`withhold_background_alone`): centred on a real interest, it meets one, whatever
label it forgot to cite. The decision prompt states it (« BACKGROUND ALONE »),
as it states every floor the code holds. A programme or an article is told when it
meets one of the person's interests, a memory or their agenda — which the decision
then cites beside it. Titles of programmes and of articles are third parties' words:
the context renders them inside an external-content block
(`context_prompt._quoted`).

**The decision's floors are one chain**, `heartbeat/prompts.held_to_the_floors`: a
notification its author rated low, one resting on background sources alone, one that
does not tell the advice a pass was admitted for. The decision door applies it, and
so does the bench that measures a prompt
(`scripts/heartbeat/measure_decisions.py`) — it used to apply a copy of its own.

**Provider calls per tick** (ADR-414) for the two sources: News is a local read.
Media reads the guide and the Stream picks locally; the cinema's ranking comes from
the instance's shared TMDB cache (`MEDIA_TMDB_LIST_TTL_SECONDS`, per country and
language), which a tick refreshes when it has expired — where only an opened home
card did before.

**The calendar is read through the pause** (`heartbeat/quiet_band.py`). A pass
runs only inside the person's window and read the calendar
`HEARTBEAT_CONTEXT_CALENDAR_HOURS` ahead: on a 09–22 window with four hours,
nothing beginning between about 01:45 and the first morning pass was ever in
front of a decision before it began (measured 2026-12-08, simulation on the
real code: 30 of 96 quarter-hour starts, the early train included). When the
horizon reaches the window's close, the SAME single read is stretched to the
first pass after the reopening; what begins in between is shown apart, under
`BEGINNING WHILE NOTIFICATIONS ARE PAUSED (22:00 → 09:00)`, and a day-long event
past the usual horizon still waits for its day. The window is computed as
instants in the person's zone (a night the clocks change is an hour shorter or
longer), and the decision is told it (`ACTIVE WINDOW: …`) — the prompt no
longer guesses a pair of hours.

**The departure advice is a plan, said while it can be acted on**
(`heartbeat/departure.py`). The first version was shown from the moment the
event entered the lookahead (up to 150 minutes before the time to leave) and
after that time had passed; it asked Routes for a DRIVE with an
`arrival_time` the client reads for TRANSIT alone; it sent a video link as a
destination and asked again, at every pass, a route nobody could compute. Now:

- the travel time is computed once and kept until the event starts (key family
  `heartbeat:departure`), refreshed with the traffic of the moment once its
  window is open and never more often than
  `HEARTBEAT_DEPARTURE_CACHE_TTL_SECONDS`; « no route », and a travel time as
  long as the lookahead (an address the provider misread), are kept as such;
- it is shown from one global cooldown and one pass before the time to TELL
  (`HEARTBEAT_GLOBAL_COOLDOWN_HOURS` + `HEARTBEAT_NOTIFICATION_INTERVAL_MINUTES`,
  two passes at least) until the time to leave, the time to tell being the
  time to leave or the start of whatever fills the calendar until then
  (`occupied_by`: nobody can be told during a meeting the pass stands aside
  for). Two passes were one cooldown wide: a notification sent just before the
  window refused both, and a simulation of the real gates lost the advice in
  3.6 % to 10 % of the windows — 0.1 % to 0.4 % one pass wider;
- the advice alone passes the activity cooldown (owner decision 2026-12-08):
  someone writing four messages an hour through the time before leaving lost
  27 to 29 % of the advices to it, 66 % at eight, under 0.2 % once it passes
  (same simulation). The checker's last gate is the activity cooldown, so a
  refusal for it means every other gate passed; the runner then asks the task
  that DECLARES an exemption (`proactive/admission.py`,
  `ExemptsActivityCooldown`), inside the pass's accounting. The heartbeat
  answers for a TICK only — a wake or a moment carries its own reason, and the
  next tick carries the advice — through `departure.departure_due`, which reads
  the calendar where the pass reads it (`heartbeat/calendar_context.py`) and
  files what it opened. The pass it admits is told so (`WRITING TO YOU NOW`)
  and held to it: a notification that does not cite `DEPARTURE_ADVICE` is
  withheld (`withhold_beyond_departure`, outcome `withheld_while_writing`).
  Measured on five model families, two runs each: 10 of 10 told the advice
  alone, an urgent-looking mail beside it never mentioned;
- the origin reaches Routes as COORDINATES. Written as a « lat,lon » string it
  was an ADDRESS waypoint, which Routes refuses (400 `INVALID_ARGUMENT`): no
  advice had ever been computed that way (one real call, 2026-12-08; production
  shows no Routes call billed in 90 days). A drive request asks for tolls, so
  it is billed at the Enterprise tier (0.0138 € for that call);
- a location that is a link is no place to go to;
- a notification that cited it marks the plan told (`note_departure_told`,
  from `on_notification_sent`), and a told plan shows nothing more — the
  prompt's « never resend it » was held by nothing (ADR-284).

**Which sources an account can produce is one table, complete by
construction** (`heartbeat/source_availability.py`): one probe per source of
`HEARTBEAT_SOURCE_ORDER`, asserted complete at import (ADR-085). The settings
panel used to compute availability for 8 of 13 sources and showed « Not
connected » for ever on habits, workboard, commitments, birthdays and the
leave-by advice (measured 2026-09-11).

**The clock the decision reads is the person's** (`prompts.message_clock`):
`current_datetime` and the psyche block's time are rendered from
`context.user_local_time` in the account's timezone — the message used to
say « il est 9h43 » at 11:43 in Paris. Since the message opens from the
conversation (2026-12-08), its present is written in the shape of the
exchanges' stamps, the zone named (`present_label`, ADR-381): « Tue 08 Dec
2026, 18:15 (Europe/Paris) », « … (UTC) » when no local time is known.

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

If the cascade returns `"last_known"`, the subsequent `get_current_weather` / `get_forecast` / reverse-geocoding all use the traveling user's coordinates. `HeartbeatContext` exposes `weather_location_source` and `weather_location_city` so the decision prompt can mention the city (its LOCATION TRANSPARENCY rule). Prometheus counter `heartbeat_weather_location_source_total{source="home|last_known"}` tracks the split.

Privacy: the persisted coordinates are encrypted (Fernet), non-historized (overwritten on each update), auto-wiped on opt-out or home deletion. See `docs/runbooks/LAST_KNOWN_LOCATION.md`.

## Two-Phase LLM Approach

### Phase 1: Decision (structured output)
- Model: the decision slot's, read from `llm_config_overrides` — never a constant (ADR-244)
- Temperature: 0.3 (deterministic)
- Output: `HeartbeatDecision` (action, reason, `skip_reason`, message_draft, priority, sources_used, `interest_topic`)
- `sources_used` uses the canonical `HeartbeatSourceLabel` enum (ADR-135: free-text labels had drifted, e.g. "USER_MEMORIES" vs "USER MEMORIES")
- `interest_topic` must be copied verbatim from the injected interest sample; anything else is dropped by a runtime guard (fail-open to `None`)
- A notification the decision itself rates `low` is not sent: the prompt forbids it and the decision door holds the same line (`schemas.withhold_low_priority`, ADR-284). A priority the model left out of a notification is read as `medium`, never as its own `low` — an omission must not cost a send
- Includes recent heartbeats (with CONTENT excerpts) + interest notifications for two-level anti-redundancy (source level AND topic/product/activity level, explicitly cross-source)
- The rules state what the code holds (revision 2026-12-08): the person's window as the context gives it, the pause block, the departure window, the reactions; English-only illustrations; no rule the code cannot see (the « 5 minutes » activity rule and the source-overuse rule are gone). Measured before and after on the SAME contexts, five model families, fourteen scenarios (`task heartbeat:decisions:measure`, `scripts/heartbeat/measure_decisions.py`): 60/60 expected actions with the revision against 58/60, no notification missed, no skip without a ground, no illustration copied

### Phase 1b: Interest enrichment (ADR-135, only when `interest_topic` is set)
- Fetches real, dated ARTICLES through `InterestStoryFinder` (the person's own Brave or Perplexity key, else the instance's search) under `HEARTBEAT_ENRICHMENT_TIMEOUT_SECONDS`; no model is called, and a person no search source serves gets no facts (ADR-407)
- Leaves out the stories the person was already told and hands on the keys of those it cites, which the unified ledger remembers (`interest_notifications.story_keys`, symmetry with the interest flow)
- Fail-open: disabled flag, timeout, failure or empty result → the message is generated from the plain draft

### Phase 2: Message Generation (if action="notify")
- Model: the message slot's, read the same way
- Temperature: 0.7 (creative)
- Rewrites `message_draft` with user's personality and language; the prompt is assembled once, by `prompts.message_prompt`, for the writing and for whoever measures it
- When facts were fetched, a VERIFIED FACTS block is appended to the system prompt with a strict contract: center the message on 1-2 **named** items, never invent, never paste raw URLs
- Source links are appended deterministically afterwards (`build_sources_block`, ADR-131)
- Output: one or two sentences under the prompt's word cap (rule 2), natural tone
- **It opens from the conversation it lands in** (owner decision 2026-12-08, ADR-407 amendment (b), `heartbeat/opening.py`). A notification that is not urgent is shown the conversation's last exchanges (`HEARTBEAT_OPENING_EXCHANGES`, each cut to `HEARTBEAT_OPENING_EXCHANGE_CHARS`) under « CONVERSATION SO FAR », stamped in the person's zone: when the conversation was going on a moment ago it starts with a few plain words (« Autre chose : »), takes up the thread when the draft names what was just discussed, and starts on the substance when the conversation is older; never a constructed link (rule 7 of `heartbeat_message_prompt.txt`). An urgent alert — rated `high`, or a departure advice whatever its rating, the one notification let through while the person writes — reads nothing and starts on the substance, and so does a notification landing in an empty conversation
- The exchanges come through the door the interest notification shares (`shared/conversation_opening.read_opening_exchanges`): read only once the message is about to be written, after the SMS gate, filed as `heartbeat:recent_exchanges` in the person's register; a conversation that could not be read is said to the writer (a few neutral words), never shown as empty. The generation log carries the facts (`exchanges_shown`, `conversation_unreadable`), never the words

### The work (ADR-431, `HEARTBEAT_WORK_ENABLED`, off by default)

With the work on, a decision that notifies hands its subject to a loop before anyone is told: the person receives the result of the work, never an offer to do it.

- **The decision knows a work follows.** It is asked with `heartbeat_decision_work_prompt.txt` (the same triggering rules; every offer becomes a brief in `reason`, the draft is the fact as it stands) and `heartbeat_decision_work_user_prompt.txt`, which adds LOOKED INTO RECENTLY: the subjects a work found nothing worth telling about within `HEARTBEAT_WORKED_MEMORY_HOURS` (`heartbeat/worked_memory.py`, Redis family `heartbeat:worked`), so a pass every half hour does not work them again. Off, the decision is asked with today's two files, unchanged.
- **The next days of the agenda.** `read_calendar_events(..., ahead_days=HEARTBEAT_WORK_AHEAD_DAYS)` reads them in the SAME one request (ADR-414); the events beyond the usual reach are marked `ahead`, shown apart under COMING UP « to prepare for, never to announce as imminent » (`context_prompt._section_calendar_events`), never a departure target (`departure.fetch_departure_advice`).
- **The loop** (`heartbeat/work.py` → `domains/shared/proactive_work.py` → `agents/services/proactive_work.py`). The heartbeat builds the request: the subject (reason, draft, sources), what was read (the context, its SMS section left out), the recent notifications, and how the person is written to (personality, language, psyche, portrait, identity, the conversation it lands in). The agents run `ReactSubAgentRunner` on the slot `heartbeat_message` with `heartbeat_work_prompt.txt`, for the person (their context given explicitly), with every reading tool of their catalogue (`build_turn_catalogue(read_only=True)`) but the SMS carriers (`sms/schemas.SMS_EVIDENCE_TOOLS`), deferred where the slot's model defers them (`tools/react_runner_deferral.py`; groups announced for Anthropic), else ranked by relevance under the slot's eager ceiling. Rounds: `HEARTBEAT_WORK_MAX_ROUNDS`; clock: `run_bound_seconds(HEARTBEAT_WORK_TIMEOUT_SECONDS, "heartbeat_message")`.
- **What the code holds.** No tool that acts, no third-party tool; an address opens only when it stands, as written, in what the loop was given or in a tool result, or is that page without its query (`tools/react_runner_provenance.py`, a refused call answered `status="error"`); the account's ceilings asked before each call (`spend_blocked`); the rules repeated inside each tool result (`work_reminder` of `heartbeat_prompt_lines.txt`). The source switches are not applied to the tools: they decide what may interrupt, never what may help (owner rule 2026-12-26).
- **How it ends.** A message (`WorkOutcome.MESSAGE`) is sent as it is (`HeartbeatTarget.prepared_message`; `generate_content` writes nothing again). `<lia_nothing_new/>` (`NOTHING`) is a silence counted `nothing_prepared`, its subject remembered, its spend billed with the decision's. A failure (an error, a declined, cut or empty answer, the clock, a ceiling) tells the fact as it stands, written in one call as before. A departure advice, a pass admitted for it alone and a subject resting on an SMS are never worked.
- **What it costs.** The loop's calls (and a tool's own model calls, on the loop's config) are captured and joined to the decision's counts (`HeartbeatTarget.decision_*`), so every path that bills a heartbeat bills the work; a work cancelled or past its clock bills what it spent itself (`capture_spend_on_failure`). The sweep commits its read transaction before the selection waits (`ProactiveTaskRunner._serve_user`, ADR-304).
- **Proof.** `test_heartbeat_work_simulation.py` runs the whole chain on LangGraph's real loop with a scripted model: a worked message (memories, places, a page read, an address composed by the model refused unopened), nothing worth telling, a provider failure told in one call.

### What became of a decision

Every way out of `HeartbeatProactiveTask.select_target` is one outcome of one
counter, `heartbeat_decisions_total{trigger, outcome}`, so the share of decisions
that notified is a ratio of the same series, by what woke them (`tick`, `push`,
`moment`). The vocabulary is `HeartbeatOutcome` (`heartbeat/schemas.py`):

| Outcome | Who says it | Meaning |
|---------|-------------|---------|
| `notify` | the model | the decision is to notify (delivery is counted by the runner) |
| `nothing_notable`, `low_value`, `already_covered`, `bad_timing` | the model | the ground of a skip, from the closed list `HeartbeatSkipReason` the schema publishes and the prompt states (`skip_reason`) |
| `unspecified` | the code | the model skipped and named no ground the list knows |
| `low_priority_withheld` | the code | the model notified and rated its own notification `low` |
| `background_only_withheld` | the code | the model notified citing nothing but background sources (`BACKGROUND_SOURCE_LABELS`: Focus, Theatre, tonight's picks, the News feed) |
| `withheld_while_writing` | the code | the person was writing to LIA, the pass was admitted for the departure advice alone, and the notification did not cite it |
| `source_withdrawn` | the code | what the decision rested on changed, or was not the model's to use (SMS guard) |
| `no_context`, `inactive` | the code | no model call: nothing to decide on, or an account away for too long |
| `failed` | the code | the decision could not be taken |
| `nothing_prepared` | the work | the decision notified, and its work (§ The work) found nothing worth telling: a silence, counted once, its subject remembered |

A ground outside the list never costs the decision: it is repaired or read as
`none`, like a source label. A decision that could **not** be taken is not a
silence: the task raises `ProactiveSelectionError`, the runner files a failure
(`selection_failed`) instead of « no target », a moment it was serving settles
`decision_failed` rather than `llm_skip` (ADR-281 amendment 2026-12-08), and a
push wake it was serving is counted `error` rather than `ineligible`.
The panel « Heartbeat decisions by outcome (24h) » of dashboard 13 reads the
counter: a ground that grows after a prompt or a model change is the drift to
look at. Every trigger × outcome series is exported at zero when the task
module loads (`export_at_zero`): `increase()` cannot see the increment that
creates a series, so a decision that failed once would otherwise read 0.

### What a notification tells its transport

Every heartbeat push was titled « Proactive notification » and lived a day on
an offline device, whatever it said (measured 2026-12-08). Two facts are now
derived by the code from what the decision cites (`heartbeat/delivery.py`),
never asked of the model:

- **a title by nature**: the most time-critical source the notification cites
  names it (`NATURE_OF_SOURCE`, ordered: departure, agenda, birthday, follow-up,
  mail, message, task, weather, health, « for you »), in six languages
  (`ProactiveMessages._HEARTBEAT_TITLES`). Every source label has a nature and
  every nature a title, or the boot stops (`assert_delivery_registry_complete`,
  run by the registries step — not left to the import, whose first importer is
  the scheduler step that logs a `RuntimeError` and carries on);
- **how long it stays true**: a departure advice until its event starts, a
  calendar notification until the last start it was shown. The app's device
  push does not outlive it (`delivery_payload.push_lifetime(expires_at)`: never
  longer than `FCM_MESSAGE_TTL_SECONDS`, zero once past), and a `high` priority
  asks web push for `Urgency: high`. ntfy and Telegram are not given the
  expiry: what they show follows their own rules. What was archived in the
  chat stays.

The traits travel as `ProactiveTaskResult.delivery` → runner → dispatcher →
`FCMNotificationService.send_to_user` → `build_message`, each hand pinned by a
test (`tests/unit/infrastructure/proactive/test_delivery_traits_reach_the_push.py`).

## Anticipated moments (ADR-281)

A THIRD way a decision starts, beside the tick and the push wake — and the one
that answers an **instant** rather than an event or a schedule. A
`proactive_moments` row is one instant for one account: a kind, a source
reference, a due time. Three kinds, each an instant the periodic tick
structurally cannot see — its calendar window starts at `now` and looks FORWARD,
and a tick draws a random batch rather than targeting a person:

| Kind | The instant | Due | Worth saying until |
|---|---|---|---|
| `event_followup` | an important meeting has ended | its end + `MOMENTS_EVENT_FOLLOWUP_DELAY_MINUTES` | + `MOMENTS_EVENT_FOLLOWUP_WINDOW_MINUTES` |
| `invitation_pending` (2026-12-12) | an invitation the person has not answered nears its start | its start − `MOMENTS_INVITATION_LEAD_HOURS` | its start − `MOMENTS_INVITATION_MIN_NOTICE_MINUTES` |
| `absence_return` (2026-12-12) | the first day back after a period of `MOMENTS_ABSENCE_MIN_DAYS` calendar days or more | that day's local midnight | + `MOMENTS_ABSENCE_RETURN_WINDOW_HOURS` |

An unanswered invitation is read through the one door every provider's answer
goes through (`own_answer`), and the occurrences of a series share ONE identity
(`series:<id>`): a daily meeting nobody answered is raised once. A period away
is filed on its last day, seen while under way; whose absence it is, the
decision judges from its title (its guidance tells it to stay silent otherwise).

**One read per pass.** The three kinds read the same calendars: a pass reads
them ONCE (`moments/detection.DetectionPass`, ADR-414) over the union of their
windows, back `MOMENTS_DETECT_LOOKBACK_MINUTES`, ahead the larger of the chain
gap and the invitation lead. No calendar connected is `SourceNotOpened` (nothing
filed in the register); a read that failed is `CalendarUnreadable`, filed as a
FAILED consultation and not retried by the next kind. The read is filed ONCE per
pass (capability `moment:calendar`), under a collector the sweep opens for the
pass — until 2026-12-12 it opened none, and the register, which keeps only what
a published collector gathers, had never filed a single one of its reads. A
period that REPEATS is a routine, never an absence; a notice that reaches the
invitation lead leaves an empty window and is refused at boot.

The moment sweep (`MOMENTS_SWEEP_INTERVAL_MINUTES`, jittered, its lock TTL tied
to its own interval through `scheduler_lock.ttl_for_interval` — the wake sweep
sizes its lock the same way since 2026-09-11) detects, claims, revalidates and serves. Like a wake it
runs the SAME `HeartbeatProactiveTask` for that account only, under the SAME
`EligibilityChecker` (no daily quota, no probabilistic pacing — ADR-328), and
skips only the learned rhythm: **an instant does not defer** to a window hours away. It is additionally held back
while the person is IN a meeting (`MOMENTS_BUSY_GUARD_ENABLED`), a verdict
cached in Redis — and a cache hit records no consultation, because Redis
answered and the calendar was never opened (ADR-263).

**Detecting is not serving** (ADR-281 amendment 2026-12-12 b). The sweep serves at every
pass, but reads an account's calendar to DETECT at most every
`MOMENTS_DETECT_INTERVAL_MINUTES` (30 by default, never longer than the lookback) and right
after an event it read ends, since a follow-up is filed once its event has ended
(`moments/cadence.py`, a Redis mark per account in the `moments:detected` family). A failed read
leaves no mark and is retried at the next pass; a Redis that cannot answer reads. With the
default 9-22 h window: 26 reads a day per account plus one per event, against 156 before —
and as many register rows. An event created or moved after the last read is seen at the next
one, at most the interval later.

**A gate that passes makes a moment wait, never disappear** (ADR-281 amendment
2026-12-08 b). A refusal time alone lifts — outside the window, the global,
cross-type and activity cooldowns, a meeting in progress — used to settle the
moment `not_eligible`: consumed, though its own window still had hours to run.
The sweep now hands the claim back (`MomentRepository.release`, conditioned on
the owner token) and the next pass asks again, until the row's `not_after`.
`proactive_moments_total{outcome="deferred_<gate>"}` counts the PASSES that
handed a moment back, not moments: it is never added to the other outcomes. A
decision that failed and a spend ceiling still consume the moment.

Waiting costs no read: before re-reading its event, the sweep asks the
checker's own gates (`moment_sweep._gate_that_holds`), and a moment one of
them holds is handed back at once — every pass of a cooldown used to re-read
the calendar, file a consultation, then stand aside. Any other refusal, and a
checker that cannot answer, take the whole path as before.

A moment is **revalidated** before it is served, through one door
(`detection.reread_event`): the event may have been cancelled, deleted,
declined, answered or moved. A fact that no longer holds settles `cancelled` and
is never sent; a re-read that FAILED settles `skipped / revalidation_failed` — a
provider answering 404 or 410 says the event is gone, any other failure says
nothing about the fact. A moment's `due_at` is its event's, the same at every
pass, so a moment cancelled because its event MOVED is armed again when the
detector proposes it at another instant (`MomentRepository.insert_candidates`);
proposed at the same instant it stays closed, and a served, skipped or expired
moment is never filed again.

What the decision sees: `HeartbeatContext.moment` renders a FRESH section
naming what became true, a GUIDANCE line saying how this kind is treated, and
its facts. Headline and guidance are prompt text, one line each in
`prompts/v1/moment_kind_lines.txt`; the registry refuses to boot on a kind that
lacks either. The decision prompt's TIER 1 rule is generic: follow the guidance,
at most two facts, never an evaluation, never combined with another signal. The
audit row persists `trigger = moment`.

Control ships with it: each kind switches off on its own
(`moment_kinds_disabled` on the user), and the whole capability has its
administrator switch (ADR-280).

**Why nothing fired** is the only question an operator asks about this, and it
has a read-only answer: `task moments:preflight` prints, per account with the
heartbeat on, the local hour against their own window, what the calendars really
returned over the pass's window, why each finished meeting was kept or dropped
(chained, already recorded by LIA, declined, score too low), and what each kind
would file. It reads through the same `DetectionPass` as the sweep but not its
path, so it writes nothing and records no consultation. (Until 2026-12-12 it
called the calendar door with a signature it no longer had, and could only
print « unreadable ».)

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
(the LEARNED RHYTHM rule: prefer those windows, never mention that a rhythm was learned).
The missed-routine OFFER the decision used to declare is retired (ADR-375): it
waited for the same request at the same hour. What LIA learns from use is
proposed in the « Proposals » inbox and under a chat answer instead, decided
there in one click — never through a heartbeat notification.

What the decision sees: the aggregator receives the wake payload — the mail
metadata the pre-filter already fetched (used instead of the delta fast-path,
then the anchor is advanced; only the messages still unread in the inbox are
listed, the cap applied after that filter; a draft being saved is never named, and
a message deleted or put away since takes no place, ADR-261 amendments 2026-12-27)
or the changed calendar events (merged into the upcoming ones) — and `HeartbeatContext.wake_trigger` renders a FRESH line at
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

### An answer typed under a notification is a reaction too

Nobody gives a thumb, and three notifications in four end with a question whose
answer is typed in the chat. Before a request the person wrote themselves joins
its discussion, the turn asks what it directly follows
(`conversations/reply_target.latest_visible_message`); a heartbeat notification
standing last keeps the instant (`replied_at`, written once by
`heartbeat/engagement.note_reply`, which never fails the turn). A routine's
instruction and an approval of a pending card are not asked. Both readers of
the instant apply the freshness window (`HEARTBEAT_REPLY_WINDOW_MINUTES`): the
« review your notifications » proposal counts a thumb or an answer inside it as
a reaction (ADR-375 amendment 2026-12-08), and so does the decision.

The discussion is read only WHILE a notification can still be answered: one
leaving opens the window for its own length (`note_replyable`, key family
`heartbeat:replyable`), and a message written outside every window costs no
database read — every message of every person used to cost one. A cache that
cannot say leaves the database to decide. An answer written after the window is
no longer recorded at all, which neither reader ever counted.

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
- `replied_at` (timestamp, nullable — when the person's own next message directly followed the notification in its discussion)
- `trigger` (string: tick/push/moment — what woke the decision; written by `HeartbeatNotificationRepository.create` since 2026-12-08, every earlier row reads `tick` whatever woke it)
- `tokens_in`, `tokens_out` (integer)
- `model_name` (string, nullable)

Index: `ix_heartbeat_notifications_user_created` on (user_id, created_at)

## Infrastructure Modifications

### ProactiveTaskRunner
- `_extract_user_settings()`: Added heartbeat fields
- `_process_user()`: Uses `self.eligibility_checker.interval_minutes` (was hardcoded)
- `_dispatch_notification()`: Added `push_enabled` parameter (generic convention: `getattr(user, f"{task_type}_push_enabled", True)`) — superseded: the per-event grid decides the channels since ADR-406

### EligibilityChecker (v1.7.1)
- Added `default_start_hour`, `default_end_hour`, `default_min_per_day`, `default_max_per_day` constructor parameters to support task-specific fallback values instead of hardcoded heartbeat defaults
- All `getattr(user, field, HARDCODED)` calls now use `self.default_*` attributes
- `heartbeat_notification.py` and `interest_notification.py` pass the correct constants from `constants.py`

### NotificationDispatcher
- `dispatch()`: Added `push_enabled: bool = True` parameter
- When `push_enabled=False`: skips FCM and channel push, only archives + SSE (since ADR-406 a ceiling the person's per-event grid narrows further)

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
| `domains/heartbeat/calendar_context.py` | The pass's one calendar read (decision and departure question), window, event time |
| `domains/heartbeat/departure.py` | Departure plan, window, told mark, `departure_due` |
| `domains/heartbeat/delivery.py` | Nature, title and push lifetime of a notification |
| `domains/heartbeat/opening.py` | What a notification opens from: the gate (urgent or not), the reading, the section |
| `domains/heartbeat/engagement.py` | Reactions; the reply window and the reply mark |
| `domains/heartbeat/quiet_band.py`, `event_times.py`, `prompt_lines.py` | Reading through the pause; event instants; one-line prompt scaffolds |
| `infrastructure/proactive/admission.py` | The one exemption from the activity cooldown, declared by a task |
| `infrastructure/proactive/runner_stats.py` | The runner's tally and the reasons sweeps read |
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
