/**
 * What the « Média » page's address says: which tab, which view, which day, and a
 * broadcast or cinema film to open.
 *
 * The address is the page's link (a card of the assistant points at a view, the
 * back button returns to it), never a store of filters: genres, moments and the
 * search stay on the page. A link may name a broadcast (`channel` and `at`, its
 * start): the page opens it in its dialog, wherever the view's pages would put it —
 * the home card and the airing alert open what they show. Anything unreadable is
 * dropped, never an error. A cinema link names the film by its positive numeric
 * `film` identifier, independently of the listing. The person's default view stands in for a view the
 * address cannot name.
 */
import {
  CINEMA_TAB_VIEWS,
  TV_VIEWS,
  type BroadcastRef,
  type CinemaTabView,
  type TvView,
} from '@/types/media';
import {
  MEDIA_COUNTRY_CODES,
  MEDIA_TMDB_ID_MAX,
  STREAM_TAB_VIEWS,
  WORK_KINDS,
  type StreamTabView,
  type WorkRef,
} from '@/types/media-stream';

export type MediaLink =
  | { tab: 'tv'; view: TvView | null; day: string | null; broadcast?: BroadcastRef | null }
  | { tab: 'cinema'; view: CinemaTabView | null; film?: number }
  | { tab: 'stream'; view: StreamTabView | null; country: string | null; work?: WorkRef };

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
/** An instant the guide can name: an ISO date-time ending in its offset (`Z` or `±hh:mm`). */
const HAS_OFFSET = /^\d{4}-\d{2}-\d{2}T[\d:.]+(?:Z|[+-]\d{2}:\d{2})$/;

/** The member of a vocabulary a string names, or `null`: a value read from the outside, typed. */
export function oneOf<T extends string>(values: readonly T[], value: string | null): T | null {
  return values.find(candidate => candidate === value) ?? null;
}

/** What an address asks for; an unreadable part reads as absent. */
export function readMediaLink(search: URLSearchParams): MediaLink {
  if (search.get('tab') === 'stream') {
    const kind = oneOf(WORK_KINDS, search.get('kind'));
    const identifier = workId(search.get('work'));
    return {
      tab: 'stream',
      view: oneOf(STREAM_TAB_VIEWS, search.get('view')),
      country: oneOf(MEDIA_COUNTRY_CODES, search.get('country')?.toUpperCase() ?? null),
      ...(kind && identifier !== null ? { work: { kind, tmdb_id: identifier } } : {}),
    };
  }
  if (search.get('tab') === 'cinema') {
    const film = filmOf(search);
    return {
      tab: 'cinema',
      view: oneOf(CINEMA_TAB_VIEWS, search.get('view')),
      ...(film === null ? {} : { film }),
    };
  }
  const day = search.get('day');
  return {
    tab: 'tv',
    view: oneOf(TV_VIEWS, search.get('view')),
    day: day && ISO_DATE.test(day) ? day : null,
    broadcast: broadcastOf(search),
  };
}

/** A film identity is a positive, exact integer; malformed values never open another film. */
function filmOf(search: URLSearchParams): number | null {
  return workId(search.get('film'));
}

function workId(raw: string | null): number | null {
  if (!raw || !/^[1-9]\d*$/.test(raw)) return null;
  const id = Number(raw);
  return Number.isSafeInteger(id) && id <= MEDIA_TMDB_ID_MAX ? id : null;
}

/** The broadcast an address names: a channel and a start with its offset, else none. */
function broadcastOf(search: URLSearchParams): BroadcastRef | null {
  const channel = search.get('channel');
  const start = search.get('at');
  if (!channel || !start || !HAS_OFFSET.test(start) || Number.isNaN(Date.parse(start))) {
    return null;
  }
  return { channel, start };
}

/** The query string of a link (`?tab=cinema&view=upcoming`), empty for the page's defaults. */
export function mediaSearch(link: MediaLink): string {
  const params = new URLSearchParams();
  if (link.tab !== 'tv') params.set('tab', link.tab);
  if (link.view) params.set('view', link.view);
  if (link.tab === 'cinema' && link.film) params.set('film', String(link.film));
  if (link.tab === 'stream') {
    if (link.country) params.set('country', link.country);
    if (link.work) {
      params.set('kind', link.work.kind);
      params.set('work', String(link.work.tmdb_id));
    }
  }
  if (link.tab === 'tv' && link.day) params.set('day', link.day);
  if (link.tab === 'tv' && link.broadcast) {
    params.set('channel', link.broadcast.channel);
    params.set('at', link.broadcast.start);
  }
  const query = params.toString();
  return query ? `?${query}` : '';
}
