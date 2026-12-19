/**
 * The « Média » page: what it shows before the configuration answers and when the
 * section is not offered, which tab its address opens, and that a tab is read
 * once and kept. Only the HTTP client and the address are replaced.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { resetAIAccount } from './ai-http-fixture';
import { streamWork } from './stream-fixtures';
import type { WorkKind, Worklist } from '@/types/media-stream';
import {
  broadcast,
  broadcastDetail,
  channel,
  cinemaPage,
  film,
  filmDetail,
  guide,
  preferences,
} from './fixtures';

const { get, post, address, push, feed } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  address: { search: '' },
  push: vi.fn(),
  // The feed's way back while the page is a card's destination (`FeedVisit.tsx`).
  feed: {
    back: null as { href: string; label: string } | null,
    claims: [] as boolean[],
  },
}));
vi.mock('@/components/feed/FeedVisit', () => ({
  useFeedReturn: (claim: boolean) => {
    feed.claims.push(claim);
    return feed.back;
  },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  const { receiptWire } = await import('./ai-http-fixture');
  const wire = receiptWire(get, post);
  return { ...original, default: { ...original.default, ...wire } };
});
vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(address.search),
  useRouter: () => ({ push, replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => '/fr/dashboard/media',
}));
vi.mock('@/hooks/useAuth', async () => {
  const { account } = await import('./ai-http-fixture');
  return { useAuth: () => ({ user: account }) };
});

import { MediaPage } from '../MediaPage';

type Params = Record<string, unknown> | undefined;

function reads(endpoint: string): Params[] {
  return get.mock.calls
    .filter(([called]) => called === endpoint)
    .map(([, config]) => (config as { params?: Params } | undefined)?.params);
}

function retainedList(kind: WorkKind, title: string): Worklist {
  return {
    items: [{ ...streamWork(kind), title, added_at: '2026-12-01T10:00:00Z' }],
    total: 1,
    offset: 0,
    limit: 24,
  };
}

beforeEach(() => {
  resetAIAccount();
  get.mockReset();
  post.mockReset();
  push.mockReset();
  feed.back = null;
  feed.claims = [];
  address.search = '';
  window.history.replaceState(null, '', '/fr/dashboard/media');
  get.mockImplementation((endpoint: string, config?: { params?: Params }) => {
    if (endpoint === '/media/tv/guide') {
      return Promise.resolve(guide({ view: (config?.params?.view as 'live') ?? 'prime' }));
    }
    if (endpoint === '/media/cinema') {
      return Promise.resolve(cinemaPage({ view: (config?.params?.view as 'upcoming') ?? 'all' }));
    }
    const records: Record<string, unknown> = {
      '/media/preferences': preferences(),
      '/media/cinema/genres': [],
      '/media/watchlist/works/ids': { refs: [], total: 0, maximum: 200 },
      '/media/watchlist/works': retainedList('tv', 'Saved series'),
    };
    if (endpoint in records) return Promise.resolve(records[endpoint]);
    if (endpoint === '/media/tv/broadcast') {
      return Promise.resolve(
        broadcastDetail({
          broadcast: broadcast({ channel_id: 'Gulli.fr', title: 'Le Polar du soir' }),
          channel: channel({ source_id: 'Gulli.fr', name: 'Gulli', rank: null }),
        })
      );
    }
    if (/^\/media\/cinema\/films\/\d+$/.test(endpoint)) return Promise.resolve(filmDetail());
    if (/^\/media\/cinema\/films\/\d+\/airings$/.test(endpoint)) {
      return Promise.resolve({
        tmdb_id: 9,
        country: 'FR',
        zone: 'Europe/Paris',
        airings: [],
        total: 0,
        covered_until: null,
      });
    }
    if (endpoint === '/media/usage/today') {
      // The day's AI use, at the foot of the page: nothing asked yet today.
      return Promise.resolve({
        day_start: '2026-12-02T00:00:00Z',
        resets_at: '2026-12-03T00:00:00Z',
        lines: [],
        calls: 0,
        input_tokens: 0,
        output_tokens: 0,
        cost_eur: '0',
        allowance_eur: null,
      });
    }
    return Promise.reject(new Error(`unexpected read ${endpoint}`));
  });
});

describe('the media page', () => {
  it('shows nothing it cannot honour before the configuration answers, and says when it is not offered', async () => {
    const { rerender } = renderWithProviders(<MediaPage available={null} />);
    expect(screen.queryByRole('tablist')).toBeNull();
    get.mockResolvedValueOnce(retainedList('movie', 'Saved cinema film'));
    rerender(<MediaPage available={false} />);
    expect(screen.getByText('media.unavailable_title')).toBeInTheDocument();
    expect(screen.queryByRole('tablist')).toBeNull();
    expect(await screen.findByText('Saved series')).toBeVisible();
    expect(await screen.findByText('Saved cinema film')).toBeVisible();
    expect(get.mock.calls.map(call => call[1]?.params.scope)).toEqual(['cinema', 'stream']);
  });

  it('opens the TV guide by default and reads the cinema only once its tab is opened', async () => {
    const { user } = renderWithProviders(<MediaPage available />);
    await screen.findByRole('heading', { name: 'TF1' });
    expect(reads('/media/cinema')).toHaveLength(0);

    await user.click(screen.getByRole('tab', { name: /media\.tabs\.cinema/ }));
    await screen.findByRole('button', { name: 'Le Film' });
    expect(window.location.search).toBe('?tab=cinema');
  });

  it('opens where its address points', async () => {
    address.search = '?tab=cinema&view=upcoming';
    renderWithProviders(<MediaPage available />);
    await screen.findByRole('button', { name: 'Le Film' });
    expect(reads('/media/cinema')[0]).toMatchObject({ view: 'upcoming' });
    expect(reads('/media/tv/guide')).toHaveLength(0);
  });

  it('opens a film by identity even when it is absent from the cinema listing', async () => {
    address.search = '?tab=cinema&view=best_rated&film=7';
    window.history.replaceState(null, '', `/fr/dashboard/media${address.search}`);
    const usualGet = get.getMockImplementation();
    get.mockImplementation((endpoint: string, config?: { params?: Params }) =>
      endpoint === '/media/cinema'
        ? Promise.resolve(cinemaPage({ items: [], total: 0 }))
        : usualGet?.(endpoint, config)
    );
    const { user } = renderWithProviders(<MediaPage available />);

    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByRole('heading', { name: 'Le Film' })).toBeVisible();
    expect(reads('/media/cinema/films/7')).toHaveLength(1);
    expect(window.location.search).toBe('?tab=cinema&view=best_rated');
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('closes a dialog a card of the feed opened back to the feed, holding its way back', async () => {
    address.search = '?tab=cinema&film=7';
    feed.back = { href: '/fr/dashboard/feed', label: 'feed.return.label' };
    const { user } = renderWithProviders(<MediaPage available />);

    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByRole('heading', { name: 'Le Film' })).toBeVisible();
    // The frame's way back lies under the dialog: the dialog holds it.
    expect(feed.claims.at(-1)).toBe(true);
    await user.keyboard('{Escape}');
    expect(push).toHaveBeenCalledWith('/fr/dashboard/feed', { scroll: false });
  });

  it('leaves a dialog the person opened in Media where it is, even after a card', async () => {
    address.search = '?tab=cinema';
    feed.back = { href: '/fr/dashboard/feed', label: 'feed.return.label' };
    const { user } = renderWithProviders(<MediaPage available />);

    await user.click(await screen.findByRole('button', { name: 'Le Film' }));
    await screen.findByRole('dialog');
    await user.keyboard('{Escape}');
    expect(push).not.toHaveBeenCalled();
    expect(feed.claims.every(claim => !claim)).toBe(true);
  });

  it('keeps an unread film identifiable and retryable without offering a fabricated preview', async () => {
    address.search = '?tab=cinema&film=7';
    const usualGet = get.getMockImplementation();
    let refused = true;
    get.mockImplementation((endpoint: string, config?: { params?: Params }) => {
      if (endpoint === '/media/cinema/films/7' && refused) {
        return Promise.reject(new Error('Unavailable'));
      }
      return usualGet?.(endpoint, config);
    });
    const { user } = renderWithProviders(<MediaPage available />);
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('media.cinema.states.error_title')).toBeVisible();
    expect(within(dialog).queryByRole('button', { name: 'media.watchlist.toggle' })).toBeNull();
    refused = false;
    await user.click(within(dialog).getByRole('button', { name: 'media.cinema.states.retry' }));
    expect(await within(dialog).findByRole('heading', { name: 'Le Film' })).toBeVisible();
    expect(within(dialog).getByRole('button', { name: 'media.watchlist.toggle' })).toBeVisible();
    expect(reads('/media/cinema/films/7')).toHaveLength(2);
  });

  it('opens a broadcast its address names, wherever the guide s pages would put it', async () => {
    // A channel the guide ranks nowhere, far down its pages: the link names the broadcast.
    address.search = '?view=prime&day=2026-11-26&channel=Gulli.fr&at=2026-11-26T20%3A10%3A00Z';
    window.history.replaceState(null, '', `/fr/dashboard/media${address.search}`);
    renderWithProviders(<MediaPage available />);

    const dialog = await screen.findByRole('dialog');
    expect(
      await within(dialog).findByRole('heading', { name: 'Le Polar du soir' })
    ).toBeInTheDocument();
    expect(reads('/media/tv/broadcast')[0]).toEqual({
      channel: 'Gulli.fr',
      start: '2026-11-26T20:10:00Z',
    });
    // Opened once: the address names the view alone, so a reload does not open it again.
    await waitFor(() => expect(window.location.search).toBe('?view=prime&day=2026-11-26'));
  });

  it('keeps a tab as it was left, without reading it again', async () => {
    const { user } = renderWithProviders(<MediaPage available />);
    await screen.findByRole('heading', { name: 'TF1' });
    await user.click(screen.getByRole('button', { name: 'media.tv.views.live' }));
    await waitFor(() => expect(reads('/media/tv/guide').at(-1)).toMatchObject({ view: 'live' }));
    expect(window.location.search).toBe('?view=live');
    const guideReads = reads('/media/tv/guide').length;

    await user.click(screen.getByRole('tab', { name: /media\.tabs\.cinema/ }));
    await screen.findByRole('button', { name: 'Le Film' });
    await user.click(screen.getByRole('tab', { name: /media\.tabs\.tv/ }));
    expect(screen.getByRole('button', { name: 'media.tv.views.live' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(reads('/media/tv/guide')).toHaveLength(guideReads);
    expect(window.location.search).toBe('?view=live');
  });

  it('lets an answer land on a tab the person left, without bringing them back to it', async () => {
    // A search asked on the guide, answered once the person is on the cinema.
    let answer!: (value: unknown) => void;
    post.mockReturnValue(
      new Promise(resolve => {
        answer = resolve;
      })
    );
    const { user } = renderWithProviders(<MediaPage available aiAvailable />);
    await screen.findByRole('heading', { name: 'TF1' });
    // The AI waits behind the sparkle, beside the search: its corner opens on request.
    await user.click(screen.getByRole('button', { name: 'media.ai.search.label' }));
    await user.type(screen.getByRole('textbox', { name: 'media.ai.search.label' }), 'en direct');
    await user.keyboard('{Enter}');
    await user.click(screen.getByRole('tab', { name: /media\.tabs\.cinema/ }));
    await screen.findByRole('button', { name: 'Le Film' });

    answer({
      usage: null,
      held: false,
      answer: {
        tab: 'tv',
        tv: { view: 'live', day: null, genres: [], slices: [], channels: [], search: null },
        cinema: null,
        unmatched: 0,
      },
    });

    // The guide reads what the words named, behind the tab the person stays on.
    await waitFor(() => expect(reads('/media/tv/guide').at(-1)).toMatchObject({ view: 'live' }));
    expect(screen.getByRole('tab', { name: /media\.tabs\.cinema/ })).toHaveAttribute(
      'aria-selected',
      'true'
    );
    expect(window.location.search).toBe('?tab=cinema');
    // Back on the guide, the address names what it shows now.
    await user.click(screen.getByRole('tab', { name: /media\.tabs\.tv/ }));
    expect(window.location.search).toBe('?view=live');
  });
});

describe('tonight s card', () => {
  it('keeps an existing Tonight receipt readable after remount with AI switched off', async () => {
    post.mockResolvedValue({
      usage: null,
      held: true,
      answer: {
        country: 'FR',
        zone: 'Europe/Paris',
        day: '2026-11-27',
        guide_state: 'ready',
        pool: null,
        broadcasts: [],
        cinema_state: 'used',
        film: { film: film({ tmdb_id: 9, title: 'Retained choice' }), reason: 'One paid choice.' },
      },
    });
    const view = renderWithProviders(<MediaPage available aiAvailable />);
    await view.user.click(await screen.findByRole('button', { name: 'media.ai.search.label' }));
    await view.user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));
    await screen.findByRole('button', { name: 'Retained choice' });
    view.unmount();
    renderWithProviders(<MediaPage available aiAvailable={false} />);
    expect(await screen.findByRole('button', { name: 'Retained choice' })).toBeVisible();
    expect(post).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button', { name: 'media.ai.tonight.ask' })).not.toBeInTheDocument();
  });

  it('is drawn only where the section s AI is offered', async () => {
    const { rerender, user } = renderWithProviders(<MediaPage available />);
    await screen.findByRole('tablist');
    expect(screen.queryByRole('button', { name: 'media.ai.search.label' })).toBeNull();

    rerender(<MediaPage available aiAvailable />);
    // Folded, the AI takes ONE button of the first screen: tonight's question waits in its corner.
    expect(screen.queryByRole('button', { name: 'media.ai.tonight.ask' })).toBeNull();
    await user.click(await screen.findByRole('button', { name: 'media.ai.search.label' }));
    expect(screen.getByRole('button', { name: 'media.ai.tonight.ask' })).toBeVisible();
    // Its answer is drawn above the tabs only once asked for.
    expect(screen.queryByRole('region', { name: 'media.ai.tonight.title' })).toBeNull();
  });

  it('opens a film pick in the cinema tab', async () => {
    post.mockResolvedValue({
      usage: null,
      held: true,
      answer: {
        country: 'FR',
        zone: 'Europe/Paris',
        day: '2026-11-27',
        guide_state: 'ready',
        pool: null,
        broadcasts: [],
        cinema_state: 'used',
        film: { film: film({ tmdb_id: 9, title: 'Le Choix' }), reason: 'A patient drama.' },
      },
    });
    const { user } = renderWithProviders(<MediaPage available aiAvailable />);

    await user.click(await screen.findByRole('button', { name: 'media.ai.search.label' }));
    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));
    await user.click(await screen.findByRole('button', { name: 'Le Choix' }));

    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    // Behind the open dialog, the page is hidden from the accessibility tree.
    expect(screen.getByRole('tab', { name: /media\.tabs\.cinema/, hidden: true })).toHaveAttribute(
      'aria-selected',
      'true'
    );
  });
});
