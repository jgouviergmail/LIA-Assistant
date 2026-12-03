/**
 * The TV guide panel, through the real hooks and query layer (only the HTTP
 * client is replaced): what it asks the API for, what it shows of each answer,
 * and what a person's favourites do. The i18n stub writes a key with its
 * parameters, so that two channels' stars or two counts can be told apart.
 */
import { act, fireEvent } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { resetAIAccount } from './ai-http-fixture';
import type {
  MediaPreferences,
  SearchResponse,
  TvBroadcastDetail,
  TvGuide,
  TvSearchFilters,
} from '@/types/media';
import { ApiError } from '@/lib/api-client';
import {
  broadcast,
  broadcastDetail,
  channel,
  filmDetail,
  guide,
  preferences,
  schedule,
} from './fixtures';

const { get, patch, post, toastError, stub } = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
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
  return { ...original, default: { ...original.default, ...wire, patch } };
});
vi.mock('react-i18next', () => ({
  useTranslation: () => stub,
  Trans: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock('sonner', () => ({ toast: { error: toastError, success: vi.fn() } }));
vi.mock('@/hooks/useAuth', async () => {
  const { account } = await import('./ai-http-fixture');
  return { useAuth: () => ({ user: account }) };
});

import { TvPanel } from '../TvPanel';

type Params = Record<string, unknown> | undefined;

let answerGuide: (params: Params) => TvGuide | Promise<TvGuide>;
let answerDetail: (params: Params) => TvBroadcastDetail | Promise<TvBroadcastDetail>;
let held: MediaPreferences;

function route(endpoint: string, config?: { params?: Params }): Promise<unknown> {
  if (endpoint === '/media/tv/guide') return Promise.resolve(answerGuide(config?.params));
  if (endpoint === '/media/preferences') return Promise.resolve(held);
  if (endpoint === '/media/tv/broadcast') return Promise.resolve(answerDetail(config?.params));
  if (endpoint.startsWith('/media/cinema/films/')) return Promise.resolve(filmDetail());
  return Promise.reject(new Error(`unexpected read ${endpoint}`));
}

function guideReads(): Params[] {
  return get.mock.calls
    .filter(([endpoint]) => endpoint === '/media/tv/guide')
    .map(([, config]) => (config as { params?: Params } | undefined)?.params);
}

function lastGuideRead(): Params {
  return guideReads().at(-1);
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const onLinkChange = vi.fn();

function renderPanel(initialView: TvGuide['view'] | null = null, initialDay: string | null = null) {
  return renderWithProviders(
    <TvPanel initialView={initialView} initialDay={initialDay} onLinkChange={onLinkChange} />
  );
}

type User = ReturnType<typeof renderPanel>['user'];

/** The filters wait behind their button: open them. */
async function openFilters(user: User) {
  await user.click(screen.getByRole('button', { name: /^common\.filters(?!_)/ }));
}

/** The search in plain words waits behind the sparkle: open it. */
async function openAsk(user: User) {
  await user.click(screen.getByRole('button', { name: 'media.ai.search.label' }));
}

/** A guide answering the view and the slice it was asked for. */
function echoing(base: Partial<TvGuide> = {}) {
  return (params: Params): TvGuide =>
    guide({ ...base, view: (params?.view as TvGuide['view'] | undefined) ?? base.view ?? 'prime' });
}

beforeEach(() => {
  resetAIAccount();
  get.mockReset();
  patch.mockReset();
  post.mockReset();
  toastError.mockReset();
  onLinkChange.mockReset();
  held = preferences();
  answerGuide = echoing();
  answerDetail = () => broadcastDetail();
  get.mockImplementation(route);
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the views', () => {
  it("reads the person's own view, then names the view a chip asks for", async () => {
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    expect(guideReads()[0]).not.toHaveProperty('view', expect.anything());
    // The default the server applied is the mode shown pressed, with its part of the evening.
    expect(screen.getByRole('button', { name: 'media.tv.modes.evening' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.getByRole('button', { name: 'media.tv.parts.prime' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );

    await user.click(screen.getByRole('button', { name: 'media.tv.parts.late' }));
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ view: 'late' }));
    // The evening is one mode: its second part keeps it pressed.
    expect(screen.getByRole('button', { name: 'media.tv.modes.evening' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );

    await user.click(screen.getByRole('button', { name: 'media.tv.views.live' }));
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ view: 'live' }));
    expect(onLinkChange).toHaveBeenLastCalledWith('live', null);
    // What airs now has no part of the evening to choose.
    expect(screen.queryByRole('group', { name: 'media.tv.parts.label' })).toBeNull();
  });

  it('holds its four modes on one row, none of them scrolled to', async () => {
    renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    const modes = screen.getByRole('group', { name: 'media.tv.filters.views' });
    expect(within(modes).getAllByRole('button')).toHaveLength(4);
    // One row of four cells, each as wide as its words: its geometry (one line, inside its
    // cell, six languages, every phone width, the largest text) is measured in the browser,
    // `dashboard-media.spec.ts`.
    expect(modes).toHaveAttribute('data-cells', '4');
  });

  it('offers a day only to the views that read one, and asks for the day chosen', async () => {
    const { user } = renderPanel();
    const days = await screen.findByRole('group', { name: 'media.tv.filters.day' });
    const list = within(days).getByRole('combobox', { name: 'media.tv.filters.day' });
    const previous = within(days).getByRole('button', { name: 'media.tv.filters.day_previous' });
    expect(list).toHaveValue('2026-11-26');
    // Today has no day before it: the step back says it is refused, and stays reachable.
    expect(previous).toHaveAttribute('aria-disabled', 'true');
    expect(previous).not.toBeDisabled();

    await user.selectOptions(list, '2026-11-28');
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ day: '2026-11-28' }));
    // The view is left to the person's default: only the day is named.
    expect(onLinkChange).toHaveBeenLastCalledWith(null, '2026-11-28');
    expect(within(days).getByRole('button', { name: 'media.tv.filters.day_next' })).toHaveAttribute(
      'aria-disabled',
      'true'
    );

    // One step back is the day before; today is « no day named ».
    await user.click(previous);
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ day: '2026-11-27' }));
    await user.click(previous);
    await waitFor(() => expect(lastGuideRead()).not.toHaveProperty('day', expect.anything()));
    expect(onLinkChange).toHaveBeenLastCalledWith(null, null);

    await user.click(screen.getByRole('button', { name: 'media.tv.views.live' }));
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ view: 'live' }));
    // Live names its own day: none is sent, and none can be chosen.
    expect(lastGuideRead()).not.toHaveProperty('day', expect.anything());
    expect(screen.queryByRole('group', { name: 'media.tv.filters.day' })).toBeNull();
  });

  it('offers the moments of the day to a whole day, and the genres where the guide has some', async () => {
    answerGuide = echoing({ genres_available: false });
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    // Folded, the filters draw none of their groups.
    expect(screen.queryByRole('group', { name: 'media.tv.filters.channels' })).toBeNull();
    await openFilters(user);
    expect(screen.getByRole('group', { name: 'media.tv.filters.channels' })).toBeVisible();
    expect(screen.queryByRole('group', { name: 'media.tv.filters.genres' })).toBeNull();
    expect(screen.queryByRole('group', { name: 'media.tv.filters.slices' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'media.tv.views.day' }));
    const moments = await screen.findByRole('group', { name: 'media.tv.filters.slices' });
    await user.click(within(moments).getByRole('button', { name: 'media.tv.slices.night' }));
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ view: 'day', slices: ['night'] }));

    // What is applied shows under the bar, counted on the button, and a press takes it away.
    expect(screen.getByRole('button', { name: /^common\.filters(?!_)/ })).toHaveTextContent('1');
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    await user.click(
      within(applied).getByRole('button', { name: /common\.filters_remove.*slices\.night/ })
    );
    await waitFor(() => expect(lastGuideRead()).not.toHaveProperty('slices', expect.anything()));
    expect(screen.queryByRole('group', { name: 'common.filters_applied_label' })).toBeNull();
  });

  it('shows « tomorrow » as the day list of the second day, and another day as a day', async () => {
    const { user } = renderPanel('tomorrow');
    const days = await screen.findByRole('group', { name: 'media.tv.filters.day' });
    expect(screen.getByRole('button', { name: 'media.tv.views.day' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    const list = within(days).getByRole('combobox', { name: 'media.tv.filters.day' });
    expect(list).toHaveValue('2026-11-27');

    // « Tomorrow » names its own day: another day chosen there is that day's list.
    await user.selectOptions(list, '2026-11-28');
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ view: 'day', day: '2026-11-28' }));
    expect(onLinkChange).toHaveBeenLastCalledWith('day', '2026-11-28');
  });
});

describe('what an answer says', () => {
  it('waits for a guide being prepared and reads it again on its own', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reads = 0;
    answerGuide = params => {
      reads += 1;
      return reads === 1
        ? guide({ state: 'preparing', channels: [], days: [] })
        : echoing()(params);
    };
    renderPanel();
    expect(await screen.findByText('media.tv.states.preparing_title')).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(8_000);
    });
    expect(await screen.findByRole('heading', { name: 'TF1' })).toBeInTheDocument();
    expect(reads).toBe(2);
  });

  it('offers to read again once the reads on its own are spent', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    answerGuide = () => guide({ state: 'preparing', channels: [], days: [] });
    renderPanel();
    expect(await screen.findByText('media.tv.states.preparing_title')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'media.tv.states.retry' })).toBeNull();
    for (let read = 0; read < 15; read += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(8_000);
      });
    }
    expect(
      await screen.findByRole('button', { name: 'media.tv.states.retry' })
    ).toBeInTheDocument();
    const reads = guideReads().length;
    // Spent: no read leaves on its own any more.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(guideReads()).toHaveLength(reads);
  });

  it('says a country no source serves', async () => {
    answerGuide = () => guide({ state: 'unavailable', channels: [], source: null, zone: null });
    renderPanel();
    expect(await screen.findByText('media.tv.states.unavailable_title')).toBeInTheDocument();
    // Its way out: the section where the country is chosen.
    expect(screen.getByRole('link', { name: /media\.tv\.states\.choose_country/ })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings?section=media'
    );
  });

  it('says a failed read and reads again on demand', async () => {
    let reads = 0;
    answerGuide = params => {
      reads += 1;
      if (reads === 1) throw new Error('down');
      return echoing()(params);
    };
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'media.tv.states.retry' }));
    expect(await screen.findByRole('heading', { name: 'TF1' })).toBeInTheDocument();
  });

  it('tells an empty moment from filters that matched nothing, and resets the filters', async () => {
    answerGuide = params => guide({ ...echoing()(params), channels: [], total_channels: 0 });
    const { user } = renderPanel();
    expect(await screen.findByText('media.tv.states.empty')).toBeInTheDocument();

    await openFilters(user);
    const genres = screen.getByRole('group', { name: 'media.tv.filters.genres' });
    await user.click(within(genres).getByRole('button', { name: 'media.tv.genres.movie' }));
    expect(await screen.findByText('media.tv.states.no_match')).toBeInTheDocument();
    // « Show everything » is offered under the bar and by the empty list: either resets.
    await user.click(screen.getAllByRole('button', { name: 'media.tv.filters.reset' })[0]);
    await waitFor(() => expect(lastGuideRead()).not.toHaveProperty('genres', expect.anything()));
    expect(await screen.findByText('media.tv.states.empty')).toBeInTheDocument();
  });

  it('applies the genres the person prefers in one press, and shows where to choose them', async () => {
    held = preferences({ favorite_tv_genres: ['documentary', 'movie'] });
    const first = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    // On the page itself, the filters' panel closed (owner, 2026-12-02).
    const mine = await screen.findByRole('button', { name: 'media.filters.my_genres' });
    expect(screen.queryByRole('region', { name: 'common.filters' })).toBeNull();
    await first.user.click(mine);
    await waitFor(() =>
      expect(lastGuideRead()).toMatchObject({ genres: ['documentary', 'movie'] })
    );
    expect(screen.getByRole('button', { name: 'media.filters.my_genres' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    // Each genre applied shows under the bar: none acts out of sight.
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    expect(within(applied).getAllByRole('button')).toHaveLength(3);
    await first.user.click(screen.getByRole('button', { name: 'media.filters.my_genres' }));
    await waitFor(() => expect(lastGuideRead()).not.toHaveProperty('genres', expect.anything()));
    first.unmount();

    // A person who chose none is shown where to choose them, never a filter of nothing.
    held = preferences();
    const second = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    expect(
      (await screen.findByRole('link', { name: 'media.filters.my_genres_choose' })).getAttribute(
        'href'
      )
    ).toMatch(/^\/fr\/dashboard\/settings/);
    // The genres one by one stay in the panel, without the chip that left it.
    await openFilters(second.user);
    const panel = screen.getByRole('region', { name: 'common.filters' });
    expect(within(panel).getByRole('group', { name: 'media.tv.filters.genres' })).toBeVisible();
    expect(
      within(panel).queryByRole('link', { name: 'media.filters.my_genres_choose' })
    ).toBeNull();
  });

  it('shows how far a live broadcast has aired, and how long it still runs', async () => {
    const now = Date.now();
    const onAir = broadcast({
      start_at: new Date(now - 30 * 60_000).toISOString(),
      stop_at: new Date(now + 30 * 60_000).toISOString(),
    });
    answerGuide = () => guide({ view: 'live', channels: [schedule({ broadcasts: [onAir] })] });
    renderPanel('live');
    const bar = await screen.findByRole('progressbar');
    expect(Number(bar.getAttribute('aria-valuenow'))).toBeGreaterThanOrEqual(49);
    expect(Number(bar.getAttribute('aria-valuenow'))).toBeLessThanOrEqual(50);
    expect(screen.getByText(/^media\.tv\.broadcast\.remaining/)).toBeInTheDocument();
  });

  it('draws every broadcast of a view alike, whatever its moment', async () => {
    // One channel, three broadcasts of its evening: over, on air, to come (owner, 2026-11-28).
    const now = Date.now();
    const at = (minutes: number) => new Date(now + minutes * 60_000).toISOString();
    const over = broadcast({ title: 'Avant', start_at: at(-120), stop_at: at(-60) });
    const onAir = broadcast({ title: 'Pendant', start_at: at(-30), stop_at: at(30) });
    const next = broadcast({ title: 'Après', start_at: at(30), stop_at: at(90) });
    answerGuide = () =>
      guide({ view: 'late', channels: [schedule({ broadcasts: [over, onAir, next] })] });
    renderPanel('late');
    await screen.findByRole('button', { name: 'Pendant' });

    // Each broadcast is a card of its own, named by its channel.
    const cards = screen.getAllByRole('region', { name: 'TF1' });
    expect(cards).toHaveLength(3);
    for (const card of cards) {
      // Its title, what it is about, its hours, what it is, how long it lasts: in every card.
      expect(within(card).getAllByRole('button')).toHaveLength(2);
      expect(
        within(card).getByText('Un homme revient dans la ville de son enfance.')
      ).toBeVisible();
      expect(card.querySelectorAll('time')).toHaveLength(2);
      expect(within(card).getByText('media.tv.genres.movie')).toBeVisible();
      expect(within(card).getByText(/^media\.duration\./)).toBeVisible();
    }
    // The one on air says so on its picture alone: its words are those of the others.
    expect(screen.getAllByRole('progressbar')).toHaveLength(1);
    expect(within(cards[1]).getByRole('progressbar')).toBeInTheDocument();
    expect(within(cards[1]).getByText(/^media\.tv\.broadcast\.remaining/)).toBeInTheDocument();
    const words = (card: HTMLElement) =>
      [...card.querySelectorAll('article > *')].map(node => node.tagName + node.className);
    expect(words(cards[0])).toEqual(words(cards[1]));
    expect(words(cards[1])).toEqual(words(cards[2]));
  });

  it('opens a whole day on what airs, what is over folded behind a line', async () => {
    const now = Date.now();
    const at = (minutes: number) => new Date(now + minutes * 60_000).toISOString();
    answerGuide = () =>
      guide({
        view: 'day',
        channels: [
          schedule({
            broadcasts: [
              broadcast({ title: 'Matin', start_at: at(-300), stop_at: at(-240) }),
              broadcast({ title: 'Midi', start_at: at(-240), stop_at: at(-30) }),
              broadcast({ title: 'Maintenant', start_at: at(-30), stop_at: at(30) }),
              broadcast({ title: 'Ce soir', start_at: at(30), stop_at: at(90) }),
            ],
          }),
        ],
      });
    const { user } = renderPanel('day');
    await screen.findByRole('button', { name: 'Maintenant' });
    expect(screen.queryByRole('button', { name: 'Matin' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Ce soir' })).toBeVisible();

    const earlier = screen.getByRole('button', { name: /^media\.tv\.channel\.earlier/ });
    expect(earlier).toHaveAttribute('aria-expanded', 'false');
    await user.click(earlier);
    expect(earlier).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: 'Matin' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Midi' })).toBeVisible();
  });

  it('folds nothing of a day that is all over, or not begun', async () => {
    const now = Date.now();
    const at = (minutes: number) => new Date(now + minutes * 60_000).toISOString();
    answerGuide = () =>
      guide({
        view: 'day',
        channels: [
          schedule({
            broadcasts: [
              broadcast({ title: 'Hier soir', start_at: at(-300), stop_at: at(-240) }),
              broadcast({ title: 'Hier nuit', start_at: at(-240), stop_at: at(-180) }),
            ],
          }),
        ],
      });
    renderPanel('day');
    expect(await screen.findByRole('button', { name: 'Hier soir' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Hier nuit' })).toBeVisible();
    expect(screen.queryByRole('button', { name: /^media\.tv\.channel\.earlier/ })).toBeNull();
  });

  it('asks each picture for the frame it is drawn in', async () => {
    answerGuide = () =>
      guide({
        channels: [
          schedule(
            { broadcasts: [broadcast({ image_url: '/api/v1/media/images/tv-still' })] },
            { logo_url: '/api/v1/media/images/tv-logo' }
          ),
        ],
      });
    const { container } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    const sources = [...container.querySelectorAll('img')].map(image => image.getAttribute('src'));
    // A card's picture is as wide as the card on a phone: the page's frame…
    expect(sources.some(src => src?.endsWith('/tv-still?variant=hero'))).toBe(true);
    // …and the smaller one from `sm`, where it sits beside the text: the browser fetches
    // the one its width calls for, never both.
    const wide = container.querySelector('picture > source');
    expect(wide?.getAttribute('srcset')).toMatch(/\/tv-still\?variant=row$/);
    expect(wide?.getAttribute('media')).toBe('(min-width: 40rem)');
    // A logo is fitted to its square, at every width.
    expect(sources.some(src => src?.endsWith('/tv-logo?variant=logo'))).toBe(true);
  });

  it('states the guide’s clock only when it is not the reader’s', async () => {
    answerGuide = () => guide({ zone: 'Asia/Shanghai', country: 'CN' });
    renderPanel();
    expect(await screen.findByText(/media\.tv\.zone/)).toBeInTheDocument();
  });
});

describe('the channels', () => {
  it('grows by slices of channels and states how many it holds', async () => {
    answerGuide = params => {
      const offset = Number(params?.offset ?? 0);
      const name = offset === 0 ? 'TF1' : 'M6';
      return guide({
        channels: [schedule({}, { source_id: `${name}.fr`, name })],
        total_channels: 21,
        offset,
        limit: 20,
      });
    };
    const { user } = renderPanel();
    await user.click(
      await screen.findByRole('button', { name: 'media.tv.more_channels{"shown":20,"total":21}' })
    );
    expect(await screen.findByRole('heading', { name: 'M6' })).toBeInTheDocument();
    expect(lastGuideRead()).toMatchObject({ offset: 20 });
    expect(screen.getByRole('heading', { name: 'TF1' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /media\.tv\.more_channels/ })).toBeNull();
  });
});

describe('the favourites', () => {
  const twoChannels = () =>
    guide({
      channels: [
        schedule({}, { source_id: 'TF1.fr', name: 'TF1' }),
        schedule({}, { source_id: 'M6.fr', name: 'M6' }),
      ],
      total_channels: 2,
    });

  const star = (name: string, on: boolean) =>
    screen.getByRole('button', {
      name: `media.tv.channel.${on ? 'favorite_remove' : 'favorite_add'}{"name":"${name}"}`,
    });

  it('changes a star at once and saves the whole list', async () => {
    patch.mockImplementation((_endpoint: string, body: { favorite_channels: string[] }) =>
      Promise.resolve(preferences({ favorite_channels: body.favorite_channels }))
    );
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    await waitFor(() => expect(get).toHaveBeenCalledWith('/media/preferences', expect.anything()));
    await user.click(star('TF1', false));
    expect(star('TF1', true)).toHaveAttribute('aria-pressed', 'true');
    expect(patch).toHaveBeenCalledWith(
      '/media/preferences',
      { favorite_channels: ['TF1.fr'] },
      undefined
    );
  });

  it("puts back the server's list when a save fails, and says so", async () => {
    patch.mockRejectedValue(new Error('refused'));
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    await user.click(star('TF1', false));
    await waitFor(() =>
      expect(toastError).toHaveBeenCalledWith('media.tv.channel.favorite_failed')
    );
    expect(star('TF1', false)).toHaveAttribute('aria-pressed', 'false');
  });

  it('refuses a star past the number the API holds, and says it', async () => {
    held = preferences({ favorite_channels: ['A.fr', 'B.fr'], favorite_channels_max: 2 });
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    await waitFor(() => expect(get).toHaveBeenCalledWith('/media/preferences', expect.anything()));
    await user.click(star('TF1', false));
    expect(toastError).toHaveBeenCalledWith('media.tv.channel.favorite_limit{"max":2}');
    expect(patch).not.toHaveBeenCalled();
    expect(star('TF1', false)).toHaveAttribute('aria-pressed', 'false');
  });

  it('sends one save at a time, the last list deciding', async () => {
    answerGuide = twoChannels;
    const first = deferred<MediaPreferences>();
    patch
      .mockImplementationOnce(() => first.promise)
      .mockImplementation((_endpoint: string, body: { favorite_channels: string[] }) =>
        Promise.resolve(preferences({ favorite_channels: body.favorite_channels }))
      );
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'M6' });
    await user.click(star('TF1', false));
    await user.click(star('M6', false));
    expect(patch).toHaveBeenCalledTimes(1);
    await act(async () => first.resolve(preferences({ favorite_channels: ['TF1.fr'] })));
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(2));
    expect(patch).toHaveBeenLastCalledWith(
      '/media/preferences',
      { favorite_channels: ['TF1.fr', 'M6.fr'] },
      undefined
    );
    await waitFor(() => expect(star('M6', true)).toHaveAttribute('aria-pressed', 'true'));
    expect(star('TF1', true)).toHaveAttribute('aria-pressed', 'true');
  });

  it('reads only the favourite channels, and nothing at all when there is none', async () => {
    const { user, unmount } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    const reads = guideReads().length;
    await openFilters(user);
    await user.click(screen.getByRole('button', { name: 'media.tv.filters.favorite_channels' }));
    expect(await screen.findByText('media.tv.filters.no_favorites')).toBeInTheDocument();
    expect(guideReads()).toHaveLength(reads);
    unmount();

    held = preferences({ favorite_channels: ['M6.fr'] });
    const again = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    await waitFor(() => expect(get).toHaveBeenCalledWith('/media/preferences', expect.anything()));
    await openFilters(again.user);
    await again.user.click(
      screen.getByRole('button', { name: 'media.tv.filters.favorite_channels' })
    );
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ channels: ['M6.fr'] }));
  });
});

describe('a broadcast’s details', () => {
  it('opens at once from the list and completes from its own read', async () => {
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: 'Le Grand Film' })).toBeInTheDocument();
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith(
        '/media/tv/broadcast',
        expect.objectContaining({ params: { channel: 'TF1.fr', start: '2026-11-26T20:10:00Z' } })
      )
    );
    expect(await within(dialog).findByText('Jane Doe')).toBeInTheDocument();
    expect(within(dialog).getByText('John Roe, Ann Poe')).toBeInTheDocument();
  });

  it('names the guests of a programme and who produced it, each under its own word', async () => {
    answerDetail = () =>
      broadcastDetail({
        credits: {
          presenter: ['Léa Salamé'],
          guest: ['Ann Poe', 'John Roe'],
          producer: ['Jane Doe'],
        },
      });
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));
    const dialog = await screen.findByRole('dialog');
    const said = async (role: string) =>
      (await within(dialog).findByText(`media.tv.credits.${role}`)).nextElementSibling?.textContent;
    expect(await said('guest')).toBe('Ann Poe, John Roe');
    expect(await said('producer')).toBe('Jane Doe');
    // In the section's order: who presents, then the guests, the producer last.
    const words = within(dialog)
      .getAllByText(/^media\.tv\.credits\./)
      .map(word => word.textContent);
    expect(words).toEqual([
      'media.tv.credits.presenter',
      'media.tv.credits.guest',
      'media.tv.credits.producer',
    ]);
  });

  it('says an age a broadcast is rated for, and nothing of « all audiences »', async () => {
    // The guide writes « all audiences » as the age 0: no restriction to warn about.
    answerGuide = () =>
      guide({ channels: [schedule({ broadcasts: [broadcast({ age_rating: 0 })] })] });
    answerDetail = () => broadcastDetail({ broadcast: broadcast({ age_rating: 0 }) });
    const first = renderPanel();
    await first.user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));
    const open = await screen.findByRole('dialog');
    expect(within(open).queryByText(/^media\.tv\.broadcast\.age/)).toBeNull();
    first.unmount();

    answerGuide = () =>
      guide({ channels: [schedule({ broadcasts: [broadcast({ age_rating: 12 })] })] });
    answerDetail = () => broadcastDetail({ broadcast: broadcast({ age_rating: 12 }) });
    const second = renderPanel();
    await second.user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));
    const rated = await screen.findByRole('dialog');
    expect(within(rated).getByText('media.tv.broadcast.age{"age":12}')).toBeVisible();
  });

  it("never shows another broadcast's details while its own are read", async () => {
    answerGuide = () =>
      guide({
        channels: [
          schedule({}, { source_id: 'TF1.fr', name: 'TF1' }),
          schedule(
            { broadcasts: [broadcast({ channel_id: 'M6.fr', title: 'Film M6' })] },
            { source_id: 'M6.fr', name: 'M6' }
          ),
        ],
        total_channels: 2,
      });
    const later = deferred<TvBroadcastDetail>();
    answerDetail = params => (params?.channel === 'M6.fr' ? later.promise : broadcastDetail());
    const { user } = renderPanel();
    await user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));
    expect(await screen.findByText('Jane Doe')).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

    // Both start at 20:10: only the channel tells them apart.
    await user.click(screen.getByRole('button', { name: 'Film M6' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: 'Film M6' })).toBeInTheDocument();
    expect(within(dialog).queryByText('Jane Doe')).toBeNull();
    await act(async () =>
      later.resolve(
        broadcastDetail({
          broadcast: broadcast({ channel_id: 'M6.fr', title: 'Film M6' }),
          channel: { source_id: 'M6.fr', name: 'M6', logo_url: null, rank: 2 },
          credits: { director: ['Max Moe'] },
        })
      )
    );
    expect(await within(dialog).findByText('Max Moe')).toBeInTheDocument();
  });
});

describe('the whole grid', () => {
  it('draws every broadcast at its place, with a way back to now', async () => {
    const now = Date.now();
    const start = new Date(now - 2 * 3_600_000).toISOString();
    const end = new Date(now + 22 * 3_600_000).toISOString();
    answerGuide = () =>
      guide({
        view: 'grid',
        window_start: start,
        window_end: end,
        channels: [
          schedule({
            broadcasts: [
              broadcast({
                start_at: new Date(now - 3_600_000).toISOString(),
                stop_at: new Date(now + 3_600_000).toISOString(),
              }),
            ],
          }),
        ],
      });
    renderPanel('grid');
    const grid = await screen.findByRole('region', { name: 'media.tv.grid_label' });
    const item = within(grid).getByRole('button', { name: /Le Grand Film/ });
    // One hour after the window's start, at four pixels a minute.
    expect(item.style.left).toBe('240px');
    expect(screen.getByRole('button', { name: 'media.tv.jump_now' })).toBeInTheDocument();
  });
});

describe('the section s AI', () => {
  const ARTE = { source_id: 'arte.fr', name: 'Arte' };

  /** An answer naming these filters of the guide, and nothing else. */
  function named(tv: Partial<TvSearchFilters>): SearchResponse {
    return {
      usage: null,
      held: false,
      answer: {
        tab: 'tv',
        tv: { view: null, day: null, genres: [], slices: [], channels: [], search: null, ...tv },
        cinema: null,
        unmatched: 0,
      },
    };
  }

  function renderAi(initialView: TvGuide['view'] | null = null) {
    return renderWithProviders(
      <TvPanel initialView={initialView} initialDay={null} onLinkChange={onLinkChange} ai />
    );
  }

  it('draws no AI control when the AI is not offered, nor in a broadcast s page', async () => {
    // A description in another language: with the AI, its translation would be offered.
    answerDetail = () =>
      broadcastDetail({ language: 'en', description: 'An English description.' });
    const { user } = renderPanel();
    await screen.findByRole('heading', { name: 'TF1' });
    expect(screen.queryByRole('search', { name: 'media.ai.search.label' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Le Grand Film' }));
    const dialog = await screen.findByRole('dialog');

    expect(await within(dialog).findByText('An English description.')).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /^media\.ai\./ })).toBeNull();
  });

  it('lands a day named while « live » shows on the whole day, which reads it', async () => {
    post.mockResolvedValue(named({ day: '2026-11-28' }));
    const { user } = renderAi('live');
    await screen.findByRole('heading', { name: 'TF1' });
    // Folded, the search in plain words takes no room: its field is not offered yet.
    expect(screen.queryByRole('textbox', { name: 'media.ai.search.label' })).toBeNull();
    await openAsk(user);

    await user.type(screen.getByRole('textbox', { name: 'media.ai.search.label' }), 'samedi');
    await user.keyboard('{Enter}');

    await waitFor(() => expect(lastGuideRead()).toMatchObject({ view: 'day', day: '2026-11-28' }));
    expect(onLinkChange).toHaveBeenLastCalledWith('day', '2026-11-28');
  });

  it('lands on the choices as they are when it arrives, never as they were when asked', async () => {
    const answer = deferred<SearchResponse>();
    post.mockReturnValue(answer.promise);
    const { user } = renderAi();
    const days = await screen.findByRole('group', { name: 'media.tv.filters.day' });
    await openAsk(user);
    await user.type(
      screen.getByRole('textbox', { name: 'media.ai.search.label' }),
      'des documentaires'
    );
    await user.keyboard('{Enter}');

    // While LIA reads the words, the person picks Saturday.
    await user.selectOptions(within(days).getByRole('combobox'), '2026-11-28');
    await waitFor(() => expect(lastGuideRead()).toMatchObject({ day: '2026-11-28' }));
    answer.resolve(named({ genres: ['documentary'] }));

    await waitFor(() =>
      expect(lastGuideRead()).toMatchObject({ day: '2026-11-28', genres: ['documentary'] })
    );
    // The answer moved neither the view nor the day: the address stays where the person put it.
    expect(onLinkChange).toHaveBeenLastCalledWith(null, '2026-11-28');
  });

  it('applies what a search in plain words named, shown and editable as the filters', async () => {
    post.mockResolvedValue({
      usage: null,
      held: false,
      answer: {
        tab: 'tv',
        tv: {
          view: 'day',
          day: null,
          genres: ['documentary'],
          slices: ['evening'],
          channels: [ARTE],
          search: 'Hitchcock',
        },
        cinema: null,
        unmatched: 0,
      },
    });
    const { user } = renderWithProviders(
      <TvPanel initialView={null} initialDay={null} onLinkChange={onLinkChange} ai />
    );
    await screen.findByRole('heading', { name: 'TF1' });
    await openAsk(user);

    await user.type(
      screen.getByRole('textbox', { name: 'media.ai.search.label' }),
      'des documentaires ce soir sur Arte'
    );
    await user.click(screen.getByRole('button', { name: 'media.ai.search.submit' }));

    await waitFor(() =>
      expect(lastGuideRead()).toMatchObject({
        view: 'day',
        genres: ['documentary'],
        slices: ['evening'],
        channels: ['arte.fr'],
        q: 'Hitchcock',
      })
    );
    expect(onLinkChange).toHaveBeenLastCalledWith('day', null);
    // What the words named is applied in the open: three filters under the bar, counted.
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    const arte = within(applied).getByRole('button', { name: /common\.filters_remove.*Arte/ });
    expect(arte).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /^common\.filters(?!_)/ })).toHaveTextContent('3');
    await openFilters(user);
    const channels = screen.getByRole('group', { name: 'media.tv.filters.channels' });
    expect(
      within(channels).getByRole('button', { name: 'media.tv.filters.all_channels' })
    ).toHaveAttribute('aria-pressed', 'false');

    // A named channel taken away: the guide reads every channel, the keyboard stays on the row.
    arte.focus();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(lastGuideRead()).not.toHaveProperty('channels', expect.anything()));
    await waitFor(() => expect(applied.contains(document.activeElement)).toBe(true));
    expect(
      within(channels).getByRole('button', { name: 'media.tv.filters.all_channels' })
    ).toHaveAttribute('aria-pressed', 'true');
  });

  it('opens a broadcast another part of the page asked for, and closes it', async () => {
    const asked = broadcast({ title: 'Le Polar', channel_id: 'tf1.fr' });
    const { user } = renderWithProviders(
      <TvPanel
        initialView={null}
        initialDay={null}
        onLinkChange={onLinkChange}
        ai
        request={{
          id: 1,
          kind: 'broadcast',
          ref: { channel: asked.channel_id, start: asked.start_at },
          seen: { preview: asked, channelName: 'TF1' },
          zone: 'Europe/Paris',
        }}
      />
    );

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: 'Le Polar' })).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'media.ai.why.ask' })).toBeInTheDocument();

    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  describe('a broadcast an address names, nothing of it seen yet', () => {
    const named = { channel: 'M6.fr', start: '2026-11-26T20:10:00Z' };
    const whole = broadcastDetail({
      broadcast: broadcast({ channel_id: 'M6.fr', title: 'Le Polar' }),
      channel: channel({ source_id: 'M6.fr', name: 'M6' }),
    });

    function renderNamed() {
      return renderWithProviders(
        <TvPanel
          initialView="day"
          initialDay="2026-11-26"
          onLinkChange={onLinkChange}
          request={{ id: 1, kind: 'broadcast', ref: named, seen: null, zone: null }}
        />
      );
    }

    it('waits for its read under a title saying so, then shows it whole', async () => {
      const later = deferred<TvBroadcastDetail>();
      answerDetail = () => later.promise;
      renderNamed();

      const dialog = await screen.findByRole('dialog');
      expect(
        within(dialog).getByRole('heading', { name: 'media.tv.broadcast.loading' })
      ).toBeInTheDocument();

      await act(async () => later.resolve(whole));

      expect(await within(dialog).findByRole('heading', { name: 'Le Polar' })).toBeInTheDocument();
      expect(dialog).toHaveAccessibleDescription(/^M6 jeudi 26 novembre 21:10 – 23:00 /);
      expect(get).toHaveBeenCalledWith(
        '/media/tv/broadcast',
        expect.objectContaining({ params: { channel: 'M6.fr', start: named.start } })
      );
    });

    it('says a broadcast the guide no longer holds, with nothing to retry', async () => {
      answerDetail = () => Promise.reject(new ApiError('Not found', 404));
      renderNamed();

      const dialog = await screen.findByRole('dialog');
      expect(
        await within(dialog).findByRole('heading', { name: 'media.tv.broadcast.gone' })
      ).toBeInTheDocument();
      expect(within(dialog).queryByRole('button', { name: /media\.tv\.states\.retry/ })).toBeNull();
    });

    it('offers a read again after any other failure, and shows it once read', async () => {
      answerDetail = () => Promise.reject(new ApiError('Unavailable', 503));
      const { user } = renderNamed();

      const dialog = await screen.findByRole('dialog');
      expect(
        await within(dialog).findByRole('heading', { name: 'media.tv.states.error_title' })
      ).toBeInTheDocument();
      answerDetail = () => whole;
      await user.click(within(dialog).getByRole('button', { name: /media\.tv\.states\.retry/ }));

      expect(await within(dialog).findByRole('heading', { name: 'Le Polar' })).toBeInTheDocument();
    });
  });

  it('offers a description in its guide s language to be read in the person s', async () => {
    answerDetail = () =>
      broadcastDetail({ language: 'en', description: 'An English description.' });
    post.mockResolvedValue({
      usage: null,
      held: true,
      answer: { text: 'Une description en français.', source_language: 'en' },
    });
    const { user } = renderWithProviders(
      <TvPanel initialView={null} initialDay={null} onLinkChange={onLinkChange} ai />
    );
    await user.click(await screen.findByRole('button', { name: 'Le Grand Film' }));
    const dialog = await screen.findByRole('dialog');

    await user.click(
      await within(dialog).findByRole('button', { name: /media\.ai\.translate\.ask/ })
    );

    expect(await within(dialog).findByText('Une description en français.')).toBeInTheDocument();
    expect(post.mock.calls[0][0]).toBe('/media/ai/translate');
    expect(post.mock.calls[0][1]).toMatchObject({ channel: 'TF1.fr' });
  });
});
