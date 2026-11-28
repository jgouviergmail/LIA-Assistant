# Media section — implementation plan and progress

Design: [2026-11-26-media-section-design](../specs/2026-11-26-media-section-design.md).
Execution: inline, TDD, one lot at a time; each lot ends with a cold adversarial review (a small
read-only review workflow, every finding verified inline) and its gates. No git action.

## Lots

| Lot | Content | State |
|---|---|---|
| 0 | Source qualification (anchors per country), measured prime windows and release weekdays, `task media:sources:measure` | done |
| A | TV data: config, constants, capability `MEDIA`, source registry, parser, normalization, genres, windows, models + migration, generation ingestion, scheduler job, metrics + panel + alert + runbook, `.env` (5 templates + 4 living) | done |
| B | TMDB: keyless connector `TMDB`, client, cache family, shaper, views, detail projection, trailer, TV↔TMDB matching, image proxy | done |
| C | REST API `/media/*`, preferences (model, migration, purge, export), `/config` features | done |
| D | Web page Media (TV + cinema), destination, hooks, i18n ×6, e2e, screenshots | done |
| E | Settings section Media and its wiring | done |
| F | Assistant: domain, tools, item/context types, cards, corpus, agent tests | done |
| G | Actions: reminders, watch list (+ tools), calendar, where to see it (free evening slots: owner decision pending) | done |
| H | AI: capability `MEDIA_AI`, slots `media_curator`/`media_translation`, door, prompts, three features + translation, cost shown | done |
| I | Proactive: watch-list airing alert, home card « Tonight » | done |
| K | Polish pass (owner request 2026-11-27): a professional, meticulous pass on the aesthetics and ergonomics of every Media interface — the page (TV, cinema, dialogs), the settings section, the chat cards — on desktop and on a phone, every screen looked at as an image; run after G, H, I and before J's final gates | done |
| J | Docs (ADR, MEDIA.md, INDEX, ADR_INDEX, living maps ×6, FAQ ×6, knowledge 48, README), final gates | done |

## Gates per lot

`task lint` (or its backend/frontend/docs parts touched), `task test:backend:unit:fast`, targeted
integration suites on a disposable database, `task test:frontend` and its coverage for web lots,
`task lint:docs:preview`, `task test:markers`; `task ci:fast` before the final report. Ratchets are
shrink-only; new files stay under 600 logical SLOC and functions under CC 15.

## Lot B spec — TMDB, images, matching (written before the lot)

- `ConnectorType.TMDB` (`"tmdb"`) is a keyless instance connector (ADR-307): in `_KEYLESS_USER_CONNECTOR_TYPES`,
  its ceiling `platform_key_missing` while `TMDB_API_KEY` is empty, the administrator's global switch honoured by
  `keyless_unavailable_reason`; the frontend lists it with the keyless types (never offered for activation).
- `clients/tmdb_client.py`: one async client per use (`async with`), `api_key` query parameter (redacted by
  `pii_filter`), the instance burst shaper (`wait_for_slot`, ADR-254), a 429 answered by its `Retry-After`
  (bounded, twice at most), a 5xx retried once (a GET repeats no act), every other failure a typed `TmdbError`.
- Cinema views are pure functions over regional lists (measured: a regional list's `release_date` IS the
  region's theatrical date, 15/15 FR now playing and upcoming): `all` = now playing released ≤ today, `this_week`
  = released in the country's release week, `still_showing` = all minus this week, `upcoming` = > today,
  `best_rated` = all with ≥ N votes by rating, `gems` = all with rating ≥ 7.2 and popularity in the lower half.
  The now playing set is read whole (≤ 10 pages) once per region and language and cached.
- Cache: Redis family `media:tmdb` (`GLOBAL`), keys from endpoint + language + region + parameters, TTL: lists
  3 h, details 24 h, genres and configuration 7 days; a miss across workers goes through `shared_flight`.
- Detail projection: runtime, genres, tagline, overview (the person's language, else the original language's
  overview marked as such), regional release date and type, certification, directors, 8 main cast, the chosen
  trailer (type Trailer > Teaser, official first, person's language > English > any, YouTube only), poster and
  backdrop paths; the 96 KB vendor tree never leaves the projection.
- Matching TV ↔ TMDB (films and TV films of a generation): deterministic, title folded + year when stated, a
  unique exact title, else runtime within 15 % of the slot breaks ties, else no match; results in
  `media_title_matches` (shared), refreshed after a generation switch by a bounded background pass.
- Image proxy: opaque references only — `tmdb:<size>:<path>` (declared sizes, path `^/[A-Za-z0-9]+\.(jpg|png)$`)
  and `tv:<broadcast id>` / `logo:<channel id>` read from the active generation — fetched through
  `validate_url` + `pinned_stream` on a declared host, `read_bounded` (2 MB), magic bytes sniffed, served with a
  long private cache; no address a client wrote is ever fetched.

## Lot C spec — the REST API, preferences, `/config` (written before the lot)

- **Router** `domains/media/router.py`, prefix `/media`, mounted by `MEDIA_ENABLED`; the reads ARE the
  ability, so every route carries `capability_dependencies(PlatformCapability.MEDIA)` and the spec
  becomes `route_enforced` (added to `test_capability_route_wiring`), except `GET /media/preferences`
  (the record stays readable, ADR-280). Authentication through `get_current_active_session`; the image
  route through the same cookie (the proxy is no open relay). Every read is rate limited per account.
- **TV guide** `GET /media/tv/guide?country&view&day&channels&genres&slices&q&offset&limit`, paged by
  CHANNEL (a guide is read channel by channel; a page of broadcasts would cut a channel's evening in
  two): `total_channels` exact, from the same filtered statement as the page (ADR-185), ordered by rank
  (main channels first), name, id; each channel carries all its broadcasts of the view, ordered by start
  then id. The views: `live` (airing now, with each channel's following broadcast), `day`, `tomorrow`,
  `grid` (overlapping the TV day 06:00→06:00), `prime` and `late` (lot A's `select_prime` /
  `select_late` over the evening's start/stop columns alone, then filtered and paged in SQL on the
  selected ids — one implementation of the rule). Filters: source channel ids, genres, time slices (the
  start's local wall time, `SLICE_BOUNDS`), a search `q` matched as the browser does
  (`normalize_search_text` substring of `search_folded`, LIKE wildcards escaped, bounded). The answer
  says its `state`: `ready`, `preparing` (no generation yet: the read is recorded and ONE refresh is
  started in the background, the claim refusing duplicates) or `unavailable` (undeclared country);
  `genres_available` is false where the guide gives no categories (a generation counts its categorized
  broadcasts at build time).
- **One broadcast** `GET /media/tv/broadcast?country&channel&start`: a broadcast is named by its
  channel's SOURCE id and its start (stable across generations; row ids are not) — the full
  description and credits; 404 when the active generation has no such broadcast.
- **List items** carry a synopsis cut at a word boundary (`MEDIA_TV_LIST_SYNOPSIS_CHARS`), every other
  fact the guide gives, the TMDB match (title, year, rating, votes, poster) joined from
  `media_title_matches`, and image URLs: `/api/v1/media/images/<reference>` (one door,
  `media/urls.py`), never a third-party address.
- **Cinema** `GET /media/cinema?country&view&genres&offset&limit` (the listing paged with its exact
  total, `complete`, the week's bounds), `GET /media/cinema/films/{tmdb_id}?country`,
  `GET /media/cinema/genres`; the listing STATES an unavailable connector (`state`, its reason); a film's
  page and the genres answer it 503 `configuration_missing`; a `TmdbError` is 503 `fetch_error` with
  TMDB's own status when it answered one (never an invented one), never an empty list.
- **Images** `GET /media/images/{reference}`: the proxy's bytes with `Cache-Control: private,
  max-age=MEDIA_IMAGE_CACHE_SECONDS`, `Cross-Origin-Resource-Policy: cross-origin` (the precedent of
  the profile image proxy), `X-Content-Type-Options: nosniff`; a refused reference 404, a failed fetch
  503.
- **Preferences** `media_preferences` (user id primary key, CASCADE; country NULL = the language's
  default; the default TV and cinema views; favourite channels as SOURCE ids, bounded, order kept):
  `GET /media/preferences` (with the declared countries and the effective country), `PATCH` (validated:
  a declared country, known views, at most `MEDIA_FAVORITE_CHANNELS_MAX` ids). Purged with the account
  (`account_deletion_service`), exported (user data map `PURGED_FULL`).
- **`/config`**: `media_enabled` published beside the other ceilings (the effective state is in
  `capabilities`).

## Lot D spec — the web page (written before the lot)

- **Destination**: `media` right after `world` (Q5), its glyph `Clapperboard` (`DESTINATION_ICONS`, both
  surfaces), offered by ONE verdict `mediaAvailable(config)` (`lib/media/availability.ts`:
  `capabilityEnabled(capabilities, 'media', features.media_enabled)`) read by `offeredDestinations`; the
  dock is measured at 1064 px with it (`dashboard-header-dock.spec.ts`) — a « Loisirs » group only if
  the row overflows there (Q5).
- **Route** `app/[lng]/dashboard/media/page.tsx`, a thin shell over `components/media/MediaPage.tsx`
  (the `WeatherPage` pattern, `FeatureErrorBoundary`); two tabs (`Tabs`), « Programme TV » and
  « Cinéma », the tab and the view in the URL (`?tab=cinema&view=gems`) so a chat card (lot F) can open
  one.
- **The API names the guide's zone** (`zone` on the guide and channels answers): a TV guide is read in
  the broadcasting country's wall time, stated beside the times when it is not the person's own.
- **TV tab**: the six views as chips; a day picker for day, grid and the evening's parts (the reach the
  API accepts); filters: channels (all, favourites, a picked set), genres (hidden where
  `genres_available` is false), the parts of the day, a search field; channels paged « more channels »
  (the exact total stated). A channel: logo, name, a star to keep it among the favourites (PATCH
  preferences, optimistic, re-read in place). A broadcast card: image (fixed ratio, lazy, a glyph when
  absent or failing), start-stop and duration, genre, rating, flags (new, rerun, subtitles, audio
  description), the synopsis cut, the TMDB film's rating and poster when matched, a live progress bar
  (`role="progressbar"`) ticking on a client clock seeded by the server's `now`; « Détails » opens a
  dialog (the broadcast whole, the matched film's page: trailer link, cast). The grid view is a
  timeline (06:00→06:00) scrolling horizontally under a sticky channel column, the blocks placed by
  minutes, keyboard-reachable.
- **Cinema tab**: the six views as chips, the genres (`/cinema/genres`), a poster grid (2 columns on a
  phone up to 6), « more films » (exact total, a cut stated when TMDB's lists were not read whole); a
  film dialog: backdrop, poster, tagline, runtime, genres, the regional release and certification,
  directors, cast with photos, the synopsis and its language when not the person's, the trailer as a
  link to YouTube (never embedded). TMDB's attribution (its logo and notice, their terms) under the tab.
- **States** (every one said, never an empty grid): first load skeletons of the real geometry; a guide
  being prepared (re-read on a timer while it is); unavailable; a cinema not set up here (its reason); a
  failed read with its retry; a refresh keeps what is on screen (`aria-busy`).
- **Hooks** `hooks/useMedia.ts` (`useApiQuery`/`useApiMutation`), **types** `types/media.ts` mirroring
  the API; every image through `apiResourceUrl`; numbers and dates through `lib/format` in the app's
  language; **i18n** a `media` namespace and `navigation.media` in the six languages.
- **Proof**: vitest for the hooks' requests, every state, the filters' requests, the progress, the
  favourites' optimistic change and its failure; a hermetic Playwright journey (mocked API) on both
  tabs with axe, keyboard (tabs, chips, dialog focus return), phone 390 px and desktop 1280 px in light
  and dark, screenshots looked at before the report.

## Lot E spec — the settings section (written before the lot)

- **Token** `media` (`lib/settings-sections.ts`, tab `preferences`, right after `radio`: the same
  family), its renderer in `settings-section-registry.tsx` (`FeatureErrorBoundary` « media »), its glyph
  `Clapperboard` (`settings-section-icons.ts`), its search entry (`settings-search.ts`, group
  `voice_media`, keywords in six languages) gated on `mediaEnabled`.
- **Gate**: the section shows a RECORD (ADR-280): it exists where the deployment mounts the Media section
  (`mediaMounted(config)`, read in `lib/media/availability.ts`, the ONE door of `media_enabled`), whatever
  the operator's switch says; switched off, it stays readable and says why, its changes closed (the
  `PATCH` refuses under the switch).
- **What it holds** (`components/media/settings/MediaSettings.tsx`, read through `useMediaPreferences`):
  the country of the guide and the cinema (a served country, or « follow my language » = `country:
  null`, what that resolves to said); the view each tab opens on (the six TV views, the six cinema
  views); the favourite channels, in their order, each removable, and a channel added from the
  country's list (`GET /media/tv/channels`), the ceiling the API publishes said and held. Every change
  is saved at once with only the field it changes (`PATCH`, absent fields kept), shown at once, put
  back and said on a failure; a save never unmounts the form.
- **The page's way out**: a country no source serves offers its exit — the section, through
  `settingsSectionHref(lng, 'media')` — and so does an empty « my favourites ».
- **Constellation**: unchanged in this lot. A node is an exact tally of rows or a switch; a preferences
  row is neither (one row a person, made by any change). The node arrives with the watch list (lot G),
  whose entries ARE the tally, as `CAPABILITIES_OFF_THE_MAP` already says.
- **Proof**: vitest on the section (every control's request, the record under the switch, a failure put
  back, the ceiling, the channel list's states), the registry and search tables' agreement guards,
  backend tests for the node (available, active, its absence under the switch), a Playwright journey
  on the section (keyboard, 390 and 1 280, axe) with its screenshots looked at.

## Lot F spec — the assistant: domains, tools, cards (written before the lot)

- **Two routable domains** in `DOMAIN_REGISTRY` (the singular vocabulary): `broadcast` (« TV guide »,
  `result_key` `broadcasts`, agent `broadcast_agent`) and `film` (« Cinema », `film`/`films`, agent
  `film_agent`), each the other's related domain (a film on TV tonight). `MEDIA`'s `CapabilitySpec`
  names both agents: switched off, the turn is offered none of their tools (`turn_catalogue`).
- **Five read tools** (names `get_`/`list_`/`search_`: no `mutation_policy` to declare), each with
  `@track_tool_metrics` and `@rate_limit` from settings, `ToolResponse`/`ToolErrorModel` with a
  `ToolErrorCode`, the facts in `structured_data`, registry items for the cards:
  `get_tv_guide_tool` (view, day, genres, moments, channels BY NAME resolved on the guide's own
  names with `fold_name`, a search, the country — every bound published in the manifest and the
  `@tool` schema from ONE constant, the cut stated with the exact total, ADR-185), `get_tv_broadcast_tool`
  (a broadcast whole: channel + start), `list_cinema_films_tool` (a view, genres by name),
  `search_films_tool` (a title at TMDB, `/search/movie`, added to the cinema service on the same cache
  door) and `get_film_details_tool` (a TMDB id from a list, a search or a broadcast's match). A source
  says why it has nothing (a guide being prepared, a country with no source, TMDB unconfigured:
  `CONNECTOR_NOT_ACTIVATED`/`CONFIGURATION_ERROR`, never an empty list).
- **Registry and context**: item types `BROADCAST` and `FILM` with their `ContextTypeDefinition`
  (title as display name, the fields a person refers to: channel, time, year), so that « the second
  film » or « the one on Arte » resolves (ADR-367).
- **Cards** (ADR-332, the one shell): a broadcast card (channel, times on the guide's clock, duration,
  genre, title, synopsis, the TMDB rating of a matched film, the still through the image proxy) and a
  film card (poster, title, release here, rating and votes, synopsis, runtime, genres, directors and
  cast, the trailer as a link — never embedded — and TMDB's page), registered with their aliases in
  `component_registry.py`, their labels in the six languages through the backend i18n, their classes
  in the sanitizer allowlist and the craft sheet; collections fold under the shared disclosure.
- **Proof**: unit tests of every tool (bounds published = bounds enforced, names resolved, each
  « why nothing »), the registry smoke test, the cards through registry JSON serialization in the six
  languages, the agent-level tests (`tests/agents`), a routing corpus of questions in six languages
  per domain (detected domain), the HTML card in the browser (Playwright on a mocked SSE answer) with
  its screenshots looked at.
- **Where each piece goes** (read in the code before the lot): manifests and the context types in
  `domains/agents/media/catalogue_manifests.py` (the `health` pattern: `ContextTypeRegistry.register` at
  import, registered by `catalogue_loader.initialize_catalogue` behind the capability); tools in
  `domains/agents/tools/media_tools.py` with the `@connector_tool(name, agent_name, context_domain,
  category="read")` preset (tool, metrics, rate limit, context save) returning
  `UnifiedToolOutput.data_success(message, registry_updates, structured_data)` or `.failure(message,
  error_code)`; the item types in `RegistryItemType`, each declared in `REGISTRY_TYPE_TO_KEY`
  (`tools/output.py`, asserted at boot), `data_registry/trust.py` (`ContentTrust.EXTERNAL`: a guide's
  and TMDB's words are third-party text) and the renderers' table (`display/component_registry.py`);
  the switch in `CapabilitySpec(MEDIA).agents`. A card's picture is `<img src="/api/v1/media/images/…">`:
  the chat's Markdown already resolves an `/api/v1/` image against the API origin with its credentials
  (`MarkdownContent.resolveMarkdownImage` → `apiImageProps`).

## Lot G spec — actions: the watch list, where to see it, a reminder, the calendar (written before the lot)

- **The watch list** (`media_watchlist`): one row per account and film (`tmdb_id`), unique; the
  film's snapshot the list shows without TMDB (title, original title, release date, poster path),
  read from the cached TMDB detail when the film is added, never from the client; `added_at`;
  `alerted_airing_at` reserved for lot I's airing alert. FK `users` ON DELETE CASCADE, declared in
  `user_data_map` (the account deletion purges it) and in the account export. A ceiling
  (`MEDIA_WATCHLIST_MAX`) published by the API (`watchlist_max`) and enforced in the insert's own
  statement (no read-then-write race). Routes: `GET /media/watchlist` (the page and its exact total,
  newest first, every ordering ending on the key), `PUT /media/watchlist/{tmdb_id}` (idempotent: a
  film kept twice answers the row), `DELETE /media/watchlist/{tmdb_id}` (idempotent). Switched off,
  the list stays readable and cannot be changed (ADR-280: the switch removes the ability, never the
  record).
- **Where to see it**: the film's upcoming broadcasts in the person's country's guide, read through
  the TV↔TMDB matches (`media_title_matches`), every one of the guide's coverage (no cut to state, or
  the cut stated); shown in the film dialog (« On TV ») and on each film of the watch list; given to
  the assistant in `get_film_details_tool`'s answer (`airings`).
- **A reminder** (Q4): « Remind me » in the broadcast dialog creates a NATIVE reminder through the
  reminders door the settings use (`useReminders`): its wall time is the broadcast's start on the
  person's own clock, less the declared lead (`MEDIA_REMINDER_LEAD_MINUTES`), and it follows the
  native rule (a wall clock follows the person); its words in the person's language (« {title} on
  {channel} at {time} »). A broadcast that starts within the lead offers no reminder. The created
  reminder is said in place (« Reminder set for 20:55 »), and the settings' reminders list holds it.
- **The calendar**: « Add to my calendar » in the broadcast dialog hands an event to the calendar
  tool's editor (`useHandoffNavigation`, `{kind: 'event', proposal}`), on the person's clock; the
  person saves it there, nothing is written from the page. The tool says itself when no calendar is
  connected.
- **The page**: a « To watch » toggle (a bookmark, `aria-pressed`) on the film card and in the film
  dialog, saved through ONE writer (a change shows at once; a failure is said and undone); a « My list »
  view in the cinema tab (its own empty state, the ceiling said), each film with where to see it.
- **The assistant**: `get_watchlist_tool` (read) and `update_watchlist_tool` (`mutation_policy`
  `reversible`, with its reason: the film can be put back or taken out again; add or remove ONE film by
  its TMDB id), registry items `FILM`; the watch list's words reach the model as data.
- **The constellation node** (lot E's deferral): the watch list's exact count.
- **Free evening slots — NOT built, owner decision pending**: nothing in the analysis defines it, and
  any version reads the person's agenda from the Media page (a direct connector read, the
  consultation register's question, ADR-263/369). Options to decide: (a) the broadcast dialog says
  whether the person's agenda is free at that hour (one bounded read when the dialog opens); (b) the
  TV tab names this week's free evenings (one read of the week's evenings); (c) drop it.
- **Proof**: unit tests of the repository on PostgreSQL (unique, ceiling under concurrency, cascade,
  idempotency), the routes (switched off, ceiling, exact total), the airings read, the tools (policy,
  reversible both ways), the page (toggle, failure undone, my list, reminder and calendar hand-offs,
  six locales), Playwright with screenshots at desktop and phone widths.

## Lot H spec — the AI: tonight for me, a search in plain words, why watch it, a translation (written before the lot)

The four features of the design's AI table, each a click of the person, never a sweep.

- **Switch.** `PlatformCapability.MEDIA_AI` (family `media`, ceiling `MEDIA_AI_ENABLED`, off by
  default as the section is): off, the `/media/ai/*` routes refuse and no model is asked; the page
  hides every AI control (`/config` capability `media_ai`). It needs the section: its routes carry
  both switches.
- **Slots** (Q2): `media_curator` (tonight's reasons, the search's filters, why watch it) and
  `media_translation` (a translation), each declared like every slot: registry metadata (structured
  output, low power), a code default, the factory's list, the admin's words in six languages, a seed
  line, and a migration starting each on the row of the Tools' assists (`tool_assist`, the short
  structured calls of a click), else the response's — output floors held, an existing row kept.
- **One door** (`domains/media/ai/door.py`, the Tools' assists' precedent, ADR-372): what is
  already held is served first and costs nothing (`usage: null`, no ceiling asked); otherwise both
  ceilings are asked (ADR-272), the spend is captured and billed to the account whatever happens
  (`bill_captured_usage` / `capture_spend_on_failure`, task type `media_ai`), the outcome counted
  under closed labels (`media_ai_requests_total{feature, outcome}`, a panel on the Media dashboard),
  nothing retried (ADR-221): a model that failed is said, and the person presses again if they want
  to pay again. Declared: the module that calls the model `CALLER` (its accountant
  `infrastructure/proactive/tracking.py`); the task type `NOT_A_READER` (it writes about public
  catalogues and the person's own Media choices, it opens no source of theirs).
- **Tonight for me** (`POST /media/ai/tonight`): the picks are DETERMINISTIC — three broadcasts of
  tonight's prime time (first part) in the person's country, on their favourite channels when they
  have some, else the guide's main ones, a matched film's TMDB rating first, then the guide's own
  channel order; and the best-rated film showing at the cinema. The model writes ONE reason per pick
  (bounded, `MEDIA_AI_REASON_MAX_CHARS`) from the picks' facts alone (title, channel, hour, genre,
  synopsis cut, rating), in the person's language. Held per account, country, TV day, language and
  the picks themselves (a change of favourites or a refreshed guide asks again), until the TV day
  ends.
- **A search in plain words** (`POST /media/ai/search`, `{text, tab}`, text ≤
  `MEDIA_AI_SEARCH_MAX_CHARS`): the model returns the page's OWN filters, bounded by their
  vocabularies (TV: view, a covered day, genres, moments, channels by name resolved to the guide's
  ids, title words; cinema: view, genres by TMDB's names resolved to ids); what it named and nothing
  matched is counted, never echoed. The page applies them as its filters — shown, editable — and
  reads deterministically. One call per search, nothing kept; the words reach the model only, never
  a log above DEBUG.
- **Why watch it** (`POST /media/ai/why`, a film by its TMDB id, or a broadcast by its channel and
  start): a brief of two or three sentences (`MEDIA_AI_BRIEF_MAX_CHARS`) from the facts the page
  shows (TMDB's detail; a broadcast's description and credits, its matched film's facts), nothing
  invented. Shared across accounts (no personal data): one per work and language for the instance
  (Redis family `media:ai:why`, GLOBAL), billed to the click that made it, held for the others.
- **A translation** (`POST /media/ai/translate`, the same references): the text is read on the
  server from the section's own doors, never sent by the page — a film's synopsis when TMDB's
  language is not the reader's, a broadcast's description when its guide's is not — and translated
  by `media_translation`; one per text and language for the instance (`media:ai:translation`,
  GLOBAL). Offered only when the languages differ: the broadcast's detail publishes its guide's
  language.
- **What it costs is shown** under every answer made now (`usage`: tokens and euros, the account's
  own price), « served from what was kept » otherwise; a ceiling closed or a model failing is said in
  the page's words (the instance's pause told apart from the account's own ceiling).
- **Prompts** in `prompts/v1/` (`media_tonight`, `media_search`, `media_why`, `media_translate`),
  generic, examples in English, every bound a placeholder its loader produces (ADR-284); each answer
  a declared `OutputSchema`.
- **Proof**: the picks (pure, ranked, ties stated); the door (held, both ceilings, billed on success
  and failure, outcomes, the switch); each feature's bounds and refusals; the prompts' placeholders
  and the schema census; the migration on PostgreSQL; the page (each control, cost shown, the switch
  off hides them, keyboard and focus), six locales, browser journeys with screenshots. Each feature's
  input tokens counted offline on a typical case (o200k) and its output bounded by its schema; a paid
  measurement waits for the owner's budget (rule of 2026-10-17).

## Lot I spec — the airing alert of a kept film, the home card « Tonight » (written before the lot)

Two proactive pieces, neither asking a model.

- **Tonight's picks, one implementation.** The deterministic part of lot H's « tonight for me »
  (tonight's prime time on the favourite channels, else the main ones; a credibly rated film
  first, then the guide's own order; the best-rated film showing) moves to `domains/media/tonight.py`
  and is read by both the AI feature (which adds the reasons) and the home card (which shows the
  picks as they are). No second ranking.
- **The home card** (`SECTION_MEDIA` of the Today briefing, the workboard card's precedent): the
  three broadcasts and the film, each opening the Media page where it is (the TV tab's prime view,
  the cinema's best rated), and the films of the person's list that air tonight. Read live from the
  database and TMDB's cached door (no model, nothing summarised by the briefing's synthesis:
  `SECTIONS_NOT_SUMMARISED`), its own session closed before returning; `ConnectorNotConfiguredError`
  when the operator switched the section off (read at call time, ADR-280). Shown on every account
  whose grid does not hide it, like every card a release adds; a brand-new account starts with it
  hidden, like every card but the weather. What could not be read is said apart from what had nothing.
- **The airing alert** (opt-in `media_preferences.airing_alerts`, off by default, a switch in the Media
  settings section): a sweep of the scheduler leader (interval with jitter, job id from constants,
  under the operator's `MEDIA` switch read at each tick, ADR-280) looks, for each opted-in account,
  for the kept films airing in its country's guide within `MEDIA_AIRING_ALERT_LEAD_HOURS`, through the
  ONE airings door (`tv_airings.airings_of`), and tells the earliest one not yet announced
  (`media_watchlist.alerted_airing_at` before it): « Film » on « channel » at « hour » (the guide's
  clock, the person's when they differ), in the person's language (`core/i18n_*`, six languages).
  Only inside the person's window (`MEDIA_AIRING_ALERT_START_HOUR`–`_END_HOUR`, the person's zone,
  `is_within_hour_window`); outside it, the next tick looks again, and an airing that has begun is no
  longer announced. The announcement is CLAIMED before the push leaves (the conditional update of
  `alerted_airing_at`, one winner, then the register's claim `proactive_notification_effect`, one
  occurrence per airing) and SETTLED from `NotificationResult` — never from the absence of an error.
  A guide not read, or not exact, announces nothing it is unsure of (ADR-292). Counted under closed
  labels (`media_airing_alerts_total{outcome}`, a panel), no PII above DEBUG.
- **Proof**: the moved ranking (the lot H tests follow it), the card (states, cut, switch, links), the
  sweep against PostgreSQL (opt-in only, the window, an airing begun, announced once across two
  sweeps and a crash between claim and push, the switch off), the settings switch, i18n ×6, the
  home and the settings in the browser with screenshots.

Builder's calls, settled before the code (2026-11-27, read against the code):

- **One implementation.** `domains/media/tonight.py` holds `Candidate`, `rank_tonight`,
  `candidates_of` and `read_tonight(code, favorites, language, now) -> TonightPicks` (the country's
  TV day whatever the guide's state, the guide's state, the pool, the broadcasts, the cinema's state,
  the film and its genres' names); `MEDIA_AI_TONIGHT_BROADCASTS` becomes `MEDIA_TONIGHT_BROADCASTS`.
  The AI keeps its prompt, its reasons and its click, and builds its answer from `TonightPicks`.
- **The card** is `SECTION_MEDIA = "media"`: last of the names and of the default order, not
  summarised, hidden for a new account, recorded by the briefing's surface as `broadcast` (the
  taxonomy's noun for what it shows). Cache-eligible at the agenda's rate (600 s), never always
  live: the cinema's best rated is a TMDB read, a slow source the progressive load never waits for
  (settled while building — the first call, « always live like the workboard », would have put a
  network read inside the dashboard's first answer).
  Its payload reuses the page's shapes — `TonightBroadcastPick`-like picks of `TvBroadcastResponse` +
  `TvChannelResponse`, the film as `CinemaFilmResponse`, the kept films' airings as `TvAiringResponse`
  — so the card draws them with the page's own helpers. « Tonight » is the guide's own evening
  (`evening_bounds`, 18:00 to 01:00, what the prime and late views read), never a second window. The
  kept block says why it has nothing: `used`, `empty` (read, exact, nothing tonight), `unavailable`
  (the guide not read, or not exact and nothing found: absence is never claimed), `nothing_kept`.
  Links are the page's addresses: a pick `?view=prime`, the film `?tab=cinema&view=best_rated`, a kept
  airing `?view=day&day=<its TV day>`.
- **The alert.** `media_preferences.airing_alerts` (migration, off). Four env settings with their
  defaults in constants (the owner's rule: what may need tuning is the environment's):
  `MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES` (15, 5-180), `MEDIA_AIRING_ALERT_LEAD_HOURS` (12,
  1-48), `MEDIA_AIRING_ALERT_START_HOUR` (8) and `_END_HOUR` (22, the window on the person's own
  clock through `is_within_hour_window`). The sweep lives in the domain
  (`domains/media/airing_alerts.py`): it spends nothing and opens no source of the person's, so it
  files no decision and records no consultation (the readers' registry follows spending doors
  alone); the notification is the register's action, claimed and settled by the proactive seam. Per
  kept film, its earliest airing within the lead, not begun, after `alerted_airing_at`: claimed by
  ONE conditional `UPDATE … RETURNING` that also requires the person's opt-in still on (a switch
  turned off between the read and the claim claims nothing), then sent with `occurrence` = the row
  and the airing, the metric counting `delivered`, `failed` or `claim_lost`. At most once: a crash
  between the claim and the push leaves the airing claimed and unsent, never sent twice. The hour is
  on the person's clock (`format_short_stamp`, the shared door: a notification is read where the
  person is), the body links the page's day view, the title is the surface's own
  (`i18n_proactive`), every word in six languages (`core/i18n_media_alerts.py`).

## Lot K spec — the polish pass (written before the lot)

The owner's request (2026-11-27): « une passe d'amélioration professionnelle et méticuleuse de
l'esthétique et ergonomie des interfaces de la fonctionnalité afin que cela soit vraiment parfait sur
desktop et sur téléphone ». Every Media surface is looked at as an image — 1280 and 390 px (320 for
the chat cards), light, dark and OLED — before and after; a behavioural defect is held by a unit
test, a visual one by the browser's geometry (in view, no overflow, no word broken mid-word).

Inventory, from the journeys' screenshots and the logs of lots F, G and H:

1. Tonight's card (lot H) on a phone stacks four tall picks: below `sm` a pick is a compact row, a
   thumbnail beside its words, so the evening reads on one screen.
2. The cinema's views row on a phone hides the pressed chip (« My list » opened from its address):
   the pressed chip is brought into view when the row is drawn and when it changes.
3. The film page: « To watch » sits after the whole cast; it moves up beside the rating, where the
   decision is made.
4. « No broadcast before Fri, Dec 4, 12:00 AM »: a coverage ending at midnight reads as its last
   covered day (« none through Thu, Dec 3 »), on the page and on the cards.
5. The « On TV » glyph is the film's camera in the fluent style: a television's.
6. A chat card at 320 px with doubled text breaks words beside its poster: the header column wraps
   on words, the poster yields.
7. French typography: a no-break space before « : », « ? », « ! » and « ; » in the Media strings.
8. The « synopsis only in … » note names the language in the reader's language for any ISO code
   (`Intl.DisplayNames`), not only the six.
9. The AI's cost line prints « €0.003100 »: a token cost in the house's own form.
10. The home card (lot I): its film set apart from the picks as the kept films are; a row's focus
    ring whole (the scroller's room, lot I) measured in the browser.
11. Whatever the pass finds on the screens not looked at yet: the grid view, the reminder, the
    dialogs in OLED, the settings in dark, the search on a phone, the empty and failed states.

## Progress log

(appended at the end of each lot: what was done, evidence, open items)

### Lot 0 — source qualification (2026-11-26, done)

Anchors read on the raw `start` of fixed-time news (throwaway probes, defusedxml stream):

| Country | Source | Verdict | Evidence |
|---|---|---|---|
| FR | xmltvfr.fr `xmltv_tnt.xml.gz` (0.8 MB gz, 30 channels, 10 days) | correct `+0100` | TF1 JT 13h `13:00 +0100`, JT 20h `20:00 +0100` |
| DE | epgshare01 `epg_ripper_DE1.xml.gz` (4.1 MB gz, 266 ch., ~4 days) | correct UTC | Das Erste Tagesschau `19:00 +0000` (20:00 Berlin) |
| GB | epgshare01 `epg_ripper_UK1.xml.gz` (2.9 MB gz, 487 ch.) | correct UTC | BBC One East News `18:00`, `22:00`, One O'Clock `13:00` |
| ES | epgshare01 `epg_ripper_ES1.xml.gz` (2.6 MB gz, 256 ch.) | correct `+0100` | Telediario 1 `14:55`, Telediario 2 `20:55` |
| IT | epgshare01 `epg_ripper_IT1.xml.gz` (1.7 MB gz, 195 ch.) | correct | Tg1 `13:30`, `16:45 +0100` |
| US | epgshare01 `epg_ripper_US2.xml.gz` (6.7 MB gz, 78 MB XML, 792 ch., 17.5 s parse) | plausible UTC, one anchor inconclusive (NBC East Stream re-airs) | Early Today `08:00`-`10:00 UTC`; requalify with the measure task |
| CN | epg.pw `epg_CN.xml.gz` (0.35 MB gz) | **local China time labelled `+0000`** → policy `naive_local:Asia/Shanghai` | CCTV-13 新闻联播 `19:00 +0000` (19:00 Beijing) |

epg.pw FR/GB/DE are rejected (+8 h, France 2/Arte +7 h). Field coverage: FR category 100 %/image 100 %; DE
category 113 %/image 82 %/credits 37 %; GB category 178 %/image 77 %; ES no category/image 98 %; IT category
147 %/image 81 %; US category 227 %/image 98 %; CN title + description only, ids duplicated (richest kept).

Prime part 1 start windows (measured histograms of ≥ 40 min starts on main channels, local zone): FR
20:50–21:30 (21:10 peak), DE 20:10–20:30 (20:15), GB 19:55–21:05 (20:00 and 21:00), ES 21:50–22:50 (22:00),
IT 21:10–21:50 (21:20–21:30), US 19:55–20:35 (network convention, not measured), CN 19:25–20:00 (19:30).

Theatrical release weekday (TMDB `release_dates` type 3, ~24 films per region): FR Wednesday (20/25), GB
Friday (18/22), DE Thursday (24/27), ES Friday (22/22), IT Thursday (17/23), US Friday (16/20), CN Friday (23/33).

### Lot A — TV data (2026-11-26)

Spec: the guide is a declared source per country (`tv_sources.py`, `countries.py`), parsed in bounded batches
off the loop (`xmltv_parser.py`, defusedxml, decompressed ceiling), normalized by pure functions
(`tv_normalization.py`: timestamp policy, one-line text, declared https images, rating age, episodes), its genre
declared by stems in three strengths (`tv_genres.py`), its views computed on absolute instants (`tv_windows.py`),
stored by generation with a claimed refresh and an atomic switch (`models.py`, `tv_repository.py`,
`tv_ingestion.py`), refreshed by the leader while someone reads it (`scheduler_media.py`). Capability
`MEDIA` (service-enforced; route-enforced in lot C, map node in lot E), `MEDIA_*` settings, metric
`media_tv_refreshes_total` (dashboard 10), `task media:sources:measure`.

Evidence: unit 111 passed (genres on 47 measured label combinations, parser refusals, policies, DST days,
prime/late selection, registries, anchors); integration 15 passed on PostgreSQL (first build, 304, replacement,
six failure modes keep the previous generation, busy claim, claim taken over mid-download, dead refresh cleaned,
sweep cadence, switched off, private address refused); live qualification with the production code: FR, DE,
GB, ES, IT, CN all on time. Genre « other »: FR 7.3 %, DE 9.2 %, GB 12.1 %, IT 20.5 %, ES and CN 100 % (no
categories: the UI hides the genre filter where a guide gives none).

Cold review (3 independent lenses, every finding verified in the code before acting), all fixed with a
regression test where behaviour changed: a cancellation during parsing became a ValueError (generator closed
while executing) and was swallowed — now suppressed and the claim plus the half-built generation released
THROUGH the cancellation (`write_through_cancellation`, outcome `cancelled`); a malformed icon port, a
non-ASCII or huge episode number, a datetime at the calendar's edge each failed a whole country — now one fact
dropped; « Fantascienza » / « Science fiction » read as documentaries — science fiction is taken out of a label
first; the download timeout bounded each read, not the transfer — `asyncio.timeout` on the whole download; an
on-screen episode regex backtracked quadratically — bounded input, unambiguous class; a folded title could
outgrow its column (Hangul NFD) — cut; ETag / Last-Modified unbounded — constants shared by model and refresh;
a channel id over 120 characters orphaned its programmes — one `channel_key`; the claim taken outside the
error handling and the sweep logging at DEBUG — claim inside, sweep warns; the measure script passed a country
with no anchor — not qualified; wrong docstrings, a test comment and a migration annotation corrected. Noted,
not a defect: lot A's sweep only refreshes guides someone READ; the reader that records it arrives with lot C.
Complexity: four functions were at CC 15-25, decomposed (max 10 now); derived counts realigned (700 metrics,
924 panels), `AGENTS.md` regenerated.

### Lot B — TMDB, cinema, matching, images (2026-11-26)

Delivered (spec above): `ConnectorType.TMDB`, keyless, its ceiling the instance's own `TMDB_API_KEY`,
switchable by the administrator (frontend list and its hand-written contract); `clients/tmdb_client.py`
(one client per use, the instance shaper, a 429 answered by its bounded `Retry-After` twice, a 5xx once,
answers streamed within `TMDB_RESPONSE_MAX_BYTES`, the key in no log or error); `media/cinema.py`, pure
(six views behind `match` + `assert_never`, the detail projection, the trailer ranked kind > official >
language, integers held to an INTEGER column, `NaN` refused); `media/cinema_service.py` (the connector
asked before every read, cache hits included; projections in `media:tmdb`, lists 3 h, details 24 h,
genres 7 d, « no such film » 1 h; ONE cache door with owner liveness, a TMDB failure recorded 30 s for the
waiters of the build that met it alone); TV↔TMDB matching (`match_key` on film broadcasts from ONE
function, `media_title_matches` per language, a bounded pass per sweep tick across every guide read
lately, the soonest first); `media/images.py` (opaque references only, guide images signed with the
instance secret over country and address, declared hosts re-checked, no redirect, bounded, typed by their
first bytes); metrics `media_tmdb_requests_total`, `media_tv_title_matches_total`,
`media_image_fetches_total` (dashboard 10); the five tables GLOBAL in the user data map; `TMDB_API_KEY`
in both templates and in `.env.prod` (copied without printing); the technical brick `t.media` of the
living maps (six languages; the functional brick waits for lot D's screen).

Builder calls, mine, beyond the spec's words: the overview falls back to English BEFORE the original
language (more people read it; the language shown is stated), one declared `TMDB_FALLBACK_LANGUAGE`
allowed by the language guard with that reason; gems also need 20 votes; guide images are referenced by a
signed address rather than a row id (stable across generations: a browser cache survives every refresh,
and no read per image); a lone exact title with no year must fit its slot; a search is read on up to three
pages and, cut beyond them, decides only with a stated year.

Evidence: unit — the connectors, media, users, infrastructure, capabilities, core suites and every
top-level guard, 18 704 passed, the two failures left being the doc-audit and maps guards reading the git
INDEX (the new files are not staged: `task lint:docs:preview` is clean); integration 27 passed on
PostgreSQL (the matching pass on two guides, paged searches, a cut search, a failure mid-pass, freshness,
read recency); migration replay from an empty database clean (`alembic check`, no drift); mypy strict
clean (37 files); CC max 12; frontend `tsc` clean, settings and connector suites green.

Cold review (three lenses, every finding verified in the code before acting), ten distinct defects, all
fixed with a regression test: concurrent waiters stranded 10 s and then each asking TMDB when the owner
published nothing (owner liveness, recorded failures, « no such film » published); an `http://` image
address at its bound growing past its column over https and failing every refresh of its country (a lot
A defect: the bound is now the address KEPT); TMDB integers past an INTEGER column wedging the matching
pass; TMDB bodies read unbounded; the matching budget spent guide by guide in country order contrary to
its docstring (one queue, soonest first); the title identity built on the search fold, blind to
compatibility forms (now `fold_name`); the decision read from the first search page only; three keyless
tests red once TMDB joined the keyless set (fixture, plus TMDB's own ceiling test); a test unable to fail
on the filter it named; two docstrings naming what the code does not have.

To stage before `task lint:docs` / `test_doc_maps_guard.py` read the index: every new file of lots A
and B (`apps/api/src/domains/media/`, the migration, the TMDB client, the tests, the two documents).

### Lot C — the REST API, preferences, `/config` (2026-11-26)

Delivered (spec above): `media/router.py` under `/media`, mounted by `MEDIA_ENABLED` (`routes.py`), the
capability `route_enforced` (route wiring test, the capability route table regenerated and the web's
guard green), `media_enabled` published by `/config`; `media/tv_guide.py` (the guide paged by CHANNEL
with its exact total, the six views, the filters, the following broadcast, the TMDB match joined, one
broadcast named by its channel's source id and its start, the channel list); `media/cinema_api.py`
(the listing paged with its exact total and its cut, the unavailable connector stated); `media/urls.py`
(the one spelling of the image path); `media/views.py` (the two view vocabularies, read by the model);
`media/preferences.py` and `media_preferences` (migration `b5e1d93c7a20`, one atomic upsert, purged with
the account, exported); a generation now counts its categorized broadcasts (`genres_available`).

Evidence: integration 58 passed on PostgreSQL (every view, filter, page and join; the switch of a
generation in the middle of a read; a guide without categories; preferences under concurrent changes;
the read cooldown; a live claim); unit 334 passed in the Media domain, 5 928 in the cross-cutting guards
(the two failures left read the git index: the new files are not staged); migration replay clean, one
head `b5e1d93c7a20`; mypy strict clean; CC max 12; the largest file 456 logical lines.

Cold review (three lenses, every finding verified in the code before acting), ten distinct defects, all
fixed with a test: a guide whose first refresh failed was downloaded again by every read (the claim
stopped two refreshes at once, not one right after another) — a read now starts one only when no claim
holds the source and none was attempted within `MEDIA_TV_ON_DEMAND_RETRY_SECONDS`
(`tv_repository.refresh_wanted`); a read spanning a generation switch could answer READY with empty
channels — every guide read runs on ONE snapshot (`guide_snapshot`, REPEATABLE READ, the `rag_spaces`
precedent); an evening's selection was recomputed per page and bound as thousands of parameters twice —
ONE array parameter, and a bounded memo per immutable generation; `day`, `offset` and `start` could
overflow into a 500 — bounded (`MEDIA_TV_DAY_REACH_DAYS`, the offset caps), and a `start` without an
offset is refused (`AwareDatetime`); the statuses: 503 throughout as the codebase intends, the upstream
status TMDB's own or none (the shared raiser takes `None`), an unavailable connector
`configuration_missing`; `Any` in the response builders (the detail is now a composition); the default
views and three bounds spelled twice (one door each, `effective_views`, `IMAGE_REFERENCE_MAX_CHARS`);
`GET /media/preferences` unlimited; `genres_available=False` untested.

### Lot D — the web page (2026-11-26/27)

Built: the destination `media` right after `world` (`dashboard-nav.ts`, `offered-destinations.ts`, glyph
`Clapperboard`), offered by ONE verdict `mediaAvailable(config)`, now the declared door of `media_enabled`
(`capability-flags.guard.test.ts`); the route `/dashboard/media` (a Suspense boundary: the page reads its
address) over `components/media/MediaPage.tsx`: two tabs, the address `?tab=&view=&day=` read once and
followed by `replaceState` (`lib/media/url-state.ts`, the link a chat card will build in lot F), a tab
mounted the first time it is opened and then kept, view and filters with it.

- TV (`TvPanel`, split into `useGuideChoices` / `useGuideReads` / `GuideContent` / `GuideStatus`): the six
  views; the day row offers exactly the days the guide covers (`days`, below); a search; « All » or « My
  favourites »; the genres where the guide categorizes; the moments of the day for the views reading a whole
  day (`SLICE_VIEWS`: day, tomorrow, grid). A channel card (`TvChannelCard`): logo, name (h2), the
  favourite's star; a broadcast (`TvBroadcastItem`): one control, its title, a button stretched over the
  item; times on the GUIDE's clock (`lib/media/format.ts`), duration, genre, « live » where the view does not
  already say it, the aired bar (`role="progressbar"`) with the time left, new/rerun marks, the matched film's
  TMDB rating. A whole day lists one line per broadcast (`RICH_VIEWS`: live and the evening's parts keep the
  picture). The grid (`TvGrid`): a frame (one scroller, the hours, the line of « now », opened on the present,
  « back to now ») and rows, 4 px a minute, a sticky channel column whose width is ONE CSS variable. A longer
  list grows by slices of channels, each its own read (`TvGuideSlice`), landing in the same list or the same
  grid, the count stated. The detail (`TvBroadcastDialog`): the list's copy at once, the whole broadcast from
  its read, an answer taken only when it names THIS channel and start, the credits in the parser's roles, the
  film block (TMDB page, trailer from the film's detail).
- Cinema (`CinemaPanel`): the six views, the genres, a poster grid (2 → 6 columns), pages with the count, the
  cut stated (`complete: false`), the week named for « out this week »; a film (`CinemaFilmDialog`): backdrop,
  tagline, rating and votes (the count in the app's language, the plural chosen by `count`), runtime, release
  here (limited said), certification, genres, the synopsis and its language when not the reader's, directors
  and cast with photos, the trailer and the TMDB page as links. TMDB's attribution closes the panel: its own
  logo, vendored unchanged (`public/media/tmdb-logo.svg`, SHA-256 equal to the one its address carries,
  recorded in NOTICE.md), smaller than LIA's marks and pointing to TMDB, beside the notice of its API terms
  as they read since 2023-10-20 (« uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise
  approved by TMDB »), in the reader's language, the English being TMDB's own words.
- Favourites (`use-favorite-channels.ts`): a star changes at once; saves leave ONE at a time with the whole
  list (the network cannot reorder two lists into the older one); a failure no later change supersedes puts
  the server's list back and says so; the ceiling the API holds is published (`favorite_channels_max`,
  ADR-184) and a star past it is refused at once with that number.
- States: first-load skeletons of the real geometry with one announcement, a change of view or filter keeping
  the previous answer dimmed (`aria-busy`), a guide being prepared read again on its own 15 times then
  offering to try again, a country no source serves, a cinema not offered here, a failed read with its retry
  (lists and dialogs alike), an empty moment told apart from filters that matched nothing (with « show
  everything »).
- Backend, in this lot: `days` on the guide (`tv_windows.covered_days`, bounded by `last_reachable_day`, the
  very bound the route applies; `TV_REACH` is now ONE definition, read by the route); `CREDIT_ROLES` public
  and sync-tested against `types/media.ts`; `favorite_channels_max` on the preferences answer.
- i18n: the `media` namespace (120 leaves) and `navigation.media`, six languages, the informal register; no
  two chips of one screen share a name (es « Mañana » and de « Morgen » were both a view and a moment; the
  day row said « Tomorrow » beside the view of that name: it now names weekdays with their month).

Spec deviations, decided: the channel filter is « All » or « My favourites » (the favourites ARE the
person's own set of channels: one way to choose them, not two); every picture goes through `apiImageProps`
(the credentials travel with the address under COEP `credentialless`), not `apiResourceUrl` alone.

A defect of an earlier lot, fixed here: the technical map's `t.media` brick named an icon (`clapperboard`)
the maps' table did not know (`map-icons.tsx`).

Evidence: vitest 47 passed in the Média suite (the page, the panels, the hooks' requests, every state, the favourites' order, ceiling and failure, the dialogs' identity, the grid's geometry) and 41 in the destination and map tests; the 47 frontend guard files (1 511 tests) green; `tsc --noEmit --incremental false` clean over the whole tree; eslint clean with CC bounded at 15 (the two hotspots split); the a11y, react-hooks, CC and double-cast ratchets hold on every Média file (`lint:frontend` stops on a double cast in `e2e/smoke/zz-diag-contract.spec.ts`, another session's untracked spec of 01:10); i18n parity across the six languages, no key left unread, the generator equal to the locales. Hermetic Playwright (`e2e/smoke/dashboard-media.spec.ts`, mocked API, a build of an isolated copy served on 3102): 4 passed — the header's order, the guide on the guide's clock, the broadcast whole with the focus returned, a star saved with the whole list, the grid opened on the half hour before « now », the cinema, a film whole, TMDB's logo loaded and its notice, a phone in dark with no overflow, axe clean on every scanned screen, the dock whole at 1 064 px; the nine screenshots looked at (1 280 light, 390 dark, 1 064), and every flaw they showed fixed and looked at again. Backend: Média unit 345 passed, integration 58 passed on PostgreSQL (the covered days, the published ceiling), mypy strict clean on the domain, 5 816 cross-cutting guards passed (red: the two documentation guards reading the git index, and an order-dependent installer test fixed here, below).

Cold review (inline, every file and line, the guards and the browser as oracles), the defects found and fixed
before the report: a detail read could show ANOTHER broadcast's or film's answer (`useApiQuery` keeps the
previous `data` while a new request loads and after it fails) — an answer is taken only when it names what
was asked, and for a broadcast the channel too (several start at the same minute); two quick stars could
reach the server out of order (serialized saves); the favourites' ceiling was enforced and unpublished; a
guide still being prepared after its retries offered nothing; `tomorrow` (a whole day) was drawn with
pictures and without its moments; two chips named « Tomorrow »; a bare `<img>` would have reached the proxy
without its cookie (the credentials guard); the TMDB notice was the old wording and its logo missing; the
grid's channel column was 144 px on a phone where the line of « now » assumed 176; a slice's failure row in
the grid would have put its button 5 760 px away; the heading levels jumped (h1 → h3 on the cards, h2 → h4 in
the dialog) and the « live » badge fell to 4.46:1 in dark (axe, in the browser); English read « 09:10 PM » and
« 27 Fri »; the request's identity depended on the order chips were pressed in; an unused key; an ad-hoc
`slice(0, 2)` of a language; two functions past CC 15 (24 and 17), split.

Also fixed, outside the lot: `test_installer_wizard_backend_alignment.py::test_new_capability_defaults_boot_the_real_settings` imported `scripts.install` without the repository root on the path and passed only after a sibling test had put it there (alone, or first on an xdist worker, it failed): one helper, `_repository_on_path`, called by both. Seen, not ours: `task test:markers` stops on two Writing tests sharing the basename `test_native_editor.py` (unit and integration, staged): one needs a unique name.

### Lot E — the settings section (2026-11-27)

Built: the token `media` (Preferences / Voice & Media, beside the radio) in `settings-sections.ts`, its
renderer, its glyph and its search entry (keywords in six languages), gated on `mediaEnabled =
mediaMounted(config)`: the deployment flag, read in the door module (`lib/media/availability.ts`),
because the person's choices are a RECORD (ADR-280) — readable under the operator's switch, the
controls closed and the reason said (`InfoBox`). The section (`components/media/settings/`): the
country (a served country, or « follow my language (France) », sorted in the reader's language), the
view each tab opens on, the favourite channels (named from the shown country's channels, removed
through `RowActions`, added from that country's list — read again when the country changes — the
API's ceiling said and closing the list).

One writer of the choices for every surface (`use-media-preferences-writer.ts`): a change shows at
once, saves leave one at a time carrying only their fields, merged; a failure rides with the next
change, or is said with the server's choice put back. The guide's stars go through it now
(`use-favorite-channels.ts` keeps the toggle and the ceiling). The page's way out: a country no source
serves offers « Choose another country », the section's deep link.

Spec deviation, decided: the constellation node waits for lot G — a node is an exact tally or a switch,
and a preferences row is neither; the watch list will be the tally.

Evidence: vitest — the Média suite 55 (the section's own 8: the one field each change sends, the
channels read again for a new country, the ceiling, the record under the switch, a failure put back, a
failed read and its retry, the channels being prepared), the settings tables 200 and every settings
test; the 47 frontend guard files (1 511 tests); `tsc` clean but for the other session's
`workbench/mail` work in progress; eslint and Prettier clean; the four ratchets hold on every Média
file; i18n parity. Playwright 8 passed (the page 5, among them the country's way out; the section 3:
one field per change, the record under the switch, a phone in dark with nothing overflowing), axe clean
(WCAG A/AA on the section, as every settings journey scans its own), the screenshots looked at.

Cold review, fixed before the report: after a change of country the channels to add from were still the
old country's (their read named no country, so it was never read again) — the read names the country
shown; the « follow my language » option was cut on a phone — a shorter wording in six languages; two
notices drawn by hand — `InfoBox`; TypeScript kept a ref's field narrowed to the `null` written before an
`await` (a change queued meanwhile was typed out of existence) — the queue is read through a function;
ten fixtures listing every deployment flag, and the deep-link tokens' count (74). Noted, not changed: the
shared `SettingsSection` title is an `h3` in every section, which axe's best-practice `heading-order`
reads as a skipped level — a choice for the whole of the settings, the owner's to make.

### Lot F — the assistant: tools, cards (2026-11-27)

Two routable domains (`broadcast`, `film`), declared in `program_domain_configs.py` (the taxonomy sits
at its size cap), gated by the mount flag in `FLAG_GATED_DOMAINS` and switched by the operator through
`CapabilitySpec(MEDIA).agents`; `habits.need_domains` decides both `_NOTHING` (a « tonight on TV »
routine is lot I's call); the semantic type `tmdb_film_id` bridges a broadcast's matched film to the
film's details. Five read tools (`media_tools.py`) on the page's doors: the person's country, else
their language's, and a country asked for is one the section serves or the call is refused naming
them; a guide read starts the refresh it is owed. Two cards (`broadcast_card.py`, `film_card.py`, pure
facts in `media_facts.py`, the page's words in `core/i18n_media_cards.py`, held equal to the `media.*`
keys by `test_i18n_media_cards.py`), drawn by `lia-cards-media.css` inside the one shell; the four card
ligatures are declared in `Icons` and mapped to the account's icon style. Twelve Media cases joined
the browser corpus (978 lines added, no existing case changed).

Evidence: unit — the tools 48, the cards 30, their facts 51, the vocabulary 3, the windows 23 (one
reach rule for the route and the tool); the agents, Média, core, semantic and root-guard suites
(27 709 before the review); `tests/agents` 1 115; mypy strict clean on every file; the 12 frontend
guard files (562: shell, tokens, icon census, trailing cards). Playwright: the Media cards 5 (images
through the API proxy, the guide's clock in each language, layouts at 1280/390/320 px, doubled text,
nothing out of a card — the measure proven on a planted word — axe clean) and the corpus-wide card
journeys 31 (alignment, motion, reference) with the Media cases in; every capture looked at.

Found by the tests before the review: « science fiction » did not reach TMDB's « Science-Fiction »
(one `name_key`, spaces and dashes out, for channels and genres); the boot refused the two undecided
domains (`need_domains`); MEDIA_ENABLED is dropped by the test harness with the developer's
environment, so the registry smoke never invokes these tools — their wrappers are invoked in
`test_media_tools.py`.
After the review the manifests reached 630 logical SLOC against the 600 cap: the wordings both the
manifests and the `@tool` schemas read moved to `media/wordings.py`; the context types stay registered
with the manifests (the `health` precedent, imported at boot under the same flag as the tools), and a
test holds every tool's `context_key` registered.

Cold review (two reviewers, the tools and the cards), all fixed: an empty « exact » answer where the
guide could not look — a guide with no genres, a day it does not cover — now refused with what it
covers; a country never validated (« UK » answered « no source serves UK », « France » read FR); names
on a guide being prepared refused as unknown; a cut that split channels with a false header — whole
channels kept, « n of m channels shown »; `then` promised for the live view and never sent; a cinema
total stated exact on a listing TMDB served in part; detail reads overwrote the shown list (now
`ContextSaveMode.CURRENT`); a release date misdescribed; a refused key and a rate limit reported as
« TMDB did not answer »; the genre list read when no genre was asked; broadcasts carrying neither
country nor zone; bounds published but not enforced (genre names) or retyped in prose (defaults,
TMDB id, the moments' hours); the day reach one day wider than the route's. Cards: English hours on
a 24-hour clock; ties rounded to even (7.45 → 7,4 against the page's 7,5); a teaser called a
trailer; Spanish counts ungrouped; « Other » drawn for a guide's silence; icons outside the account's
icon style; runtime, release and publisher not in the page's words; ASCII brackets in Chinese;
« not rated » judged on an unreadable average; a test that could not fail (now: the same bytes
whether read on air or the day after) and an overflow check blind inside a card.

Left for the polish pass (lot K): the « synopsis only in … » note (a language named in the reader's
language needs a table beyond the six); the French no-break space before « : » in « Titre original »
and « Classification » (the page's locale has the same plain space); a card's header column at 320 px
with doubled text.

### Lot G — the watch list, where a film airs, a reminder, the calendar (2026-11-27)

Delivered (spec above):
- **Server.** `media_watchlist` (migration `c3a91f6d2b84`, single head; unique per account and
  film; the ceiling `MEDIA_WATCHLIST_MAX` counted under the account's advisory lock in the
  keep's own transaction; purge and export through `user_data_map`); `media/watchlist.py` (the one
  writer, shared by the routes and the tool); routes `GET /media/watchlist` (the record: readable
  switched off, where its films air read only while the section is on), `GET /media/watchlist/ids`,
  `PUT`/`DELETE /media/watchlist/{tmdb_id}` (TMDB read with no session open, ADR-304),
  `GET /media/cinema/films/{tmdb_id}/airings`; `reminder_lead_minutes` published in the choices
  (the page computes the reminder from it alone); the counted constellation node `media`.
- **Where a film airs**: ONE door, `tv_airings.airings_of` — a read of the guide like any other
  (recorded, starting the refresh it is owed), on one snapshot; `GuideAirings` says where the
  guide's days end (`covered_until`) and whether its counts are exact (every upcoming film-like
  broadcast identified). « Not known » (`None`: no guide, coverage ended, read failed, a title
  still pending) is never « nowhere ».
- **Assistant.** `get_watchlist_tool` (the whole list, bounded by its ceiling) and
  `update_watchlist_tool` (`reversible`, `REASON_UNDONE_BY_ONE_CALL`) in
  `media_watchlist_tools.py`; `get_film_details_tool` answers `airings`, `airings_total` (null
  when not known) and `tv_guide_until`; shared support `agents/media/tool_support.py` (declared
  `NOT_A_CAPABILITY_READ`); output schemas in `agents/media/output_schemas.py` (the manifests
  module was at its SLOC cap). The film card draws « On TV » (first broadcasts on the guide's
  clock, how many more exactly; nothing when not known; never « kept »).
- **Page.** One writer `use-watchlist-writer.ts` (a change shows at once, one save per film, only
  the last word sent, nothing the server already holds, a keep the ceiling admits thanks to a drop
  waits for that drop, a failure undone and said); `WatchToggle` (`aria-pressed`, stable names);
  « My list » (`?tab=cinema&view=watchlist`, `CINEMA_TAB_VIEWS`) with its count and ceiling, an
  empty state leading back to the cinema, the keyboard kept when a film leaves; « On TV » in the
  film's page (none before the guide's end, not known, partial); a broadcast's « Remind me »
  (`use-broadcast-reminders.ts`, owned by the TV panel beyond the dialog, the exact instant sent,
  a press too late said) and « Add to my calendar » (`useHandoffNavigation`, the person's clock);
  `useReminderCreation`, the one creation door `useReminders` uses too.

Evidence: unit — media 70 router tests, tools 24 + 52, cards 44, the agents and semantic suites
21 974 passed; the touched suites with the root guards 12 674 passed (the two index-reading doc
guards red until the new files are staged; `doc_audit --include-unstaged` and
`doc_maps --include-unstaged`: 0 living broken link, maps up to date); integration on PostgreSQL 69
(the list's race for the last place and for one film, the table's own uniqueness, the account's
cascade, airings in start order with the cut stated, a coverage ended, a title pending); web —
vitest 110 for the section, 1 524 guards, the four ratchets hold; browser — 13 journeys without
retries (keep from a poster, My list, the film's « On TV », a reminder said in place with the
keyboard handed on, the calendar's hand-off, a phone in dark), every screen looked at.

Found while building, fixed: a 0 that meant « not read »; the guide read outside a tool's `try`; a
unit test that reached a real PostgreSQL (the film tests now refuse any real session, proven to
bite); a second DELETE for a word the server held; the focus lost when the last film leaves the
list (the keeper must live in the component that owns the read) and when a reminder is set inside
a Radix dialog (its FocusScope never lets the focus be « lost »: the leaving button hands it on);
the poster frame stretched by a tall lead at 320 px; a schedule's lines indented by the answer's
prose; a lazy still beyond Chrome's look-ahead in a long thread (the spec asks its pictures at
once); the media tool support undeclared for the direct-client guard; a constellation slot and the
capability route table forgotten.

Cold review (two reviewers, server and page), all fixed: the airings count claimed exact past the
guide's coverage, with titles pending, and on a guide nobody refreshed (now the door above); an
unbounded `offset` (now 422); TMDB's and the guide's titles in the tool's trusted header (now data
only); the model not told what « not known » means (nullable outputs, a sentence); the tool reading
100 of 200 films; three tests that could not fail; two docstrings describing behaviour the code
does not have; a reminder created twice when the dialog closed during its request; the focus lost
on the last « Show more » (the page that arrives takes it, in both lists); a failed read of the list
silently removing every bookmark (now said, with a retry); the fall-back night (an exact instant);
a keep racing a drop to a 409; a reminder armed in the past; My list's loads unannounced; two
clocks side by side unnamed (the person's zone named when not the guide's).

Not built, owner decision pending: free evening slots (options a/b/c in the spec).

Left for the polish pass (lot K), seen on the screenshots: the active « My list » chip scrolled out
of the views row on a phone; the film page's « To watch » at its bottom; the « On TV » icon the same
camera as the film's in the fluent style; a narrow card with doubled text breaking words beside
its poster.

Seen, not ours: `WordInsertBar.tsx` (tsc, Rédaction) and `TicketRow` in the e2e helpers (the
board's contract) are other sessions' work in progress.

### Lot H — the AI: tonight for me, a search in plain words, why watch it, a translation (2026-11-27)

Delivered. The switch `PlatformCapability.MEDIA_AI` (family `media`, ceiling `MEDIA_AI_ENABLED`, off by
default, enforced on its routes — the routes ARE the ability —, off the capability map with its reason; the four templates
and the four living files, the local `.env` following its own `MEDIA_ENABLED`; `/config` publishes
`media_ai_enabled`; the route table regenerated). The slots `media_curator` and `media_translation`
(structured output, low power, defaults copied from the Tools' assists with their own output caps,
the factory's list, two seed lines, migration `d4b82e6f1a37` — the assists' row, else the response's,
floors held, an existing row kept — the admin's words in six languages). One door
(`domains/media/ai/door.py`): a click is a context that counts its outcome whatever happens
(`media_ai_requests_total{feature, outcome}`, panel 82 of dashboard 10; `failed` once the slot was
asked, `error` for what broke before it), a kept answer is served
first for nothing, otherwise both ceilings are asked before any model, the spend captured and billed
to the account on success and on failure (task type `media_ai`, source `user`), a ceiling the
structured door meets mid-click still a ceiling, an empty answer a failure, nothing retried; five
refusal codes (`errors.py`), paired with the page by a test. One structured call (`llm.py`): the
whole request — prompt, schema as sent, the slot's output budget — must fit the slot's window or
the click is refused before any client is built. The answers are read leniently (`answers.py`, no
schema bound a model could break): each prompt states its bounds through a placeholder, the code cuts
a reason or a brief on a word and resolves every value against its vocabulary. The four features:
tonight (pure ranking, a rated film only past the cinema's minimum of votes, ties by the guide's
order, a pick over is no pick; its REASONS kept per account, country, TV day — the country's,
whatever the guide's state — language and picks, laid on a fresh answer, so where the picks come
from and the cinema's state are read anew; an answer giving no pick a reason is a failure, never
kept), the search (the tab's vocabulary listed below the marker, the
moments from the guide's own table, genres only where the guide gives some and never one the page
has no chip for, a value copied with its listing's annotation still read, a value naming nothing
counted never echoed, a cinema TMDB cannot read refused before any model, nothing kept), why watch it (facts only, shared per facts and
language, a broadcast's brief kept until it ends) and a translation (read on the server, refused
when there is no text or it is already in the reader's language — the broadcast's detail now
publishes its guide's language —, the source named to the model by its ISO 639-1 code, so a
language outside the six is never renamed). Declared: the spend road (`CALLER`, accountant `tracking.py`), the
TMDB importers (`NOT_A_CAPABILITY_READ`), the four prompt names, the prompt cache's marker and the
bounds before it, the bounds guard's wrapper, the key families (tonight `USER_CACHE`, why and the
translations `GLOBAL`); the metric count realigned (704) and `AGENTS.md` regenerated. The readers
registry declares the door (`NOT_A_READER["media_ai"]`, with its reason), its guard following the
door's billing class among the funnels. The page: `useMediaAi.ts`, `lib/media/ai-errors.ts`
(a pause's wait in minutes, a switch closed between two clicks, a moment's limit; a retry offered
only where another click may get past), `mediaAiAvailable`, tonight's card above both tabs (a pick
opens its dialog in its tab through a numbered request each panel derives during render), the
search on both tabs (the guide's named channels a row of removable chips, the keyboard kept), why
and the translation in both dialogs (ONE button switching translation and original), 41 keys × 6.

Evidence (as delivered; after the review below). Unit 111 (the door, tonight, the search, why and
translations, facts, the call, the router, the web pairing); the slots' migration on PostgreSQL 8; the guards and the touched suites on 8 xdist
workers: every test passes but the two documentation guards, which read the git index and wait for
the new files to be added. Web: Media 115 (tonight's card, the search, why, the translation, the panels'
and the page's AI blocks, the refusal reader), `tsc` clean but other sessions' `WordInsertBar` and
`TicketRow`, ESLint clean, the a11y, react-hooks, CC and double-cast ratchets hold. Browser, against
the isolated build: 17 journeys (the Media destination and the Media cards of the chat), four of them
the AI's — tonight with its reasons and its cost, a TV pick opening its broadcast with « why watch
it » taking the keyboard, the film pick opening the cinema with its synopsis translated, the search on
both tabs with a named channel removed and the keyboard kept, a phone in dark without overflow, and
nothing drawn with the AI off — axe finding nothing; screenshots `media-ai-*` in
`apps/web/e2e/test-results-media-h/`. Offline counts (o200k, typical cases): tonight 751 tokens + a
192-token schema, the TV search over 150 channels 1 555 + 287, the cinema's 624 + 287, why 507 + 70,
a 1 400-character translation 459 + 66; outputs bounded by their schemas and stated bounds. No paid
measurement: it waits for the owner's budget.

Found while building, fixed: an unregistered `media_ai` reader entry the guard refused as stale; the
route walker bypassed by a test; two functions over the CC cap (the broadcast dialog's body, the
translatable text) decomposed; axe's heading order (the picks under the card's own level); in a
Radix dialog the focus is never « lost » once the commit is over, so the brief takes it in the very
commit that removes the button (a layout effect), measured in Chrome; tonight dated in UTC when the
guide was not ready.

Cold review (three lenses — server, page, journeys —, every finding verified in the code before
acting), 24 distinct defects, all fixed. Server: anything breaking before the model was counted as the
slot's failure (`error` added, its metric and panel descriptions); tonight kept its whole answer, so a
pick's provenance and the cinema's state went stale (the reasons alone are kept and laid on a fresh
answer, an answer giving no reason a failure never kept); the search offered genres to a guide that
has none, offered the one the page has no chip for, and resolved nothing for a value copied with its
listing's annotation (`genres_available`, `SEARCHABLE_TV_GENRES`, annotations stripped — a channel's
own parentheses kept —, the prompt saying both); a synopsis in a language outside the six was named to
the model as the instance's default (its ISO code); the capability declared a service gate it does
not have (`route_enforced` alone); the readers guard did not follow the door's billing class (`_Bill`
among its funnels, the entry declared); a comment sat on the wrong slot; the guide's language had no
integration oracle. Page: a switch closed between two clicks was never recognised (`capability_disabled`,
the guard's own code, pinned to the API by a pairing test); a refusal was shown under the previous
search's success and words naming nothing reset the person's filters (the call reset first, nothing
applied unless named); the guide's answer landed on the choices captured when it was asked, undoing a
day picked meanwhile, and a day or moments named where the view cannot read them acted out of sight
(`apply-search.ts`, pure: the latest choices, the whole day where they are read, nothing unread kept);
genres named on « My list », which reads none, were set and invisible (they land on the cinema's
listing); a panel's link change forced its tab, so an answer landing on a tab the person had left
brought them back (functional updates, the address written by an effect after each change, never at
the first render); tonight's answer took the keyboard on a bare container (its first pick now) and
did not name the guide's clock to a reader on another one; the translation was offered and named for
the address's language, not the account's the server translates into; a dead key ×6. Tests added for
each: the refusals of why and the translation (TMDB twice, a broadcast gone, a start out of reach,
counted `refused`, no prompt), a Chinese guide for a `zh-CN` reader, a Korean synopsis by its code, a
tie the alphabet would have decided otherwise, the availability matrix, both dialogs with the AI off,
the costs of a search, a brief and a translation, the first pick's focus, the clock named; the two
subtle ones (the tab not forced, the latest choices) proven to fail against the old behaviour. In the
journeys: the operator's switch off with the ceiling on (no control in either dialog, a synopsis that
would be translatable), the tokens of why and of a search, the first pick's focus, the clock named.
Found by the gates: a write to the ref a hook returned (unneeded, removed: one search is ever in
flight); the phone journey claimed dark while emulating the system's scheme, which the account's theme
overrides (dark asked of the account, the `dark` class asserted, the screenshot now dark).

Evidence after the review. Unit 131 (`domains/media/ai`); the guards and the touched suites 1 677
(prompts, feature switches, spend roads, bounds, logs, metrics, key families, file sizes, CC);
integration 34 on PostgreSQL (the guide, its language now asserted, and the slots' migration). Web: Media 140 in 13 files, `tsc` clean but other sessions' `WordInsertBar`
and `TicketRow`, ESLint clean on every touched file, the a11y, react-hooks, CC and double-cast
ratchets hold. Browser, against the rebuilt isolated copy: the 17 journeys, then the phone one replayed
in the account's dark; screenshots `media-ai-*` in `apps/web/e2e/test-results-media-h/` and
`test-results-media-h-dark/`. Seen, not ours, NOT locked: the CC and react-hooks ratchets read gains
in other sessions' files (`ChatInput`, four settings sections, `JournalsSettings`).

### Lot I — the airing alert of a kept film, the home card « Tonight on screen » (2026-11-27)

Delivered. Tonight's picks have ONE implementation (`domains/media/tonight.py`), read by the AI's
« tonight for me » and by the home card: three broadcasts of tonight's prime time on the person's
favourite channels when one airs something, else on the guide's main ones, a rated film first, then
the guide's channel order; the cinema's best-rated film; the person's kept films airing in the guide's
evening, through the ONE airings door. « Tonight » is the evening under way or ahead (`tonight_of`):
past 01:00, the next one. The home card (`briefing/media_card.py`, `media_schemas.py`, `MediaCard.tsx`)
is cache-eligible (TMDB is a slow source the progressive load never waits for) for two minutes, says
why each source has nothing, opens each broadcast ITSELF on the Media page (the address names it,
`channel` and `at`; the page opens its dialog once and the address then names the view alone) and is
hidden by the one verdict on the section the header and the page share. The airing alert: a switch in
the Media settings (`media_preferences.airing_alerts`, migration `e7a5c2d94b18`), an hourly sweep of
the scheduler leader (`infrastructure/scheduler/media_airing_alerts_runs.py`), on the person's own
hours and clock, each kept film's earliest airing within the lead told at most once a TV day of the
guide, CLAIMED by one conditional `UPDATE` (opt-in still on) and committed before the push, through
the proactive seam, which claims and settles the register's action from the delivery's result; the
tick's read of the guide filed in the register as a `scheduled` consultation (`media_airing_alerts`)
beside its act, as the weather alerts' is; the words in six languages, a third party's quoted
literally, the link opening the airing itself. Four settings checked as a matrix at boot (an empty
window, a lead shorter than the interval refuse it), two counters with their panels.

Cold review (three lenses: tests, page and integration, server; each finding verified in the code
before acting), about thirty findings, all fixed. Server: a film re-timed by the guide, a timeshift
channel's copy or a second showing the same day was told again (the claim now fences a TV day of the
guide, `day_start`); the cinema the instance does not serve read as « could not look » on every load
(`disabled`, said by nothing); one film-like title undecided anywhere silenced every alert and the
kept block (`undecided_from`, `identified_before`: only what starts before the identification stops
is told, the card exact over its evening); between 01:00 and 06:00 « tonight » was the evening just
ended, claimed empty (`tonight_of`, the AI's kept answer held until that evening ends); a guide whose
coverage stops before the evening said « nothing left » (unavailable unless a pick was found); the
settings were never checked together; the sweep's reads were filed nowhere while the card's were
(the runner moved to the infrastructure, the register's door being `agents`'); a section not
configured was filed as a failed consultation by the briefing's recorder, for every section
(neither a read nor a failure, ADR-263, two tests); the card's cache outlived the operator's switch
(hidden by the shared verdict), the person's own changes and the TV day (two minutes, stated); a
docstring promised every channel to an unranked guide. Page: a pick far down the guide's channels was
not on the view its link opened (the address names the broadcast; the dialog reads it whole, says a
broadcast the guide no longer holds, offers a read again after any other failure); a known cut of the
kept airings was silent (« at least », `kept_found`/`kept_exact`); an empty cinema said nothing; the
list's heading was grey text (a heading with its themed icon, the list named by it); the film's rating
was hidden from its link's name; the guide's clock was named over a card showing no hour; the settings'
description and search words ignored the alert; a stale docstring. Tests: the two clocks of an alert
(a New York reader of the French guide: 18:20 said, the 27th's TV day linked), the hours on the
person's own clock (Paris, New York, Tokyo, both bounds, read from the settings), the start order, an
evening airing already over, the guide's query (view, country, day, page), the session closed before
every read of the card, the TV day never the guide's, the title as kept and a channel quoted
literally, the sweep's pages followed to their end, the lead read from the settings, the switch read
per person, every instant relative to the instance's lead and hours; on PostgreSQL: a film claimed
once a TV day and never backwards, a deleted account never listed nor served, a person read with their
own clock and their guide's, a country withdrawn, the window, an airing begun, the switch; the
settings switch « at once » proven before the API answers, its second toggle refused; the kept link
built on a coherent evening. Two regressions the review named (the two zones swapped, the UTC hour)
proven to fail the new tests (1 and 9 failures), then restored.

Evidence after the review. Unit 3 476 (media, briefing, config, the media tools, effects, shared,
startup, the size, cycle and env-template guards; one pair of effect-label tests seen failing once
under xdist, passing alone, in sequence and in three parallel replays: files another session is
editing); integration 86 on PostgreSQL (media, briefing; the airing alert's 16). `mypy` clean on
every touched source. Web: 712 tests in the Media and dashboard folders plus the settings (11), the
address (38) and the AI cards (29); `tsc` clean but another session's `WordInsertBar`; ESLint clean;
the a11y, react-hooks, CC and double-cast ratchets hold (gains in other sessions' files, NOT locked).
Browser, against the rebuilt isolated copy: 24 journeys (the home card in light at 1280 and in the
account's dark at 390 with the guide's hour asserted, a broadcast a link names on a channel the
guide's first page does not hold, the settings, the chat cards); screenshots in
`apps/web/e2e/test-results-media-i/`. Not done here: `briefing:media` and the sweep's register rows
read on a running instance, a paid measurement (none needed: no model is asked).

### Lot K — the polish pass (2026-11-27)

Delivered, every surface looked at as an image (1280 and 390 px, 320 for the chat cards with the
text doubled; light, dark and OLED), the spec's eleven points:

1. Tonight's picks on a phone are compact rows, a thumbnail beside the words, which break where
   their language allows (`TonightCard`).
2. A row of chips keeps its pressed chip in view when it changes from OUTSIDE the row (an address,
   an answer): the row scrolls, never the page; the person's own press moves nothing; a row in a
   tab kept mounted but hidden waits for its box (`ChipGroup`).
3. The film page: « To watch » beside the rating, at the row's end whether the rating is known yet.
4. A guide whose days end at midnight is named by the first day it does not hold, the day alone:
   « No broadcast before Fri, Dec 4 » (`guideUntil`), never « 12:00 AM »; « avant le », « vor ».
5. « On TV » draws the page's television glyph (`CalendarClock`, its TV tab's) in the chat too.
6. The chat cards at 320 px with doubled text break no word beside a poster: the header column
   wraps on words, the poster yields, the reading runs under it on the card's width.
7. French typography: a no-break space before « : ? ! ; » in every Media string, page, home card
   and chat cards, held by a test.
8. The synopsis note: the page names any language Intl knows (`namedLanguage`, never a code shown
   as a name), the card names the six and says « another language » beyond them (no CLDR on the
   server: Babel would be a new dependency, the owner's call); TMDB's `cn` is read as Cantonese
   (`yue`); the note stands before the words it is about, which carry their `lang`.
9. The AI's cost line is the house's own (`LLMUsageBadge`).
10. The home card's film set apart from the picks as the kept films are.
11. The rest of the sweep: the grid's channel names on a phone (the logo gives the name its room),
    the broadcast dialog's facts parted as the card's (a row with a gap, the hours and the
    duration held whole), « Directors » and « Cast » headed by their themed icons, a chip's focus
    ring whole in a scrolling row.

Cold review (two lenses, server and page; each finding verified in the code before acting), 21
findings, all fixed. Server: the card named the six languages only and said nothing beyond them;
the note could be false (the overview's region fallback took another language than the one named:
`_overview` now returns the language it used); codes reconciled by hand (`split('-')[0]`) instead
of the declared door (`canonical_language`); a `{language}` placeholder colliding with
`media_card_label`'s own parameter (a `TypeError` on the first foreign synopsis: positional-only);
no `lang` on a foreign synopsis (a voice read it in the page's language); the note's tests built on
a payload no producer emits; no rule held the French no-break spaces; `cn` shown as a code. Page:
deselecting a genre scrolled the row (the first pressed chip changed under the finger); a row in a
hidden tab marked its chip shown and never brought it in; the focus ring clipped at a scrolling
row's top; `nowrap` on every part of the dialog's line (a regional channel's name overflowed) and a
« · » left at the end of a wrapped line; German « bis » and French « d'ici le » reading the first day
not held as covered; 55 px left for a channel's name on a phone; the toggle at the row's left while
the rating loaded; a 104 px text column with no wrapping beside tonight's thumbnail; two headings
without their icon; two journeys asserting less than their comment (the note never named, the
hours' range checked at 1280 px where it never wraps).

Found after the review. At the image: the dialog's duration cut in two at 320 px (« 1 h » /
« 45 min »: held whole); « On TV » still drew the film's camera in the fluent style (`live_tv` went
to the clapperboard, whose fluent drawing is `movie`'s: now the page's television glyph, a test
comparing the two drawings in the three styles). By lot J's full frontend run, two gaps of earlier
lots: the browser's card contract (`MarkdownContent.card-reference`) never learned the Media
references lot F added to the corpus (12 failures; it now holds their facts, the note's count and
the synopsis's language), and lot I's airing switch, disabled while the operator switches Media off,
was not declared to the busy-not-disabled guard (declared with its reason, ADR-280). Lots F to I
ran their folders, never the whole web suite: that is how both stayed red until lot J.

Evidence after the review. Backend: `mypy src` clean (4 804 files); 4 178 tests (media, the chat's
display, the Media labels, the settings matrix, briefing); Ruff and Black clean. Web: the Media,
`lib/media` and dashboard-card folders 341 tests; the guide panel and page 36; the chat's icons 20
(the new test failing on the former mapping in the three styles, and in fluent alone once its
identity check is set aside: the drawings compared are the defect); the card contract 162; the chip
row 5 (the own-press test failing without the mark, before and after the hook owns its refs).
Browser, against the rebuilt isolated copy: the four Media journeys, 24 tests (the dialog at 320 px
with the largest text: each fact held whole, the long name breaking, nothing sideways; the synopsis
note before its words in five languages, none in French); screenshots in
`apps/web/e2e/test-results-media-k8/`, the broadcast and film cards looked at with their glyph.

### Lot J — docs and final gates (2026-11-27)

Delivered: ADR-401 (what Media reads comes from declared sources; a kept film is told at most once
a TV day), `docs/technical/MEDIA.md` (its values pointed at their constants), the `docs/INDEX.md`
rows and the ADR index entry, the living maps (the functional brick `f.media`, decision 401, their
words in six languages: 65 functional bricks, 399 decisions), the FAQ section « Media » in six
languages (9 questions), `docs/knowledge/48_media.md`, the README's line, the public counts
realigned (398 ADR files, ADR-401 latest), `AGENTS.md` regenerated.

Final gates, on the final tree: `task test:frontend:coverage` passes (1 840 files, 25 336 tests,
every global and scoped threshold held; global statements 88.27 %, branches 82.58 %, functions
86.21 %, lines 89.76 %); `task lint:frontend` passes (ESLint, the a11y, react-hooks, CC and
double-cast ratchets, the world catalogue, `tsc` non-incremental); `task lint:i18n`,
`task lint:docs:preview` (the index-based `lint:docs` waits for the new files to be staged) and
`task test:markers` (73 591 tests collected, no orphan) pass; Ruff (`src`, `tests`), Black (9 904
files) and `mypy src` clean. Ratchet gains read in other sessions' files (react-hooks, CC) are not
locked.

Neighbouring defects the whole runs found, fixed (the owner's rule: an identified defect is fixed):
the meeting page test still asked for the cost breakdown the page no longer shows (the total alone,
owner request 2026-11-25); `mailAnalysisStore` held the stores under their 100 % (its « stop twice »
untested: four tests); ADR-400's sentence on scanned documents put the `how` guides past their
length budget in en, fr, de (tightened in the six languages alike, its facts kept); four files
another session had staged with unsorted imports (sorted: to be staged again); the duplicate test
name `test_native_editor.py` broke `task test:markers` (the two `writing` test folders made
packages, as their neighbours are).

Not run: the full backend unit gate and `task ci:fast` (the owner's rule for this session); the
integration suites since lot I (86 on PostgreSQL then; lots K and J changed no repository, model
or migration);
`briefing:media` and the sweep's register rows read on a running instance; a paid measurement (none
needed). Open for the owner: stage the 189 new files; re-encrypt `.env.encrypted` and
`.env.prod.encrypted`; the free evening slots (lot G); naming a synopsis's language beyond the six
on the server (Babel, a new dependency).

## Second programme — the interface rejected, redone phone first (owner, 2026-11-27 evening)

The owner rejected the interface lots D to K delivered: « not professional on desktop and even
less on a phone: empty areas, thumbnails badly used, filters scrolling sideways with a scrollbar
underneath ». Asked for: a top-tier, ergonomic, responsive, beautiful interface inside the
application's theme, inspired by its phone screens and going beyond; precise notification
settings; every defect met on the way fixed. Asked while the work was under way (he watches the
dev instance): no « not for under 0s » mark, « Search » as the field's word, every broadcast of
a view drawn alike (title, description, hours, type, duration), preferred TV and cinema genres in
the settings, a film's country among the cinema's filters, producers beside directors.

| Lot | Content | State |
|---|---|---|
| N | Pictures drawn for their frame: `GET /media/images/{ref}?variant=row|hero|logo`, composed by the server (`domains/media/image_variants.py`), `MediaImage variant=` / `wideVariant=` | done |
| L | The page redone phone first: one-line header, four guide modes and three cinema modes on one row (`lib/media/modes.ts`, `Segmented`), day stepper, filters folded behind one button with applied chips (`MediaFilters`), one card per broadcast, picture first on a phone, « on air » said on the picture, details as a sheet on a phone (`media-sheet.ts`), cinema shelf of three posters, the list as rows, tonight's question in the AI corner | done |
| M | Settings: the airing alert's lead and hours, the reminder's lead, per person (migration `f8b6d3a05c29`) | done |
| O | Preferred TV and cinema genres (settings + « My genres »); the cinema narrowed by a film's origin; guests and producers | done |
| P | Tests adapted (vitest, e2e), full web suite, docs (MEDIA.md, ADR-401 amendment, FAQ ×6, knowledge 48), gates, cold review | done |

Measured before designing (dev database, one evening of the French guide): 30 channels, every one
with a logo; a picture on every prime-time broadcast; titles up to 133 characters; 43 % of the
pictures are 3:4 portraits (a landscape frame showed a band of them); a source weighs 93 KB at the
median and a 480 px logo 133 KB, against 5.6 KB and 1.7 KB once composed for their frame.

Proof with real content: `apps/web/e2e/smoke/zz-media-look.spec.ts` (TEMPORARY, DELETED at
the close) reads an evening and a page of films kept outside the repository and photographs
each screen; screenshots under `apps/web/e2e/test-results-media-look*/`.

### Log of the second programme (2026-11-28)

**N — frames.** A portrait frame (`tile`, 256 × 320) was first given to a card's side; seen at
the image with the real evening it showed 38 % of a still's width and cut the titles drawn on
them, so it was REMOVED: every still frame is 16:9 (`test_every_still_frame_is_landscape`), a
portrait shown whole over its own blurred fill. `row` grew to 480 × 270 (a card's whole width on
a phone at three device pixels). Measured on the 231 pictures of the evening: a source 106 KB at
the median, `row` 9.7 KB (23 ms to draw), `hero` 23.5 KB, `logo` 1.5 KB. The page and the API
share the frames' names (`test_the_page_asks_only_the_frames_the_proxy_draws`).

**L — the page.** Three passes judged at the image (390, 320 and 1280 px, light and dark, real
content: `zz-media-look.spec.ts`, deleted at the close). Pass 1: modes, filters folded, one card
per broadcast. Pass 2: the day row (the arrows wait for `sm` beside an evening's parts), the
film sheet's people in two columns, the origin's own label. Pass 3: the card's picture FIRST on
a phone, as wide as the card, the channel and the star laid on it (`ChannelOnCard`), beside the
text from `sm` (`MediaImage` asks `hero` on a phone and `row` from `sm` through a `<picture>`);
the day lines' hours in one column. Seen and fixed on the way: « 1re/2e partie » cut at 390 px,
« Aujourd'hui » cut at 320 px (the parts wrap to their own row there), two `rounded-md` the
radius guard refuses.

**M — a person's own alert.** Four nullable columns (`NULL` follows the instance), ONE door
(`preferences.effective_alert`, `effective_reminder_lead`), the bounds published (the shortest
lead is the sweep's step). The last look of the evening tells what no later look could:
`told_until`. A first rule ran the horizon to the lead past the reopening and told a film of the
next afternoon the evening before (twelve hours' lead); corrected before it shipped
(`test_a_film_of_the_next_afternoon_is_never_told_the_evening_before`).

**O — genres, origin, credits.** `cinema_origins.py` (13 countries, 6 parts of the world, boot
assert), origins read per film when a view is narrowed, kept a month, the unread counted
(`origin_unread`); measured on France's 160 films: 9.3 s for the instance's first cut, 3 ms
after. The filter reaches the page, the assistant's tool (manifest and bound schema held equal)
and the search in plain words (its prompt lists the enum). Guests and producers kept by the
guide's parser (2 883 guests in the French guide, 15 148 producers in the German one); a film's
producers and countries on its sheet, the assistant's detail and the chat card.

**P — gates.** Backend: ruff, black and mypy strict over the whole tree; Media and neighbouring
unit suites 8 547 passed; PostgreSQL integration 88 passed; the migration chain replayed from an
empty database. Web: `task lint:frontend` green (ESLint, a11y, react-hooks, complexity — two
functions decomposed to keep it —, double-cast, tsc); the full suite with coverage 25 369 tests
passed, thresholds held (88.29 / 82.62 / 86.25 / 89.79). Browser: the four Media journeys
adapted (26 passed), with geometric oracles — modes on one row, the first card in the first
screen, its picture 16:9 as wide as the card, no row of controls scrolling sideways (the oracle
proven on a row drawn to scroll) —, the card corpus journeys and `focus.spec.ts` (44 passed).
`task lint:docs:preview`, `lint:i18n`, `lint:hygiene`, `test:markers` green.

**Cold review.** The three-reviewer workflow failed on the account's usage limit and returned
nothing; the review was then made inline, at cold, on the riskiest points. Three defects found
and fixed, each with a test proven to fail on the former code: (1) the last look of the evening
ignored the scheduler's spread (up to its jitter, 9 minutes an hour, plus a 5-minute grace), so
a film of the night could still be missed (`look_gap`, `MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS`
shared with the registrar); (2) origins were kept only once every film had answered, so a read
cut short learned nothing (now kept one by one); (3) a reminder set to ring as the programme
starts said « 0 min before » (`set_at_start`, six languages); also (4) on a 12-hour clock a
day's hours ran onto the titles (a browser oracle measures the hours themselves).

Asked by the owner at the close: « Programme TV » → « TV », the tab and the register's domain alike (they name the section's two halves as a pair with « Cinéma »), in the six languages, the page and the server's register exports (`core/i18n_treatments.py`).

Then: « À 320 px de large, « En direct » passe sur deux lignes ». Measured in the six languages
at 320 and 360 px: the switchers' equal cells were narrower than their longest labels, 11 labels
on two lines and three out of their cells (« Prochainement », « Próximamente », « Prossimamente »).
`Segmented` now sizes each cell by its words and shares what the row has left (`auto` columns),
drops an icon first, and below 19.8em of the person's own text size lays three or four cells on
two rows: at the largest text a person can choose (20 px), a 320 px phone cut Italian's fourth
mode by 20 px. Two journeys hold it: one line per label at 320, 360, 375, 390 and 412 px in the
six languages (14 faults on the former build), nothing cut at the largest text (the overflow
measured before the two-row fallback). The person's fonts were measured too: the serif ones wrapped a two-word label between its
words at 320 px in Spanish and Italian.

Then (« traite ces 2 cas et toute amélioration ou correction restante »): no calibrated threshold
any more. A cell is never narrower than its label (`min-w-max`), the cells go in PAIRS that take
the next row when the row cannot hold them (four modes on two rows of two, three on two then
one), a pair that cannot hold its two labels stacks them; the browser decides from the labels as
drawn. An evening's parts take most of the row's leftover beside the day (the day keeping
`8.75em`, its name at the person's text size) and leave it, rather than tighten, when they do not
fit (Italian at 375 to 412 px: 9 px around a label, the chip's own padding, was 6 + 1). The lone
icon of « My list » is gone. Found on the way and fixed: the cinema's selection list cut its long
labels beside the AI corner and « Filters » on most phones (23 cuts in six languages at 320, 360
and 390 px, « Now showing » itself at 320) — `FittedSelect` reserves the CHOSEN label measured on
an invisible twin, and the two actions take the next row together; a cinema not set up answered a
prose 503, so the settings offered a Retry that could never succeed — `raise_service_not_set_up`,
a coded 503 on the cinema's four doors, said without a Retry. Four journeys hold the switchers
and the list (default font at five widths, the three widest fonts, the largest text, every
selection in six languages), each proven to fail on a mutant copy or on the former build.
