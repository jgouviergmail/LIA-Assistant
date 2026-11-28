# The agenda's weather — Implementation Plan

> **For agentic workers:** executed INLINE by the owner's rule (no subagent), task by task, TDD,
> cold adversarial review at the end of each task. No git action: the owner stages and commits.

**Goal:** Day and Week views of Tools › Calendar show, per day, the condition glyph, low/high and
rain chance, from the provider's days already cached for the Météo page.

**Architecture:** a days-only reading in the briefing's weather door (`GET /briefing/weather/days`),
accounted exactly as the Météo page; a hook that reads it once per visit when a Day/Week view
shows today or later; one compact `DayWeather` line drawn in the week band and, on a phone's Day
view, under the toolbar's day name.

**Tech Stack:** FastAPI, Pydantic v2, pytest; Next.js 16, React 19, vitest, Playwright + axe.

**Spec:** `docs/superpowers/specs/2026-11-26-agenda-weather-design.md`

## Global Constraints

- Google: one `days:lookup` at most per place and cache window (`weather:days`, shared); no
  current conditions, hourly page, alerts or reverse geocoding for this screen.
- Registers: billed (`out_of_turn_spend`), consultation `briefing`/`weather`, act route `weather_days`.
- No request session held across the provider call (ADR-304): the route authenticates through
  `get_current_active_session_for_stream`.
- Dates: a provider day (`date_iso`, the place's calendar) is drawn on the agenda day of the same
  date; no instant is computed.
- Layout: the phone toolbar keeps its height and its one line; the band grows by one compact line
  only when a shown day has weather; nothing overflows a column at 320/390/1280/1440 px.
- Copy reuses `weather_page.low`, `weather_page.high`, `weather_page.rain_chance`,
  `weather_page.source.*`, `common.label_separator`; FAQ in the six locales.
- Files under the logical-SLOC cap; raw palette inks only in a declared weather file.

## Review Focus

1. A person who shares a fresh position and never set a home → the weather is read at the
   position (Task 1 test `test_a_shared_position_without_a_home_is_a_place`).
2. Before 07:00 the provider's first day is dated yesterday → never drawn on yesterday's
   column (Task 4 test `drops days before today`).
3. A week entirely in the past, or beyond the provider's days → no request, no taller band
   (Task 4 test `reads nothing for a past week`; Task 6 e2e height oracle).
4. A narrow column (≈ 81 px desk with an open event, ≈ 92 px phone) with `-12°`/`-3°` and
   `100 %` → the line wraps inside its column, never past it (Task 6 e2e `expectInside`).
5. An unknown condition code → no 20 px emoji, the figures still drawn (Task 5 test).

---

### Task 1: The weather's place door accepts a shared position without a home

**Files:**
- Modify: `apps/api/src/domains/users/user_location_service.py` (new method after `get_person_places`)
- Modify: `apps/api/src/domains/briefing/weather_fetchers.py` (`_open_weather`)
- Test: `apps/api/tests/unit/domains/users/test_user_location_service.py`,
  `apps/api/tests/unit/domains/briefing/test_weather_card_fetch.py` (patch target follows)

**Interfaces:**
- Produces: `UserLocationService.get_effective_location(user: User) -> EffectiveLocation`
  — position (`source="last_known"`) when `get_person_places` gives one, else home
  (`source="home"`), else `NoLocationAvailableError`.

- [ ] Tests: home only → home; fresh far position + home → last_known; position close to home →
  home; **position, no home → last_known** (`test_a_shared_position_without_a_home_is_a_place`);
  stale position, no home → raises; not opted in, no home → raises.
- [ ] Run, see the new-method tests fail; implement on `get_person_places` (no second cascade).
- [ ] `_open_weather` calls it; existing card/page tests re-pointed; run briefing + users suites.

### Task 2: The place's name, from the geocoding cache only

**Files:**
- Modify: `apps/api/src/domains/connectors/geocoding.py`
- Test: the module's existing test file (`tests/unit/domains/connectors/` — find by import)

**Interfaces:**
- Produces: `async def cached_city_name(lat: float, lon: float) -> str | None` — the same key as
  `resolve_city_name`, never calls Google, never raises.

- [ ] Tests: hit → name (bytes decoded); miss → None and `google_reverse_city` not called; Redis
  down or failing → None.
- [ ] Implement sharing `_cache_key`; run.

### Task 3: `GET /briefing/weather/days`, accounted like the page

**Files:**
- Modify: `apps/api/src/domains/briefing/weather_page_schemas.py` (`WeatherDaysData`,
  `WeatherDaysResponse`; descriptions on `WeatherPageDay`/`WeatherPageHour` fields)
- Modify: `apps/api/src/domains/briefing/weather_page.py` (`build_weather_days`)
- Modify: `apps/api/src/domains/briefing/weather_fetchers.py` (`fetch_weather_days`)
- Modify: `apps/api/src/domains/briefing/weather_page_service.py` (`_read_weather(..., route)`,
  `WEATHER_DAYS_ROUTE = "weather_days"`, `read_weather_days`)
- Modify: `apps/api/src/domains/briefing/router.py` (route)
- Test: `apps/api/tests/unit/domains/briefing/test_weather_days.py` (new)

**Interfaces:**
- Consumes: Task 1 door (through `_open_weather`), Task 2 `cached_city_name`.
- Produces: JSON `{status, error_code, generated_at, data: {place: {name, source}, days: WeatherPageDay[]}}`.

- [ ] Tests (non-UTC zone, Paris): `build_weather_days` days equal `build_weather_page(...).days`
  for the same input; `fetch_weather_days` awaits `get_daily_summaries(lat, lon, lang=…, days=10)`
  once and `cached_city_name` once, never `get_current_weather`, `get_hourly_forecast`,
  `get_public_alerts`, `resolve_city_name`, `publish_companion_weather`; closes the client on
  success and on failure; a provider failure is `ConnectorAccessError`; the act: run id starts
  `weather_days_`, spend label and act route `weather_days`, `opened == ["weather"]`,
  `failed == ()` (error → `["weather"]`); not configured → nothing recorded or filed; the page's
  act still files `weather_page`; route: anonymous 401 + `no-store`, account 200 with the
  reading, and its dependency is the stream door (no request session).
- [ ] Implement; run the briefing suite and the effects/spend-road guards.

### Task 4: `useWeatherDays` — once per visit, only when a day needs it

**Files:**
- Modify: `apps/web/src/types/weather-page.ts` (`WeatherDaysData`, `WeatherDaysResponse`)
- Create: `apps/web/src/hooks/useWeatherDays.ts`
- Test: `apps/web/src/hooks/__tests__/useWeatherDays.test.tsx`

**Interfaces:**
- Produces: `useWeatherDays(wanted: boolean, today: string): CalendarWeather | null` with
  `interface CalendarWeather { days: ReadonlyMap<string, WeatherPageDay>; place: WeatherPagePlace }`;
  `refresh(): Promise<void>` on the result for the toolbar's Refresh.

- [ ] Tests (real hook, fake HTTP client): not wanted → no request; wanted → one request to
  `/briefing/weather/days`; wanted → not wanted → wanted → still one request; a new `today` →
  one more; `not_configured`/`error`/failed request → `null`; drops days before today.
- [ ] Implement with `useApiQuery` (`deps: [today]`, `enabled` latched per day).

### Task 5: `DayWeather` — one compact line

**Files:**
- Create: `apps/web/src/components/weather/DayWeather.tsx`
- Modify: `apps/web/src/components/dashboard/cards/WeatherIllustration.tsx` (`fallbackEmoji`
  optional: none draws nothing)
- Modify: `apps/web/src/components/ui/__tests__/raw-colour.guard.test.ts` (declare `DayWeather`, DATA)
- Test: `apps/web/src/components/weather/__tests__/DayWeather.test.tsx`

**Interfaces:**
- Produces: `DayWeather({ lng, day, place, className? })`.

- [ ] Tests (en + fr): low/high rounded with `°`; rain shown with its sr label only when > 0;
  the condition's words and the low/high labels are in the accessible text; tooltip
  `place + label_separator + words` (name, else the source's label); unknown code → no emoji.
- [ ] Implement (`text-[11px] leading-4`, `flex-wrap justify-center`, muted low, droplet + rain in
  the page's rain ink); run vitest + the guard.

### Task 6: The calendar draws it

**Files:**
- Modify: `apps/web/src/components/workbench/calendar/CalendarTool.tsx` (hook, Refresh, props)
- Modify: `apps/web/src/components/workbench/calendar/WeekView.tsx` (band line)
- Modify: `apps/web/src/components/workbench/calendar/CalendarToolbar.tsx` (phone Day caption)
- Modify: `apps/web/e2e/fixtures/dashboard-shell.ts` (default `not_configured` days answer)
- Modify: `apps/web/e2e/smoke/workbench-calendar.spec.ts` (a section of its own: it already plays
  the calendar's API, and a spec importing another would replay its tests)
- Test: calendar component tests beside the existing ones

- [ ] Vitest: the band shows a day's line only for days the reading has; the phone Day caption
  sits under the `h2`, outside its live region, only in the Day view.
- [ ] E2E (hermetic): week 1280 light / 1440 dark / 390 OLED / 320; day 390 + 1280; with an
  open event at 1280; band height grows by at most one line and not at all without weather;
  toolbar line height unchanged on a phone's Day view; each line inside its column; no page
  overflow; axe clean; only one days request per visit across view switches; screenshots looked at.

### Task 7: Documentation and FAQ

**Files:** ADR-369 (amendment 2026-11-26), `docs/technical/WORKBENCH.md`,
`docs/technical/BRIEFING_DOMAIN.md`, `docs/knowledge/42_workbench.md`, the six locales (FAQ
`workbench` q3 amended + q15 new, `weather` q1/q2 amended; counts), `docs/INDEX.md` if needed.

- [ ] Write; `task lint:docs`, `task lint:i18n`.

### Task 8: Gates and final review

- [ ] `task lint`, `task test:backend:unit:fast`, `task test:frontend`, the two calendar and the
  weather-page e2e specs, `task ci:fast`; cold review of the whole diff; report.
