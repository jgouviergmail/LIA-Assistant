/**
 * What a search in plain words does to a panel's choices: pure, so that what lands is decided
 * from the choices as they are when the answer lands, never as they were when it was asked.
 *
 * What the words named replaces; a view or a day they did not name stays. A day or moments
 * named with no view that reads them land on the whole day, which reads both; what the view
 * landed on cannot read is not kept, so no filter ever acts out of sight. On the cinema, genres
 * or an origin named while the person's list is open land on the cinema's own listing, where
 * they are read.
 */
import { DAY_VIEWS, SLICE_VIEWS } from '@/hooks/useMedia';
import type {
  CinemaOrigin,
  CinemaSearchFilters,
  CinemaTabView,
  TvSearchFilters,
  TvView,
  StreamSearchFilters,
} from '@/types/media';
import type { StreamFilters } from '@/types/media-stream';
import type { TvFilterState } from '../TvFilters';

/** A named kind and its genre namespace travel together; the displayed country stays. */
export function searchedStreamChoices(
  current: StreamFilters,
  answer: StreamSearchFilters
): StreamFilters {
  const kind = answer.kind ?? current.kind;
  return {
    ...current,
    view: answer.view ?? current.view,
    kind,
    platform: answer.platform,
    origin: answer.origin,
    genres: answer.genres.filter(genre => kind === null || kind === 'all' || genre.kind === kind),
  };
}

function reads(view: TvView | null, views: ReadonlySet<TvView>): boolean {
  return view !== null && views.has(view);
}

/**
 * The guide's choices once a search's filters land on them.
 *
 * @param current - The panel's choices now.
 * @param tv - The filters the words named.
 * @param shownView - The view shown when the choices name none (the person's default).
 * @returns The new choices.
 */
export function searchedTvChoices(
  current: TvFilterState,
  tv: TvSearchFilters,
  shownView: TvView | null
): TvFilterState {
  const asked = tv.view ?? current.view;
  const shown = asked ?? shownView;
  const unread =
    (tv.day !== null && !reads(shown, DAY_VIEWS)) ||
    (tv.slices.length > 0 && !reads(shown, SLICE_VIEWS));
  const view: TvView | null = tv.view === null && unread ? 'day' : asked;
  const landed = view ?? shownView;
  return {
    view,
    day: reads(landed, DAY_VIEWS) ? (tv.day ?? current.day) : null,
    slices: reads(landed, SLICE_VIEWS) ? tv.slices : [],
    genres: tv.genres,
    channels: tv.channels,
    onlyFavorites: false,
    search: tv.search ?? '',
  };
}

/**
 * The cinema's choices once a search's filters land on them.
 *
 * @param currentView - The view now (`null`: the person's default).
 * @param cinema - The filters the words named.
 * @returns The view, the genres and the origin to show.
 */
export function searchedCinemaChoices(
  currentView: CinemaTabView | null,
  cinema: CinemaSearchFilters
): { view: CinemaTabView | null; genres: number[]; origin: CinemaOrigin | null } {
  const asked = cinema.view ?? currentView;
  const narrowed = cinema.genres.length > 0 || cinema.origin !== null;
  // The person's list neither shows nor reads a genre or an origin: named there, they land
  // on the cinema.
  const view = asked === 'watchlist' && cinema.view === null && narrowed ? 'all' : asked;
  const onList = view === 'watchlist';
  return { view, genres: onList ? [] : cinema.genres, origin: onList ? null : cinema.origin };
}
