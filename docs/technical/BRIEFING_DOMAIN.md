# Today Briefing — Technical Documentation

> **Bounded context** : `apps/api/src/domains/briefing/`
> **Endpoints** : `GET /api/v1/briefing/cards`, `GET /api/v1/briefing/synthesis`, `POST /api/v1/briefing/refresh`
> **Frontend** : `apps/web/src/components/dashboard/`
> **ADR** : [ADR-077 — Today Briefing as a Standalone Bounded Context](../architecture/ADR-077-Today-Briefing-Domain.md)

---

## Overview

The Today briefing turns the dashboard home page into a **daily ritual**: an LLM-generated greeting + contextual synthesis above a 10-card grid (weather, agenda, unread mails, upcoming birthdays from the active contacts provider (Google, Apple or Microsoft — ADR-077 amendment 2026-11-07), active reminders, health metrics, the « For you » card — open loops + automations digest, ADR-139/140 —, pending/overdue tasks of every list of the active tasks provider, the latest modified Drive documents, and the workboard — what on the person's board needs them, ADR-276).

Architecture in one line: **lecture pure, asyncio.gather parallel, per-section Redis cache, two lightweight LLM calls** (greeting + synthesis), no LangGraph, no DB model, no scheduler.

---

## Backend layout

```
apps/api/src/domains/briefing/
├── __init__.py          Exposes only the router for FastAPI wiring
├── constants.py         TTLs, internal limits, error codes, prompt names
├── exceptions.py        ConnectorNotConfiguredError, ConnectorAccessError
├── schemas.py           Pydantic v2 models (CardStatus, *Data, BriefingResponse)
├── companion.py         Minimal, fresh weather projection and kept sun for the expressive avatar
├── formatters.py        Pure functions: raw API/DB → UI strings
├── fetchers.py          One async fetcher per source (testable in isolation)
├── workboard_card.py    The Workboard card's fetcher (ADR-276), a local read
├── llm.py               generate_greeting() + generate_synthesis() + token tracking
├── service.py           BriefingService — orchestrator
└── router.py            GET /briefing/cards + GET /briefing/synthesis + POST /briefing/refresh
```

> **Per-widget content limits are env-configurable.** The item caps and scope
> windows (agenda items + lookahead, mails/birthdays/reminders caps, birthdays
> horizon, health window, weather forecast days) are exposed via `BriefingSettings`
> (`BRIEFING_*` env vars). Their defaults live in `src/core/constants.py`
> (`BRIEFING_*_DEFAULT`) — not in the domain `constants.py` — so `src/core/config`
> can import them without triggering a config↔domain circular import. Read them at
> runtime through `settings.briefing_*`, never the constants directly.

### Passive companion context

`GET /api/v1/briefing/companion-context` returns the authenticated account's
timezone and an optional current-weather snapshot: the NEWER of two reads, never a
fetch (`companion.read_present_weather`). One is the weather card's cache
(`BriefingService.read_cached_weather`); the other is the newest observation any other
read of the person's place left — the heartbeat, the proactive discussions, the weather
routines, the chat's own-place weather — through ONE door,
[`connectors/companion_weather`](../../apps/api/src/domains/connectors/companion_weather.py)
(`publish_companion_weather`, guarded by `test_companion_weather_readers_guard.py`), which
keeps only a newer observation (a script on the Redis server), for as long as it is the
present (`PRESENT_WEATHER_FRESH_SECONDS`), and says it on the person's channel
(`companion_weather`) so an open page reads it at once. A hidden weather card hides both.
A failed, future-dated, expired or malformed card produces no weather; an observation is
never dated after the read that made it (a later or unreadable provider instant is read as
the read's own), and one that holds an impossible value is refused. Both sides apply one
rule of what is still the present (`is_present`), and the projection strips
location/description/forecast fields. Cache absence or Redis failure returns
`weather: null`; visiting the chat cannot incur a weather-provider request. The avatar's
ephemeral frontend lifecycle and animation priorities are documented in
[ADR-294](../architecture/ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md).

The answer also carries `sun`: the days of sunrise and sunset at the person's place the
face's night follows (ADR-294, follow-up of 2026-12-11) — the day that set within the last
day, the one whose light is under way or next, and the next, at most
`COMPANION_SUN_SHOWN_DAYS`. Never a fetch either: every read of the provider's days at the
person's own place (the card, the weather page, the agenda's days, the chat's own-place
weather and forecast) offers them through ONE door,
[`connectors/companion_sun`](../../apps/api/src/domains/connectors/companion_sun.py)
(`publish_companion_sun`, held by the same guard), the sun BEFORE the weather so the
weather's signal brings an open page both. They are kept, newer read first, until a day has
passed since the last kept sunset (one read of ten days covers ten nights). A hidden weather
card hides the weather, never the sun: the face's night is no condition it plays. No kept
sun returns `sun: []`, and the face keeps the account clock's civil bands. The world's
`GET /api/v1/world/environment` carries the same sun.

| Env var | Default | Bounds | Effect |
|---------|---------|--------|--------|
| `BRIEFING_MAX_AGENDA_ITEMS` | 10 | 1–50 | Max events on the agenda card (within the lookahead window) |
| `BRIEFING_AGENDA_LOOKAHEAD_HOURS` | 24 | 1–168 | Forward window (h) scanned for agenda events |
| `BRIEFING_MAX_MAILS_ITEMS` | [source default](../../apps/api/src/core/constants.py) | 1–50 | Max emails on the mails card |
| `BRIEFING_MAX_SMS_ITEMS` | [source default](../../apps/api/src/core/constants.py) | 1–50 | Latest retained SMS previews on the personal card; separate from consent-gated model evidence |
| `BRIEFING_MAX_BIRTHDAYS_ITEMS` | 5 | 1–50 | Max upcoming birthdays |
| `BRIEFING_MAX_BIRTHDAYS_HORIZON_DAYS` | 14 | 1–365 | Forward window (days) for upcoming birthdays |
| `BRIEFING_MAX_REMINDERS_ITEMS` | 5 | 1–50 | Max pending reminders |
| `BRIEFING_MAX_TASKS_ITEMS` | [source default](../../apps/api/src/core/constants.py) | 1–20 | Max OVERDUE tasks on the tasks card; what is due today or within the horizon is never cut, the late ones left out are counted |
| `BRIEFING_TASKS_HORIZON_DAYS` | [source default](../../apps/api/src/core/constants.py) | 1–30 | Tasks card window: overdue, today and the next N days, on the person's days |
| `BRIEFING_HEALTH_WINDOW_DAYS` | 14 | 1–90 | Rolling window (days) for the health card averages |
| `BRIEFING_WEATHER_DAILY_FORECAST_DAYS` | 5 | 1–5 | Forecast days on the weather card (its daily strip has five columns) |
| `BRIEFING_MAX_WORKBOARD_ITEMS` | 3 | 1–10 | Tickets waiting on the person listed on the workboard card, beside its exact counts |

### Per-section TTL strategy

| Section     | TTL    | Justification                                     |
|-------------|--------|---------------------------------------------------|
| Weather     | 1 h    | Slow variations, free-tier API friendly           |
| Agenda      | 10 min | Occasional event edits                            |
| Mails       | 5 min  | Important but Gmail-quota friendly                |
| Birthdays   | local midnight, capped at 24 h | `days_until` is pre-computed, so day N's "in 1 day" must not survive into day N+1 |
| Reminders   | 1 min  | The CARD is always live (the plan forces it); the TTL exists so the section is WRITTEN and therefore readable by the cache-only readers |
| Health      | 15 min | Aligned with iPhone Shortcuts ingest cadence      |
| Workboard   | 1 min  | Always live like the reminders (a ticket answered a moment ago must stop reading « waits on you »); the TTL only makes the section readable by the cache-only readers |

**Every section has a TTL above zero, and that is a rule rather than a
coincidence** (ADR-271): a section that is never written is invisible to every
cache-only reader, and freshness is decided by whether the cache HOLDS each
visible section. `reminders` sat at `0` and was therefore missing from the
bundle the synthesis reads — the reminders branch of `_summarize_cards_for_llm`
existed but no ordinary page load could reach it.

Cache keys: `briefing:v2:{user_id}:{language}:{section}`, and the long-TTL
side key `briefing:v2:lastgood:{user_id}:{language}:{section}`. **Both are built
in exactly one place**, `briefing/cache_keys.py` — the push invalidation in
`push_channels/` deletes the very same keys, and a second hand-written builder
there is how it silently stopped matching for the length of one commit
(`redis.delete` on an absent key succeeds and returns 0). A caller that knows a
source changed but not the reader's language asks for
`section_keys_every_language`. **The language is part of the key** because agenda times, mail dates, reminder wordings and
document timestamps are pre-formatted server-side; keyed on the account alone,
the cache served the previous language until each TTL elapsed. The family
prefixes are unchanged, so both keep the scopes they declare in
`infrastructure/cache/key_families.py` (ADR-260). Defensive: any Redis error
degrades gracefully to a live fetch.

### Status mapping

Each section yields a `CardSection` with one of four statuses:

| Status            | Trigger                                              | Frontend rendering                  |
|-------------------|------------------------------------------------------|-------------------------------------|
| `ok`              | Fetcher returned a non-empty payload                 | Normal display                      |
| `empty`           | Fetcher returned an empty list                       | Positive empty state ("Inbox propre 🎉"); on a phone (one column) the card shrinks to its title and that sentence |
| `error`           | `ConnectorAccessError` or unexpected exception       | Message + CTA mapped from `error_code` |
| `not_configured`  | `ConnectorNotConfiguredError`                        | Card entirely hidden (`return null`)|

`error_code` is a stable identifier (see `constants.py`) used by the frontend to choose the correct localized CTA — `connector_oauth_expired` → "Reconnect", `connector_network` → "Retry", etc. A `not_configured` section carries `connector_not_configured`, except a weather card whose provider is there and whose ADDRESS is not: `LocationNotConfiguredError` says `location_not_configured`, and the setup line sends the person to their location settings rather than to the connectors (since ADR-307 the weather has a provider of its own on every instance that keeps its platform key).

### LLM tracking

Both LLM calls go through `track_proactive_tokens(task_type="briefing", ...)`. Tokens land in the existing `message_token_summary` and `user_statistics` tables, so the briefing's cost is visible in the same dashboards as heartbeat / interest tokens. Cached input tokens are subtracted from `input_tokens` before tracking — aligned with `TokenAccumulator.add_from_usage_metadata` — so the cost calculation does not double-charge cached tokens.

In addition to the analytics persistence, `_invoke_and_track` returns a `(text, LLMUsage | None)` tuple. `LLMUsage` carries `tokens_in`, `tokens_out`, `tokens_cache`, `cost_eur` (computed via the in-memory pricing cache), and `model_name`. Both `generate_greeting` and `generate_synthesis` propagate this object up to the service, which attaches it to `TextSection.usage` so the frontend can surface real consumption next to the timestamp (see `<LLMUsageBadge>`).

The synthesis is **skipped** (returns `(None, None)`) when fewer than `BRIEFING_SYNTHESIS_MIN_CARDS_WITH_DATA` (=2) cards have OK data — avoids forcing the LLM to write meaningful content from a near-empty dashboard.

### Greeting fallback

`generate_greeting` always returns a `(text, usage)` tuple where `text` is non-empty. If the LLM call fails for any reason, a static localized greeting is returned (`Bonjour Jean.`, `Good morning, Jean.`, etc.) with `usage=None` (no LLM call was made), so the page always renders without a misleading token / cost badge.

---

## API contract

The dashboard load is split into **two non-blocking GET endpoints** — fast cards first, slow LLM-bound synthesis afterwards. A third POST endpoint covers user-triggered refresh.

### `GET /api/v1/briefing/cards`

Returns the 9-card bundle. **No LLM call** — fetchers run in parallel via `asyncio.gather` and the response returns as soon as every section has been fetched (or recovered from Redis cache).

**Response (200)** — `CardsResponse`:

```json
{
  "cards": {
    "weather":   { "status": "ok", "data": {...}, "generated_at": "...", "error_code": null, "error_message": null },
    "agenda":    { "status": "ok", "data": {...}, ... },
    "mails":     { "status": "empty", "data": null, ... },
    "birthdays": { "status": "ok", "data": {...}, ... },
    "reminders": { "status": "empty", "data": null, ... },
    "health":    { "status": "not_configured", "data": null, "error_code": "connector_not_configured", ... }
  }
}
```

### `GET /api/v1/briefing/preferences` / `PUT /api/v1/briefing/preferences`

Per-user grid preferences (UXR B4, v1.25.16) stored in the nullable JSONB
column `users.briefing_preferences` (`{hidden: [...], order: [...]}` — writes
are full NEW-dict replacements per the JSONB rule). The GET returns the
**sanitized** view: unknown stored names are filtered and the order is
completed with every missing section in the historical display order, so a
NULL column (or a future section) never reshuffles the grid. The PUT is
**strict** (unknown or duplicated section names → 422).

A NULL column means every card visible: it is the column of an account created
before 2026-10-22 whose grid was never saved. A brand-new account (an e-mail
registration, a first Google sign-in or the installer's first account — the
one declaration `auth/new_account_columns.py`) is instead created with every card but the weather in `hidden`
(`NEW_ACCOUNT_VISIBLE_SECTIONS`, `preferences.new_account_briefing_preferences`,
owner decision 2026-10-22): on an instance serving Google Weather (ADR-307) the
weather needs nothing but an address, which the starter checklist asks for
first, and the person switches the other cards on in the grid settings. A
deployment without the platform key — the public demonstrator, where nobody
can link a provider either — could never draw the weather card, and a grid
holding it alone would be empty: a new account there starts with every card
(`keyless_ceiling_reason`, the deployment half of the keyless predicate), and
the checklist leaves the address out (`/config.features.home_address_enabled`).
A card added by a later release is in nobody's `hidden`, so it shows on every
account alike.

A hidden section short-circuits inside `_section()` **before any fetch or
cache IO** and returns a `status: "hidden"` placeholder — the economy is
server-side, not just cosmetic. Force-refreshing a hidden section is a 400
with the stable code `section_hidden`; `refresh all` silently keeps hidden
sections hidden. `RefreshSectionLiteral` covers all 9 sections + `all`
(completeness pinned by `tests/unit/domains/briefing/test_preferences.py`).

### `GET /api/v1/briefing/synthesis`

Returns the LLM greeting + synthesis. Reads the cards from Redis cache (populated by `/cards` moments before, in normal usage).

**Response (200)** — `SynthesisResponse`:

```json
{
  "greeting": {
    "text": "Bonjour Jean — prêt pour ce lundi pluvieux ?",
    "generated_at": "2026-04-22T08:14:00Z",
    "usage": {
      "tokens_in": 142,
      "tokens_out": 18,
      "tokens_cache": 0,
      "cost_eur": 0.0000412,
      "model_name": "gpt-4.1-nano"
    }
  },
  "synthesis": {
    "text": "Journée dense : 3 rdv dont Marc à 14h. Pluie vers 16h, parapluie. Pauline 🎂 vendredi.",
    "generated_at": "2026-04-22T08:14:00Z",
    "usage": {
      "tokens_in": 487,
      "tokens_out": 64,
      "tokens_cache": 64,
      "cost_eur": 0.0001824,
      "model_name": "gpt-4.1-nano"
    }
  }
}
```

`synthesis` is `null` when fewer than `BRIEFING_SYNTHESIS_MIN_CARDS_WITH_DATA` (=2) cards have OK data, or when the LLM call itself fails. The frontend renders an i18n fallback line — see "Synthesis fallback" below.

The `usage` field is `null` when no LLM call was made (fallback greeting, skipped synthesis). The frontend only renders the inline `<LLMUsageBadge>` when `usage` is present.

> **Note on `DailyForecastItem`** — the `weekday_short` field shipped before 1.18.0 has been removed. The frontend now derives the localized weekday label from `date_iso` via `Intl.DateTimeFormat` (locale-aware), avoiding the C-locale label that the backend produced.

> **Where the daily strip comes from** (spec 2026-10-21 W1b) — a provider that serves its own daily
> summaries declares it (`native_daily_summaries`, Google Weather): the card then reads 24 hours of
> slots for its alert, its header range and the next hours' precipitation (one hourly page), plus ONE
> `forecast/days:lookup` request for the strip — 3 Google Weather requests per live read instead of
> 6 (5 hourly pages before). The strip's low and high are then the provider's own for its local date,
> whose day runs from 07:00 to 07:00 the next day: the low is usually the night that follows the date
> (measured 2026-10-29 at Greenwich: highs equal to the slot aggregation's on 5 days of 5, lows 0 to
> 1.6 °C lower), its icon the most severe of the day's and the night's conditions, as the slot
> aggregation picks it. Google Weather is the instance's only weather source since OpenWeatherMap
> was retired (2026-11-20).

#### One page load is one act of reading (ADR-271)

`/cards` and `/synthesis` are called in parallel by the frontend (`useBriefing`
fires both via `useApiQuery`), and both need the bundle. Each used to obtain it
on its own, so a page load opened the same person's sources **twice within the
same second** — measured on the running instance: two builds 23 ms apart,
`duration_ms=1108` each, with `weather_current_retrieved`,
`calendar_events_listed`, `drive_search_completed` and `treatments_recorded`
all appearing exactly twice. Over seven days: 151 builds, **44 of them
duplicates, 39 % of page loads paying double** — and **44 of 44** concurrent
with a `/cards` build.

Two changes end it, and only the first carries the volume.

**The gathering is coalesced.** `build_cards` runs `_gather_cards` through
`infrastructure/utils/single_flight.py`: whoever asks first builds, whoever asks
while it runs is handed the same object. The key is the whole identity —
account, language, timezone, hidden sections, forced sections — so a forced
refresh never joins an unforced build (joining would silently ignore the force).
It is not a cache: a finished build is never handed to a later request.

Two consequences worth naming:

- **Both responses describe the same bundle.** Independent fetches could
  disagree — the card saying one unread while the synthesis described two, which
  is a claim the reader cannot reconcile (ADR-185).
- **The effect register stops double-counting.** The shared task runs in the
  context of the caller that started it, so consultations land in that caller's
  live list; a joining caller collects nothing and files no decision. One act,
  one set of rows, with no register code involved.

**`/synthesis` decides on coverage, not richness.** The question is "has this
bundle been built?", never "does it hold anything interesting?" — the second
cannot tell a cold cache from a legitimately quiet day, and it was answered by a
SECOND implementation of a threshold `generate_synthesis` already owned (six
sections here, nine there, against the same constant).

```python
cards, missing = await self._read_cached_bundle()
if missing:                      # a visible section the cache has no entry for
    cards = await self.build_cards()   # joins the build /cards is running
```

`build_text(cards=...)` still accepts a pre-built bundle to bypass the cache read
entirely, used by `build_today` (the `/refresh` path).

The known limits are stated in ADR-271: coalescing is in-process (one uvicorn
process today), a failing connector costs one extra build when `/synthesis` runs
with no concurrent `/cards`, and a language change costs one build.

### `POST /api/v1/briefing/refresh`

Force-refresh selected sections (bypasses cache). Greeting + synthesis are always regenerated for consistency.

**Request body** — `RefreshRequest`:

```json
{ "sections": ["weather"] }
```

Or `["all"]` to bypass every cache.

**Response (200)** — `BriefingResponse` (cards + greeting + synthesis bundled in one payload — convenient for atomic UI swaps after a user-triggered refresh).

### `GET /api/v1/briefing/weather/days`

The provider's days at the person's place, alone, for a screen that draws them beside its own
days: the Tools calendar (2026-11-26, ADR-369 amendment). **No LLM call**, and nothing else billed
beside one `days:lookup`, which the `weather:days` cache every account at the place shares usually
answers: no current conditions, hours or official warnings, and the place's name read from the
geocoding cache only (`connectors/geocoding.cached_city_name`). The days are the weather page's own
projection (`weather_page.build_weather_days`). The reading is the page's act under the route
`weather_days` (`weather_page_service.read_weather_days`): billed to the person, recorded as a read
of the briefing's weather source, filed in the decision register; a refusal is said by its status.
The route authenticates without holding a request session across the provider call (ADR-304).

**Response (200)** — `WeatherDaysResponse`: `status`, `error_code`, `generated_at`, and `data` =
`{ place: { name, source }, days: WeatherPageDay[] }`, each day dated on the place's calendar.

Every weather reader (the card, the page, its warnings, a weather routine's check, these days) opens
ONE door, `weather_fetchers._open_weather`, which reads the person's place through
`UserLocationService.get_effective_location`: a fresh shared position away from home, else the home
address, no home required (2026-11-26; the proactive cascade, which requires a home, serves the
heartbeat, interests and discussions).

Every weather reading carries what its act cost (`WeatherReading.cost`, `domains/shared/run_cost.
RunCost`: the chat meter's five figures, read from the act's own tracker; a cached answer bills no
request; a cost that cannot be read leaves the reading whole). The weather page closes on that
line, as a chat answer does, and the feed's weather cards show it (owner rule ADR-272, 2026-12-14).

The weather page reads where the browser is while its geolocation is on in LIA (ADR-219
amendment 2026-12-14): the position goes with the read (`?lat=&lon=`, rounded to two decimals),
for that read alone, never stored; the place says `live`. An opening reads once: the read waits
for the geolocation's start-up (`useGeolocation().initialized`), which ends on the browser's
answer and never reopens, so a retry of the hook neither hides the reading nor reads it again;
the read then follows the rounded point. Otherwise, with no home, the place is
the position the browser shares under « Remember my last position » (`use_last_known_location`),
sent at most every 30 minutes and fresh for `last_known_location_ttl_hours`. Back after that
freshness lapsed, the page reads before the browser sends the new one: a page that found no
place reads again once it lands (`useLastKnownLocationSync` announces `locations`), a page
showing a reading is not read again for a position sent (2026-12-14).

### Synthesis fallback (frontend)

When `text.synthesis === null` after the synthesis query has resolved, `<TodayBriefing>` renders a discreet single-line fallback instead of leaving the slot empty:

```tsx
{text ? (
  text.synthesis ? <BriefingSynthesis synthesis={text.synthesis} />
                 : <p role="status" className="px-1 text-sm italic text-muted-foreground">
                     {t('dashboard.briefing.synthesis_unavailable')}
                   </p>
) : (textLoading ? <SynthesisSkeleton /> : null)}
```

The i18n key `dashboard.briefing.synthesis_unavailable` is provided in all 6 supported locales (en, fr, de, es, it, zh).

---

## The progressive dashboard

The web draws the dashboard as ONE act per page load (spec 2026-10-21 §5.8, ADR-271 amendment
2026-10-28). Measured before it: the fast cards waited for the slowest source (p95 4.4 s), and the
text for all of them.

| Route | Reads | Returns |
|---|---|---|
| `GET /briefing/cards/initial` | Hidden sections as placeholders; reminders, workboard and SMS live (local reads); a cache-eligible section from its cache, else `pending` — never a slow source | `cards`, `pending`, `windows`, `act`, `act_expires_at`, `section_concurrency` |
| `GET /briefing/sections/{name}?act=` | Exactly that section, under a section-level claim shared by the workers | `CardSection` |
| `POST /briefing/text` `{act, force}` | Caches and recent failures only (the SMS previews, a local read, are read live); a section nobody read is unavailable | greeting, synthesis, `reused`, `state` (`ready`, `uncertain`, `sms_stale`) |
| `POST /briefing/sections/{name}/refresh` | That section, forced | `CardSection`; the text is not regenerated by itself |

**The act.** The token (`act_token.py`) signs the act id, the account, the context — language,
timezone, local day, hidden set — and an expiry (`BRIEFING_ACT_TOKEN_TTL_SECONDS`). Every request of
the act files its consultations, and every section read its spend, under the act's run id, and the
act's decision once (`act_decision.py`, `record_decision_once`). The text's two model calls are
billed as before the act existed — each on a run of its own (`track_proactive_tokens`), counted
and attributed to the person — so the act's run carries the sections' spend, not the text's. An expired act, or one whose context changed (a section
asked after local midnight would mix two days), answers `409 {"code": "briefing_context_changed"}`
and the client starts a new load; a token for another account, or an unreadable one, is never
honoured — the request runs as a fresh act of the caller.

**The text** (`text_cache.py`, `progressive.py`) is generated once per distinct input: the projected
sections and their statuses, the windows, the slot's effective configuration, the prompt versions,
the local hour, what the prompts read of the person (display name, LIA's personality, the user model
block — `person_inputs_digest`) and, when SMS fed the prompts, the SMS witness. It is kept for
`BRIEFING_TEXT_CACHE_TTL_SECONDS` — only when the model wrote it (a written fallback stands for a
failure or a refusal; `0` keeps, reads and waits for nothing: each request generates its own) — and
generated under a lease the workers share. The text reads the page the person sees: the first
response keeps the sections it served for the act's lifetime (`act_snapshot.py`, key
`briefing:v2:act:{user}:{act}`), and a section the cache let go before the text was asked for is read
from that copy rather than as « not configured » (a section re-read since keeps its newer payload; SMS
reads its own witness). A lost lease answers
`uncertain` and relaunches nothing; a waiter whose holder left without a text answers `uncertain`
too; an SMS that changed during the generation answers `sms_stale` and the text is not kept.

**The client** (`useBriefing` → `useBriefingProgressive`) reads the pending sections at most
`section_concurrency` at a time (`BRIEFING_SECTION_CONCURRENCY`, so a browser on HTTP/1.1 never
queues the page behind its SSE stream), draws a pending card as a skeleton of its geometry with ONE
loading announcement for the page (never the setup hint), asks for the text once every section
settled, re-reads every changed card — a push or an explicit refresh — on its own route while an
act serves the page (the bundle route would also re-read, live, a section still pending on its own
request: one paid read bought twice; it remains the route of a page whose first load failed),
starts a new act on a 409 (bounded per lifetime), and keeps the SMS barrier, the queued
invalidations and the double-press guard. The four routes
authenticate on a session of their own, closed before the route (ADR-304 amendment 2026-10-28).

---

## Reading the cache without fetching (ADR-199)

`BriefingService.read_cached_cards()` is **public**: "what we already know, at
no cost" is a capability of this domain rather than a detail. Without it a
caller would either reach into the Redis keys itself or call `build_cards` and
wake every connector.

Its one consumer today is the empty chat's grounded suggestions
(`domains/chat/suggestions.py`). The chat page deliberately knows nothing about
the account's connectors — offering "show my last emails" to someone with no
mail connector turns the very first interaction into a failure — so a
suggestion is produced only where the briefing has ALREADY computed the
evidence. Sections without a cache entry come back as `NOT_CONFIGURED`
placeholders, and the builder treats them as "no evidence": a cold cache yields
an empty list, which is the ordinary cold-start case, not a degraded one.

`CardStatus.OK` is required on purpose. `ERROR` means the connector failed —
an absence of knowledge, not a fact — and `HIDDEN` means the reader removed
that card, which a suggestion must not override.

**One source is read LIVE, and only one.** Measured on a real account
(2026-08-03): `agenda` and `mails` were `NOT_CONFIGURED` — no connector — and
`for_you` `EMPTY`, so the rail could never be anything but generic. The three
cache-backed sources are exactly the ones a connector-less account cannot fill.
Reminders close that gap without costing anything the rule above forbids: they
live in a LOCAL table, `fetch_reminders` is documented as "always succeeds —
does not raise `ConnectorNotConfiguredError`", and the read is rated at < 10 ms.
The card is therefore always fetched live (the build plan forces it). It used
to carry `SECTION_REMINDERS_TTL_SECONDS = 0` as well, so the section was never
WRITTEN either — which is why a cache-only reader could not see the cheapest
source in the system. Since ADR-271 the TTL is 60 s: the card is unchanged, and
the section is finally readable by the synthesis.

## Unconfigured cards (W7)

`BriefingCard` returns `null` on `status === 'not_configured'`, and **seven of
the nine** sections can reach that status: weather, agenda, mails, birthdays,
health, tasks and documents each raise `ConnectorNotConfiguredError` when their
source is missing. Only `reminders` and `for_you` always resolve — and both are
empty on a new account.

The first screen after signing up therefore showed two empty cards and seven
invisible holes: no card, no message, no path to the settings. The existing
fallback in `TodayBriefing` only covers the case where the user **hid** every
card, which is a different situation.

`unconfiguredCards()` (`lib/briefing-setup.ts`) answers, purely: among the
sections the user actually displays, which ones report a missing configuration,
and where each is configured (`SECTION_SETTINGS_TARGET`, verified against the
fetchers one raise site at a time — a weather card reporting
`location_not_configured` goes to the location settings instead). Hidden cards
are excluded — asking someone to connect a card they chose to hide is noise,
not help.

`BriefingSetupHint` renders one discreet line, each card name linking to its
settings section. Never seven promotional cards: on mobile the grid is already
the whole screen.

The workboard card is `not_configured` for one reason only: the INSTANCE
switched the workboard off (`PlatformCapability.WORKBOARD`, read at call time
by `fetch_workboard`, ADR-280). Nothing the person can configure, so it is
listed in `INSTANCE_GATED_SECTIONS` and the hint never names it.

## The workboard card

`fetch_workboard` reads the person's board through the workboard's own
statements (`workboard/summary_queries.read_attention`: the visibility
predicate, the board filters and the « needs me » set), so the card, the board
and the notifications hub cannot disagree about a figure. Exact aggregates
over OPEN tickets (ADR-185) — held by the person (« my tickets », first: never a
ticket LIA or a peer holds, late or not — owner request 2026-10-21), held by LIA,
held by peers, late, open — each a link into the board narrowed to the very set
it counts (`?assignee=me&status=…`, `?assignee=lia&status=…`,
`?assignee=peer&status=…`, `?overdue=1`, the open columns); each holder count
uses the board’s existing assignee filter, independently of the others. Older
cached bundles without an aggregate omit its tile rather than display an
invented zero. Then the first two tickets of each set, each a link to
`/dashboard/workboard/<id>`; a bundle without grouped previews lists none. The
« needs me » set (waiting on the person, or late on their board) keeps its
count — the « nothing waits » line — and stays the notifications hub's.
A board with no open ticket is the empty state; an open board that needs
nothing says so in one line. Its consultation reads as the `ticket` domain, as
the heartbeat's reading of the same board does. The greeting and synthesis do
not read it (`SECTIONS_NOT_SUMMARISED`), so it does not count toward the
synthesis threshold either.

## An unread mail already answered (2026-11-11)

The mails card lists UNREAD mail, and unread is not unanswered: a message answered from a phone's notification stays unread. Each listed mail carries its
[reply state](./MAIL_REPLY_STATE.md) (`MailItem.reply_state`), read through the one door while the mailbox is open, for the listed mails alone. The card marks « answered » and withdraws « reply expected »; the greeting and the synthesis read the state beside the qualification (`prompt_cards._project_mails`), a reading of a moment lapsing by itself on a cached card; the radio's journal leaves an answered mail out. A routine's mail condition has a reader of its own (`awaited_mail.py`: the same page of the inbox, then the last days of every folder, [ADR-322](../architecture/ADR-322-One-Clock-Per-Routine.md)) and tells no state: a watch waits for an arrival.

## The unread figure is the mailbox's (2026-11-15)

The figure above the list was the LENGTH of the list (`briefing_max_mails_items`, one page under
the agents' per-request ceiling), so an inbox holding more read as « 10 unread ». It is now the
mailbox's own count of unread mail in the inbox (`unread_counts(0)`: the inbox and spam roles
alone, no label listed, no folder walked), and absent when the mailbox could not tell
(`MailsData.total_unread_today: int | None`). It is said as the inbox's, never « today's »: the
card's label, the synthesis (`unread_in_inbox`) and the radio's journal alike (ADR-185 amendment
2026-11-15).

## A card's icon opens its section's page (owner, 2026-12-02)

The icon at the head of a card is the door to its section: the weather, News, Media, the
workboard and the health data to their pages, the mails, the agenda, the tasks (their « All »
view) and the documents (the drive's files) to their tool of « Tools », the reminders to theirs
(their settings section where the Tools are off), the SMS to their stable address, which forwards
to « Tools ». The birthdays and « For you » have no page of their own and keep a mark. One table
says it, exhaustive by type (`components/dashboard/card-pages.ts`, read by `BriefingCard` through
its `kind`): a page this instance does not offer now (the header's own verdicts,
`offered-destinations`) is no door, and the card asks nothing of its own — it reads the dashboard
layout's configuration. The link is named for where it leads (« Open the Weather page », as the
mouse's title too) and goes through `DashboardLink`, so the World's embedded dashboard opens it its
own way and says, at the icon's corner, a link that leaves it.

## From the home to the Tools (owner, 2026-11-07)

Where the instance offers the « Tools » (ADR-369), a click on an item opens it in its tool, on
the address that tool already reads (`lib/briefing-tools.ts`, the search's addresses): an event
in the calendar on its day in the account's zone, an unread mail in the inbox, a task in its own
list, a file in Files, the contact whose birthday it is; an SMS keeps its own page. The row is
then a link (`CardItemRow` `href`, through `DashboardLink`, so an embedded dashboard still opens
it its own way). The operator's switch keeps the chat, as does an item cached before its ids
joined it: rows and LIA's acts are then exactly what they were.

What a card carries for that: `AgendaEventItem.calendar_id` (the calendar read, `primary` an
alias the calendar tool resolves to the account's own calendar) and `conference_url` (one reader
for the Tools and the home, `connectors/clients/normalizers/calendar_links.py`);
`TaskItem.list_id` and `list_name`, the task's own list by its REAL id and its name (the card
reads every list, so the ids are the provider's own listing, never an alias such as `@default`);
`BirthdayItem.contact_id`, `email` and
`phone` (ADR-077 amendment). The tasks tool opens a task past the pages it read through
`GET /workbench/tasks/task`, kept at the head of its list (`useKeptTask`, `keepItem`).

The tasks card gathers EVERY list of the tasks provider (owner, 2026-11-10), not the settings'
default one: `fetch_tasks` lists the lists (up to `TASK_LISTS_READ_MAX`) and reads each, page
after page up to `BRIEFING_TASKS_PAGES_MAX` (a reader of a window drains its pages, ADR-185
amendment 2026-11-15), through the walk the Tools' views share (`connectors/clients/task_lists.py`),
a few lists at a time, then orders the whole (overdue first, oldest first). Its scope: open tasks,
late, due today or due within the next `briefing_tasks_horizon_days` days, the undated outside —
decided on the person's DAYS (owner, 2026-12-02, « to anticipate »): each list is asked up to the
start of the day after the window in UTC (`tasks_card.provider_due_max`, more permissive than the
decider whatever the zone) and `tasks_card.in_window` keeps what is due at most that many days
after today; « now + 7 × 24 h » let the seventh day in or out by the hour, and an eighth in west
of Greenwich. The card shows every task of today and of the coming days, and the late ones up to
`briefing_max_tasks_items` (`tasks_card.card_rows`): before, the late ones filled the card's ten
rows first and the week never showed. `TasksData.overdue_count` counts every late task read (it
was counted after the cut), the card says the rest under the late rows (« And N more overdue
tasks », opening the Tools' « Overdue » view where the Tools are offered) and states its window
(`TasksData.horizon_days`). Each row names its list in a badge. A list
that fails leaves the others on the card and `TasksData.partial` says so under the tasks, as it
does for a list cut at its page or an account holding more lists than were read; with nothing
left to show, the failure is the card's — « nothing to do » is never told on a list nobody read
(ADR-303). The readers of this section follow: the synthesis, the radio's tasks due soon (the
section's cache) and the « overdue task » routine (`whole_page=True`, ADR-322), which now waits
on every list.

Each card's « More actions » holds at most five acts, direct ones first — no model, no register
row (ADR-369, D5) — then LIA's, through the chat as before:

| Card | Direct | With LIA |
|---|---|---|
| Agenda | Directions (a map's link, when there is a place) · Join the video call · Remind me | Prepare it |
| Mail | Mark as read · Archive · Watch for a reply | Summarise · Draft a reply |
| Task | Mark as done · Postpone to tomorrow (a task due by today) · Remind me | Help me move forward |
| Document | Download · Send by email · Open on its drive | Summarise · Ask a question |
| Birthday | Write to them · Call (when there is a number) · Remind me | Birthday message |
| SMS | Call the sender · Add to contacts (a sender the address book does not name yet) · Block (the reviewed command, which asks first) · Remind me | — |

The Tools' acts call the Tools' own routes (`cards/useHomeActs.tsx`); one that takes the item off
the card reads the card again (`onInvalidate`), one refused is said and changes nothing. What is
handed to ANOTHER tool (a file to a new message, a sender to the contacts) is offered only where
`GET /workbench`, read once for the home by `HomeToolsProvider`, says that tool is connected.
« Remind me » is the Tools' reminder dialog, on the account's clock. A task whose list could not
be read keeps « done » and « postpone » as LIA's acts.

## Frontend layout

The Media card uses the section's deterministic selection and personal list, with no model
call on the home. Kept films airing in the dated evening are shown first and duplicate
broadcasts are removed from the general picks. Source pictures, synopses, duration and hours
make the choices readable; the shared media clock marks running and finished broadcasts while
keeping rows stable. A programme or cinema film opens its exact record on the Media page, whose
dialog offers the existing actions. Source failures, partial counts and timezone differences
remain explicit. See [Media](MEDIA.md) for the source and navigation contracts.

The News card reads the account's existing localized feed through its native projection.
It publishes exact unread and preparation counts, source health, and links to immutable
article revisions. A hidden card is not queried. Opening or refreshing the card never
collects a publisher or starts a model call, and its content does not enter the briefing
synthesis. News writes invalidate the card after commit; its cache identity includes the
account, language and generation. See [News](NEWS.md) for source, retention and billing
authority.

```
apps/web/src/
├── components/dashboard/
│   ├── TodayBriefing.tsx      Orchestrator — Hero (greeting overlay) + synthesis + card grid
│   ├── HeroLiaCard.tsx        Marketing hero — accepts `greeting` prop and renders the LLM
│   │                          greeting on top of the LIA avatar (replaces the rotating
│   │                          random taglines as of v1.18.1). Falls back to a static localized
│   │                          tagline while the LLM call is in flight; LLMUsageBadge below.
│   ├── BriefingGreeting.tsx   (legacy — exported but no longer mounted by TodayBriefing
│   │                          since v1.18.1; kept as a non-breaking deprecation cushion)
│   ├── BriefingSynthesis.tsx  AI synthesis banner — primary accent + LLMUsageBadge
│   ├── LLMUsageBadge.tsx      Inline tokens + EUR cost badge (used in Hero + Synthesis)
│   ├── BriefingCard.tsx       Generic 4-state card. Per-card refresh icon visible by
│   │                          default on mobile, hover-revealed on `sm+` (touch devices
│   │                          have no hover, so the previous opacity-0 default was
│   │                          invisible there — fixed in v1.18.1). Its `kind` makes the
│   │                          head's icon the door to the section's page (2026-12-02).
│   ├── card-pages.ts          Where each card's icon leads: one entry per section,
│   │                          the header's verdicts on what this instance offers.
│   ├── BriefingSkeleton.tsx   Initial load skeleton (CardsGridSkeleton, SynthesisSkeleton)
│   ├── BriefingError.tsx      Page-level fallback (full payload error)
│   ├── QuickAccessCompact.tsx Help + Settings as ONE compact bar above the dashboard
│   │                          grid: two links (icon, label, subline, chevron), stacked
│   │                          below `sm` and side by side above it. Stacking below `sm`
│   │                          is measured, not stylistic — two segments leave 54-78 px
│   │                          of text width at 320 px, which truncates "Einstellungen"
│   │                          (92 px). ~208 px → ~120 px on a phone, ~104 px → ~60 px
│   │                          on desktop, with no label or subline dropped.
│   ├── UsageStatistics.tsx    Stats block — title typography matches "Mon dashboard"
│   │                          (BarChart3 icon prefix), each StatCard shows the cycle
│   │                          dates AND the lifetime "since DD/MM/YYYY" anchor below
│   │                          the total (from `total_since` on the stats payload).
│   ├── RefreshAllButton.tsx   "Tout rafraîchir" header button
│   └── UpdatedAtBadge.tsx     Relative timestamp + "updated ✨" badge
│   └── cards/                 6 specific cards (Weather, Agenda, Mails, Birthdays,
│                              Reminders, Health) — Health draws each measure on a dial
│                              (`HealthDial`, `lib/health-dial.ts`), the two side by side.
├── hooks/useBriefing.ts       Two parallel useApiQuery calls (cards + synthesis) for
│                              non-blocking progressive rendering
├── types/briefing.ts          Mirror of Pydantic schemas (LLMUsage, TextSection.usage)
└── lib/briefing-utils.ts      computeTimeAgo, resolveErrorCtaKey, parseBirthdayIso
```

### UX behaviour

The weather summary also shows received humidity, pressure and UV measurements;
missing fields remain absent, including on older cached payloads. Its enlarged
opening leaves the hourly heading at the scroll boundary. Health dials keep their
accessible names while removing visible repeated headings. The mail quick action
moves a message to the provider's trash. SMS Reply opens the selected message's
composer through the existing sending-availability gate; the click sends nothing.


- **Initial load**: `<BriefingSkeleton>` shown immediately, replaced by content with `animate-in fade-in 300 ms` + 50 ms stagger between cards.
- **Card refresh**: clicking 🔄 on a card calls `POST /briefing/sections/{section}/refresh`: the backend reads that source again and answers that section alone; the greeting and the synthesis are not rewritten (« Refresh all » does that). Only the targeted card changes.
- **"Updated ✨" badge**: `<BriefingSynthesis>` watches `generated_at` and flashes the badge for 1.5 s when it changes.
- **`prefers-reduced-motion`**: all animations are wrapped in `motion-safe:` so users who disable motion get instant transitions.
- **Dark mode parity**: every color token is OKLCH-based via the LIA design system — no `dark:` overrides needed.

### Card grid (validated order)

```
Météo (0)         Anniversaires (1)   Rappels (2)
Santé (3)         Agenda (4)          Mails (5)
```

Read row-by-row: 3 cols on desktop (`lg:`), 2 cols on tablet (`sm:`), 1 col on mobile.

---

## LLM configuration

The briefing uses a single LLM slot in `LLM_TYPES_REGISTRY`:

```python
"briefing": LLMTypeMetadata(
    llm_type="briefing",
    display_name="Briefing (Greeting + Synthesis)",
    category=CATEGORY_BRIEFING,
    required_capabilities=[],
    power_tier=POWER_TIER_MEDIUM,
)
```

Default config: the slot's entry in `LLM_DEFAULTS` (production's configuration since 2026-12-05). Admin can override via the existing LLM config UI.

Prompts live in `apps/api/src/domains/agents/prompts/v1/`:
- `briefing_greeting_prompt.txt` — single sentence, max 20 words
- `briefing_synthesis_prompt.txt` — 2-3 sentences, max 60 words

Both prompts receive the same template variables: `{user_name}`, `{time_of_day}`, `{day_of_week}`, `{language}`, `{personality_brief}`, `{active_sections}` (compact JSON of the cards data).

---

## Observability

### Prometheus metrics (`metrics_briefing.py`)

| Metric                                    | Labels                                | Use                                |
|-------------------------------------------|---------------------------------------|------------------------------------|
| `briefing_build_duration_seconds`         | `cache_state` (cold/warm/partial)     | E2E latency histogram              |
| `briefing_section_status_total`           | `section`, `status`, `origin`         | Per-source health & cache hit rate |
|                                           | (origin=`hidden` since v1.25.16)      | User-hidden placeholders (zero IO) |
| `briefing_refresh_requests_total`         | `scope` (single/all)                  | User-initiated refresh activity    |
| `briefing_llm_invocations_total`          | `kind` (greeting/synthesis), `outcome`| LLM reliability                    |

`outcome="error"` counts a call that failed and an answer its provider declined, cut or left empty
(ADR-285): the greeting is then the written one, the synthesis is absent, and the payload keeps what
the call cost.

LLM tokens are tracked via `track_proactive_tokens(task_type="briefing")` and surface in the existing `message_token_summary` table.

### Logging

Every build emits a single structured log line:

```
briefing_built  user_id=…  duration_ms=412  cache_state=warm
                synthesis_included=True  sections_status={...}
```

Section failures emit `briefing_section_failed` with the source name and error type. ConnectorAccessErrors emit `briefing_section_access_error` at INFO level (expected, recoverable).

---

## Testing

Unit tests in `apps/api/tests/unit/domains/briefing/`:

- `test_formatters.py` — pure-function coverage of weather/event/email/reminder/birthday/health formatters
- `test_service.py` — `_has_content` truth table, `_section` exception → status mapping, end-to-end `build_today` orchestration with mocked fetchers + LLM

Frontend tests can be added under `apps/web/src/components/dashboard/__tests__/` following the project's vitest pattern.

---

## Adding a new source / card

Adding a new card (e.g. "tasks") follows a 5-step recipe:

1. **Add the section name** to `briefing/constants.py` — `SECTION_TASKS`, added to
   `SECTION_NAMES`, plus a TTL constant that is **strictly above zero** (a
   section that is never written is invisible to every cache-only reader).
2. **Add the data schema** to `briefing/schemas.py` (`TasksData`, ensure it's part of the `SectionPayload` union and `CardsBundle`).
3. **Add a fetcher** to `briefing/fetchers.py` following the existing pattern (raise `ConnectorNotConfiguredError` / `ConnectorAccessError`).
4. **Add a `_SectionPlan`** to `BriefingService._build_plan()` — one declaration,
   read by the gather, the cold/warm verdict and the structured log alike. There
   is nothing else to wire: coverage, coalescing and the synthesis threshold all
   derive from it (a card the prompts do not summarise is declared in
   `SECTIONS_NOT_SUMMARISED`, so it never counts toward that threshold). `test_page_load_single_flight.py` fails if `_build_plan`,
   `SECTION_NAMES` and `CardsBundle` stop agreeing.
5. **Add a frontend card** under `components/dashboard/cards/TasksCard.tsx` and include it in `<TodayBriefing>` with a `staggerIndex`; give its `BriefingCard` its `kind` and say where its icon leads in `components/dashboard/card-pages.ts` (the type refuses a section with no entry; `NO_PAGE` for a card with no page of its own).

i18n: add new keys to `dashboard.briefing.cards.tasks.*` in the 6 locale files.

Tests + docs.

---

## Cost & performance characteristics

- **Latency target** : < 1 s P95 on warm cache, < 2 s P95 on cold cache.
- **LLM cost** : ~ 250 input + 60 output tokens per call, 2 calls per build, gpt-4.1-nano pricing → ~ 0.005 cent per build. At 100 active users × 5 builds/day = 500 builds/day → < 1 €/month total. Negligible.
- **Cache footprint** : ~ 10 KB per section × 10 sections × N users. For 1000 users: ~ 100 MB Redis.

If latency creeps up at scale, the existing heartbeat scheduler can pre-compute the cache for active users without breaking the API surface.
