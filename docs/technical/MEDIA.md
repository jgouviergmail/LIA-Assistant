# Media — the TV guide and the cinema

The « Media » destination gathers a country's TV guide and the films showing at its cinemas, in
the person's language, with three acts (a reminder, the calendar, a list of films to watch), an
airing alert, a home card, the assistant's tools and cards, and an optional AI layer. Decision
record: [ADR-401](../architecture/ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md).
Design and evidence: [design](../superpowers/specs/2026-11-26-media-section-design.md),
[plan and progress log](../superpowers/plans/2026-11-26-media-section-plan.md).

## Switches and settings

| Setting | What it decides |
|---|---|
| `MEDIA_ENABLED` | The deployment ships the section (capability `media`, family `media`); off by default. |
| `MEDIA_AI_ENABLED` | The deployment ships the section's AI (capability `media_ai`); off by default. |
| `TMDB_API_KEY` | The instance's TMDB key (v3): the cinema half; empty, the cinema says it is not configured. |
| `MEDIA_TV_SOURCE_URLS` | Operator overrides of declared guide addresses (`FR=https://…;GB=https://…`). |
| `MEDIA_TV_SWEEP_INTERVAL_MINUTES`, `MEDIA_TV_REFRESH_INTERVAL_MINUTES` | How often the leader looks for a guide to refresh, and how often a read guide is asked again. |
| `MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES` | How often the leader looks for a kept film airing soon. |
| `MEDIA_AIRING_ALERT_LEAD_HOURS`, `_START_HOUR`, `_END_HOUR` | The instance's values of the airing alert: how far ahead an airing is told, and the hours of the person's own day it may be told in. A person who set none of their own has these. |

The operator switches both capabilities in the administration (ADR-280). The person's choices
(`media_preferences`) and kept films (`media_watchlist`) are records: readable under the switch,
their changes closed, and the section's own reads (the channels to add from, the cinema's genres)
are not asked while it is off. The four airing-alert settings are checked together at boot
(`core/config/media.py`): an empty window, or a lead shorter than the sweep's interval, refuses it.

### What a person sets for themselves

Each value is the person's own once they choose it, the instance's until then (`null` in the
row follows the instance again); the settings answer publishes what applies and the bound each
choice is held to (ADR-184), and ONE door reads them for the settings, the sweep and the page
(`preferences.effective_alert`, `effective_reminder_lead`).

| Choice | Bound | Read by |
|---|---|---|
| The alert's lead, in hours | From the sweep's step, in whole hours (`alert_lead_hours_min`), to `MEDIA_AIRING_ALERT_LEAD_HOURS_MAX`; a lead set before an operator widened the step is held to the step. | `airing_alerts.told_until` |
| The alert's hours (a pair; the window may wrap midnight) | Two different hours, sent together: one alone names no window. | `airing_alerts.within_hours` |
| How long before a broadcast « Remind me » rings | 0 (as it starts) to `MEDIA_REMINDER_LEAD_MINUTES_MAX`. | the page's reminder |
| Preferred TV genres, preferred cinema genres | The guide's genres; TMDB's genre ids, at most `MEDIA_FAVORITE_CINEMA_GENRES_MAX`. | « My genres », one press in each tab's filters |

A short lead and closed hours would lose a film of the night (half past midnight, two hours ahead,
hours ending at ten: its two hours fall where nothing is told). At the LAST look before a person's
hours close, the horizon also reaches whatever starts before the first look that can follow their
reopening, so that film is told that evening — and nothing further is brought forward: a film of
the next afternoon is told the next day, no earlier than the person chose (`told_until`, proven on
Paris and New York clocks).

## Backend — `apps/api/src/domains/media/`

| Module | Responsibility |
|---|---|
| `countries.py`, `tv_sources.py` | The served countries (zone, release weekday, prime window) and the declared XMLTV source of each, with its timestamp policy, attribution, byte ceiling and image hosts. |
| `xmltv_parser.py`, `tv_normalization.py`, `tv_genres.py` | A bounded streaming parse off the loop (`defusedxml`), pure normalization (UTC instants per policy, one-line text, declared https images, ratings, episodes), canonical genres from declared stems. |
| `tv_windows.py` | View arithmetic on absolute instants: the TV day (06:00→06:00 on the guide's clock), prime time, the late evening, `tonight_of` (the evening under way or ahead). |
| `tv_repository.py`, `tv_ingestion.py` | Generations: a refresh claimed with an owner token, written whole, switched atomically; the last good generation kept on failure. |
| `tv_guide.py` | The guide paged by channel with its exact total, on one snapshot (`guide_snapshot`); one broadcast named by its channel and start; the channel list. |
| `tv_airings.py` | Where a film airs: ONE door (`airings_of`), its coverage (`covered_until`) and where identification stops (`undecided_from`, `identified_before`). |
| `title_matching.py`, `title_match_repository.py`, `title_match_pass.py` | TV title → TMDB film, deterministic, shared per language; « none » recorded, never guessed; a bounded pass per sweep tick, soonest first. |
| `cinema.py`, `cinema_service.py`, `cinema_api.py` | The six cinema views from TMDB lists by regional release date; ONE cache door (`media:tmdb`) over the keyless connector; the listing paged with its total and its cut. |
| `cinema_origins.py` | Where a film comes from: a closed vocabulary (`CinemaOrigin`: the countries a person asks for, and the parts of the world), each country in ONE part (boot assert), Québec read as a Canadian film in French. A TMDB list gives the original language only, so the origin is each film's own record: read when a view is narrowed to one, a few at a time, kept a month; a film whose origin could not be read is counted (`origin_unread`), never read as « not from there ». |
| `images.py`, `image_variants.py`, `urls.py` | The same-origin image proxy: opaque references, guide images signed, declared hosts, bounded bytes, no redirect. A surface asks for a FRAME (`?variant=row|tile|hero|logo`): the server composes it off the loop (a portrait whole over its own blurred fill in a landscape frame, a logo contained with its alpha) and answers WebP, so a list never downloads a source to crop it (measured: 93 KB a source, 6-8 KB a frame). |
| `preferences.py`, `watchlist.py` | The person's choices (one atomic upsert) and kept films (the account's ceiling under an advisory lock); the airing alert's claim (`claim_airing`). |
| `tonight.py` | Tonight's picks, ONE implementation: three broadcasts of tonight's prime time (favourite channels first), the cinema's best rated, the kept films airing in the evening. |
| `airing_alerts.py` | What one tick tells one person: hours, due airing, claim, words, push. The sweep: `infrastructure/scheduler/media_airing_alerts_runs.py`. |
| `ai/` | The AI door (`door.py`), its structured call (`llm.py`), four features (`tonight.py`, `search.py`, `why.py`, the translation in `answers.py`), refusal codes (`errors.py`), routes under `/media/ai`. |
| `router.py`, `schemas.py`, `models.py`, `views.py` | Routes under `/api/v1/media`, their schemas, the tables, the view vocabularies. |

Tables: `media_tv_sources`, `media_tv_channels`, `media_tv_broadcasts` (by generation),
`media_title_matches` (shared, no personal data), `media_preferences` and `media_watchlist` (per
account, purged with it and exported, declared in the user data map).

## Time

A guide's hours are read under its declared timestamp policy, then held as UTC instants. A TV day
runs from 06:00 to 06:00 on the guide's clock (`MEDIA_TV_DAY_START_HOUR`); prime time is each
channel's first programme of at least `MEDIA_TV_PRIME_MIN_MINUTES` in the country's declared window;
« tonight » is the evening under way until 01:00 (`MEDIA_TV_LATE_END_HOUR`), the next one past it. Hours are shown on the guide's clock, which a surface names when it is
not the reader's. A reminder is the person's native reminder (its wall time follows the person).

## Surfaces

- **The page** (`apps/web/src/components/media/`, route `/[lng]/dashboard/media`): two tabs, the
  address `?tab=&view=&day=` (`lib/media/url-state.ts`). A link may name a broadcast
  (`&channel=<source id>&at=<start with offset>`): the page opens it in its dialog once, read whole
  (it says a broadcast the guide no longer holds), and the address then names the view alone.
  It is drawn phone first (owner, 2026-11-27): the API's views are grouped into modes held on ONE
  row (`lib/media/modes.ts`: now, evening with its two parts, day, grid; in cinemas, soon, my
  list), nothing scrolls sideways, the filters fold behind one button with what is applied shown
  under the bar (`MediaFilters.tsx`), every broadcast of a list is ONE card of the same shape
  whatever its moment (« on air » is said on its picture), and a detail is a sheet on a phone, a
  dialog from `sm`. The cinema is narrowed by genres and by ONE origin (a native list: countries
  named by the engine in the reader's language, then the parts of the world).
  A label never wraps and is never cut, whatever the person's font, text size or language: the
  ROW gives way (2026-11-28). A mode switcher (`Segmented.tsx`) holds cells never narrower than
  their labels, in pairs, the second pair taking the next row when the row cannot hold them all;
  an evening's two parts leave the day's side rather than tighten; the cinema's selection list
  (`FittedSelect.tsx`) reserves its CHOSEN label, measured by the browser on an invisible twin,
  and the AI corner and « Filters » take the next row together when it does not fit beside them.
  Nothing is calibrated: four journeys of `dashboard-media.spec.ts` hold it in six languages,
  at five phone widths, in the widest fonts and at the largest text.
- **The settings** (`components/media/settings/`): the country, the view each tab opens on, the
  favourite channels, the preferred genres of each tab, the airing alert (on or off, its lead, its
  hours) and the reminder's lead. An instance with no cinema set up says so where the cinema's
  genres would be, with no Retry: the cinema's routes refuse it with a CODED 503
  (`raise_service_not_set_up`, `detail.code = service_not_set_up`), which a page tells from TMDB
  not answering (a plain 503, which a Retry may cure).
- **The assistant**: two domains (`broadcast`, `film`), tools `get_tv_guide_tool`,
  `get_tv_broadcast_tool`, `list_cinema_films_tool` (by view, genres and one origin),
  `search_films_tool`, `get_film_details_tool` (directors, producers, countries of origin),
  `get_watchlist_tool`, `update_watchlist_tool` (reversible); cards `broadcast_card.py` and
  `film_card.py`, their words in `core/i18n_media_cards.py`, drawn by `lia-cards-media.css`.
- **Credits**: a broadcast keeps the roles the page can name, in its order
  (`xmltv_parser.CREDIT_ROLES`: director, actor, presenter, guest, writer, producer — the French
  guide names 2 883 guests for 525 directors); a film names its directors and producers.
- **The AI** (`MEDIA_AI`): tonight for me, a search in plain words, why watch it, a translation;
  slots `media_curator` and `media_translation`; both ceilings asked first, the spend billed to the
  account, a kept answer served for nothing, the cost shown.
- **The home card** (`briefing/media_card.py`, `MediaCard.tsx`): tonight's picks, the cinema's best
  rated, the kept films airing tonight; cache-eligible for `SECTION_MEDIA_TTL_SECONDS` (TMDB is a
  slow source the progressive load never waits for); each broadcast opens itself on the page.
- **The airing alert**: the person's opt-in; on their hours and clock, a kept film's earliest airing
  within the lead is told at most once a TV day of the guide, claimed before it is sent, through the
  proactive seam; the tick's read of the guide is a `scheduled` consultation of the register
  (surface `media_airing_alerts`).

## Observability

Counters on dashboard 10: `media_tv_refreshes_total`, `media_tmdb_requests_total`,
`media_tv_title_matches_total`, `media_image_fetches_total`, `media_ai_requests_total`,
`media_airing_alert_people_total`, `media_airing_alerts_total`. `task media:sources:measure`
re-reads a source's anchors.

## Privacy and attribution

No title, query or taste above DEBUG (ADR-317); third-party prose is external content; images only
through the proxy. TMDB's logo and notice and each guide's attribution are shown on the page
([NOTICE.md](../../NOTICE.md)).

## Proof

Unit tests under `apps/api/tests/unit/domains/media/` (and `briefing/test_media_card.py`), PostgreSQL
tests under `apps/api/tests/integration/domains/media/`, the chat cards in the browser reference
corpus (`tests/unit/domains/agents/display/card_reference_corpus.json`), web tests beside the
components, and the journeys `dashboard-media`, `settings-media`, `media-home` and
`chat-media-cards` in `apps/web/e2e/smoke/`.
