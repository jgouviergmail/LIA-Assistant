/**
 * How the page groups the API's views into the few modes a person switches between.
 *
 * The API keeps its vocabulary (a link, a default view of the settings and the assistant
 * all name a VIEW); the page shows four guide modes and three cinema modes, so that a
 * phone holds them on one row, every one in reach, with nothing to scroll. A mode that
 * covers several views keeps the one already shown: the evening its part, the cinema
 * its selection.
 */
import type { CinemaTabView, CinemaView, TvView } from '@/types/media';

export const TV_MODES = ['live', 'evening', 'day', 'grid'] as const;
export type TvMode = (typeof TV_MODES)[number];

const TV_MODE_OF: Readonly<Record<TvView, TvMode>> = {
  live: 'live',
  prime: 'evening',
  late: 'evening',
  day: 'day',
  tomorrow: 'day',
  grid: 'grid',
};

export function tvModeOf(view: TvView | null): TvMode | null {
  return view ? TV_MODE_OF[view] : null;
}

/** The view a mode opens, keeping what the mode already showed. */
export function tvViewOfMode(mode: TvMode, shown: TvView | null): TvView {
  if (mode === 'evening') return shown === 'late' ? 'late' : 'prime';
  if (mode === 'day') return shown === 'tomorrow' ? 'tomorrow' : 'day';
  return mode;
}

/** The two parts of an evening, in the order they air. */
export const EVENING_PARTS = ['prime', 'late'] as const satisfies readonly TvView[];
export type EveningPart = (typeof EVENING_PARTS)[number];

/** The day the guide shows: « tomorrow » names the second day, else the chosen one or today. */
export function shownDay(
  view: TvView | null,
  day: string | null,
  days: readonly string[]
): string | null {
  if (view === 'tomorrow') return days[1] ?? null;
  return day ?? days[0] ?? null;
}

/**
 * What choosing a day asks of the guide: today is « no day named », and the view is left as
 * it is (the person's default stays unnamed) — except on « tomorrow », which names its own
 * day: a day chosen there becomes that day's list.
 */
export function dayChoice(
  view: TvView | null,
  iso: string,
  days: readonly string[]
): { view?: TvView; day: string | null } {
  const day = iso === days[0] ? null : iso;
  return view === 'tomorrow' ? { view: 'day', day } : { day };
}

export const CINEMA_MODES = ['now', 'upcoming', 'watchlist'] as const;
export type CinemaMode = (typeof CINEMA_MODES)[number];

/** What « in cinemas » can show: everything, or one selection of it. */
export const NOW_SELECTIONS = [
  'all',
  'this_week',
  'still_showing',
  'best_rated',
  'gems',
] as const satisfies readonly CinemaView[];
export type NowSelection = (typeof NOW_SELECTIONS)[number];

export function cinemaModeOf(view: CinemaTabView | null): CinemaMode | null {
  if (view === null) return null;
  if (view === 'watchlist') return 'watchlist';
  return view === 'upcoming' ? 'upcoming' : 'now';
}

/** The view a cinema mode opens, keeping the selection « in cinemas » already showed. */
export function cinemaViewOfMode(mode: CinemaMode, shown: CinemaTabView | null): CinemaTabView {
  if (mode === 'watchlist') return 'watchlist';
  if (mode === 'upcoming') return 'upcoming';
  return shown !== null && cinemaModeOf(shown) === 'now' ? shown : 'all';
}

/** Whether a view is a selection of « in cinemas ». */
export function isNowSelection(view: CinemaTabView | null): view is NowSelection {
  return view !== null && (NOW_SELECTIONS as readonly string[]).includes(view);
}
