/**
 * The cinema panel, through the real hooks and query layer (only the HTTP client
 * is replaced): the views and genres it asks for, what it says of a cut or empty
 * listing, how the list grows, a film's details, and the person's list (lot G): a
 * bookmark shown at once and saved through one writer, a failure undone and said, the
 * ceiling refused at once, « My list » read without the cinema, where a film airs.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { resetAIAccount } from './ai-http-fixture';
import { ApiError } from '@/lib/api-client';
import { guideUntil } from '@/lib/media/format';
import type {
  CinemaFilmDetail,
  CinemaPage,
  CinemaSearch,
  CinemaTabView,
  FilmAirings,
  MediaPreferences,
  Watchlist,
  WatchlistIds,
} from '@/types/media';
import {
  cinemaPage,
  film,
  filmAirings,
  filmDetail,
  preferences,
  watchlist,
  watchlistIds,
  watchlistItem,
} from './fixtures';

const { get, put, del, post, toastError, stub } = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  post: vi.fn(),
  toastError: vi.fn(),
  stub: {
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key}${JSON.stringify(options)}` : key,
    i18n: { language: 'fr', changeLanguage: () => undefined, getResourceBundle: () => ({}) },
  },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  const { receiptWire } = await import('./ai-http-fixture');
  const wire = receiptWire(get, post);
  return { ...original, default: { ...original.default, ...wire, put, delete: del } };
});
vi.mock('sonner', () => ({ toast: { error: toastError, success: vi.fn() } }));
vi.mock('react-i18next', () => ({
  useTranslation: () => stub,
  Trans: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock('@/hooks/useAuth', async () => {
  const { account } = await import('./ai-http-fixture');
  return { useAuth: () => ({ user: account }) };
});

import { CinemaPanel as SharedCinemaPanel } from '../CinemaPanel';
import { MediaWatchlistProvider } from '../MediaWatchlistProvider';
import type { ComponentProps } from 'react';

function CinemaPanel(props: ComponentProps<typeof SharedCinemaPanel>) {
  return (
    <MediaWatchlistProvider scope="cinema" enabled>
      <SharedCinemaPanel {...props} />
    </MediaWatchlistProvider>
  );
}

type Params = Record<string, unknown> | undefined;

let answerPage: (params: Params) => CinemaPage;
let answerFilm: () => CinemaFilmDetail | Promise<CinemaFilmDetail>;
let answerIds: () => WatchlistIds;
let answerList: (params: Params) => Watchlist;
let answerAirings: () => FilmAirings;
let answerPreferences: () => MediaPreferences;

const AIRINGS = /^\/media\/cinema\/films\/\d+\/airings$/;
/** « No broadcast before … », where the doubled guide's days end, on its clock. */
const NONE_BEFORE = `media.cinema.film.on_tv_none{"when":"${guideUntil(
  '2026-12-03T23:00:00+00:00',
  'fr',
  'Europe/Paris'
)}"}`;

function cinemaReads(): Params[] {
  return get.mock.calls
    .filter(([endpoint]) => endpoint === '/media/cinema')
    .map(([, config]) => (config as { params?: Params } | undefined)?.params);
}

const onLinkChange = vi.fn();

function renderPanel(initialView: CinemaTabView | null = null) {
  return renderWithProviders(<CinemaPanel initialView={initialView} onLinkChange={onLinkChange} />);
}

type User = ReturnType<typeof renderPanel>['user'];

/** The genres wait behind « Filters »: open them. */
async function openFilters(user: User) {
  await user.click(screen.getByRole('button', { name: /^common\.filters(?!_)/ }));
}

/** The search in plain words waits behind the sparkle: open it. */
async function openAsk(user: User) {
  await user.click(screen.getByRole('button', { name: 'media.ai.search.label' }));
}

beforeEach(() => {
  resetAIAccount();
  get.mockReset();
  put.mockReset();
  del.mockReset();
  post.mockReset();
  toastError.mockReset();
  onLinkChange.mockReset();
  answerPage = params =>
    cinemaPage({ view: (params?.view as CinemaPage['view'] | undefined) ?? 'all' });
  answerFilm = () => filmDetail();
  answerIds = () => watchlistIds();
  answerList = () => watchlist();
  answerAirings = () => filmAirings({ tmdb_id: 7, airings: [], total: 0 });
  answerPreferences = () => preferences();
  put.mockResolvedValue({
    ref: { kind: 'movie', tmdb_id: 7 },
    title: 'Le Film',
    original_title: null,
    release_date: null,
    poster_url: null,
    added_at: '2026-12-01T00:00:00Z',
  });
  del.mockResolvedValue(undefined);
  get.mockImplementation((endpoint: string, config?: { params?: Params }) => {
    if (endpoint === '/media/watchlist/works/ids') {
      const ids = answerIds();
      return Promise.resolve({
        refs: ids.tmdb_ids.map(tmdb_id => ({ kind: 'movie', tmdb_id })),
        total: ids.tmdb_ids.length,
        maximum: ids.watchlist_max,
      });
    }
    if (endpoint === '/media/preferences') return Promise.resolve(answerPreferences());
    if (endpoint === '/media/watchlist') return Promise.resolve(answerList(config?.params));
    if (AIRINGS.test(endpoint)) return Promise.resolve(answerAirings());
    if (endpoint === '/media/cinema') return Promise.resolve(answerPage(config?.params));
    if (endpoint === '/media/cinema/genres') {
      return Promise.resolve([
        { id: 28, name: 'Action' },
        { id: 18, name: 'Drame' },
      ]);
    }
    if (endpoint.startsWith('/media/cinema/films/')) return Promise.resolve(answerFilm());
    return Promise.reject(new Error(`unexpected read ${endpoint}`));
  });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the listing', () => {
  it('searches explicitly, states the cut and restores the filtered catalogue on close', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/cinema/search'
        ? Promise.resolve({
            country: 'FR',
            items: [film({ tmdb_id: 99, title: 'Moon' })],
            total: 40,
            truncated: true,
          })
        : original?.(endpoint, ...args)
    );
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    await openFilters(user);
    await user.click(screen.getByRole('button', { name: 'Action' }));
    const input = screen.getByRole('searchbox', { name: 'media.cinema.search_label' });
    await user.type(input, 'Moon');
    expect(get.mock.calls.filter(call => call[0] === '/media/cinema/search')).toHaveLength(0);
    await user.keyboard('{Enter}');
    await screen.findByRole('button', { name: 'Moon' });
    expect(screen.queryByRole('button', { name: 'Le Film' })).toBeNull();
    expect(screen.getByText(/^media.cinema.search_cut/)).toBeVisible();
    expect(screen.queryByRole('button', { name: /^common\.filters(?!_)/ })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'media.stream.search_close' }));
    await screen.findByRole('button', { name: 'Le Film' });
    // No button asks the search (Enter does): the keyboard goes back to « Filters », never to the
    // field where typing would begin.
    expect(screen.queryByRole('button', { name: 'common.search' })).toBeNull();
    expect(screen.getByRole('button', { name: /^common\.filters(?!_)/ })).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Action' })).toHaveAttribute('aria-pressed', 'true');
    expect(cinemaReads().at(-1)?.genres).toEqual([28]);
  });

  it('keeps a failed title search retryable and never announces an empty success', async () => {
    const original = get.getMockImplementation();
    let failed = true;
    get.mockImplementation((endpoint: string, ...args: unknown[]) => {
      if (endpoint !== '/media/cinema/search') return original?.(endpoint, ...args);
      return failed
        ? Promise.reject(new ApiError('unavailable', 503))
        : Promise.resolve({ country: 'FR', items: [], total: 0, truncated: false });
    });
    const { user } = renderPanel();
    await user.type(
      screen.getByRole('searchbox', { name: 'media.cinema.search_label' }),
      'Moon{Enter}'
    );
    await screen.findByText('media.cinema.states.error_title');
    expect(screen.queryByText('media.cinema.search_empty')).toBeNull();
    failed = false;
    await user.click(screen.getByRole('button', { name: 'media.cinema.states.retry' }));
    await screen.findByText('media.cinema.search_empty');
  });

  it('explains an unconfigured title source without a retry that cannot help', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/cinema/search'
        ? Promise.reject(
            new ApiError('not configured', 503, {
              detail: { code: 'service_not_set_up', service: 'tmdb', reason: 'no_key' },
            })
          )
        : original?.(endpoint, ...args)
    );
    const { user } = renderPanel();
    await user.type(
      screen.getByRole('searchbox', { name: 'media.cinema.search_label' }),
      'Moon{Enter}'
    );
    await screen.findByText('media.cinema.states.unavailable');
    expect(screen.queryByRole('button', { name: 'media.cinema.states.retry' })).toBeNull();
  });

  it('hides the previous query while the next title loads and ignores its answer after closing', async () => {
    let settle: ((value: CinemaSearch) => void) | undefined;
    const pending = new Promise<CinemaSearch>(resolve => {
      settle = resolve;
    });
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, config?: { params?: Params }) => {
      if (endpoint !== '/media/cinema/search') return original?.(endpoint, config);
      return config?.params?.q === 'Moon'
        ? Promise.resolve({
            country: 'FR',
            items: [film({ title: 'Moon' })],
            total: 1,
            truncated: false,
          })
        : pending;
    });
    const { user } = renderPanel();
    const input = screen.getByRole('searchbox', { name: 'media.cinema.search_label' });
    await user.type(input, 'Moon{Enter}');
    await screen.findByRole('button', { name: 'Moon' });
    await user.clear(input);
    await user.type(input, 'Sun{Enter}');
    expect(screen.queryByRole('button', { name: 'Moon' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'media.stream.search_close' }));
    if (!settle) throw new Error('Pending search fixture missing');
    settle({ country: 'FR', items: [film({ title: 'Sun' })], total: 1, truncated: false });
    await screen.findByRole('button', { name: 'Le Film' });
    expect(screen.queryByRole('button', { name: 'Sun' })).toBeNull();
  });

  it("reads the person's own view, then the view and genres chosen", async () => {
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    expect(cinemaReads()[0]).not.toHaveProperty('view', expect.anything());
    // Three modes on one row; « in cinemas » shows the selection the server applied.
    const modes = screen.getByRole('group', { name: 'media.cinema.filters.views' });
    expect(within(modes).getAllByRole('button')).toHaveLength(3);
    expect(screen.getByRole('button', { name: 'media.cinema.modes.now' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    const selection = screen.getByRole('combobox', { name: 'media.cinema.filters.selection' });
    expect(selection).toHaveValue('all');

    // A selection of what is showing is a view of its own, the mode staying pressed.
    await user.selectOptions(selection, 'best_rated');
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ view: 'best_rated' }));
    expect(onLinkChange).toHaveBeenLastCalledWith('best_rated');
    expect(screen.getByRole('button', { name: 'media.cinema.modes.now' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );

    await user.click(screen.getByRole('button', { name: 'media.cinema.views.upcoming' }));
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ view: 'upcoming' }));
    expect(onLinkChange).toHaveBeenLastCalledWith('upcoming');
    // What is to come has no selection to choose.
    expect(screen.queryByRole('combobox', { name: 'media.cinema.filters.selection' })).toBeNull();

    // Folded, the genres are not drawn.
    expect(screen.queryByRole('group', { name: 'media.cinema.filters.genres' })).toBeNull();
    await openFilters(user);
    const genres = screen.getByRole('group', { name: 'media.cinema.filters.genres' });
    await user.click(within(genres).getByRole('button', { name: 'Drame' }));
    await user.click(within(genres).getByRole('button', { name: 'Action' }));
    // Pressed in any order, the genres name one request.
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ genres: [18, 28] }));
    await user.click(
      within(genres).getByRole('button', { name: 'media.cinema.filters.all_genres' })
    );
    await waitFor(() =>
      expect(cinemaReads().at(-1)).not.toHaveProperty('genres', expect.anything())
    );
  });

  it('says when TMDB lists more than was read, never the week the selection names', async () => {
    answerPage = () => cinemaPage({ view: 'this_week', complete: false });
    renderPanel('this_week');
    expect(await screen.findByText('media.cinema.cut')).toBeInTheDocument();
    // « Releases of the week » says its week already (owner, 2026-12-05).
    expect(screen.queryByText(/^media\.cinema\.week/)).toBeNull();
  });

  it('grows by pages and states how many it holds', async () => {
    answerPage = params => {
      const offset = Number(params?.offset ?? 0);
      return cinemaPage({
        items: [film(offset === 0 ? {} : { tmdb_id: 9, title: 'Le Suivant' })],
        total: 41,
        limit: 40,
        offset,
      });
    };
    const { user } = renderPanel();
    const more = await screen.findByRole('button', {
      name: 'media.cinema.more_films{"shown":40,"total":41}',
    });
    more.focus();
    await user.keyboard('{Enter}');
    const next = await screen.findByRole('button', { name: 'Le Suivant' });
    expect(cinemaReads().at(-1)).toMatchObject({ offset: 40 });
    // The last page took the button away: the page it asked for takes the keyboard.
    await waitFor(() => expect(document.activeElement).toBe(next));
  });

  it('tells genres that matched nothing apart from an empty view', async () => {
    answerPage = params =>
      cinemaPage({ items: [], total: 0, view: (params?.view as CinemaPage['view']) ?? 'all' });
    const { user } = renderPanel();
    expect(await screen.findByText('media.cinema.states.empty')).toBeInTheDocument();
    await openFilters(user);
    const genres = screen.getByRole('group', { name: 'media.cinema.filters.genres' });
    await user.click(within(genres).getByRole('button', { name: 'Action' }));
    expect(await screen.findByText('media.cinema.states.no_match')).toBeInTheDocument();
    // The genre applied shows under the bar; a press takes it away, and the view is empty again.
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    await user.click(
      within(applied).getByRole('button', { name: /common\.filters_remove.*Action/ })
    );
    expect(await screen.findByText('media.cinema.states.empty')).toBeInTheDocument();
  });

  it('says a cinema the instance does not offer, and a read that failed', async () => {
    answerPage = () =>
      cinemaPage({ state: 'unavailable', items: [], unavailable_reason: 'disabled_by_admin' });
    const { unmount } = renderPanel();
    expect(await screen.findByText('media.cinema.states.unavailable_title')).toBeInTheDocument();
    unmount();

    let reads = 0;
    answerPage = () => {
      reads += 1;
      if (reads === 1) throw new Error('TMDB down');
      return cinemaPage();
    };
    const again = renderPanel();
    await again.user.click(
      await screen.findByRole('button', { name: 'media.cinema.states.retry' })
    );
    expect(await screen.findByRole('button', { name: 'Le Film' })).toBeInTheDocument();
  });

  it('leaves the sources’ credits to the section’s settings', async () => {
    renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    // Owner, 2026-12-01: no logo and no notice on the Media page; they stand in Settings › Media.
    expect(screen.queryByText('media.cinema.attribution')).toBeNull();
    expect(screen.queryByRole('link', { name: /media\.cinema\.attribution_link/ })).toBeNull();
  });
});

describe('a film’s details', () => {
  it('opens at once and completes with its facts, its people and its trailer', async () => {
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: 'Le Film' })).toBeInTheDocument();
    expect(await within(dialog).findByText('John Roe')).toBeInTheDocument();
    expect(within(dialog).getByText('Paul')).toBeInTheDocument();
    // Who directed it and who produced it, each under its own heading.
    expect(
      within(dialog).getByRole('heading', { name: 'media.cinema.film.directors' })
    ).toBeInTheDocument();
    expect(within(dialog).getByText('Jane Doe')).toBeInTheDocument();
    expect(
      within(dialog).getByRole('heading', { name: 'media.cinema.film.producers' })
    ).toBeInTheDocument();
    expect(within(dialog).getByText('Ann Poe')).toBeInTheDocument();
    // Where it comes from, the countries named in the reader's language.
    expect(within(dialog).getByText('France et Belgique')).toBeInTheDocument();
    expect(
      within(dialog).getByRole('link', { name: /media\.cinema\.film\.trailer/ })
    ).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc');
    expect(within(dialog).getByRole('link', { name: /media\.film_on_tmdb/ })).toHaveAttribute(
      'href',
      'https://www.themoviedb.org/movie/7'
    );
    expect(within(dialog).getByText(/media\.cinema\.film\.original_title/)).toBeInTheDocument();
  });

  it('names the language of a synopsis written in another one', async () => {
    answerFilm = () => filmDetail({ overview_language: 'en' });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');
    expect(
      await within(dialog).findByText('media.cinema.film.overview_language{"language":"anglais"}')
    ).toBeInTheDocument();
  });
});

const bookmarkOf = (title: string) =>
  screen.findByRole('button', { name: `media.watchlist.toggle_named{"title":"${title}"}` });

describe('the list', () => {
  it('keeps a film from its poster at once, through one save', async () => {
    const { user } = renderPanel();
    const bookmark = await bookmarkOf('Le Film');
    expect(bookmark).toHaveAttribute('aria-pressed', 'false');

    await user.click(bookmark);

    expect(bookmark).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0][0]).toBe('/media/watchlist/7');
    expect(bookmark).toHaveAttribute('aria-pressed', 'true');
  });

  it('takes a kept film out on a second press, the last word winning', async () => {
    answerIds = () => watchlistIds({ tmdb_ids: [7] });
    let release: () => void = () => undefined;
    del.mockImplementationOnce(() => new Promise<void>(resolve => (release = resolve)));
    const { user } = renderPanel();
    const bookmark = await bookmarkOf('Le Film');
    expect(bookmark).toHaveAttribute('aria-pressed', 'true');

    await user.click(bookmark);
    await user.click(bookmark);
    await user.click(bookmark);
    expect(bookmark).toHaveAttribute('aria-pressed', 'false');
    release();

    // One save at a time, and only the last word follows the one under way.
    await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(put).not.toHaveBeenCalled());
    expect(bookmark).toHaveAttribute('aria-pressed', 'false');
  });

  it('undoes a keep that failed and says it', async () => {
    put.mockRejectedValueOnce(new ApiError('down', 503));
    const { user } = renderPanel();
    const bookmark = await bookmarkOf('Le Film');

    await user.click(bookmark);

    await waitFor(() => expect(toastError).toHaveBeenCalledWith('media.watchlist.failed'));
    expect(bookmark).toHaveAttribute('aria-pressed', 'false');
  });

  it('refuses a keep past the ceiling at once, with that ceiling', async () => {
    answerIds = () => watchlistIds({ tmdb_ids: [1, 2], watchlist_max: 2 });
    const { user } = renderPanel();
    const bookmark = await bookmarkOf('Le Film');

    await user.click(bookmark);

    expect(toastError).toHaveBeenCalledWith('media.watchlist.full{"max":2}');
    expect(put).not.toHaveBeenCalled();
    expect(bookmark).toHaveAttribute('aria-pressed', 'false');
  });

  it('says the ceiling the API answers with (a keep made elsewhere filled the list)', async () => {
    answerIds = () => watchlistIds({ tmdb_ids: [1], watchlist_max: 2 });
    put.mockRejectedValueOnce(new ApiError('full', 409));
    const { user } = renderPanel();
    const bookmark = await bookmarkOf('Le Film');

    await user.click(bookmark);

    await waitFor(() => expect(toastError).toHaveBeenCalledWith('media.watchlist.full{"max":2}'));
    expect(bookmark).toHaveAttribute('aria-pressed', 'false');
  });

  it('says a list it could not read, draws no bookmark, and reads it again', async () => {
    let reads = 0;
    answerIds = () => {
      reads += 1;
      if (reads === 1) throw new Error('down');
      return watchlistIds({ tmdb_ids: [7] });
    };
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    expect(
      screen.queryByRole('button', { name: 'media.watchlist.toggle_named{"title":"Le Film"}' })
    ).toBeNull();
    expect(screen.getByText('media.watchlist.error_title')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'media.cinema.states.retry' }));

    expect(await bookmarkOf('Le Film')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText('media.watchlist.error_title')).toBeNull();
  });

  it('keeps a film the ceiling admits thanks to a drop only once that drop is saved', async () => {
    answerPage = () =>
      cinemaPage({ items: [film(), film({ tmdb_id: 9, title: 'Le Neuf' })], total: 2 });
    answerIds = () => watchlistIds({ tmdb_ids: [7, 8], watchlist_max: 2 });
    let saved: () => void = () => undefined;
    del.mockImplementationOnce(() => new Promise<void>(resolve => (saved = resolve)));
    const { user } = renderPanel();

    await user.click(await bookmarkOf('Le Film'));
    await user.click(await bookmarkOf('Le Neuf'));

    // The server would count three films while the drop is not committed: the keep waits.
    expect(await bookmarkOf('Le Neuf')).toHaveAttribute('aria-pressed', 'true');
    expect(put).not.toHaveBeenCalled();
    saved();
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0][0]).toBe('/media/watchlist/9');
    expect(toastError).not.toHaveBeenCalled();
  });
});

describe('My list', () => {
  it('shows saved cinema films and their count without any TV-airing message', async () => {
    answerList = () =>
      watchlist({
        items: [
          watchlistItem(),
          watchlistItem({ tmdb_id: 604, title: 'Le Second', next_airing: null, airings_total: 0 }),
          watchlistItem({
            tmdb_id: 605,
            title: 'Le Troisième',
            next_airing: null,
            airings_total: null,
          }),
        ],
      });
    renderPanel('watchlist');

    expect(
      await screen.findByText('media.watchlist.count{"count":3,"max":200}')
    ).toBeInTheDocument();
    expect(screen.queryByText(/media\.cinema\.film\.(airing|on_tv)/)).toBeNull();
    expect(screen.queryByText(NONE_BEFORE)).toBeNull();
    expect(cinemaReads()).toHaveLength(0);
    expect(screen.queryByRole('group', { name: 'media.cinema.filters.genres' })).toBeNull();
    expect(screen.getByRole('button', { name: 'media.cinema.views.watchlist' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
  });

  it('lets a film taken out leave it, the keyboard staying on the list', async () => {
    answerIds = () => watchlistIds({ tmdb_ids: [603, 604] });
    let kept = [watchlistItem(), watchlistItem({ tmdb_id: 604, title: 'Le Second' })];
    answerList = () => watchlist({ items: kept });
    del.mockImplementation(() => {
      kept = kept.filter(item => item.tmdb_id !== 603);
      return Promise.resolve();
    });
    const { user } = renderPanel('watchlist');
    const bookmark = await bookmarkOf('Le Grand Film');
    bookmark.focus();

    await user.click(bookmark);

    await waitFor(() => expect(screen.queryByRole('button', { name: 'Le Grand Film' })).toBeNull());
    expect(screen.getByText('media.watchlist.count{"count":1,"max":200}')).toBeInTheDocument();
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole('button', { name: 'media.watchlist.toggle_named{"title":"Le Second"}' })
      )
    );
  });

  it('leads an empty list back to the films at the cinema', async () => {
    answerList = () => watchlist({ items: [] });
    const { user } = renderPanel('watchlist');

    await user.click(await screen.findByRole('button', { name: 'media.watchlist.browse' }));

    expect(onLinkChange).toHaveBeenLastCalledWith('all');
    await screen.findByRole('button', { name: 'Le Film' });
  });

  it('says a list that could not be read, and reads it again', async () => {
    let reads = 0;
    answerList = () => {
      reads += 1;
      if (reads === 1) throw new Error('down');
      return watchlist();
    };
    const { user } = renderPanel('watchlist');

    await user.click(await screen.findByRole('button', { name: 'media.cinema.states.retry' }));

    expect(await screen.findByRole('button', { name: 'Le Grand Film' })).toBeInTheDocument();
  });

  it("opens a kept film's page without a rating its copy does not know", async () => {
    let land: (detail: CinemaFilmDetail) => void = () => undefined;
    answerFilm = () => new Promise<CinemaFilmDetail>(resolve => (land = resolve));
    answerAirings = () => filmAirings();
    const { user } = renderPanel('watchlist');

    await user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).queryByText('media.cinema.film.no_rating')).toBeNull();
    land(filmDetail({ film: film({ tmdb_id: 603, title: 'Le Grand Film', vote_average: null }) }));
    expect(await within(dialog).findByText('media.cinema.film.no_rating')).toBeInTheDocument();
  });
});

describe('where a film airs', () => {
  it("lists its broadcasts on the guide's clock and how many more, exactly", async () => {
    answerAirings = () => filmAirings({ tmdb_id: 7, total: 3 });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');

    expect(
      await within(dialog).findByText(
        'media.cinema.film.airing{"channel":"Arte","day":"samedi 28 novembre","time":"20:55"}'
      )
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText('media.cinema.film.airings_more{"count":2}')
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole('heading', { name: 'media.cinema.film.on_tv' })
    ).toBeInTheDocument();
  });

  it('says what it found without a count while the guide identifies its films', async () => {
    answerAirings = () => filmAirings({ tmdb_id: 7, total: null });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');

    expect(await within(dialog).findByText('media.cinema.film.on_tv_partial')).toBeInTheDocument();
    expect(within(dialog).queryByText(/airings_more/)).toBeNull();
  });

  it.each([
    [0, NONE_BEFORE],
    [null, 'media.cinema.film.on_tv_unknown'],
  ])('tells « nowhere » (%s) from « not known »', async (total, said) => {
    answerAirings = () => filmAirings({ tmdb_id: 7, airings: [], total });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');

    expect(await within(dialog).findByText(said)).toBeInTheDocument();
  });

  it('keeps the film to watch from its page', async () => {
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');
    const toggle = await within(dialog).findByRole('button', { name: 'media.watchlist.toggle' });

    await user.click(toggle);

    expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() =>
      expect(put).toHaveBeenCalledWith('/media/watchlist/7', undefined, {
        signal: expect.any(AbortSignal),
      })
    );
  });
});

describe('where the films come from (lot O)', () => {
  it('asks the origin chosen, shows it among what is applied, and a press takes it away', async () => {
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    await openFilters(user);
    const origin = screen.getByLabelText('media.cinema.filters.origin');
    const countries = within(
      within(origin).getByRole('group', { name: 'media.cinema.filters.origin_countries' })
    )
      .getAllByRole('option')
      .map(option => option.textContent ?? '');
    // Named by the engine in the reader's language, in that language's alphabet; Québec is
    // no ISO country, so the locale names it.
    expect(countries).toContain('Corée du Sud');
    expect(countries).toContain('Royaume-Uni');
    expect(countries).toContain('media.cinema.origins.qc');
    expect(countries).toEqual([...countries].sort((a, b) => a.localeCompare(b, 'fr')));
    const areas = within(
      within(origin).getByRole('group', { name: 'media.cinema.filters.origin_areas' })
    ).getAllByRole('option');
    expect(areas.map(option => option.getAttribute('value'))).toEqual([
      'europe',
      'north_america',
      'latin_america',
      'asia',
      'africa',
      'oceania',
    ]);

    await user.selectOptions(origin, 'kr');
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ origin: 'kr' }));
    // One filter applied, said on the button and shown under the bar.
    expect(screen.getByRole('button', { name: /^common\.filters(?!_)/ })).toHaveTextContent('1');
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    await user.click(
      within(applied).getByRole('button', { name: 'common.filters_remove{"name":"Corée du Sud"}' })
    );
    await waitFor(() =>
      expect(cinemaReads().at(-1)).not.toHaveProperty('origin', expect.anything())
    );
    expect(screen.getByLabelText('media.cinema.filters.origin')).toHaveValue('');
  });

  it('says the films it could not place, and an empty cut offers its way out', async () => {
    answerPage = params =>
      cinemaPage(
        params?.origin
          ? { items: [], total: 0, origin: 'jp', origin_unread: 3 }
          : { origin: null, origin_unread: 0 }
      );
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    await openFilters(user);
    await user.selectOptions(screen.getByLabelText('media.cinema.filters.origin'), 'jp');

    // Said, never read as « no Japanese film »: three films nobody could place.
    expect(await screen.findByText('media.cinema.origin_unread{"count":3}')).toBeInTheDocument();
    expect(screen.getByText('media.cinema.states.no_match')).toBeInTheDocument();
    const [, wayOut] = screen.getAllByRole('button', { name: 'media.tv.filters.reset' });
    await user.click(wayOut);
    await waitFor(() =>
      expect(cinemaReads().at(-1)).not.toHaveProperty('origin', expect.anything())
    );
    expect(await screen.findByRole('button', { name: 'Le Film' })).toBeInTheDocument();
  });

  it('reads the next pages of a cut with the same origin', async () => {
    answerPage = params =>
      cinemaPage({
        items: [
          film({ tmdb_id: params?.offset ? 8 : 7, title: params?.offset ? 'Suite' : 'Le Film' }),
        ],
        total: 2,
        limit: 1,
        offset: Number(params?.offset ?? 0),
      });
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    await openFilters(user);
    await user.selectOptions(screen.getByLabelText('media.cinema.filters.origin'), 'europe');
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ origin: 'europe' }));
    await user.click(await screen.findByRole('button', { name: /^media\.cinema\.more_films/ }));
    await screen.findByRole('button', { name: 'Suite' });
    expect(cinemaReads().at(-1)).toMatchObject({ origin: 'europe', offset: 1 });
  });

  it('lands the origin a search in plain words named', async () => {
    post.mockResolvedValue({
      usage: null,
      held: false,
      answer: {
        tab: 'cinema',
        tv: null,
        cinema: { view: null, genres: [], origin: 'asia' },
        unmatched: 0,
      },
    });
    const { user } = renderWithProviders(
      <CinemaPanel initialView={null} onLinkChange={onLinkChange} ai />
    );
    await screen.findByRole('button', { name: 'Le Film' });
    await openAsk(user);
    await user.type(
      screen.getByRole('textbox', { name: 'media.ai.search.label' }),
      'films asiatiques'
    );
    await user.keyboard('{Enter}');
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ origin: 'asia' }));
    expect(
      screen.getByRole('button', {
        name: 'common.filters_remove{"name":"media.cinema.origins.asia"}',
      })
    ).toBeInTheDocument();
  });
});

describe('« My genres » (lot O)', () => {
  it('applies the genres the person prefers in one press, and takes them away with a second', async () => {
    // A genre TMDB no longer lists is not applied: it would filter out of sight.
    answerPreferences = () => preferences({ favorite_cinema_genres: [18, 99] });
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    // On the page itself, the filters' panel closed (owner, 2026-12-02).
    const mine = await screen.findByRole('button', { name: 'media.filters.my_genres' });
    expect(screen.queryByRole('region', { name: 'common.filters' })).toBeNull();
    expect(mine).toHaveAttribute('aria-pressed', 'false');

    await user.click(mine);
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ genres: [18] }));
    expect(screen.getByRole('button', { name: 'media.filters.my_genres' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    // The chip pressed keeps the keyboard through the re-read.
    expect(screen.getByRole('button', { name: 'media.filters.my_genres' })).toHaveFocus();

    await user.click(screen.getByRole('button', { name: 'media.filters.my_genres' }));
    await waitFor(() =>
      expect(cinemaReads().at(-1)).not.toHaveProperty('genres', expect.anything())
    );
  });

  it('shows where to choose them while the person chose none', async () => {
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Le Film' });
    const choose = await screen.findByRole('link', { name: 'media.filters.my_genres_choose' });
    expect(choose.getAttribute('href')).toMatch(/^\/fr\/dashboard\/settings/);
    expect(screen.queryByRole('button', { name: 'media.filters.my_genres' })).toBeNull();
    // The panel keeps the genres one by one, without the chip that left it.
    await openFilters(user);
    const panel = screen.getByRole('region', { name: 'common.filters' });
    expect(within(panel).getByRole('group', { name: 'media.cinema.filters.genres' })).toBeVisible();
    expect(
      within(panel).queryByRole('link', { name: 'media.filters.my_genres_choose' })
    ).toBeNull();
  });
});

describe('the section s AI', () => {
  it('applies the view and the genres a search in plain words named', async () => {
    post.mockResolvedValue({
      usage: null,
      held: false,
      answer: {
        tab: 'cinema',
        tv: null,
        cinema: { view: 'upcoming', genres: [35], origin: null },
        unmatched: 0,
      },
    });
    const { user } = renderWithProviders(
      <CinemaPanel initialView={null} onLinkChange={onLinkChange} ai />
    );
    await screen.findByRole('button', { name: 'Le Film' });
    // Folded, the search in plain words takes no room.
    expect(screen.queryByRole('textbox', { name: 'media.ai.search.label' })).toBeNull();
    await openAsk(user);

    await user.type(
      screen.getByRole('textbox', { name: 'media.ai.search.label' }),
      'une comédie qui sort bientôt'
    );
    await user.click(screen.getByRole('button', { name: 'media.ai.search.submit' }));

    await waitFor(() =>
      expect(cinemaReads().at(-1)).toMatchObject({ view: 'upcoming', genres: [35] })
    );
    expect(onLinkChange).toHaveBeenLastCalledWith('upcoming');
    expect(post.mock.calls[0][1]).toEqual({
      text: 'une comédie qui sort bientôt',
      tab: 'cinema',
      request_id: expect.any(String),
    });
  });

  it('opens a film another part of the page asked for, with « why watch it »', async () => {
    renderWithProviders(
      <CinemaPanel
        initialView={null}
        onLinkChange={onLinkChange}
        ai
        request={{
          id: 1,
          kind: 'film',
          film: { tmdb_id: 7, title: 'Le Film', original_title: null, poster_url: null },
        }}
      />
    );

    const dialog = await screen.findByRole('dialog');
    expect(
      await within(dialog).findByRole('button', { name: 'media.ai.why.ask' })
    ).toBeInTheDocument();
  });

  it('lands genres named while the person went to their list on the cinema s listing', async () => {
    let answer!: (value: unknown) => void;
    post.mockReturnValue(new Promise(resolve => (answer = resolve)));
    const { user } = renderWithProviders(
      <CinemaPanel initialView={null} onLinkChange={onLinkChange} ai />
    );
    await screen.findByRole('button', { name: 'Le Film' });
    await openAsk(user);
    await user.type(screen.getByRole('textbox', { name: 'media.ai.search.label' }), 'comédies');
    await user.keyboard('{Enter}');

    // While LIA reads the words, the person opens their list — which offers no AI of its own.
    await user.click(screen.getByRole('button', { name: 'media.cinema.views.watchlist' }));
    expect(screen.queryByRole('button', { name: 'media.ai.search.label' })).toBeNull();
    answer({
      usage: null,
      held: false,
      answer: {
        tab: 'cinema',
        tv: null,
        cinema: { view: null, genres: [35], origin: null },
        unmatched: 0,
      },
    });

    // The list reads no genre: the cinema does, and the address follows it there.
    await waitFor(() => expect(cinemaReads().at(-1)).toMatchObject({ genres: [35] }));
    expect(onLinkChange).toHaveBeenLastCalledWith('all');
  });

  it('draws no AI control without the AI, nor in a film s page', async () => {
    // A synopsis in another language: with the AI, its translation would be offered.
    answerFilm = () => filmDetail({ overview_language: 'en' });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    const dialog = await screen.findByRole('dialog');

    expect(
      await within(dialog).findByText('media.cinema.film.overview_language{"language":"anglais"}')
    ).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /^media\.ai\./ })).toBeNull();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.queryByRole('textbox', { name: 'media.ai.search.label' })).toBeNull();
  });
});
