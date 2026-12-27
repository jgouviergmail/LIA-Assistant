/** « The essentials »: what was written is read, and only a comparison asks a model. */
import { webcrypto } from 'node:crypto';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type {
  NewsAIAnswer,
  NewsAssistView,
  NewsEvidenceArticle,
  NewsFeedAssist,
  NewsJob,
  NewsTopic,
} from '@/types/news';
import { NewsFeedInsights } from '../NewsFeedInsights';

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    user: { id: '36a7804c-265d-4920-bb93-fde1a9e36b99', timezone: 'Europe/Paris' },
  }),
}));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

const FOLD_KEY = 'lia_news_essentials';
/** The card's name: its title, and the day its readings are those of. */
const ESSENTIALS = 'news.ai.essentials news.ai.essentials_window';
const TOPIC = '33333333-3333-4333-8333-333333333333';

const job = (own: Partial<NewsJob> = {}): NewsJob => ({
  job_id: 'job',
  replaces_job_id: null,
  state: 'succeeded',
  call_ids: ['call'],
  reserved_eur: '0',
  usage: {
    reported_eur: '0.004',
    billed_eur: '0.004',
    input_tokens: 1200,
    output_tokens: 200,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    final: true,
  },
  ...own,
});
const source = (id: number): NewsEvidenceArticle => ({
  id,
  ref: { article_id: `article-${id}`, revision_id: `revision-${id}` },
  title: `Titre ${id}`,
  source_label: `Source ${id}`,
  published_at: null,
  scope: 'preview',
  blocks: [],
});
const answer = (own: Partial<NewsAIAnswer> = {}): NewsAIAnswer => ({
  language: 'fr',
  absent: false,
  points: [],
  groups: [],
  matches: [],
  ...own,
});
function view(action: NewsAssistView['action'], own: Partial<NewsAssistView> = {}): NewsAssistView {
  return {
    job: job({ job_id: `${action}-job` }),
    action,
    language: 'fr',
    stale: false,
    covered_articles: 4,
    total_articles: 4,
    created_at: '2026-12-01T06:05:00Z',
    sources: [1, 2, 3, 4].map(source),
    answer: answer(),
    ...own,
  };
}
const quote = (article: number) => ({ article, block: 'b', quote: `Passage ${article}` });

const DIGEST = view('digest', {
  answer: answer({
    points: [
      { kind: 'reported', text: 'Le sommet s’ouvre lundi.', quotes: [quote(1), quote(2)] },
      { kind: 'reported', text: 'Les marchés reculent.', quotes: [quote(3)] },
    ],
  }),
});
const GROUP = view('group', {
  answer: answer({
    groups: [{ title: 'Sommet sur le climat', articles: [1, 2, 3, 4], quotes: [] }],
  }),
});
const CLASSIFY = view('classify', {
  answer: answer({
    matches: [
      { article: 2, subject: TOPIC, score: 0.9, reason: 'Parle du solaire.', quotes: [] },
      {
        article: 3,
        subject: 'gone-topic',
        score: 0.8,
        reason: 'Parle d’un sujet retiré.',
        quotes: [],
      },
    ],
  }),
});
const COMPARISON = view('compare', {
  job: job({ job_id: 'compare-job' }),
  sources: [1, 2, 3].map(source),
  covered_articles: 3,
  total_articles: 3,
  answer: answer({
    points: [
      { kind: 'difference', text: 'Les chiffres diffèrent.', quotes: [quote(2)] },
      { kind: 'agreement', text: 'Toutes annoncent un accord.', quotes: [quote(1), quote(3)] },
    ],
  }),
});
const topics: NewsTopic[] = [
  {
    id: TOPIC,
    version: 1,
    rules: { enabled: true, label: 'Énergie', include: [], exclude: [], subscription_ids: [] },
  },
];

let feed: NewsFeedAssist[];
function wire() {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (url, options) => {
    const path = String(url);
    if (path.endsWith('/assists/feed')) return Response.json(feed);
    if (path.endsWith('/assists') && options?.method === 'POST')
      return Response.json(COMPARISON, { status: 202 });
    if (path.endsWith('/assists/compare-job')) return Response.json(COMPARISON);
    throw new Error(`Unexpected request ${path} ${options?.method}`);
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}
const paidActs = (fetch: ReturnType<typeof wire>) =>
  fetch.mock.calls.filter(([, options]) => options?.method === 'POST');
const entry = (
  current: NewsAssistView,
  previous: NewsAssistView | null = null
): NewsFeedAssist => ({
  action: current.action as NewsFeedAssist['action'],
  current,
  previous,
});
function mount(own: Partial<Parameters<typeof NewsFeedInsights>[0]> = {}) {
  return renderWithProviders(
    <NewsFeedInsights lng="fr" topics={topics} comparisonLimit={3} dayHours={24} allowed {...own} />
  );
}

beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto);
  sessionStorage.clear();
  // The fold is the device's: every test starts from an open card.
  localStorage.setItem(FOLD_KEY, 'open');
  feed = [entry(DIGEST), entry(GROUP), entry(CLASSIFY)];
});
afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

describe('the essentials of the feed', () => {
  it('reads the brief as lines, each beside the picture of the article it opens, and starts no paid act', async () => {
    const fetch = wire();
    mount();
    const card = screen.getByRole('region', { name: ESSENTIALS });
    // A point's words are the link to the article it rests on first, pictured beside them.
    const first = await within(card).findByRole('link', { name: 'Le sommet s’ouvre lundi.' });
    expect(first).toHaveAttribute('href', '/fr/dashboard/news/article-1?revision=revision-1');
    expect(first.closest('li')?.querySelector('img')).toHaveAttribute(
      'src',
      expect.stringContaining('revision-1')
    );
    // Under them, every article the point names, each once, in the order cited: the source
    // is read, and its title is said, since two articles of one publisher are two links.
    const cited = within(card).getAllByRole('list', { name: 'news.ai.sources' });
    expect(
      within(cited[0]!)
        .getAllByRole('link')
        .map(link => [link.textContent, link.getAttribute('aria-label'), link.getAttribute('href')])
    ).toEqual([
      ['Source 1', 'Source 1, Titre 1', '/fr/dashboard/news/article-1?revision=revision-1'],
      ['Source 2', 'Source 2, Titre 2', '/fr/dashboard/news/article-2?revision=revision-2'],
    ]);
    expect(within(cited[1]!).getAllByRole('link')).toHaveLength(1);
    expect(paidActs(fetch)).toHaveLength(0);
  });

  it('gives each sentence of a point its own line', async () => {
    feed = [
      entry(
        view('digest', {
          answer: answer({
            points: [
              {
                kind: 'reported',
                text: 'Le sommet s’ouvre lundi. M. Durand le présidera.',
                quotes: [quote(1)],
              },
            ],
          }),
        })
      ),
    ];
    wire();
    mount();
    const point = await screen.findByRole('link', {
      name: 'Le sommet s’ouvre lundi. M. Durand le présidera.',
    });
    // Two sentences, two lines: a title's full stop opens no line of its own.
    expect([...point.children].map(line => line.textContent)).toEqual([
      'Le sommet s’ouvre lundi.',
      'M. Durand le présidera.',
    ]);
  });

  it('says in its title which day the essentials are those of, once the window is known', async () => {
    wire();
    const { unmount } = mount();
    expect(await screen.findByRole('button', { name: ESSENTIALS })).toHaveTextContent(
      'news.ai.essentials news.ai.essentials_window'
    );
    unmount();
    mount({ dayHours: undefined });
    expect(await screen.findByRole('button', { name: 'news.ai.essentials' })).toBeVisible();
  });

  it('says so when the brief was written before the day it is shown in', async () => {
    const written = (hoursAgo: number) => new Date(Date.now() - hoursAgo * 3_600_000).toISOString();
    // One hour past the window: a brief of an earlier day is never read as today's.
    feed = [entry({ ...DIGEST, created_at: written(25) })];
    wire();
    const { unmount } = mount();
    await screen.findByText('Le sommet s’ouvre lundi.');
    expect(screen.getByRole('note')).toHaveTextContent('news.ai.essentials_earlier');
    unmount();
    feed = [entry({ ...DIGEST, created_at: written(23) })];
    mount();
    await screen.findByText('Le sommet s’ouvre lundi.');
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
  });
  it('lists one event told by several sources, and compares them only when asked', async () => {
    const fetch = wire();
    const { user } = mount();
    const events = await screen.findByRole('region', { name: 'news.ai.events_title' });
    expect(within(events).getByText('Sommet sur le climat')).toBeVisible();
    expect(
      within(events)
        .getAllByRole('link')
        .map(link => link.getAttribute('href'))
    ).toEqual([1, 2, 3, 4].map(id => `/fr/dashboard/news/article-${id}?revision=revision-${id}`));
    expect(paidActs(fetch)).toHaveLength(0);
    await user.click(within(events).getByRole('button', { name: 'news.ai.compare' }));
    // A comparison reads the published number of articles at most: the first ones listed.
    await waitFor(() => expect(paidActs(fetch)).toHaveLength(1));
    expect(JSON.parse(String(paidActs(fetch)[0]?.[1]?.body))).toMatchObject({
      action: 'compare',
      scope: 'preview',
      refs: [1, 2, 3].map(id => ({ article_id: `article-${id}`, revision_id: `revision-${id}` })),
    });
    // Its findings are sorted under what the sources agree on, then where they differ.
    expect(await within(events).findByText('Toutes annoncent un accord.')).toBeVisible();
    const kinds = within(events)
      .getAllByRole('heading', { level: 4 })
      .map(heading => heading.textContent);
    expect(kinds).toEqual(['news.ai.kinds.agreement', 'news.ai.kinds.difference']);
    // Asked once: the button leaves, the answer stays.
    expect(
      within(events).queryByRole('button', { name: 'news.ai.compare' })
    ).not.toBeInTheDocument();
  });

  it('hands the keyboard on when the comparison it asked takes its button’s place', async () => {
    // Chrome blurs a removed node inside the DOM call; jsdom does not unless told to.
    const restore = emulateChromeBlur();
    try {
      wire();
      const { user } = mount();
      const events = await screen.findByRole('region', { name: 'news.ai.events_title' });
      within(events).getByRole('button', { name: 'news.ai.compare' }).focus();
      await user.keyboard('{Enter}');
      expect(await within(events).findByText('Toutes annoncent un accord.')).toBeVisible();
      await waitFor(() => expect(document.activeElement).not.toBe(document.body));
      expect(events.contains(document.activeElement)).toBe(true);
    } finally {
      restore();
    }
  });

  it.each([
    ['new paid acts are closed', { allowed: false }],
    ['the number a comparison reads is not known yet', { comparisonLimit: undefined }],
    ['a comparison may read fewer than two articles', { comparisonLimit: 1 }],
  ])('offers no comparison while %s, and keeps the event readable', async (_reason, own) => {
    wire();
    mount(own);
    const events = await screen.findByRole('region', { name: 'news.ai.events_title' });
    expect(within(events).getByText('Sommet sur le climat')).toBeVisible();
    expect(
      within(events).queryByRole('button', { name: 'news.ai.compare' })
    ).not.toBeInTheDocument();
  });

  it("reads the person's subjects first, then the events several sources tell", async () => {
    // Owner, 2026-12-15: the subjects on the left (above on a phone), the events on the right;
    // the order a keyboard and a screen reader meet them is the order drawn.
    wire();
    mount();
    const subjects = await screen.findByRole('region', { name: 'news.ai.subjects_title' });
    const events = screen.getByRole('region', { name: 'news.ai.events_title' });
    expect(subjects.parentElement).toBe(events.parentElement);
    expect(
      subjects.compareDocumentPosition(events) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it('says which articles speak of each followed subject, and why', async () => {
    wire();
    mount();
    const subjects = await screen.findByRole('region', { name: 'news.ai.subjects_title' });
    expect(within(subjects).getByText('Énergie')).toBeVisible();
    expect(within(subjects).getByText('Parle du solaire.')).toBeVisible();
    expect(within(subjects).getByRole('link', { name: /Titre 2/ })).toHaveAttribute(
      'href',
      '/fr/dashboard/news/article-2?revision=revision-2'
    );
    // A subject removed since is said so, never shown as an identity.
    expect(within(subjects).getByText('news.ai.subject_gone')).toBeVisible();
    expect(within(subjects).queryByText('gone-topic')).not.toBeInTheDocument();
  });

  it('says a figure to check beside the title that holds it, in the events and in the subjects', async () => {
    const SIGN = 'news.article.figures_to_check';
    const mark = (block_id: string) => ({ kind: 'figures' as const, block_id, original: '1200人' });
    const sources = [1, 2, 3, 4].map(source);
    sources[1] = { ...sources[1]!, marks: [mark('news_title')] };
    // A lead is not shown here: a figure to check in one is said where the lead is read.
    sources[2] = { ...sources[2]!, marks: [mark('news_preview')] };
    feed = [entry({ ...GROUP, sources }), entry({ ...CLASSIFY, sources })];
    wire();
    mount();
    for (const name of ['news.ai.events_title', 'news.ai.subjects_title']) {
      const part = await screen.findByRole('region', { name });
      const told = within(part).getByRole('link', { name: /Titre 2/ });
      expect(within(told).getByText(SIGN)).toBeVisible();
      expect(within(part).getAllByText(SIGN)).toHaveLength(1);
    }
  });

  it('says so plainly when a reading found nothing', async () => {
    feed = [entry(view('group')), entry(view('classify'))];
    wire();
    mount();
    expect(await screen.findByText('news.ai.events_none')).toBeVisible();
    expect(screen.getByText('news.ai.subjects_none')).toBeVisible();
  });

  it('keeps the last written brief on screen while a new one is being written', async () => {
    const running = view('digest', {
      answer: null,
      job: job({ job_id: 'next', state: 'running' }),
    });
    feed = [entry(running, DIGEST)];
    wire();
    mount();
    expect(await screen.findByText('Le sommet s’ouvre lundi.')).toBeVisible();
    expect(screen.queryByText('news.ai.states.working')).not.toBeInTheDocument();
  });

  it.each([
    ['being written', 'running', 'news.ai.states.working'],
    ['not written yet', 'failed', 'news.ai.states.none_yet'],
  ] as const)('says a first brief is %s', async (_reason, state, sentence) => {
    feed = [entry(view('digest', { answer: null, job: job({ state }) }))];
    wire();
    mount();
    expect(await screen.findByText(sentence)).toBeVisible();
  });

  it('never shows a brief written in another language', async () => {
    feed = [entry({ ...DIGEST, language: 'en' })];
    wire();
    mount();
    expect(await screen.findByText('news.ai.states.none_yet')).toBeVisible();
    expect(screen.queryByText('Le sommet s’ouvre lundi.')).not.toBeInTheDocument();
  });

  it('says what LIA can write and where to choose it when nothing is switched on', async () => {
    feed = [];
    wire();
    mount();
    expect(await screen.findByText(/news\.ai\.essentials_off/)).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.ai.essentials_settings' })).toHaveAttribute(
      'href',
      expect.stringContaining('news')
    );
  });

  it('draws nothing, not even its title, when the AI is closed and nothing was written', async () => {
    feed = [];
    const fetch = wire();
    const { container } = mount({ allowed: false });
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it('keeps what was written readable when the AI is closed, with its events and no comparison', async () => {
    wire();
    mount({ allowed: false });
    expect(await screen.findByText('Le sommet s’ouvre lundi.')).toBeVisible();
    expect(screen.getByText('Sommet sur le climat')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'news.ai.compare' })).not.toBeInTheDocument();
  });

  it('says what each reading cost, the events’ included', async () => {
    wire();
    mount();
    const events = await screen.findByRole('region', { name: 'news.ai.events_title' });
    expect(within(events).getByText(/0,004/)).toBeVisible();
  });

  it('folds, remembers it on the device, and reads nothing while folded', async () => {
    const fetch = wire();
    const { user, unmount } = mount();
    const toggle = screen.getByRole('button', { name: ESSENTIALS });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await screen.findByText('Le sommet s’ouvre lundi.');
    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('Le sommet s’ouvre lundi.')).not.toBeInTheDocument();
    expect(localStorage.getItem(FOLD_KEY)).toBe('closed');
    unmount();
    fetch.mockClear();
    mount();
    expect(screen.getByRole('button', { name: ESSENTIALS })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
    expect(fetch).not.toHaveBeenCalled();
  });
});
