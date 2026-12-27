import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '@/__tests__/test-utils';
import { NewsReader } from '../NewsReader';
import { article } from './fixtures';

const switches = vi.hoisted(() => ({ enabled: true }));
const navigation = vi.hoisted(() => ({ push: vi.fn() }));
// The feed's way back while the article a card of the feed opened is shown (`FeedVisit.tsx`).
const feed = vi.hoisted(() => ({ back: null as { href: string; label: string } | null }));
vi.mock('@/components/feed/FeedVisit', () => ({ useFeedArrivalReturn: () => feed.back }));
beforeEach(() => {
  switches.enabled = true;
  navigation.push.mockClear();
  feed.back = null;
});

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { news_enabled: switches.enabled },
      capabilities: { news: { enabled: switches.enabled } },
    },
  }),
}));
vi.mock('next/navigation', () => ({ useRouter: () => navigation }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});
describe('News reader', () => {
  it('goes back to the feed, at the card, for an article a card of the feed opened', async () => {
    feed.back = { href: '/fr/dashboard/feed', label: 'feed.return.label' };
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(article))
    );
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });

    expect(screen.getByRole('link', { name: 'feed.return.label' })).toHaveAttribute(
      'href',
      '/fr/dashboard/feed'
    );
    expect(screen.queryByRole('link', { name: 'news.reader.back' })).toBeNull();
  });

  it('identifies an original-language article without announcing a translation', async () => {
    const original = {
      ...article,
      body: article.body ? { ...article.body, treatment: 'original' as const } : null,
      metadata: article.metadata ? { ...article.metadata, treatment: 'original' as const } : null,
    };
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(original));
    vi.stubGlobal('fetch', fetch);
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });
    expect(screen.queryByText('news.article.language_translated')).not.toBeInTheDocument();
    expect(screen.queryByText('news.article.language_mixed')).not.toBeInTheDocument();
    expect(
      fetch.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')
    ).toBe(true);
  });
  it.each(['translated', 'mixed'] as const)('says a %s text is one', async treatment => {
    const shown = {
      ...article,
      body: article.body ? { ...article.body, treatment } : null,
      metadata: article.metadata ? { ...article.metadata, treatment } : null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(shown))
    );
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    expect(await screen.findByText(`news.article.language_${treatment}`)).toBeVisible();
  });
  it('says a doubt under the headline it concerns, when the article’s own title is shown', async () => {
    const original = 'A measured discovery of 1,200 stars';
    const body = article.body
      ? {
          ...article.body,
          marks: [{ kind: 'figures' as const, block_id: 'news_title', original }],
        }
      : null;
    // A title refused on its own: the server gives the article's view for the headline too.
    const marked = { ...article, metadata: body, body };
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(marked))
    );
    const { container } = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });

    const header = container.querySelector('header');
    expect(header).not.toBeNull();
    const note = within(header as HTMLElement).getByRole('note');
    expect(note).toHaveTextContent('news.reader.marks.figures');
    expect(within(note).getByText(original)).toHaveAttribute('lang', 'en');
    expect(screen.getByRole('heading', { level: 1 }).nextElementSibling).toBe(note);
  });
  it('says nothing under a headline prepared on its own, whatever the article’s translation holds', async () => {
    const marked = {
      ...article,
      body: article.body
        ? {
            ...article.body,
            marks: [{ kind: 'figures' as const, block_id: 'news_title', original: 'A title' }],
          }
        : null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(marked))
    );
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });

    // The headline shown is the prepared title's: a doubt on other words is not its own.
    expect(screen.queryByRole('note')).toBeNull();
  });
  it('opens on a bar of icon acts, the source and hour, the headline and its by-line', async () => {
    const dated = { ...article, published_at: '2026-12-01T13:32:00Z' };
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(dated))
    );
    const { container } = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });
    expect(screen.getByRole('link', { name: 'news.reader.back' })).toHaveAttribute(
      'href',
      '/fr/dashboard/news'
    );
    expect(screen.getByRole('button', { name: 'news.reader.mark_read' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    expect(screen.getByRole('button', { name: 'news.reader.keep_named' })).toBeEnabled();
    expect(container.querySelector('header time')).toHaveTextContent('14:32 1 déc. 2026');
    expect(screen.getByText('news.reader.by')).toBeVisible();
    // A feed's excerpt carries no mark (owner, 2026-12-02); the publisher's link stays.
    expect(dated.content_kind).toBe('excerpt');
    expect(screen.queryByText('news.article.excerpt')).toBeNull();
    expect(screen.queryByText('news.article.unavailable')).toBeNull();
    // An article without a picture is not given a cover in its reader: nothing is missing.
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[data-news-cover]')).toBeNull();
  });
  it('says what the article is filed under as chips under its source, and that it is advertising', async () => {
    const filed = { ...article, categories: ['technology', 'misc'], commercial: true };
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(filed))
    );
    const { container } = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });
    // Chips of their own, in the order the server filed them: no longer words of the line.
    const chips = within(screen.getByRole('list', { name: 'news.filters.categories' }));
    expect(chips.getAllByRole('listitem').map(chip => chip.textContent)).toEqual([
      'news.categories.technology',
      'news.categories.misc',
    ]);
    expect(container.querySelector('header p')).not.toHaveTextContent(/news\.categories\./);
    expect(screen.getByText('news.article.commercial')).toBeVisible();
  });
  it('says neither of an article nobody judged', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(article))
    );
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée', level: 1 });
    expect(screen.queryByText(/news\.categories\./)).not.toBeInTheDocument();
    expect(screen.queryByText('news.article.commercial')).not.toBeInTheDocument();
  });
  it('writes a reading choice under the displayed revision and version, from its icon', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation((_url, options) =>
        Promise.resolve(
          Response.json(
            options?.method === 'PATCH'
              ? { version: 1, read_revision_id: article.ref.revision_id, hidden: false }
              : article
          )
        )
      );
    vi.stubGlobal('fetch', fetch);
    const { user } = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    const toggle = await screen.findByRole('button', { name: 'news.reader.mark_read' });
    await user.click(toggle);
    const read = await screen.findByRole('button', { name: 'news.reader.mark_unread' });
    expect(read).toHaveAttribute('aria-pressed', 'true');
    // The same control, in place: the keyboard stays on it.
    expect(read).toBe(toggle);
    const writes = fetch.mock.calls.filter(([, options]) => options?.method === 'PATCH');
    expect(writes).toHaveLength(1);
    expect(String(writes[0]?.[0])).toContain(`/news/articles/${article.ref.article_id}/state`);
    expect(JSON.parse(String(writes[0]?.[1]?.body))).toEqual({
      revision_id: article.ref.revision_id,
      expected_version: 0,
      patch: { read: true },
    });
  });
  it('says a refused reading choice and keeps the state the server holds', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation((_url, options) =>
        Promise.resolve(
          options?.method === 'PATCH'
            ? Response.json({ detail: 'news_state_conflict' }, { status: 409 })
            : Response.json(article)
        )
      );
    vi.stubGlobal('fetch', fetch);
    const { user } = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await user.click(await screen.findByRole('button', { name: 'news.reader.mark_read' }));
    expect(await screen.findByRole('alert')).toBeVisible();
    expect(screen.getByRole('button', { name: 'news.reader.reload' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'news.reader.mark_read' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
  });
  it('never exposes a stale locale, including a retained body with valid foreign words', async () => {
    switches.enabled = false;
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(article));
    vi.stubGlobal('fetch', fetch);
    renderWithProviders(<NewsReader reference={article.ref} lng="de" />);
    await screen.findByRole('heading', { name: 'news.translation.pending', level: 1 });
    expect(screen.queryByText('Une découverte mesurée')).not.toBeInTheDocument();
    expect(screen.queryByText(/Texte complet disponible/)).not.toBeInTheDocument();
    expect(
      fetch.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')
    ).toBe(true);
  });
  it('presents admitted words without preparing another translation or reading before presentation', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(() => Promise.resolve(Response.json(article)));
    vi.stubGlobal('fetch', fetch);
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée' });
    expect(screen.getByText('<script>hostile()</script>Texte complet disponible.')).toBeVisible();
    expect(screen.getByRole('link', { name: 'news.reader.original_named' })).toHaveAttribute(
      'rel',
      'noopener noreferrer'
    );
    expect(
      fetch.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')
    ).toBe(true);
  });
  it('opens exactly one stable preparation per missing part and reuses it across remounts', async () => {
    const pending = {
      ...article,
      metadata: null,
      body: null,
      preparations: {
        metadata: { state: null, job_id: null, has_view: false },
        body: { state: null, job_id: null, has_view: false },
      },
    };
    const job = {
      job_id: 'job',
      state: 'uncertain',
      call_ids: ['call'],
      reserved_eur: '0.03',
      usage: {
        reported_eur: '0',
        billed_eur: '0',
        input_tokens: 0,
        output_tokens: 0,
        cache_read_tokens: 0,
        cache_write_tokens: 0,
        final: false,
      },
    };
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation((url, options) => {
      return Promise.resolve(
        Response.json(String(url).includes('/jobs/') || options?.method === 'POST' ? job : pending)
      );
    });
    vi.stubGlobal('fetch', fetch);
    const first = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await waitFor(() =>
      expect(fetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(2)
    );
    const identities = fetch.mock.calls
      .filter(([, options]) => options?.method === 'POST')
      .map(([, options]) => String(options?.body))
      .sort();
    first.unmount();
    renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    await waitFor(() =>
      expect(fetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(4)
    );
    expect(
      fetch.mock.calls
        .filter(([, options]) => options?.method === 'POST')
        .slice(2)
        .map(([, options]) => String(options?.body))
        .sort()
    ).toEqual(identities);
    expect(screen.queryByText('Une découverte mesurée')).not.toBeInTheDocument();
  });
  it('keeps already translated retained copies readable when spending is switched off', async () => {
    switches.enabled = false;
    const saved = { ...article, ref: { saved_id: 'saved' }, source_url: null };
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(Response.json(saved)))
    );
    renderWithProviders(<NewsReader reference={saved.ref} lng="fr" />);
    await screen.findByRole('heading', { name: 'Une découverte mesurée' });
    // A kept copy has no reading state, no second keep and, here, no source to open.
    expect(screen.queryByRole('button', { name: 'news.reader.mark_read' })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'news.reader.keep_named' })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('link', { name: 'news.reader.original_named' })
    ).not.toBeInTheDocument();
    expect(screen.getByText('news.article.saved')).toBeVisible();
    expect(screen.getByRole('button', { name: 'news.reader.remove_named' })).toBeVisible();
  });
  it('removes a kept copy only once confirmed, then returns to what the person keeps', async () => {
    const saved = { ...article, ref: { saved_id: 'saved' }, source_url: null };
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation((_url, options) =>
        Promise.resolve(
          options?.method === 'DELETE' ? new Response(null, { status: 204 }) : Response.json(saved)
        )
      );
    vi.stubGlobal('fetch', fetch);
    const { user } = renderWithProviders(<NewsReader reference={saved.ref} lng="fr" />);
    const remove = await screen.findByRole('button', { name: 'news.reader.remove_named' });
    await user.click(remove);
    expect(screen.getByText('news.reader.remove_title')).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(fetch.mock.calls.filter(([, options]) => options?.method === 'DELETE')).toHaveLength(0);
    await user.click(remove);
    await user.click(screen.getByRole('button', { name: 'common.delete' }));
    await waitFor(() =>
      expect(fetch.mock.calls.filter(([, options]) => options?.method === 'DELETE')).toHaveLength(1)
    );
    expect(
      String(fetch.mock.calls.find(([, options]) => options?.method === 'DELETE')?.[0])
    ).toContain('/news/saved/saved');
    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith('/fr/dashboard/news?view=saved')
    );
  });
  it('requires explicit extra-cost acknowledgement and reuses a lost new-request identity', async () => {
    const pending = {
      ...article,
      body: null,
      preparations: {
        ...article.preparations,
        body: { state: 'refused', job_id: 'uncertain-job', has_view: false },
      },
    };
    const job = {
      job_id: 'uncertain-job',
      replaces_job_id: null,
      state: 'uncertain',
      call_ids: ['call'],
      reserved_eur: '0.03',
      usage: {
        reported_eur: '0',
        billed_eur: '0',
        input_tokens: 0,
        output_tokens: 0,
        cache_read_tokens: 0,
        cache_write_tokens: 0,
        final: false,
      },
    };
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation((url, options) => {
      if (options?.method === 'POST') return Promise.resolve(Response.json({}, { status: 503 }));
      return Promise.resolve(Response.json(String(url).includes('/jobs/') ? job : pending));
    });
    vi.stubGlobal('fetch', fetch);
    const { user } = renderWithProviders(<NewsReader reference={article.ref} lng="fr" />);
    const request = await screen.findByRole('button', { name: 'news.jobs.new_request' });
    await user.click(request);
    expect(fetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(fetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(0);
    for (let index = 0; index < 2; index++) {
      await user.click(request);
      await user.click(screen.getByRole('button', { name: 'news.jobs.new_confirm' }));
      await waitFor(() =>
        expect(fetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(
          index + 1
        )
      );
    }
    const bodies = fetch.mock.calls
      .filter(([, options]) => options?.method === 'POST')
      .map(([, options]) => String(options?.body));
    expect(bodies[0]).toBe(bodies[1]);
    expect(JSON.parse(bodies[0]).replacement).toEqual({
      job_id: 'uncertain-job',
      acknowledge_extra_cost: true,
    });
  });
});
