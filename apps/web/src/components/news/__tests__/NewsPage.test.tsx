/** The News destination, over its real hooks: the address narrows, the device draws. */
import { act } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { publishApplicationResources } from '@/lib/application-resources';
import { NEWS_LAYOUT_KEY, NEWS_PAGE_SIZE_KEY } from '@/lib/news/presentation';
import type { NewsItem, NewsPageData } from '@/types/news';
import { NewsPage } from '../NewsPage';
import { NewsVisit } from '../NewsVisit';
import { item, pageData } from './fixtures';
import { screenWidth } from './screen-width';

/**
 * The section's AI as the API publishes it: `absent` (an API without it), `off` (published,
 * switched off: its records stay readable), `on`.
 */
const state = vi.hoisted(() => ({ ai: 'absent' as 'absent' | 'off' | 'on' }));
/** The address the page reads and writes, as a store the router mock publishes. */
const address = vi.hoisted(() => {
  let search = '';
  const listeners = new Set<() => void>();
  const replaced: string[] = [];
  return {
    replaced,
    read: () => search,
    write(next: string) {
      search = next;
      listeners.forEach(listener => listener());
    },
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
});
vi.mock('next/navigation', async () => {
  const { useSyncExternalStore } = await import('react');
  const router = {
    push: () => {},
    replace: (href: string) => {
      address.replaced.push(href);
      address.write(href.split('?')[1] ?? '');
    },
  };
  return {
    useParams: () => ({ lng: 'fr' }),
    useRouter: () => router,
    useSearchParams: () =>
      new URLSearchParams(useSyncExternalStore(address.subscribe, address.read, address.read)),
  };
});
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: {
        news_enabled: true,
        ...(state.ai === 'absent' ? {} : { news_ai_enabled: state.ai === 'on' }),
      },
      capabilities: {
        news: { enabled: true },
        ...(state.ai === 'absent' ? {} : { news_ai: { enabled: state.ai === 'on' } }),
      },
    },
  }),
}));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

const SOURCE = '11111111-1111-4111-8111-111111111111';
const TOPIC = '22222222-2222-4222-8222-222222222222';
const limits = {
  sources: 10,
  topics: 8,
  search_characters: 300,
  page_size: 100,
  comparison_articles: 4,
  question_characters: 1600,
  point_articles: 100,
};
const sources = [
  {
    id: SOURCE,
    source_id: SOURCE,
    version: 1,
    label: 'Le Quotidien',
    url: 'https://press.example/feed',
    kind: 'rss',
    paused: false,
    frequency_minutes: null,
    state: 'healthy',
    last_attempt_at: null,
    last_success_at: null,
    retry_at: null,
    article_count: 3,
    refresh_requested_at: null,
  },
];
const articles = (from: number, count: number): NewsItem[] =>
  Array.from({ length: count }, (_, index) => ({
    ...item,
    id: `article-${from + index}`,
    ref: { article_id: `article-${from + index}`, revision_id: `revision-${from + index}` },
    title: `Titre ${from + index}`,
  }));

/** A brief LIA wrote earlier: a retained record, readable whatever the switch says. */
const BRIEF = {
  action: 'digest',
  previous: null,
  current: {
    job: {
      job_id: 'digest-job',
      replaces_job_id: null,
      state: 'succeeded',
      call_ids: ['call'],
      reserved_eur: '0',
      usage: {
        reported_eur: '0.003',
        billed_eur: '0.003',
        input_tokens: 900,
        output_tokens: 120,
        cache_read_tokens: 0,
        cache_write_tokens: 0,
        final: true,
      },
    },
    action: 'digest',
    language: 'fr',
    stale: false,
    covered_articles: 2,
    total_articles: 2,
    created_at: '2026-12-01T06:05:00Z',
    sources: [],
    answer: {
      language: 'fr',
      absent: false,
      groups: [],
      matches: [],
      points: [{ kind: 'reported', text: 'Le sommet s’ouvre lundi.', quotes: [] }],
    },
  },
};

/** A subject the account follows, as the API lists it. */
const followed = {
  id: TOPIC,
  version: 1,
  rules: {
    label: 'Énergie',
    enabled: true,
    include: ['énergie'],
    exclude: [],
    subscription_ids: [],
  },
};

let configured: unknown[];
let subjects: unknown[];
/** Whether the instance files articles under categories, and the account's choices for them. */
let labelling: boolean;
let favourites: string[];
let longest: number;
let written: unknown[];
let queries: Record<string, unknown>[];
/** The « mark all read » commands the page sent, and what the server answers them. */
let readAll: number;
let marked: number;
let page: (query: Record<string, unknown>) => NewsPageData;
beforeEach(() => {
  state.ai = 'absent';
  written = [];
  address.write('');
  address.replaced.length = 0;
  localStorage.setItem(NEWS_LAYOUT_KEY, 'cards');
  localStorage.removeItem(NEWS_PAGE_SIZE_KEY);
  configured = sources;
  subjects = [];
  labelling = false;
  favourites = [];
  longest = limits.page_size;
  queries = [];
  readAll = 0;
  marked = 3;
  page = query =>
    query.cursor
      ? { ...pageData, items: articles(30, 30), next_cursor: null }
      : { ...pageData, items: articles(0, 30), next_cursor: 'second' };
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (input, config) => {
      const path = new URL(String(input), 'http://localhost').pathname;
      if (path.endsWith('/news/sources')) return Response.json(configured);
      if (path.endsWith('/news/topics')) return Response.json(subjects);
      if (path.endsWith('/news/limits'))
        return Response.json({ ...limits, page_size: longest, labelling });
      if (path.endsWith('/news/preferences'))
        return Response.json({
          version: 1,
          categories_enabled: true,
          curation_enabled: false,
          favourite_categories: favourites,
        });
      if (path.endsWith('/news/assists/feed')) return Response.json(written);
      if (path.endsWith('/news/usage/today'))
        // The day's AI use, at the foot of the page: nothing spent yet today.
        return Response.json({
          day_start: '2026-12-02T00:00:00Z',
          resets_at: '2026-12-03T00:00:00Z',
          lines: [],
          calls: 0,
          input_tokens: 0,
          output_tokens: 0,
          cost_eur: '0',
          allowance_eur: '0.25',
        });
      if (path.endsWith('/news/read-all') && config?.method === 'POST') {
        readAll += 1;
        return Response.json({ marked });
      }
      if (path.endsWith('/news/query') && config?.method === 'POST') {
        const query = JSON.parse(String(config.body)) as Record<string, unknown>;
        queries.push(query);
        return Response.json(page(query));
      }
      throw new Error(`Unexpected request ${config?.method ?? 'GET'} ${path}`);
    })
  );
});
afterEach(() => vi.unstubAllGlobals());

const mount = () =>
  renderWithProviders(
    <NewsVisit>
      <NewsPage />
    </NewsVisit>
  );
const feed = () => document.querySelector('[data-news-layout]');

describe('the News destination', () => {
  it('opens on its title, then its views right above the search, then the articles', async () => {
    mount();
    expect(screen.getByRole('heading', { level: 1, name: 'navigation.news' })).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.feed.settings' })).toHaveAttribute(
      'href',
      expect.stringContaining('news')
    );
    expect(await screen.findByRole('article', { name: 'Titre 0' })).toBeVisible();
    // The views as the cinema's modes, on their own line right above the search (owner,
    // 2026-12-05): chips, the one shown pressed.
    const group = screen.getByRole('group', { name: 'news.feed.views' });
    const views = within(group).getAllByRole('button');
    expect(views.map(view => view.textContent)).toEqual([
      'news.feed.all',
      'news.feed.topics',
      'news.feed.saved',
    ]);
    expect(views[0]).toHaveAttribute('aria-pressed', 'true');
    // Nothing between them and the search: the bar's own line follows them.
    expect(group.nextElementSibling).toContainElement(
      screen.getByRole('searchbox', { name: 'news.filters.search' })
    );
    // Under the title's line, never among its acts: the settings, its last, come before them.
    const settings = screen.getByRole('link', { name: 'news.feed.settings' });
    expect(group.compareDocumentPosition(settings) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
    expect(screen.getByText('news.feed.count')).toBeVisible();
    // Without the section's AI, neither LIA's readings nor « a point » are drawn.
    expect(screen.queryByRole('region', { name: 'news.ai.essentials' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'news.ai.point' })).not.toBeInTheDocument();
  });

  it('marks every article of the feed read in one command, before the settings', async () => {
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    const markAll = screen.getByRole('button', { name: 'news.feed.mark_all_read' });
    const settings = screen.getByRole('link', { name: 'news.feed.settings' });
    // Before the settings, in the order the keyboard walks.
    expect(
      markAll.compareDocumentPosition(settings) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    const read = queries.length;
    await user.click(markAll);
    await waitFor(() => expect(readAll).toBe(1));
    // The page reads its articles again: their dots are the server's word.
    await waitFor(() => expect(queries.length).toBeGreaterThan(read));
  });

  it('asks the feed for one page of the selection, with none of the retired filters', async () => {
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(queries).toHaveLength(1);
    expect(queries[0]).toEqual({
      surface: 'feed',
      topics_only: false,
      source_ids: [],
      topic_ids: [],
      categories: [],
      my_categories: false,
      set_aside: false,
      search: null,
      read: 'all',
      hidden: false,
      source_language: null,
      since: null,
      until: null,
      limit: 30,
      cursor: null,
    });
  });

  it('offers « my categories » and the category filter where the instance files articles', async () => {
    labelling = true;
    favourites = ['sport'];
    // Filters chosen in another view: none of them follows into « my categories ».
    address.write('read=unread&period=week&category=economy');
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    const views = within(screen.getByRole('group', { name: 'news.feed.views' })).getAllByRole(
      'button'
    );
    // The categories come before the subjects (owner, 2026-12-05).
    expect(views.map(view => view.textContent)).toEqual([
      'news.feed.all',
      'news.feed.categories',
      'news.feed.topics',
      'news.feed.saved',
    ]);
    await user.click(screen.getByRole('button', { name: 'news.feed.categories' }));
    expect(address.replaced.at(-1)).toBe('/fr/dashboard/news?view=categories');
    await waitFor(() =>
      expect(queries.at(-1)).toMatchObject({ my_categories: true, categories: [], read: 'all' })
    );
    // The favourites are the categories chosen, and are shown as such; no other is.
    await user.click(screen.getByRole('button', { name: /^common\.filters(?!_)/ }));
    const panel = screen.getByRole('region', { name: 'common.filters' });
    const chip = (name: string) =>
      within(panel).getByRole('button', { name: `news.categories.${name}` });
    expect(chip('sport')).toHaveAttribute('aria-pressed', 'true');
    expect(chip('economy')).toHaveAttribute('aria-pressed', 'false');
    // One more named: the address names what is chosen, the favourites with it.
    await user.click(chip('politics'));
    expect(address.replaced.at(-1)).toBe(
      '/fr/dashboard/news?view=categories&category=politics&category=sport'
    );
    await waitFor(() =>
      expect(queries.at(-1)).toMatchObject({
        my_categories: true,
        categories: ['politics', 'sport'],
      })
    );
    // Back to the favourites alone is naming none: the address is the view's own again.
    await user.click(chip('politics'));
    expect(address.replaced.at(-1)).toBe('/fr/dashboard/news?view=categories');
    expect(chip('sport')).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows at once what a hint changed of the rows on screen, and only says a list that moved', async () => {
    let served: NewsItem[] = articles(0, 2).map(one => ({
      ...one,
      title: null,
      translation: 'pending' as const,
    }));
    page = () => ({ ...pageData, items: served, next_cursor: null });
    const { user } = mount();
    await waitFor(() => expect(queries).toHaveLength(1));
    expect(await screen.findAllByText('news.translation.pending')).toHaveLength(2);
    // Their words were prepared and filed: the same rows, read again, show as they now are.
    served = articles(0, 2).map(one => ({ ...one, categories: ['politics' as const] }));
    act(() => publishApplicationResources('owner', new Set(['news'])));
    const settled = await screen.findByRole('article', { name: 'Titre 0' }, { timeout: 3000 });
    expect(within(settled).getByText('news.categories.politics')).toBeVisible();
    expect(screen.queryByText('news.translation.pending')).not.toBeInTheDocument();
    expect(screen.queryByText('news.feed.changed')).not.toBeInTheDocument();
    // An article arrived: the list does not move under its reader, the change is said.
    served = [...articles(5, 1), ...served];
    act(() => publishApplicationResources('owner', new Set(['news'])));
    expect(await screen.findByText('news.feed.changed', {}, { timeout: 3000 })).toBeVisible();
    expect(screen.queryByRole('article', { name: 'Titre 5' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'news.feed.refresh' }));
    expect(await screen.findByRole('article', { name: 'Titre 5' })).toBeVisible();
    expect(screen.queryByText('news.feed.changed')).not.toBeInTheDocument();
  });

  it('says how to choose categories when « my categories » has none, and reads nothing', async () => {
    labelling = true;
    address.write('view=categories');
    mount();
    expect(await screen.findByText('news.feed.no_categories')).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.feed.choose_categories' })).toHaveAttribute(
      'href',
      expect.stringContaining('news')
    );
    expect(queries).toHaveLength(0);
  });

  it('reads a category the address names even when no favourite is chosen', async () => {
    labelling = true;
    address.write('view=categories&category=sport');
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(screen.queryByText('news.feed.no_categories')).not.toBeInTheDocument();
    expect(queries[0]).toMatchObject({ my_categories: true, categories: ['sport'] });
  });

  it('says what a category selection cannot hold yet, and only there', async () => {
    labelling = true;
    page = () => ({ ...pageData, items: articles(0, 3), unlabelled: 4, next_cursor: null });
    address.write('category=sport');
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(screen.getByText('news.feed.unlabelled')).toBeVisible();
    expect(queries[0]).toMatchObject({ categories: ['sport'] });
  });

  it('keeps the articles not filed yet out of the words of a plain feed', async () => {
    page = () => ({ ...pageData, items: articles(0, 3), unlabelled: 4, next_cursor: null });
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(screen.queryByText('news.feed.unlabelled')).not.toBeInTheDocument();
  });

  it('says how much advertising was set aside, and shows it when asked', async () => {
    page = query => ({
      ...pageData,
      items: articles(0, 3),
      set_aside: query.set_aside ? 0 : 2,
      next_cursor: null,
    });
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    // ONE button at the end of the count's line, « Show 2 ads », its sentence as its tooltip
    // (owner, 2026-12-05).
    const show = screen.getByRole('button', { name: 'news.feed.set_aside_show' });
    expect(show).toHaveAttribute('title', 'news.feed.set_aside');
    expect(show.parentElement).toContainElement(screen.getByText('news.feed.count'));
    await user.click(show);
    expect(address.replaced.at(-1)).toBe('/fr/dashboard/news?aside=1');
    await waitFor(() => expect(queries.at(-1)).toMatchObject({ set_aside: true }));
    // What was set aside is the selection now: nothing more is said to be left out, and the
    // filter can be taken away.
    await waitFor(() =>
      expect(
        screen.queryByRole('button', { name: 'news.feed.set_aside_show' })
      ).not.toBeInTheDocument()
    );
    const applied = screen.getByRole('group', { name: 'common.filters_applied_label' });
    expect(within(applied).getByText('news.filters.set_aside')).toBeVisible();
  });

  it('keeps what narrows the list in the address, and reads the feed again with it', async () => {
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    await user.click(screen.getByRole('button', { name: /^common\.filters(?!_)/ }));
    const panel = screen.getByRole('region', { name: 'common.filters' });
    await user.click(within(panel).getByRole('button', { name: 'news.filters.reads.unread' }));
    await user.click(within(panel).getByRole('button', { name: 'Le Quotidien' }));
    expect(address.replaced.at(-1)).toBe(`/fr/dashboard/news?read=unread&source=${SOURCE}`);
    await waitFor(() =>
      expect(queries.at(-1)).toMatchObject({ read: 'unread', source_ids: [SOURCE] })
    );
    // The panel the person is working in stays open across the re-read.
    expect(screen.getByRole('region', { name: 'common.filters' })).toBeVisible();
  });

  it('reads a named period in the account’s calendar, whatever the device’s clock', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-01T23:30:00Z') });
    try {
      address.write('period=today');
      mount();
      await screen.findByRole('article', { name: 'Titre 0' });
      // 23:30 UTC is already the 2nd in Paris: « today » starts at that midnight there.
      expect(queries[0]).toMatchObject({ since: '2026-12-01T23:00:00.000Z', until: null });
    } finally {
      vi.useRealTimers();
    }
  });

  it('leaves the reading filters behind when it opens what the person kept', async () => {
    address.write('read=unread&hidden=1&period=week&category=sport&aside=1');
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    await user.click(screen.getByRole('button', { name: 'news.feed.saved' }));
    // A kept copy has no reading state and carries no label: none of those filters follows.
    expect(address.replaced.at(-1)).toBe('/fr/dashboard/news?view=saved&period=week');
    await waitFor(() => expect(queries.at(-1)).toMatchObject({ surface: 'saved', read: 'all' }));
    expect(await screen.findByText('news.feed.count_saved')).toBeVisible();
  });

  it('draws the list as the device chose, without touching the address or reading again', async () => {
    const desk = screenWidth(1280);
    try {
      localStorage.setItem(NEWS_LAYOUT_KEY, 'list');
      const { user } = mount();
      await screen.findByRole('article', { name: 'Titre 0' });
      expect(feed()).toHaveAttribute('data-news-layout', 'list');
      await user.click(screen.getByRole('button', { name: 'news.layout.magazine' }));
      expect(feed()).toHaveAttribute('data-news-layout', 'magazine');
      expect(localStorage.getItem(NEWS_LAYOUT_KEY)).toBe('magazine');
      expect(address.replaced).toHaveLength(0);
      expect(queries).toHaveLength(1);
      expect(screen.getAllByRole('article')).toHaveLength(30);
    } finally {
      desk.restore();
    }
  });

  it('draws the cards on a narrow screen where the device chose the magazine, and keeps the choice', async () => {
    const phone = screenWidth(390);
    try {
      localStorage.setItem(NEWS_LAYOUT_KEY, 'magazine');
      mount();
      await screen.findByRole('article', { name: 'Titre 0' });
      expect(feed()).toHaveAttribute('data-news-layout', 'cards');
      const layouts = screen.getByRole('group', { name: 'news.layout.label' });
      expect(within(layouts).queryByRole('button', { name: 'news.layout.magazine' })).toBeNull();
      expect(within(layouts).getByRole('button', { name: 'news.layout.cards' })).toHaveAttribute(
        'aria-pressed',
        'true'
      );
      // The gate draws; only a press writes the device's choice.
      expect(localStorage.getItem(NEWS_LAYOUT_KEY)).toBe('magazine');
      // Wider again, the magazine comes back by itself.
      act(() => phone.resize(1280));
      expect(feed()).toHaveAttribute('data-news-layout', 'magazine');
    } finally {
      phone.restore();
    }
  });

  it('says where the page stands in the whole selection, and turns it both ways', async () => {
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(screen.getByText('news.feed.range')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'news.feed.previous' })).not.toBeInTheDocument();
    const next = screen.getByRole('button', { name: 'news.feed.next' });
    await user.click(next);
    expect(await screen.findByRole('article', { name: 'Titre 30' })).toBeVisible();
    expect(queries.at(-1)).toMatchObject({ cursor: 'second', limit: 30 });
    // The last page has no « next »: the keyboard goes to the button that stays.
    expect(screen.queryByRole('button', { name: 'news.feed.next' })).not.toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'news.feed.previous' })).toHaveFocus()
    );
    await user.click(screen.getByRole('button', { name: 'news.feed.previous' }));
    expect(await screen.findByRole('article', { name: 'Titre 0' })).toBeVisible();
  });

  it('lets the person choose a page’s length on the page, and keeps it on the device', async () => {
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    const size = screen.getByRole('combobox', { name: 'news.feed.page_size' });
    expect(size).toHaveValue('30');
    expect(
      within(size)
        .getAllByRole('option')
        .map(option => option.textContent)
    ).toEqual(['10', '20', '30', '50', '100']);
    // A page turned first: another length starts over, a cursor continues the one it was cut at.
    await user.click(screen.getByRole('button', { name: 'news.feed.next' }));
    await screen.findByRole('article', { name: 'Titre 30' });
    page = () => ({ ...pageData, items: articles(0, 100), next_cursor: 'second' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'news.feed.page_size' }), '100');
    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(100));
    expect(queries.at(-1)).toMatchObject({ limit: 100, cursor: null });
    expect(localStorage.getItem(NEWS_PAGE_SIZE_KEY)).toBe('100');
    // Neither the address nor the filters moved, and the keyboard is still on the list.
    expect(address.replaced).toHaveLength(0);
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'news.feed.page_size' })).toHaveFocus()
    );
    expect(screen.getByRole('combobox', { name: 'news.feed.page_size' })).toHaveValue('100');
  });

  it('never offers or asks a page longer than the server serves', async () => {
    longest = 50;
    localStorage.setItem(NEWS_PAGE_SIZE_KEY, '100');
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    const size = screen.getByRole('combobox', { name: 'news.feed.page_size' });
    expect(
      within(size)
        .getAllByRole('option')
        .map(option => option.textContent)
    ).toEqual(['10', '20', '30', '50']);
    expect(size).toHaveValue('50');
    expect(queries[0]).toMatchObject({ limit: 50 });
  });

  it('keeps the page’s length within reach when everything fits on one page', async () => {
    localStorage.setItem(NEWS_PAGE_SIZE_KEY, '100');
    page = () => ({ ...pageData, items: articles(0, 40), total: 40, next_cursor: null });
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    // Forty articles on one page of a hundred: a shorter page would still turn them.
    expect(screen.getByRole('combobox', { name: 'news.feed.page_size' })).toHaveValue('100');
    expect(screen.queryByRole('button', { name: 'news.feed.next' })).not.toBeInTheDocument();
  });

  it('draws no pager for a selection the shortest page holds whole', async () => {
    page = () => ({ ...pageData, items: articles(0, 4), total: 4, next_cursor: null });
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(screen.queryByRole('combobox', { name: 'news.feed.page_size' })).not.toBeInTheDocument();
    expect(screen.queryByText('news.feed.range')).not.toBeInTheDocument();
  });

  it('reads « my topics » through the subjects the account follows', async () => {
    subjects = [followed];
    address.write('view=topics');
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(queries[0]).toMatchObject({ topics_only: true, topic_ids: [] });
  });

  it('sends a person who follows no subject to where one is created, and reads no feed', async () => {
    subjects = [{ ...followed, rules: { ...followed.rules, enabled: false } }];
    address.write('view=topics');
    mount();
    expect(await screen.findByText('news.feed.no_topics')).toBeVisible();
    expect(screen.getByText('news.feed.no_topics_help')).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.topics.add' })).toHaveAttribute(
      'href',
      expect.stringContaining('news')
    );
    expect(queries).toHaveLength(0);
    // The other views are untouched by it.
    expect(screen.queryByText('news.feed.no_sources')).not.toBeInTheDocument();
  });

  it('says a search matched nothing, and offers to clear what narrows it', async () => {
    address.write('read=unread');
    page = () => ({
      ...pageData,
      items: [],
      total: 0,
      unread: 0,
      unsearchable: 0,
      untranslatable: 0,
      next_cursor: null,
    });
    const { user } = mount();
    const empty = (await screen.findByText('news.feed.empty')).closest('section');
    expect(screen.queryByText('news.feed.count')).not.toBeInTheDocument();
    // The empty list offers its own way out, beside the bar's.
    await user.click(within(empty!).getByRole('button', { name: 'common.filters_reset' }));
    expect(address.replaced.at(-1)).toBe('/fr/dashboard/news');
  });

  it('tells an empty library from an empty search on what the person kept', async () => {
    address.write('view=saved');
    page = () => ({
      ...pageData,
      items: [],
      total: 0,
      unread: 0,
      unsearchable: 0,
      untranslatable: 0,
      next_cursor: null,
    });
    mount();
    expect(await screen.findByText('news.feed.no_saved')).toBeVisible();
    expect(screen.getByText('news.feed.no_saved_help')).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.feed.all' })).toHaveAttribute(
      'href',
      '/fr/dashboard/news'
    );
  });

  it('sends a person without a source to where one is added, and reads no feed', async () => {
    configured = [];
    mount();
    expect(await screen.findByText('news.feed.no_sources')).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.feed.add_source' })).toHaveAttribute(
      'href',
      expect.stringContaining('news')
    );
    expect(queries).toHaveLength(0);
  });

  it('keeps LIA’s earlier readings readable and refuses a new point while the AI is switched off', async () => {
    state.ai = 'off';
    written = [BRIEF];
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    const essentials = await screen.findByRole('region', { name: 'news.ai.essentials' });
    expect(await within(essentials).findByText('Le sommet s’ouvre lundi.')).toBeVisible();
    const point = screen.getByRole('button', { name: 'news.ai.point' });
    expect(point).toHaveAttribute('aria-disabled', 'true');
    expect(point).toHaveAttribute('title', 'news.ai.disabled');
    await user.click(point);
    expect(
      screen.queryByRole('region', { name: /^news\.ai\.point_title/ })
    ).not.toBeInTheDocument();
  });

  it('draws no empty invitation while the AI is switched off and nothing was written', async () => {
    state.ai = 'off';
    mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    // A card that holds nothing would only invite to a choice nobody can make.
    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'news.ai.essentials' })).not.toBeInTheDocument()
    );
    expect(screen.queryByText(/news\.ai\.essentials_off/)).not.toBeInTheDocument();
  });

  it('adds LIA’s readings and « a point » with the section’s AI, never on what was kept', async () => {
    state.ai = 'on';
    const { user } = mount();
    await screen.findByRole('article', { name: 'Titre 0' });
    expect(screen.getByRole('region', { name: 'news.ai.essentials' })).toBeVisible();
    // The point reads the page's first prepared articles, up to the published number.
    const point = screen.getByRole('button', { name: 'news.ai.point' });
    expect(point).not.toHaveAttribute('aria-disabled');
    await user.click(screen.getByRole('button', { name: 'news.feed.saved' }));
    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'news.ai.essentials' })).not.toBeInTheDocument()
    );
  });
});
