/** « A point on what I see »: the page's own articles, their previews only, asked by a press. */
import { webcrypto } from 'node:crypto';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { useNewsAssistAct } from '@/hooks/useNewsAssist';
import type { NewsAssistView, NewsContentRef, NewsItem } from '@/types/news';
import { NewsPointButton, NewsPointPanel, pointSelection } from '../NewsPointRequest';
import { item } from './fixtures';

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    user: { id: '36a7804c-265d-4920-bb93-fde1a9e36b99', timezone: 'Europe/Paris' },
  }),
}));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto);
  sessionStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

const article = (index: number, own: Partial<NewsItem> = {}): NewsItem => ({
  ...item,
  id: `article-${index}`,
  ref: { article_id: `article-${index}`, revision_id: `revision-${index}` },
  title: `Titre ${index}`,
  ...own,
});
const refsOf = (count: number): NewsContentRef[] =>
  Array.from({ length: count }, (_, index) => article(index).ref);

const POINT: NewsAssistView = {
  job: {
    job_id: 'point-job',
    replaces_job_id: null,
    state: 'succeeded',
    call_ids: ['call'],
    reserved_eur: '0',
    usage: {
      reported_eur: '0.003',
      billed_eur: '0.003',
      input_tokens: 800,
      output_tokens: 90,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
      final: true,
    },
  },
  action: 'digest',
  language: 'fr',
  stale: false,
  covered_articles: 3,
  total_articles: 3,
  created_at: '2026-12-01T10:00:00Z',
  sources: [],
  answer: {
    language: 'fr',
    absent: false,
    groups: [],
    matches: [],
    points: [{ kind: 'reported', text: 'Trois sources parlent du sommet.', quotes: [] }],
  },
};

function wire(status = 202) {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (url, options) => {
    const path = String(url);
    if (path.endsWith('/assists') && options?.method === 'POST')
      return status === 202
        ? Response.json(POINT, { status })
        : Response.json({ detail: { code: 'NEWS_BUDGET_LIMIT' } }, { status });
    if (path.endsWith('/assists/point-job')) return Response.json(POINT);
    throw new Error(`Unexpected request ${path} ${options?.method}`);
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}
const asked = (fetch: ReturnType<typeof wire>) =>
  fetch.mock.calls.filter(([, options]) => options?.method === 'POST');

/** The two pieces of the act, as the page mounts them: the button in a header, the answer apart. */
function Point({ refs, allowed = true }: { refs: NewsContentRef[]; allowed?: boolean }) {
  const act = useNewsAssistAct('fr');
  return (
    <>
      <NewsPointButton act={act} refs={refs} allowed={allowed} />
      <NewsPointPanel act={act} lng="fr" allowed={allowed} />
    </>
  );
}

describe('the articles a point reads', () => {
  it('takes the page’s first prepared articles, in its order, up to the published number', () => {
    const items = [
      article(0),
      article(1, { translation: 'pending' }),
      article(2, { title: null, preview: null }),
      article(3, { title: null }),
      article(4),
      article(5),
    ];
    expect(pointSelection(items, 3)).toEqual([article(0).ref, article(3).ref, article(4).ref]);
    expect(pointSelection(items, 0)).toEqual([]);
    expect(pointSelection(items, -4)).toEqual([]);
  });

  it.each([20, 40, 100])(
    'reads every prepared article a page of %i shows: the page’s length decides, no figure of its own',
    shown => {
      // The published number is a page's longest length (owner, 2026-12-02): whatever the
      // page holds, the point reads it, and its button says that very count.
      const items = Array.from({ length: shown }, (_, index) => article(index));
      expect(pointSelection(items, 100)).toHaveLength(shown);
      // An article whose words are not ready is not read, and is not counted.
      const waiting = items.map((one, index) =>
        index % 10 === 0 ? { ...one, translation: 'pending' as const } : one
      );
      expect(pointSelection(waiting, 100)).toHaveLength(shown - shown / 10);
    }
  );

  it('shows only its mark, named for a screen reader and saying what it reads as a title', () => {
    renderWithProviders(<Point refs={refsOf(40)} />);
    const button = screen.getByRole('button', { name: 'news.ai.point' });
    // The name is the button's own, never a visible word (owner, 2026-12-02).
    expect(button).toHaveAttribute('aria-label', 'news.ai.point');
    expect(button).toHaveTextContent('');
    expect(button).toHaveAttribute('title', 'news.ai.point_scope');
  });
});

describe('a point on what the page shows', () => {
  it('asks for the previews of the listed articles on a press, and shows the answer with its cost', async () => {
    const fetch = wire();
    const { user } = renderWithProviders(<Point refs={refsOf(3)} />);
    expect(
      screen.queryByRole('region', { name: /^news\.ai\.point_title/ })
    ).not.toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
    // The button says what it reads: the articles shown here, not the feed's day.
    const button = screen.getByRole('button', { name: 'news.ai.point' });
    expect(button).toHaveAttribute('title', 'news.ai.point_scope');
    await user.click(button);
    // Asked, the panel's title says how many articles the point was written on.
    const panel = await screen.findByRole('region', { name: 'news.ai.point_title_counted' });
    expect(await within(panel).findByText('Trois sources parlent du sommet.')).toBeVisible();
    expect(asked(fetch)).toHaveLength(1);
    expect(JSON.parse(String(asked(fetch)[0]?.[1]?.body))).toMatchObject({
      action: 'digest',
      scope: 'preview',
      refs: refsOf(3),
    });
    expect(within(panel).getByText('news.ai.facts.from')).toBeVisible();
    expect(within(panel).getByText(/0,003/)).toBeVisible();
  });

  it('closes its answer, and hands the keyboard on rather than to the page', async () => {
    wire();
    const { user } = renderWithProviders(<Point refs={refsOf(2)} />);
    const button = screen.getByRole('button', { name: 'news.ai.point' });
    await user.click(button);
    const close = await screen.findByRole('button', { name: 'news.ai.point_close' });
    await user.click(close);
    await waitFor(() =>
      expect(
        screen.queryByRole('region', { name: /^news\.ai\.point_title/ })
      ).not.toBeInTheDocument()
    );
    expect(document.activeElement).not.toBe(document.body);
  });

  it.each([
    ['fewer than two articles are ready', { refs: refsOf(1) }, 'news.ai.point_too_few'],
    ['new paid acts are closed', { refs: refsOf(4), allowed: false }, 'news.ai.disabled'],
  ])('refuses in place, saying why, while %s', async (_reason, own, why) => {
    const fetch = wire();
    const { user } = renderWithProviders(<Point {...own} />);
    const button = screen.getByRole('button', { name: 'news.ai.point' });
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(button).toHaveAttribute('title', why);
    await user.click(button);
    button.focus();
    await user.keyboard('{Enter}');
    expect(fetch).not.toHaveBeenCalled();
    expect(button).toHaveFocus();
  });

  it('says a refused request in its panel, and lets it be asked again', async () => {
    const fetch = wire(429);
    const { user } = renderWithProviders(<Point refs={refsOf(2)} />);
    await user.click(screen.getByRole('button', { name: 'news.ai.point' }));
    const panel = await screen.findByRole('region', { name: /^news\.ai\.point_title/ });
    expect(await within(panel).findByRole('alert')).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'news.ai.point' }));
    await waitFor(() => expect(asked(fetch)).toHaveLength(2));
  });
});
