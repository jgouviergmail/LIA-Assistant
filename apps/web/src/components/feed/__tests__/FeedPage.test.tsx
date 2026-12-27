/**
 * The feed's page (ADR-422): its first load and its failures said, its cards under their days,
 * the person's last visit marked, a filter by kind, a removal from the card itself, and nothing
 * read on an instance that does not offer it. The hooks' own contracts are proven apart
 * (`hooks/__tests__/useFeed.test.tsx`).
 */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { FakeIntersectionObserver } from '@/__tests__/intersection-observer';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { renderWithProviders } from '@/__tests__/test-utils';
import type { FeedReturnPoint } from '@/lib/feed/return';
import type { FeedCard, FeedResponse } from '@/lib/feed/schemas';

const port = vi.hoisted(() => ({
  feed: {
    feed: undefined as FeedResponse | undefined,
    loading: false,
    refreshing: false,
    forcing: false,
    error: null as Error | null,
    refreshFailure: null as 'too_soon' | 'failed' | null,
    refresh: vi.fn(),
    source: { error: null as Error | null, refetch: vi.fn() },
  },
  enabled: [] as boolean[],
  dismiss: vi.fn(),
  offered: true,
  leave: vi.fn(),
  returning: null as { point: FeedReturnPoint; consume: () => void } | null,
}));

vi.mock('@/components/feed/FeedVisit', () => ({
  useFeedVisitLeave: () => port.leave,
  useFeedReturning: () => port.returning,
}));

vi.mock('@/hooks/useFeed', () => ({
  useFeed: (enabled: boolean) => {
    port.enabled.push(enabled);
    return port.feed;
  },
}));
// A removal that takes the card off the page, as the real hook does at once.
vi.mock('@/hooks/useFeedDismissal', async () => {
  const React = await import('react');
  const { feedCardKey } = await import('@/lib/feed/view');
  return {
    useFeedDismissal: () => {
      const [removed, setRemoved] = React.useState<ReadonlySet<string>>(() => new Set());
      return {
        removed,
        dismiss: async (card: FeedCard) => {
          port.dismiss(card);
          setRemoved(current => new Set([...current, feedCardKey(card)]));
        },
      };
    },
  };
});
vi.mock('@/hooks/useFeedSeen', () => ({ useFeedSeen: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'u-1', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: appConfigFixture({
      features: { feed_enabled: true, news_enabled: true, media_enabled: true },
      capabilities: {
        feed: { enabled: port.offered, family: 'media' },
        news: { enabled: true, family: 'media' },
        media: { enabled: true, family: 'media' },
      },
    }),
  }),
}));

import { FEED_SLICE, FeedPage } from '../FeedPage';

function card(
  kind: FeedCard['kind'],
  key: string,
  addedAt: string,
  over: Partial<FeedCard> = {}
): FeedCard {
  return {
    kind,
    item_key: key,
    variant: null,
    occurred_at: null,
    title: `${kind} ${key}`,
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: addedAt,
    ...over,
  };
}

function feed(cards: FeedCard[], over: Partial<FeedResponse> = {}): FeedResponse {
  return {
    cards,
    totals: [
      { kind: 'news', status: 'used', total: 2, truncated: false, note: null },
      { kind: 'initiative', status: 'used', total: 1, truncated: false, note: null },
      { kind: 'sms', status: 'unavailable', total: null, truncated: false, note: null },
    ],
    built_at: '2026-12-14T09:00:00Z',
    next_refresh_at: '2026-12-14T10:00:00Z',
    seen_at: null,
    refresh_minutes: 60,
    depth_days: 14,
    cut: false,
    grounds: { initiative: 'red', reminder: 'red', discussion: 'blue' },
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  port.offered = true;
  port.enabled = [];
  port.returning = null;
  port.feed = {
    feed: undefined,
    loading: false,
    refreshing: false,
    forcing: false,
    error: null,
    refreshFailure: null,
    refresh: vi.fn(),
    source: { error: null, refetch: vi.fn(async () => undefined) },
  };
});

describe('FeedPage — reading', () => {
  it('draws the list’s geometry on a first load', () => {
    port.feed.loading = true;
    const { container } = renderWithProviders(<FeedPage lng="fr" />);

    expect(container.querySelector('[data-slot="feed-skeleton"]')).not.toBeNull();
  });

  it('says a failed read the application’s way and offers to read again', async () => {
    port.feed.error = new Error('down');
    port.feed.source.error = port.feed.error;
    const { user } = renderWithProviders(<FeedPage lng="fr" />);

    expect(screen.getByRole('alert')).toHaveTextContent('feed.error');
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(port.feed.source.refetch).toHaveBeenCalled();
  });

  it('reads again by itself without a sign: only the person’s refresh turns its control', () => {
    // The page opened on the feed its last read left, or reads at the interval: the cards update
    // when the answer lands, nothing on screen saying a read is on its way (owner, 2026-12-19).
    port.feed.feed = feed([card('news', 'n-1', '2026-12-14T09:00:00Z')]);
    port.feed.refreshing = true;
    const { container, rerender } = renderWithProviders(<FeedPage lng="fr" />);

    const control = screen.getByRole('button', { name: 'feed.refresh' });
    expect(control).not.toHaveAttribute('aria-busy');
    // Assistive technologies are still told the list is being read again.
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(container.querySelector('[data-slot="feed-skeleton"]')).toBeNull();

    port.feed.forcing = true;
    rerender(<FeedPage lng="fr" />);
    expect(screen.getByRole('button', { name: 'feed.refresh' })).toHaveAttribute(
      'aria-busy',
      'true'
    );
  });

  it('keeps the feed on screen under a failed re-read, said once', () => {
    port.feed.feed = feed([card('news', 'n-1', '2026-12-14T09:00:00Z')]);
    port.feed.error = new Error('down');
    port.feed.source.error = port.feed.error;
    renderWithProviders(<FeedPage lng="fr" />);

    expect(screen.getAllByText('feed.error')).toHaveLength(1);
    expect(screen.getByRole('article', { name: 'news n-1' })).toBeInTheDocument();
  });

  it('opens the feed’s settings from an empty feed', () => {
    port.feed.feed = feed([]);
    renderWithProviders(<FeedPage lng="fr" />);

    expect(screen.getByText('feed.empty.title')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /feed\.empty\.action/ })).toHaveAttribute(
      'href',
      expect.stringContaining('feed')
    );
  });

  it('names a source that could not be read, never « nothing new »', () => {
    port.feed.feed = feed([card('news', 'n-1', '2026-12-14T09:00:00Z')]);
    renderWithProviders(<FeedPage lng="fr" />);

    expect(screen.getByText('feed.notices.unread')).toBeInTheDocument();
  });

  it('says what Media is preparing for the feed, never « nothing new »', () => {
    port.feed.feed = feed([card('news', 'n-1', '2026-12-14T09:00:00Z')], {
      totals: [
        { kind: 'news', status: 'used', total: 1, truncated: false, note: null },
        { kind: 'tv', status: 'empty', total: 0, truncated: false, note: 'preparing' },
        { kind: 'stream', status: 'empty', total: 0, truncated: false, note: 'preparing' },
      ],
    });
    renderWithProviders(<FeedPage lng="fr" />);

    // One notice for every kind being prepared: the feed's update asked Media for both.
    expect(screen.getByText('feed.notices.preparing')).toBeInTheDocument();
    expect(screen.queryByText('feed.notices.unread')).toBeNull();
  });

  it('reads nothing on an instance that does not offer the feed', () => {
    port.offered = false;
    renderWithProviders(<FeedPage lng="fr" />);

    expect(port.enabled.every(enabled => enabled === false)).toBe(true);
    expect(screen.getByText('feed.unavailable')).toBeInTheDocument();
  });
});

describe('FeedPage — the cards', () => {
  const cards = [
    card('news', 'n-new', '2026-12-14T09:00:00Z', {
      target: { type: 'news_article', params: { article_id: 'a-1', revision_id: 'r-1' } },
    }),
    card('initiative', 'i-old', '2026-12-14T07:00:00Z'),
    card('news', 'n-old', '2026-12-13T18:00:00Z'),
  ];

  it('opens an item through its card, and what LIA said on its own opens nothing', () => {
    port.feed.feed = feed(cards);
    renderWithProviders(<FeedPage lng="fr" />);

    const news = screen.getByRole('article', { name: 'news n-new' });
    expect(within(news).getByRole('link', { name: 'news n-new' })).toHaveAttribute(
      'href',
      expect.stringContaining('/dashboard/news/a-1?revision=r-1')
    );
    const said = screen.getByRole('article', { name: 'initiative i-old' });
    expect(within(said).queryByRole('link')).toBeNull();
  });

  it('marks the person’s last visit between the cards added since and the others', () => {
    port.feed.feed = feed(cards, { seen_at: '2026-12-14T08:00:00Z' });
    const { container } = renderWithProviders(<FeedPage lng="fr" />);

    const items = Array.from(container.querySelectorAll('ul > li'));
    const milestone = items.findIndex(item => item.matches('[data-slot="feed-last-visit"]'));
    const newer = items.findIndex(item => item.textContent?.includes('news n-new'));
    const older = items.findIndex(item => item.textContent?.includes('initiative i-old'));
    expect(newer).toBeLessThan(milestone);
    expect(milestone).toBeLessThan(older);
  });

  it('marks nothing on a first visit', () => {
    port.feed.feed = feed(cards, { seen_at: null });
    const { container } = renderWithProviders(<FeedPage lng="fr" />);

    expect(container.querySelector('[data-slot="feed-last-visit"]')).toBeNull();
  });

  it('shows one kind at a time, its chips folded and only for the kinds that have cards', async () => {
    port.feed.feed = feed(cards);
    const { user } = renderWithProviders(<FeedPage lng="fr" />);

    // Folded at every width: the cards come first.
    expect(screen.queryByRole('group', { name: 'feed.filter.label' })).toBeNull();
    await user.click(screen.getByText('common.filters'));
    const chips = screen.getByRole('group', { name: 'feed.filter.label' });
    // Not offered (weather), or offered with no card (SMS could not be read): no chip.
    expect(within(chips).queryByRole('button', { name: /feed\.kinds\.weather/ })).toBeNull();
    expect(within(chips).queryByRole('button', { name: /feed\.kinds\.sms/ })).toBeNull();
    await user.click(within(chips).getByRole('button', { name: /feed\.kinds\.initiative/ }));

    expect(screen.queryByRole('article', { name: 'news n-new' })).toBeNull();
    expect(screen.getByRole('article', { name: 'initiative i-old' })).toBeInTheDocument();
  });

  it('goes back to every kind when the kind chosen is no longer offered', async () => {
    port.feed.feed = feed(cards);
    const { user, rerender } = renderWithProviders(<FeedPage lng="fr" />);
    await user.click(screen.getByText('common.filters'));
    const chips = screen.getByRole('group', { name: 'feed.filter.label' });
    await user.click(within(chips).getByRole('button', { name: /feed\.kinds\.initiative/ }));
    expect(screen.queryByRole('article', { name: 'news n-new' })).toBeNull();

    port.feed.feed = feed(
      cards.filter(item => item.kind !== 'initiative'),
      {
        totals: [{ kind: 'news', status: 'used', total: 2, truncated: false, note: null }],
      }
    );
    rerender(<FeedPage lng="fr" />);

    expect(screen.getByRole('article', { name: 'news n-new' })).toBeInTheDocument();
  });

  it('removes a card from the card itself', async () => {
    port.feed.feed = feed(cards);
    const { user } = renderWithProviders(<FeedPage lng="fr" />);

    const news = screen.getByRole('article', { name: 'news n-new' });
    await user.click(within(news).getAllByRole('button', { name: 'feed.dismiss' })[0]);

    expect(port.dismiss).toHaveBeenCalledWith(cards[0]);
    expect(screen.queryByRole('article', { name: 'news n-new' })).toBeNull();
  });

  it('hands the keyboard to the card now at its place when one is removed', async () => {
    port.feed.feed = feed(cards);
    const restoreBlur = emulateChromeBlur();
    try {
      const { user } = renderWithProviders(<FeedPage lng="fr" />);
      const news = screen.getByRole('article', { name: 'news n-new' });
      await user.click(within(news).getAllByRole('button', { name: 'feed.dismiss' })[0]);

      const next = screen.getByRole('article', { name: 'initiative i-old' });
      await waitFor(() => expect(next).toContainElement(document.activeElement as HTMLElement));
    } finally {
      restoreBlur();
    }
  });
});

describe('FeedPage — an infinite scroll', () => {
  // Enough cards for three slices: each one dated a minute before the previous.
  const many = (count: number) =>
    Array.from({ length: count }, (_, index) =>
      card(
        'news',
        `n-${index}`,
        new Date(Date.UTC(2026, 11, 14, 9, 0) - index * 60_000).toISOString()
      )
    );
  const drawn = () => screen.getAllByRole('article').length;

  beforeEach(() => {
    FakeIntersectionObserver.reset();
    vi.stubGlobal('IntersectionObserver', FakeIntersectionObserver);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('draws the next slice as the end nears, with nothing to press, and stops at the last card', () => {
    port.feed.feed = feed(many(2 * FEED_SLICE + 5));
    renderWithProviders(<FeedPage lng="fr" />);

    expect(drawn()).toBe(FEED_SLICE);
    expect(screen.queryByRole('button', { name: 'feed.more' })).toBeNull();
    // The sentinel is watched a screen ahead of the reader.
    expect(FakeIntersectionObserver.live()?.options?.rootMargin).toBe('0px 0px 100% 0px');

    const firstWatch = FakeIntersectionObserver.live();
    act(() => firstWatch?.intersect());
    expect(drawn()).toBe(2 * FEED_SLICE);
    // Re-armed for the new end: a browser calls an observer that stays intersecting no more,
    // so the slice that fired lets its observer go and a new one watches the new end.
    expect(firstWatch?.disconnected).toBe(true);
    expect(FakeIntersectionObserver.live()).not.toBe(firstWatch);
    act(() => FakeIntersectionObserver.live()?.intersect());
    expect(drawn()).toBe(2 * FEED_SLICE + 5);
    // Everything drawn: nothing is watched any more.
    expect(FakeIntersectionObserver.live()).toBeUndefined();
  });

  it('draws nothing more while the end is still far', () => {
    port.feed.feed = feed(many(FEED_SLICE + 1));
    renderWithProviders(<FeedPage lng="fr" />);

    act(() => FakeIntersectionObserver.live()?.intersect(false));
    expect(drawn()).toBe(FEED_SLICE);
  });

  it('draws the whole list where the browser cannot watch the end', () => {
    vi.stubGlobal('IntersectionObserver', undefined);
    port.feed.feed = feed(many(2 * FEED_SLICE + 5));
    renderWithProviders(<FeedPage lng="fr" />);

    expect(drawn()).toBe(2 * FEED_SLICE + 5);
  });
});

describe('FeedPage — what a card wears and cites', () => {
  it('wears the ground the person chose for its kind, and red for a run that failed', () => {
    port.feed.feed = feed(
      [
        card('initiative', 'i-1', '2026-12-14T09:00:00Z'),
        card('news', 'n-1', '2026-12-14T08:59:00Z'),
        card('routine', 'r-1', '2026-12-14T08:58:00Z', {
          facts: [{ label_key: 'routine_outcome', values: { outcome: 'failure' } }],
        }),
      ],
      { grounds: { initiative: 'red', news: 'green' } }
    );
    renderWithProviders(<FeedPage lng="fr" />);

    expect(screen.getByRole('article', { name: 'initiative i-1' })).toHaveAttribute(
      'data-ground',
      'red'
    );
    expect(screen.getByRole('article', { name: 'news n-1' })).toHaveAttribute(
      'data-ground',
      'green'
    );
    // A failure is a state: red whatever the kind's ground.
    expect(screen.getByRole('article', { name: 'routine r-1' })).toHaveAttribute(
      'data-ground',
      'red'
    );
  });

  it('says a mail was answered, and cites a message’s sources as links, never a script', () => {
    port.feed.feed = feed([
      card('email', 'm-1', '2026-12-14T09:00:00Z', {
        facts: [{ label_key: 'mail', values: { answered_at: '2026-12-14T08:00:00Z' } }],
      }),
      card('interest', 'in-1', '2026-12-14T08:59:00Z', {
        links: [
          { label: 'rail.example', url: 'https://rail.example/a' },
          { label: 'trap', url: 'javascript:alert(1)' },
        ],
      }),
    ]);
    renderWithProviders(<FeedPage lng="fr" />);

    expect(
      within(screen.getByRole('article', { name: 'email m-1' })).getByText('feed.badges.replied')
    ).toBeInTheDocument();
    const interest = screen.getByRole('article', { name: 'interest in-1' });
    const source = within(interest).getByRole('link', { name: 'rail.example' });
    expect(source).toHaveAttribute('href', 'https://rail.example/a');
    expect(source).toHaveAttribute('target', '_blank');
    expect(within(interest).queryByRole('link', { name: 'trap' })).toBeNull();
  });

  it('says a figure to check on the News card that shows it, and on no other', () => {
    const news = (key: string, own: Record<string, boolean>) =>
      card('news', key, '2026-12-14T09:00:00Z', {
        facts: [{ label_key: 'news', values: { source: 'Public Science', ...own } }],
      });
    port.feed.feed = feed([news('n-1', { figures_to_check: true }), news('n-2', {})]);
    renderWithProviders(<FeedPage lng="fr" />);

    const said = 'news.article.figures_to_check';
    const doubtful = screen.getByRole('article', { name: 'news n-1' });
    expect(within(doubtful).getByText(said)).toBeInTheDocument();
    expect(
      within(screen.getByRole('article', { name: 'news n-2' })).queryByText(said)
    ).not.toBeInTheDocument();
  });

  it('shows what a billed read cost on the card it fed, and nothing on a free one', () => {
    port.feed.feed = feed([
      card('weather', 'w-1', '2026-12-14T09:00:00Z', {
        cost: {
          tokens_in: 0,
          tokens_out: 0,
          tokens_cache: 0,
          google_requests: 1,
          cost_eur: 0.004275,
        },
      }),
      card('news', 'n-1', '2026-12-14T08:59:00Z'),
    ]);
    renderWithProviders(<FeedPage lng="fr" />);

    // The chat meter's own line: the four figures, then the euros at six decimals.
    const weather = screen.getByRole('article', { name: 'weather w-1' });
    expect(within(weather).getByText(/1 GOOGLE/)).toBeInTheDocument();
    expect(within(weather).getByText(/0,004275/)).toBeInTheDocument();
    expect(
      within(screen.getByRole('article', { name: 'news n-1' })).queryByText(/GOOGLE/)
    ).toBeNull();
  });
});

describe('FeedPage — a search', () => {
  const cards = [
    card('news', 'n-dune', '2026-12-14T09:00:00Z', { title: 'Dune : deuxième partie' }),
    card('initiative', 'i-train', '2026-12-14T08:00:00Z', {
      title: 'Ton train part plus tôt',
      excerpt: 'Le TGV pour Lyon avance son départ.',
    }),
    card('news', 'n-lyon', '2026-12-13T18:00:00Z', { title: 'Lyon inaugure une ligne' }),
  ];

  it('keeps the cards that say what was typed, says how many, and marks the words found', async () => {
    port.feed.feed = feed(cards);
    const { user, container } = renderWithProviders(<FeedPage lng="fr" />);

    await user.type(screen.getByRole('searchbox', { name: 'feed.search.label' }), 'DEUXIEME');

    expect(screen.getByRole('article', { name: 'Dune : deuxième partie' })).toBeInTheDocument();
    expect(screen.queryByRole('article', { name: 'Ton train part plus tôt' })).toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent('feed.search.count');
    expect(container.querySelector('mark')).toHaveTextContent('deuxième');
  });

  it('finds what a card’s words say beyond its title', async () => {
    port.feed.feed = feed(cards);
    const { user } = renderWithProviders(<FeedPage lng="fr" />);

    await user.type(screen.getByRole('searchbox', { name: 'feed.search.label' }), 'lyon');

    expect(screen.getByRole('article', { name: 'Ton train part plus tôt' })).toBeInTheDocument();
    expect(screen.getByRole('article', { name: 'Lyon inaugure une ligne' })).toBeInTheDocument();
    expect(screen.queryByRole('article', { name: 'Dune : deuxième partie' })).toBeNull();
  });

  it('says the feed’s depth when nothing matches, and starts over from the reset', async () => {
    port.feed.feed = feed(cards);
    const { user } = renderWithProviders(<FeedPage lng="fr" />);
    const search = screen.getByRole('searchbox', { name: 'feed.search.label' });

    await user.type(search, 'introuvable');

    expect(screen.queryAllByRole('article')).toHaveLength(0);
    expect(screen.getAllByText('feed.search.empty').length).toBeGreaterThan(0);
    await user.click(screen.getByRole('button', { name: 'common.filters_reset' }));
    expect(search).toHaveValue('');
    expect(screen.getAllByRole('article')).toHaveLength(3);
  });

  it('says when the kind chosen holds no match while another does, the search kept', async () => {
    port.feed.feed = feed(cards);
    const { user, container } = renderWithProviders(<FeedPage lng="fr" />);
    await user.click(screen.getByText('common.filters'));
    const chips = screen.getByRole('group', { name: 'feed.filter.label' });
    await user.click(within(chips).getByRole('button', { name: /feed\.kinds\.news/ }));

    await user.type(screen.getByRole('searchbox', { name: 'feed.search.label' }), 'TGV');

    const empty = container.querySelector<HTMLElement>('[data-reason="no-match"]');
    if (!empty) throw new Error('the empty state is not drawn');
    expect(empty).toHaveTextContent('feed.search.empty_kind');
    await user.click(within(empty).getByRole('button', { name: 'feed.filter.all' }));
    expect(screen.getByRole('article', { name: 'Ton train part plus tôt' })).toBeInTheDocument();
    expect(screen.getByRole('searchbox', { name: 'feed.search.label' })).toHaveValue('TGV');
  });

  it('keeps the kind chosen in view, to be taken back, when the search leaves only it', async () => {
    port.feed.feed = feed(cards);
    const { user } = renderWithProviders(<FeedPage lng="fr" />);
    await user.click(screen.getByText('common.filters'));
    const chips = screen.getByRole('group', { name: 'feed.filter.label' });
    await user.click(within(chips).getByRole('button', { name: /feed\.kinds\.news/ }));

    await user.type(screen.getByRole('searchbox', { name: 'feed.search.label' }), 'dune');

    const still = screen.getByRole('group', { name: 'feed.filter.label' });
    await user.click(within(still).getByRole('button', { name: 'feed.filter.all' }));
    await user.clear(screen.getByRole('searchbox', { name: 'feed.search.label' }));
    expect(screen.getAllByRole('article')).toHaveLength(3);
  });

  it('offers no search over a feed that holds no card', () => {
    port.feed.feed = feed([]);
    renderWithProviders(<FeedPage lng="fr" />);

    expect(screen.queryByRole('searchbox', { name: 'feed.search.label' })).toBeNull();
  });
});

describe('FeedPage — a round trip through a card', () => {
  /** Forty-five articles, the newest first: two slices of thirty. */
  const articles = Array.from({ length: 45 }, (_, index) =>
    card(
      'news',
      `n-${index}`,
      new Date(Date.UTC(2026, 11, 14, 9, 0) - index * 60_000).toISOString(),
      {
        title: `Article ${index}`,
        target: { type: 'news_article', params: { article_id: `a-${index}`, revision_id: 'r' } },
      }
    )
  );

  function point(over: Partial<FeedReturnPoint> = {}): FeedReturnPoint {
    return {
      anchors: ['news:n-40', 'news:n-41', 'news:n-39'],
      offset: 80,
      kind: 'news',
      query: 'Article',
      seenAt: null,
      target: { pathname: '/dashboard/news/a-40', params: [['revision', 'r']] },
      destination: 'news',
      ...over,
    };
  }

  let scrolled: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    scrolled = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
  });
  afterEach(() => {
    scrolled.mockRestore();
  });

  it('leaves the point a followed card comes back to, and none for a new tab', () => {
    port.feed.feed = feed(articles.slice(0, 3));
    renderWithProviders(<FeedPage lng="fr" />);
    const link = within(screen.getByRole('article', { name: 'Article 1' })).getByRole('link');
    // jsdom follows no address: the click alone is what is under test.
    link.addEventListener('click', event => event.preventDefault());

    fireEvent.click(link, { ctrlKey: true });
    expect(port.leave).not.toHaveBeenCalled();
    fireEvent.click(link);
    expect(port.leave).toHaveBeenCalledWith(
      expect.objectContaining({
        anchors: ['news:n-1', 'news:n-2', 'news:n-0'],
        kind: null,
        query: '',
        destination: 'news',
      })
    );
  });

  it('comes back to its card: the kind and words as left, the slice drawn, the keyboard on it', () => {
    const consume = vi.fn();
    port.returning = { point: point(), consume };
    port.feed.feed = feed(articles);
    renderWithProviders(<FeedPage lng="fr" />);

    const back = screen.getByRole('article', { name: 'Article 40' });
    expect(document.activeElement).toBe(within(back).getByRole('link'));
    expect(screen.getByRole('searchbox', { name: 'feed.search.label' })).toHaveValue('Article');
    expect(consume).toHaveBeenCalledTimes(1);
    expect(scrolled).toHaveBeenCalledWith(expect.objectContaining({ behavior: 'instant' }));
  });

  it('keeps the visit’s milestone, which the page’s « seen » on leaving would have moved', () => {
    port.returning = {
      point: point({ kind: null, query: '', seenAt: articles[2].added_at }),
      consume: vi.fn(),
    };
    port.feed.feed = feed(articles, { seen_at: articles[0].added_at });
    const { container } = renderWithProviders(<FeedPage lng="fr" />);

    expect(container.querySelector('[data-slot="feed-last-visit"]')).not.toBeNull();
  });

  it('goes to the top when the card and its neighbours are gone', () => {
    port.returning = {
      point: point({ anchors: ['news:gone'], kind: null, query: '' }),
      consume: vi.fn(),
    };
    port.feed.feed = feed(articles);
    renderWithProviders(<FeedPage lng="fr" />);

    expect(scrolled).toHaveBeenCalledWith({ top: 0, behavior: 'instant' });
    expect(document.activeElement).toBe(document.body);
  });
});
