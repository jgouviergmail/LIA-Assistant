/** Full Stream surface with real hooks; only the HTTP boundary is controlled. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { MediaWatchlistProvider } from '../MediaWatchlistProvider';
import { StreamPanel } from '../StreamPanel';
import { StreamChoices } from '../StreamChoices';
import { preferences } from './fixtures';
import { streamDetail, streamRead, streamWork } from './stream-fixtures';
import { ApiError } from '@/lib/api-client';

const { get, put, del } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock('@/lib/api-client', async original => ({
  ...(await original<typeof import('@/lib/api-client')>()),
  default: { get, put, delete: del },
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'one' } }) }));

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  put.mockResolvedValue({});
  del.mockResolvedValue(undefined);
  get.mockImplementation((endpoint: string) => {
    if (endpoint === '/media/preferences') return Promise.resolve(preferences());
    if (endpoint === '/media/watchlist/works/ids')
      return Promise.resolve({ refs: [], total: 0, maximum: 200 });
    if (endpoint === '/media/watchlist/works/offers')
      return Promise.resolve({ country: 'FR', items: [], pending: 0 });
    if (endpoint === '/media/stream') return Promise.resolve(streamRead());
    if (endpoint === '/media/stream/genres')
      return Promise.resolve({
        movie: [{ id: 18, name: 'Drama films' }],
        tv: [{ id: 18, name: 'Drama series' }],
      });
    if (endpoint === '/media/stream/platforms')
      return Promise.resolve({
        country: 'FR',
        platforms: [],
        sources: { movie: 'used', tv: 'used' },
      });
    if (endpoint === '/media/stream/works/tv/42') return Promise.resolve(streamDetail());
    throw new Error(`Unexpected boundary: ${endpoint}`);
  });
});

function renderPanel(onLinkChange = vi.fn()) {
  return renderWithProviders(
    <MediaWatchlistProvider scope="stream" enabled>
      <StreamPanel visible initialView={null} initialCountry={null} onLinkChange={onLinkChange} />
    </MediaWatchlistProvider>
  );
}

describe('Stream browsing', () => {
  it('distinguishes a filtered saved list from an empty collection and clears the format directly', async () => {
    const original = get.getMockImplementation();
    const movie = streamWork('movie');
    get.mockImplementation((endpoint: string, config?: { params?: { kind?: string } }) => {
      if (endpoint === '/media/preferences')
        return Promise.resolve(preferences({ stream_kind: 'movie' }));
      if (endpoint === '/media/watchlist/works/ids')
        return Promise.resolve({ refs: [movie.ref], total: 1, maximum: 200 });
      if (endpoint === '/media/watchlist/works') {
        const items = config?.params?.kind === 'tv' ? [] : [movie];
        return Promise.resolve({ items, total: items.length, offset: 0, limit: 24 });
      }
      return original?.(endpoint, config);
    });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'media.cinema.views.watchlist' }));
    // This harness echoes i18n keys; real translated counts are checked in the browser.
    expect(await screen.findByText('media.stream.watchlist_matches')).toBeVisible();
    expect(screen.queryByText(/media.watchlist.count/)).toBeNull();
    await user.click(screen.getByRole('button', { name: /^common\.filters(?!_)/ }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'media.stream.kind' }), 'tv');
    await screen.findByText('media.stream.watchlist_no_match');
    expect(screen.queryByText('media.stream.watchlist_empty')).toBeNull();
    within(screen.getByTestId('empty-state'))
      .getByRole('button', { name: 'media.tv.filters.reset' })
      .focus();
    await user.keyboard('{Enter}');
    await screen.findByRole('button', { name: movie.title });
    expect(await screen.findByText('media.watchlist.count')).toBeVisible();
    expect(screen.getByRole('button', { name: /^common\.filters(?!_)/ })).toHaveFocus();
  });

  it('offers documentary and programme genres independently of the movie/TV format', async () => {
    const onChange = vi.fn();
    const { user } = renderWithProviders(
      <StreamChoices
        filters={{
          country: 'FR',
          kind: 'all',
          view: 'all',
          platform: null,
          genres: [],
          origin: null,
        }}
        view="all"
        genres={{
          movie: [{ id: 99, name: 'Documentary film' }],
          tv: [
            { id: 99, name: 'Documentary series' },
            { id: 10764, name: 'Reality' },
          ],
        }}
        preferences={preferences()}
        onChange={onChange}
        onView={vi.fn()}
      />
    );
    await user.click(screen.getByRole('button', { name: 'common.filters' }));
    const films = screen.getByRole('group', { name: 'media.stream.genre_groups.movie' });
    const programmes = screen.getByRole('group', { name: 'media.stream.genre_groups.tv' });
    await user.click(within(films).getByRole('button', { name: 'Documentary film' }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        genres: [{ kind: 'movie', tmdb_id: 99, name: 'Documentary film' }],
      })
    );
    await user.click(within(programmes).getByRole('button', { name: 'Documentary series' }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ genres: [{ kind: 'tv', tmdb_id: 99, name: 'Documentary series' }] })
    );
    expect(within(programmes).getByRole('button', { name: 'Reality' })).toBeVisible();
  });

  it('offers both genre namespaces when the kind is unspecified', async () => {
    const onChange = vi.fn();
    const { user } = renderWithProviders(
      <StreamChoices
        filters={{
          country: 'FR',
          kind: null,
          view: 'all',
          platform: null,
          genres: [],
          origin: null,
        }}
        view="all"
        genres={{
          movie: [{ id: 18, name: 'Drama films' }],
          tv: [{ id: 18, name: 'Drama series' }],
        }}
        preferences={preferences({
          favorite_stream_movie_genres: [18],
          favorite_stream_tv_genres: [18],
        })}
        onChange={onChange}
        onView={vi.fn()}
      />
    );
    // « My genres » stands on the page, the filters' panel closed (owner, 2026-12-02).
    expect(screen.getByRole('button', { name: 'media.filters.my_genres' })).toBeVisible();
    expect(screen.queryByRole('region', { name: 'common.filters' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'common.filters' }));
    expect(screen.getByRole('button', { name: 'Drama films' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Drama series' })).toBeVisible();
    // The panel keeps the genres one by one, without the chip that left it.
    expect(
      within(screen.getByRole('region', { name: 'common.filters' })).queryByRole('button', {
        name: 'media.filters.my_genres',
      })
    ).toBeNull();
    await user.click(screen.getByRole('button', { name: 'media.filters.my_genres' }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        genres: [
          { kind: 'movie', tmdb_id: 18, name: 'Drama films' },
          { kind: 'tv', tmdb_id: 18, name: 'Drama series' },
        ],
      })
    );
  });

  it('folds platform filters and counts only the filters that act on the current list', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/watchlist/works'
        ? Promise.resolve({ items: [], total: 0, offset: 0, limit: 24 })
        : original?.(endpoint, ...args)
    );
    const onLinkChange = vi.fn();
    const { user } = renderPanel(onLinkChange);
    await screen.findByRole('button', { name: 'Film Forty Two' });
    await user.selectOptions(
      screen.getByRole('combobox', { name: 'media.stream.selection' }),
      'recent'
    );
    expect(screen.queryByRole('combobox', { name: 'media.stream.platform' })).toBeNull();
    const filters = () => screen.getByRole('button', { name: /^common\.filters(?!_)/ });
    await user.click(filters());
    await user.click(screen.getByRole('combobox', { name: 'media.stream.platform' }));
    await user.click(await screen.findByRole('option', { name: 'media.stream.brands.netflix' }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'media.stream.kind' }), 'tv');
    await user.click(screen.getByRole('button', { name: 'Drama series' }));
    await user.click(filters());
    expect(filters()).toHaveTextContent('3');
    const applied = () => screen.getByRole('group', { name: 'common.filters_applied_label' });
    expect(within(applied()).getByText('media.stream.brands.netflix')).toBeVisible();
    expect(within(applied()).getByText('media.stream.kinds.tv')).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'media.cinema.views.watchlist' }));
    expect(filters()).toHaveTextContent('1');
    expect(within(applied()).queryByText('media.stream.brands.netflix')).toBeNull();
    expect(within(applied()).queryByText('Drama series · media.work_kinds.tv')).toBeNull();
    await user.click(within(applied()).getByRole('button', { name: 'media.tv.filters.reset' }));
    expect(screen.queryByRole('group', { name: 'common.filters_applied_label' })).toBeNull();
    expect(onLinkChange).toHaveBeenLastCalledWith('watchlist', 'FR');
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/watchlist/works').at(-1)?.[1].params.kind
      ).toBeUndefined()
    );
    await user.click(
      within(screen.getByRole('group', { name: 'media.stream.browse_label' })).getByRole('button', {
        name: 'media.stream.catalogue',
      })
    );
    expect(within(applied()).getByText('media.stream.brands.netflix')).toBeVisible();
    expect(within(applied()).getByText('Drama series · media.work_kinds.tv')).toBeVisible();
    expect(filters()).toHaveTextContent('2');
    expect(screen.getByRole('combobox', { name: 'media.stream.selection' })).toHaveValue('recent');
    await user.click(within(applied()).getByRole('button', { name: 'media.tv.filters.reset' }));
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params
      ).toMatchObject({
        kind: 'all',
        platform: undefined,
        genres: undefined,
        origin: undefined,
      })
    );
  });

  it('stacks the filters in reading order: format, platform, country, then the origin under it', async () => {
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Film Forty Two' });
    await user.click(screen.getByRole('button', { name: 'common.filters' }));
    const panel = screen.getByRole('region', { name: 'common.filters' });
    const order = within(panel)
      .getAllByRole('combobox')
      .map(field => field.getAttribute('id')?.split('-').at(-1));
    expect(order).toEqual(['kind', 'platform', 'country', 'origin']);
    // The origin's choices are those of the cinema: countries in the reader's alphabet, then areas.
    const origin = within(panel).getByRole('combobox', { name: 'media.cinema.filters.origin' });
    expect(within(origin).getAllByRole('group')).toHaveLength(2);
  });

  it('names every platform with its logo on a card, and in the applied filter', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) => {
      if (endpoint === '/media/stream/platforms')
        return Promise.resolve({
          country: 'FR',
          sources: { movie: 'used', tv: 'used' },
          platforms: [
            {
              key: 'netflix',
              name: 'Netflix',
              provider_ids: [8],
              monetizations: ['flatrate'],
              variants: [
                { provider_id: 8, name: 'Netflix', logo_url: '/api/v1/media/images/netflix' },
              ],
            },
          ],
        });
      if (endpoint === '/media/stream') {
        const read = streamRead();
        const film = read.page?.items[0].work;
        if (film) film.provider_logos = [{ provider_id: 8, logo_url: '/api/v1/media/images/n8' }];
        return Promise.resolve(read);
      }
      return original?.(endpoint, ...args);
    });
    const { user } = renderPanel();
    const card = (await screen.findByRole('button', { name: 'Film Forty Two' })).closest('article');
    if (!card) throw new Error('A catalogue card is an article');
    const marks = within(card).getByRole('list', { name: 'media.stream.available_on' });
    expect(within(marks).getByText('media.stream.brands.netflix')).toBeVisible();
    // The work's own picture of the brand, through the API's image proxy.
    expect(marks.querySelector('img')?.getAttribute('src')).toContain('/media/images/n8');
    await user.click(screen.getByRole('button', { name: 'common.filters' }));
    await user.click(screen.getByRole('combobox', { name: 'media.stream.platform' }));
    await user.click(await screen.findByRole('option', { name: 'media.stream.brands.netflix' }));
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    // This harness echoes i18n keys: the chip is named by its « remove » key.
    const chip = within(applied).getByRole('button', { name: 'common.filters_remove' });
    expect(chip).toHaveTextContent('media.stream.brands.netflix');
    // A filter has no work: its logo is the region's reference.
    expect(chip.querySelector('img')?.getAttribute('src')).toContain('/media/images/netflix');
  });

  it('shows the catalogue as one list, says what the selection holds and lets a page be longer', async () => {
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Film Forty Two' });
    // No layout by platform here: a page's works grouped by platform passed for a platform's
    // own, so who wants one platform chooses it in the filters.
    expect(screen.queryByRole('group', { name: 'media.stream.grouping.label' })).toBeNull();
    expect(
      screen
        .queryAllByRole('region')
        .filter(region => region.getAttribute('aria-labelledby')?.startsWith('stream-group-'))
    ).toEqual([]);
    // What the selection holds is said, with the note that it is a selection.
    expect(screen.getByText(/media\.stream\.selection_rules\.all/)).toBeVisible();
    expect(screen.getByText(/media\.stream\.selection_note/)).toBeVisible();
    // The page's length is the reader's: asked of the server from its start, kept on the device.
    const asked = () =>
      get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params;
    expect(asked()).toMatchObject({ limit: 40 });
    await user.selectOptions(screen.getByLabelText('media.stream.page_size'), '100');
    await waitFor(() => expect(asked()).toMatchObject({ limit: 100, offset: 0 }));
    expect(window.localStorage.getItem('lia_media_stream_page_size')).toBe('100');
  });

  it("shows one platform's own catalogue on the source's positions and says what a page left out", async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) => {
      if (endpoint !== '/media/stream') return original?.(endpoint, ...args);
      const read = streamRead({ platform_window: 'a'.repeat(64) });
      if (read.page) {
        // Forty positions of the source's listing; two of them set aside, so 38 cards at most.
        read.page.generation = 'platform';
        read.page.catalogue_exhaustive = true;
        read.page.limit = 40;
        read.page.total = 1240;
        read.page.set_aside = 2;
        read.page.catalogue_cut = true;
      }
      return Promise.resolve(read);
    });
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Film Forty Two' });
    // It is the platform's catalogue, said as such: neither a rule nor « a selection ».
    expect(screen.getByText(/media\.stream\.catalogue_note/)).toBeVisible();
    expect(screen.queryByText(/media\.stream\.selection_note/)).toBeNull();
    expect(screen.queryByText(/media\.stream\.selection_rules/)).toBeNull();
    // What the page left out is counted, never silent; nor a listing the source cuts short.
    expect(screen.getByRole('status')).toHaveTextContent('media.stream.set_aside');
    expect(screen.getByRole('status')).toHaveTextContent('media.stream.catalogue_cut');
    // The next page starts where this one ends in the SOURCE's listing, whatever the cards.
    await user.click(screen.getByRole('button', { name: 'media.stream.next' }));
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params
      ).toMatchObject({ generation: 'platform', offset: 40 })
    );
  });

  it("says a platform's catalogue page is being read while its job runs", async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/stream'
        ? Promise.resolve(
            streamRead({
              status: 'preparing',
              page: null,
              retry_after_seconds: 2,
              platform_window: 'a'.repeat(64),
            })
          )
        : original?.(endpoint, ...args)
    );
    renderPanel();
    expect(await screen.findByRole('status')).toHaveTextContent(
      'media.stream.states.reading_catalogue'
    );
    expect(screen.queryByText('media.stream.states.empty')).toBeNull();
  });

  it('says where each kept work can be watched and lays the list out by platform', async () => {
    const original = get.getMockImplementation();
    const film = streamWork('movie');
    const series = streamWork('tv');
    const other = {
      ...streamWork('movie'),
      ref: { kind: 'movie' as const, tmdb_id: 7 },
      title: 'Rare Film',
    };
    const unread = {
      ...streamWork('tv'),
      ref: { kind: 'tv' as const, tmdb_id: 9 },
      title: 'Unread Series',
    };
    const kept = [film, series, other, unread];
    get.mockImplementation((endpoint: string, ...args: unknown[]) => {
      if (endpoint === '/media/watchlist/works/ids')
        return Promise.resolve({ refs: kept.map(work => work.ref), total: 4, maximum: 200 });
      if (endpoint === '/media/watchlist/works')
        return Promise.resolve({ items: kept, total: 4, offset: 0, limit: 24 });
      if (endpoint === '/media/watchlist/works/offers')
        return Promise.resolve({
          country: 'FR',
          pending: 0,
          items: [
            {
              ref: film.ref,
              state: 'known',
              platforms: [{ platform: 'prime', provider_ids: [119], monetizations: ['flatrate'] }],
              provider_logos: [{ provider_id: 119, logo_url: '/api/v1/media/images/prime' }],
              observed_at: '2026-12-01T10:00:00Z',
            },
            {
              ref: series.ref,
              state: 'known',
              platforms: [
                { platform: 'prime', provider_ids: [119], monetizations: ['flatrate'] },
                { platform: 'apple', provider_ids: [350], monetizations: ['flatrate'] },
              ],
              provider_logos: [],
              observed_at: '2026-12-01T10:00:00Z',
            },
            {
              ref: other.ref,
              state: 'known',
              platforms: [],
              provider_logos: [],
              observed_at: null,
            },
            {
              ref: unread.ref,
              state: 'unknown',
              platforms: [],
              provider_logos: [],
              observed_at: null,
            },
          ],
        });
      return original?.(endpoint, ...args);
    });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'media.cinema.views.watchlist' }));
    const row = (title: string) => {
      const found = screen.getByRole('button', { name: title }).closest('article');
      if (!found) throw new Error('A kept work is an article');
      return found;
    };
    await screen.findByRole('button', { name: 'Film Forty Two' });
    // Mixed: every row says its platforms; no platform and a refusing source are two facts.
    const marks = await within(row('Film Forty Two')).findByRole('list', {
      name: 'media.stream.available_on',
    });
    expect(within(marks).getByText('media.stream.brands.prime')).toBeVisible();
    expect(marks.querySelector('img')?.getAttribute('src')).toContain('/media/images/prime');
    expect(within(row('Rare Film')).getByText('media.stream.kept.none')).toBeVisible();
    expect(within(row('Unread Series')).getByText('media.stream.kept.unverified')).toBeVisible();
    expect(
      get.mock.calls.find(call => call[0] === '/media/watchlist/works/offers')?.[1].params
    ).toMatchObject({ country: 'FR', scope: 'stream' });
    // By platform: the whole list, brands by name, then what no brand offers, then the unverified.
    await user.click(screen.getByRole('button', { name: 'media.stream.grouping.platform' }));
    await waitFor(() =>
      expect(
        screen
          .getAllByRole('region')
          .map(region => region.getAttribute('aria-labelledby'))
          .filter(Boolean)
      ).toEqual([
        'stream-group-apple',
        'stream-group-prime',
        'stream-group-none',
        'stream-group-unverified',
      ])
    );
    expect(
      get.mock.calls.filter(call => call[0] === '/media/watchlist/works').at(-1)?.[1].params
    ).toMatchObject({ offset: 0, limit: 100 });
    const prime = document.querySelector('[aria-labelledby="stream-group-prime"]');
    if (!(prime instanceof HTMLElement)) throw new Error('The Prime group is drawn');
    expect(within(prime).getByRole('button', { name: 'Film Forty Two' })).toBeVisible();
    expect(within(prime).getByRole('button', { name: 'Series Forty Two' })).toBeVisible();
  });

  it('asks again for the offers a request left pending, and says a failed reading', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const original = get.getMockImplementation();
      const film = streamWork('movie');
      let rounds = 0;
      get.mockImplementation((endpoint: string, ...args: unknown[]) => {
        if (endpoint === '/media/watchlist/works/ids')
          return Promise.resolve({ refs: [film.ref], total: 1, maximum: 200 });
        if (endpoint === '/media/watchlist/works')
          return Promise.resolve({ items: [film], total: 1, offset: 0, limit: 24 });
        if (endpoint === '/media/watchlist/works/offers') {
          rounds += 1;
          if (rounds === 1)
            return Promise.resolve({
              country: 'FR',
              pending: 1,
              items: [
                {
                  ref: film.ref,
                  state: 'pending',
                  platforms: [],
                  provider_logos: [],
                  observed_at: null,
                },
              ],
            });
          return Promise.reject(new ApiError('down', 503));
        }
        return original?.(endpoint, ...args);
      });
      const { user } = renderPanel();
      await user.click(await screen.findByRole('button', { name: 'media.cinema.views.watchlist' }));
      const row = (await screen.findByRole('button', { name: 'Film Forty Two' })).closest(
        'article'
      );
      if (!row) throw new Error('A kept work is an article');
      // Pending: nothing is claimed about the work.
      expect(within(row).queryByRole('list')).toBeNull();
      expect(within(row).queryByText(/media.stream.kept/)).toBeNull();
      await vi.advanceTimersByTimeAsync(1500);
      expect(await screen.findByText('media.stream.kept.offers_failed')).toBeVisible();
      expect(rounds).toBe(2);
      // The list itself never depended on that reading.
      expect(screen.getByRole('button', { name: 'Film Forty Two' })).toBeVisible();
    } finally {
      vi.useRealTimers();
    }
  });

  it('applies only the preferred genres of the selected kind', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/preferences'
        ? Promise.resolve(
            preferences({
              favorite_stream_movie_genres: [18],
              favorite_stream_tv_genres: [18],
            })
          )
        : original?.(endpoint, ...args)
    );
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Film Forty Two' });
    await user.click(screen.getByRole('button', { name: 'common.filters' }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'media.stream.kind' }), 'tv');
    await user.click(screen.getByRole('button', { name: 'media.filters.my_genres' }));
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params.genres
      ).toEqual(['tv:18'])
    );
  });
  it('separates rental from subscription and marks only the exact tracked offer', async () => {
    const original = get.getMockImplementation();
    const detail = streamDetail();
    if (!detail.work.availability) throw new Error('Offer fixture required');
    detail.work.availability.offers.push({
      provider_id: 8,
      monetization: 'rent',
      provider_name: 'Netflix rental',
      logo_path: null,
    });
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/stream/works/tv/42'
        ? Promise.resolve(detail)
        : original?.(endpoint, ...args)
    );
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Series Forty Two' }));
    const dialog = await screen.findByRole('dialog');
    const subscription = await within(dialog).findByRole('region', {
      name: 'media.stream.modes.flatrate',
    });
    expect(within(subscription).getByText(/media.stream.offers.tracked/)).toBeVisible();
    const rental = within(dialog).getByRole('region', { name: 'media.stream.modes.rent' });
    expect(within(rental).getByText('Netflix rental')).toBeVisible();
    expect(within(rental).queryByText(/media.stream.offers.tracked/)).toBeNull();
    expect(within(dialog).getByText('media.stream.offers.observed')).toBeVisible();
  });
  it('keeps same-number film and series separate, opens a series and returns focus', async () => {
    const { user } = renderPanel();
    const series = await screen.findByRole('button', { name: 'Series Forty Two' });
    expect(screen.getByRole('button', { name: 'Film Forty Two' })).toBeVisible();
    await user.click(series);
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByRole('heading', { name: 'Series Forty Two' })).toBeVisible();
    await user.click(within(dialog).getByRole('button', { name: 'media.watchlist.toggle' }));
    await waitFor(() => expect(put.mock.calls[0][0]).toBe('/media/watchlist/works/tv/42'));
    expect(within(dialog).queryByText(/0 min/)).not.toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(series).toHaveFocus());
  });

  it('sends typed genres and the chosen country without changing preferences', async () => {
    const { user } = renderPanel();
    await screen.findByRole('button', { name: 'Film Forty Two' });
    await user.click(screen.getByRole('button', { name: 'common.filters' }));
    await user.click(screen.getByRole('button', { name: 'Drama series' }));
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params.genres
      ).toEqual(['tv:18'])
    );
    await user.selectOptions(
      screen.getByRole('combobox', { name: 'media.settings.country' }),
      'IT'
    );
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params.country
      ).toBe('IT')
    );
    expect(put).not.toHaveBeenCalled();
  });

  it('names unsupported coverage without pretending the selection is empty', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) =>
      endpoint === '/media/stream'
        ? Promise.resolve(
            streamRead({ status: 'unavailable', reason: 'country_unsupported', page: null })
          )
        : original?.(endpoint, ...args)
    );
    renderPanel();
    expect(await screen.findByText('media.stream.states.country_unsupported')).toBeVisible();
    expect(screen.queryByText('media.stream.states.empty')).not.toBeInTheDocument();
  });

  it('can remove a retained series after its provider detail disappears', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) => {
      if (endpoint === '/media/watchlist/works/ids')
        return Promise.resolve({ refs: [{ kind: 'tv', tmdb_id: 42 }], total: 1, maximum: 200 });
      if (endpoint === '/media/watchlist/works')
        return Promise.resolve({
          items: [{ ...streamDetail().work, added_at: '2026-12-01T10:00:00Z' }],
          total: 1,
          offset: 0,
          limit: 24,
        });
      if (endpoint === '/media/stream/works/tv/42')
        return Promise.reject(new ApiError('gone', 404));
      return original?.(endpoint, ...args);
    });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'media.cinema.views.watchlist' }));
    await user.click(await screen.findByRole('button', { name: 'Series Forty Two' }));
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText('media.stream.states.error');
    await user.click(within(dialog).getByRole('button', { name: 'media.watchlist.toggle' }));
    await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
    expect(del.mock.calls[0][0]).toBe('/media/watchlist/works/tv/42');
    expect(put).not.toHaveBeenCalled();
  });

  it('pins the next page to the exact generation and origin revision already shown', async () => {
    const original = get.getMockImplementation();
    get.mockImplementation((endpoint: string, ...args: unknown[]) => {
      if (endpoint !== '/media/stream') return original?.(endpoint, ...args);
      const read = streamRead();
      if (read.page) {
        read.page.total = 35;
        read.page.origin_revision = 'origins:one';
      }
      return Promise.resolve(read);
    });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'media.stream.next' }));
    await waitFor(() =>
      expect(
        get.mock.calls.filter(call => call[0] === '/media/stream').at(-1)?.[1].params
      ).toMatchObject({ generation: 'frozen:1', origin_revision: 'origins:one', offset: 20 })
    );
  });
});
