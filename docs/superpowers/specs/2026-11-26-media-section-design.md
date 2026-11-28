# Media section design — TV guide and cinema

**26 November 2026 · Owner request and approved decisions.** Supersedes the
[Video domain design](2026-11-20-video-domain-design.md) of 20 November (owner, 2026-11-26, Q2):
its verified contracts are kept where they still hold, its streaming, group-choice, comparator and
audio journeys are deferred. Plan: [2026-11-26-media-section-plan](../plans/2026-11-26-media-section-plan.md).

## Why

A person decides what to watch at two moments: *now or tonight on television*, and *which film to
see at the cinema*. LIA gives one place for both, in the person's language and country, that
never shows a wrong time or an invented fact, that acts (remind me, add to my calendar, keep it
for later) and that the assistant reads and acts on with the same facts as the page.

## Decisions (owner, 2026-11-26)

| # | Decision |
|---|---|
| Q1 | The TV guide reads a **declared registry of XMLTV sources per country**, each qualified on fixed-time anchors before it is declared. epg.pw is used only where nothing better exists, with its timestamp defect declared. |
| Q2 | Media replaces Video. One curator slot `media_curator`, one translation slot `media_translation` used only when a guide's language is not the person's, on demand. |
| Q3 | Default country follows the language: fr→FR, en→GB, de→DE, es→ES, it→IT, zh-CN→CN; the person can change it. |
| Q4 | A broadcast reminder is a native reminder and follows the native rule « a wall clock follows the person » (2026-09-06); no second time policy. |
| Q5 | The header destination sits right after `world`; a « Leisure » group gathers World and Media only if the row overflows at `dock` in one of the six languages. |

## Measured facts this design rests on (2026-11-26)

- **epg.pw** labels China time (UTC+8) as `+0000` (TF1 « JT 20h » at `03:00 +0000`, BBC One, Das Erste,
  CCTV), France 2 and Arte at +7 h; no ES or IT archive; FR file has no category, image or logo; US
  file 202 MB decompressed. Terms: personal non-commercial use, no retransmission.
- **xmltvfr.fr** TNT: 30 channels, 10 days, correct `+0100` times, category 100 %, image 100 %,
  CSA rating 49 %, episode 31 %, logos; refreshed daily ~03:22 UTC.
- **epgshare01** ES/IT: correct times, images 98 %/81 %, categories in IT only.
- **TMDB**: `now_playing` carries films not yet released (window to 2 December); `top_rated` is all-time;
  a detail with `append_to_response` weighs 96 KB; trailers must be chosen explicitly; non-commercial use
  with the TMDB logo and notice; about 40 requests/s upper limit.
- **Matching** 40 TNT films to TMDB: 62.5 % unique exact, 25 % homonyms, 7.5 % inexact, 5 % none.
- **Tokens** (o200k): a TNT evening 20:30–23:30 is 101 broadcasts, 4,124 tokens compact (41 per item).
- **Code**: `img-src https:` allows posters but COEP `require-corp` (an operator option) would block
  image.tmdb.org (no CORP, no ACAO); `frame-src` has no YouTube; keyless instance connectors
  (ADR-307) and `ConnectorTool[...]` exist; the Tools assist door is bound to the workbench.

## Scope

In: TV guide (views live, day, prime part 1, prime part 2, tomorrow, whole grid; channel filter;
genre, time-slice, new-only and parental filters; search; complete programme facts), cinema
(views all, this week's releases, still showing, upcoming, best rated, gems; genre filter; complete
film facts, trailer link), a Settings section, the assistant's tools and HTML cards, reminders,
a « to watch » list with alerts, calendar and « where to see it » actions, three AI features
(tonight for me, natural-language search, why watch it), on-demand translation, a home card.

Out (stated in the product): cinema showtimes (no source), streaming offers (deferred), group choice,
comparator, audio briefing, embedded trailer playback (external link only), implicit taste learning.

## Architecture

### Backend

`apps/api/src/domains/media/` owns the business logic; the routes are `/api/v1/media/*`.

| Module | Responsibility |
|---|---|
| `tv_sources.py` | The declared source registry: country, URL, archive format, **timestamp policy** (`declared` or `naive_local:<zone>`), source zone, attribution, licence note, decompressed byte ceiling, image hosts. Operator overrides by `.env`. |
| `xmltv_parser.py` | Pure streaming parser (defusedxml `iterparse`, gzip stream, decompressed bytes bounded) yielding typed records; runs in `asyncio.to_thread`. |
| `tv_normalization.py`, `tv_genres.py` | UTC instants per timestamp policy, text cleaned of markup, https-only images on declared hosts, ratings, episode numbers, bounded credits; source category → canonical genre through a declared table per source language. |
| `tv_windows.py` | Pure view arithmetic: live, TV day (06:00→06:00 in the source zone), prime part 1/2 from a declared per-country window, tomorrow, grid; DST-safe on absolute instants (ADR-318). |
| `tv_ingestion.py` | Conditional download (ETag/Last-Modified), parse, write a **new generation**, atomic switch, last good generation kept on failure, retention; claimed per source with an owner token. |
| `tmdb_*` | Native async client (keyless instance connector `ConnectorType.TMDB`, ADR-307), Redis cache in a declared `GLOBAL` family, burst shaper (ADR-254), view definitions, bounded detail projection, trailer choice, deterministic TV↔TMDB matching. |
| `images.py` | Same-origin image proxy over opaque references, declared hosts only, `pinned_stream`, bounded bytes. |
| `service.py`, `router.py`, `schemas.py`, `repository.py`, `models.py` | The one door the page and the tools read; one filtered statement returns a page and its exact total (ADR-185). |
| `ai_door.py` (+ prompts `v1/media_*.txt`) | The media AI door, modelled on `tool_assists/door.py`: both ceilings first, spend billed to the account, sources filed, closed outcome labels, no retry, cost returned. |

The scheduler job is registered in `startup/schedulers.py` (leader only, jittered, ADR-123). Two
capabilities (ADR-280): `MEDIA` (section, tools, ingestion) and `MEDIA_AI` (model calls), both opt-in
by environment, switched by the operator, off on the public demonstrator.

### Data

| Table | Content and lifetime |
|---|---|
| `media_tv_sources` | One row per declared source: active generation, ETag, Last-Modified, last check, last success, state, counts; claim token and lease |
| `media_tv_channels` | Channels of one generation: source channel id (stable across generations), name, logo reference, rank among the country's main channels |
| `media_tv_broadcasts` | Broadcasts of one generation: start/stop `timestamptz`, title, folded title (ONE fold function), subtitle, description, source categories, canonical genre, image reference, rating system/value, episode, year, country, credits (bounded), premiere/rerun flags, TMDB match key |
| `media_title_matches` | Shared TV↔TMDB matches: normalized title + year + kind → TMDB id or « none », checked instant |
| `media_preferences` | One row per account: country, favourite/hidden channels, liked/disliked genres, parental ceiling, default tab, reminder lead, best-rated vote floor, AI switches, version |
| `media_watchlist` | One row per account and work: TMDB kind/id, snapshot, added instant, last alerted occurrence |

User tables are declared in `user_data_map` (logical account deletion purges them explicitly) and the
account export. Shared tables hold no personal data.

### Frontend

`app/[lng]/dashboard/media/page.tsx` and `components/media/*`, hooks `useMedia*.ts` on
`useApiQuery`/`useApiMutation`; destination `media` in `DASHBOARD_DESTINATIONS`; Settings section
`media` wired like the weather alerts (sections, registry, search, capability sections and
availability, app config, constellation). Existing primitives only (`tabs`, `ListToolbar`/`ListFilters`,
`search-input`, `filter-chip`, `skeleton`, `empty-state`, `read-failure`, `dialog`, `image-lightbox`,
`usage-line`).

## Views

### Television

| View | Definition |
|---|---|
| Live | start ≤ now < stop; progress and remaining time recomputed client-side every minute |
| Day | the TV day 06:00→06:00 in the source zone, any date of the coverage |
| Prime part 1 | per channel, the first broadcast of at least 40 minutes starting in the country's declared window (measured per country) |
| Prime part 2 | the broadcasts that follow part 1 until 01:00 |
| Tomorrow | the next TV day |
| Grid | the whole coverage, paged by day |

Filters: channels (main, favourites, all, one), canonical genres, time slices (morning, midday,
afternoon, early evening, evening, night), new only, parental ceiling. Search over folded title,
subtitle and description. A genre the source does not provide is unknown, never guessed.

### Cinema

| View | Definition |
|---|---|
| All | now playing with a **regional theatrical release ≤ today** |
| This week | releases in the country's release week (declared release weekday per country) |
| Still showing | all minus this week |
| Upcoming | regional release > today |
| Best rated | now playing with at least N votes (setting), by rating — never `top_rated` |
| Gems | high rating, low popularity among now playing |

Filters: TMDB genres by id with localized names. Provider totals are kept with the cut stated.

## Assistant

One domain `media` in `DOMAIN_REGISTRY` (agent `media_agent`, result key `medias`), registry item
types `TV_BROADCAST` and `MOVIE` with their context types, EXTERNAL trust for provider prose. Read
tools: TV guide, TV search, movies, movie details, watch list; reversible watch-list update. Reminders
and calendar reuse the existing tools. Cards `tv_broadcast_card` and `movie_card` show the instant of
the answer, never a stale progress; images go through the proxy. Default TV answer: prime part 1 on
the main channels (≈ 30 items, ≈ 1.2 k tokens); descriptions come through the detail tool; every cut
is stated (ADR-286).

## AI

| Feature | Mechanism | Unit cost (measured at implementation) |
|---|---|---|
| Tonight for me | deterministic ranking, then the model writes one reason per pick (3 TV + 1 film) | one call per person and evening, cached until preferences change |
| Natural-language search | the model returns bounded structured filters, shown and editable; the query stays deterministic | one call per search |
| Why watch it | a short brief from sourced facts only, on click, shared across accounts (no personal data) | one call per work and language for the instance |
| Translate | `media_translation`, only when the guide's language is not the person's, on click | one call per text and language for the instance |

Platform-paid calls answer to both ceilings (ADR-272); `MEDIA_AI` off means no call. Cost is shown.

## Security and privacy

No credential reaches the browser or a log; provider prose is EXTERNAL; images only through the
proxy on declared hosts; no title, query or taste above DEBUG (ADR-317); preferences are explicit.
TMDB attribution (logo and notice) on the page and in About; source attributions on the page.
