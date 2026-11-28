# The agenda's weather — design (2026-11-26)

Short design, approved by the owner on 2026-11-26 (« ok », with the register choice and
the presentation constraint quoted below).

## Intent

In **Tools › Calendar**, the **Day** and **Week** views show, beside each day, a small
weather glyph, the day's low and high, and its chance of rain. The owner: « affichage
discret et optimisé desktop et téléphone » — then « cela doit impacter au minimum la mise
en page, notamment sur téléphone, c'est de l'information auxiliaire qui ne doit pas
déranger les informations principales » and « réutiliser au maximum les infos météo
existantes et réduire au maximum la consommation des API google ».

## Goals

- One compact line per day ABOVE the day (owner, 2026-11-26: « plus pertinent d'afficher la
  météo au-dessus du jour, et sur téléphone veille à bien aligner verticalement »): above
  the day's name in the band, a day without weather keeping the line's room so every name
  and number stands at one height; on a phone's Day view (no band there since the owner's
  request of 2026-11-24) above the toolbar's day name, ending where it ends. Measured on
  the first build: a line wrapping in a phone's 92 px column doubled the whole band, so
  the line tightens in a narrow container (10 px, no slash, no droplet) and holds one line
  even for « -15° -10° 100% ».
- The same numbers as the Météo page: the provider's days (`days:lookup`), projected by
  the page's own projection.
- The place the Météo page reads: the person's recent position when they share it and are
  away from home, else their home.

## Non-goals

- The **Agenda** (list) and **Month** views: not asked; the owner named Day and Week.
- The weather where each appointment takes place.
- Past days (no forecast exists) and days beyond the provider's ten.

## Anti-goals

- Anything that pushes the toolbar onto a second line on a phone, or moves an event.
- A placeholder, an error or a hint when the weather is missing: auxiliary information
  says nothing when it has nothing.
- Any Google call this screen does not need: no current conditions, no hourly page, no
  official alerts, no reverse geocoding.

## Approaches considered

1. **The Météo page's endpoint** (`GET /briefing/weather`). Rejected: it also reads the
   current conditions and an hourly page, uncached, plus the alerts and the place's name —
   three to five billed requests for four figures a day.
2. **A Tools route** (`/workbench/calendar/weather`). Rejected: the weather is the
   instance's, not the person's own service; the Tools would open a paid client and a
   ledger of their own (ADR-369 D5), a second door onto the weather.
3. **A days-only reading in the weather's own door (chosen).** `GET /briefing/weather/days`
   beside the page: the provider's days from the cache every account at the place shares,
   the place's name only if it is already cached, accounted exactly as the page.

### Registers (owner's choice)

ADR-369 D5: the Tools write nothing to the registers, because a person acting by hand
uses no capability of LIA. The weather is the instance's, paid on its key, read at the
person's place. Two ways were offered; the owner chose « faire comme la page Météo, qui
inscrit une consultation et un acte ». So each reading is billed to the person
(`out_of_turn_spend`), recorded as a read of the briefing's weather source and filed as
an act (route `weather_days`). D5 stays true of every Tools route: this one is a
briefing route the calendar reads.

## Decided

- **Backend.** `read_weather_days` in `briefing/weather_page_service.py`, through the
  page's accounted act (generalised over its route); `fetch_weather_days` in
  `briefing/weather_fetchers.py`: one `get_daily_summaries` (ten days, the shared
  `weather:days` cache), the name through a cache-only read of the geocoding cache; the
  projection `build_weather_days` in `briefing/weather_page.py` reuses the page's `_day`;
  the route authenticates without holding a request session (ADR-304).
- **Defect fixed in the same lot** (owner rule: an identified defect is corrected): the
  Météo page says « share your position or give your home address », but the weather's
  place door (`_open_weather`) used the proactive cascade, which requires a home. The
  weather's door now reads the person's places (`get_person_places`, already the weather
  alerts' door): a shared, fresh position is enough without a home. Every reader of that
  door follows (the card, the page, its warnings, a weather routine's check, the days).
- **Frontend.** `useWeatherDays` reads once per visit and per day, only when a Day or Week
  view shows today or a later day; switching views never reads again; Refresh re-reads it.
  `DayWeather` (in `components/weather/`, the weather's own inks) draws the line: the
  page's condition glyph, low (muted) and high, the rain chance with a droplet only above
  0 %; it wraps onto two lines when its column is narrow; the place and the provider's
  words in the tooltip; a screen reader hears the condition, low, high and rain chance
  with the page's own labels.
- **Dates.** A provider day is dated on the place's calendar and drawn on the agenda's day
  of the same date: no hour is converted (owner directive on time zones, 2026-11-12).

## Left to the builder

Exact sizes and spacing, measured in a real browser at 320, 390, 1280 and 1440 px in light,
dark and OLED, with the oracles kept as hermetic journeys; FAQ (six languages), the Tools
and briefing documentation, an ADR-369 amendment.
