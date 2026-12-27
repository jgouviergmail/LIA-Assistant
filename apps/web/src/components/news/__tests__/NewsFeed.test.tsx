import { fireEvent } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { NEWS_LAYOUTS } from '@/lib/news/presentation';
import type { NewsItem, NewsListedPart, NewsPageData } from '@/types/news';
import { NewsFeed } from '../NewsFeed';
import { NewsBlocks } from '../NewsBlocks';
import { item, pageData, article } from './fixtures';
import { screenWidth } from './screen-width';

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
afterEach(() => vi.unstubAllGlobals());

const TITLE = item.title ?? '';
/** The layouts that draw every article as a card or a row; the magazine composes them. */
const CARD_LAYOUTS = NEWS_LAYOUTS.filter(layout => layout !== 'magazine');

/** Seven articles of one page, each its own identity and title, in the server's order. */
function manyItems(): NewsItem[] {
  return Array.from({ length: 7 }, (_, index) => ({
    ...item,
    id: `article-${index}`,
    ref: { article_id: `article-${index}`, revision_id: `revision-${index}` },
    title: `Titre ${index}`,
  }));
}

describe('the News feed and safe reading surface', () => {
  it.each(NEWS_LAYOUTS)('opens the same immutable record from the %s layout', layout => {
    renderWithProviders(<NewsFeed page={pageData} lng="fr" layout={layout} />);
    expect(screen.getByRole('link', { name: new RegExp(TITLE) })).toHaveAttribute(
      'href',
      `/fr/dashboard/news/${item.id}?revision=${item.ref.revision_id}`
    );
    expect(screen.getByText('news.article.date_unknown')).toBeVisible();
    // A feed's excerpt carries no mark (owner, 2026-12-02): nearly every feed gives one.
    expect(pageData.items[0].content_kind).toBe('excerpt');
    expect(screen.queryByText('news.article.excerpt')).toBeNull();
    expect(screen.queryByText('news.article.unavailable')).toBeNull();
    expect(screen.getByText('news.feed.unsearchable')).toBeVisible();
  });

  it.each(NEWS_LAYOUTS)('still says a text that could not be read, in the %s layout', layout => {
    const unread: NewsItem = { ...item, content_kind: 'unavailable' };
    renderWithProviders(
      <NewsFeed page={{ ...pageData, items: [unread] }} lng="fr" layout={layout} />
    );
    expect(screen.getByText('news.article.unavailable')).toBeVisible();
  });

  it.each(NEWS_LAYOUTS)('draws no empty frame for a page without an article, in %s', layout => {
    // The selection says it is empty below: an empty list, grid or sheet above it is a hole.
    const { container } = renderWithProviders(
      <NewsFeed page={{ ...pageData, items: [], total: 0 }} lng="fr" layout={layout} />
    );
    expect(container.querySelector('ul, [data-news-magazine]')).toBeNull();
    expect(screen.getByText('news.feed.unsearchable')).toBeVisible();
  });

  it('says apart what waits for a translation and what only the person can retry', () => {
    // Production, 2026-12-13: refusals nothing would retry were counted as « awaiting ».
    const { rerender } = renderWithProviders(
      <NewsFeed page={{ ...pageData, unsearchable: 5, untranslatable: 2 }} lng="fr" layout="list" />
    );
    const status = screen.getByRole('status');
    expect(within(status).getByText('news.feed.unsearchable')).toBeVisible();
    expect(within(status).getByText('news.feed.untranslatable')).toBeVisible();

    rerender(
      <NewsFeed page={{ ...pageData, unsearchable: 2, untranslatable: 2 }} lng="fr" layout="list" />
    );
    expect(screen.queryByText('news.feed.unsearchable')).toBeNull();
    expect(screen.getByText('news.feed.untranslatable')).toBeVisible();

    rerender(
      <NewsFeed page={{ ...pageData, unsearchable: 0, untranslatable: 0 }} lng="fr" layout="list" />
    );
    expect(screen.queryByRole('status')).toBeNull();
  });

  it.each(NEWS_LAYOUTS)('shows every article of the page once, in its order, in %s', layout => {
    const items = manyItems();
    renderWithProviders(<NewsFeed page={{ ...pageData, items }} lng="fr" layout={layout} />);
    const shown = screen.getAllByRole('article').map(card => card.getAttribute('aria-label'));
    expect(shown).toEqual(items.map(entry => entry.title));
  });

  it.each(CARD_LAYOUTS)('says what an article is filed under as chips, in %s', layout => {
    const filed = { ...item, categories: ['politics', 'economy'] as NewsItem['categories'] };
    renderWithProviders(
      <NewsFeed page={{ ...pageData, items: [filed] }} lng="fr" layout={layout} />
    );
    const card = screen.getByRole('article', { name: TITLE });
    // Chips of their own under the publisher and the date, in the order the server filed them.
    const chips = within(within(card).getByRole('list', { name: 'news.filters.categories' }));
    expect(chips.getAllByRole('listitem').map(chip => chip.textContent)).toEqual([
      'news.categories.politics',
      'news.categories.economy',
    ]);
    const line = within(card).getByText('Public Science').closest('p');
    expect(line).toHaveTextContent(/Public Science.*news\.article\.date_unknown$/);
    expect(within(card).queryByText('news.article.commercial')).not.toBeInTheDocument();
  });

  it('says what an article is filed under as a kicker over its title, in the magazine', () => {
    const filed = { ...item, categories: ['politics', 'economy'] as NewsItem['categories'] };
    renderWithProviders(
      <NewsFeed page={{ ...pageData, items: [filed] }} lng="fr" layout="magazine" />
    );
    const story = screen.getByRole('article', { name: TITLE });
    // One line in the theme's colour over the title, in the order the server filed them.
    const kicker = story.querySelector('[data-news-kicker]');
    expect(kicker).toHaveTextContent('news.categories.politics · news.categories.economy');
    expect(kicker?.compareDocumentPosition(within(story).getByRole('heading'))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING
    );
    expect(within(story).queryByRole('list', { name: 'news.filters.categories' })).toBeNull();
    const line = within(story).getByText('Public Science').closest('p');
    expect(line).toHaveTextContent(/Public Science.*news\.article\.date_unknown$/);
  });

  it('says nothing of the categories of an article nobody judged, and marks an advertisement', () => {
    const [first, second] = manyItems();
    renderWithProviders(
      <NewsFeed
        page={{
          ...pageData,
          items: [first!, { ...second!, categories: ['misc'], commercial: true }],
        }}
        lng="fr"
        layout="list"
      />
    );
    const plain = screen.getByRole('article', { name: 'Titre 0' });
    expect(within(plain).queryByText(/news\.categories\./)).not.toBeInTheDocument();
    expect(within(plain).queryByText('news.article.commercial')).not.toBeInTheDocument();
    const advert = screen.getByRole('article', { name: 'Titre 1' });
    expect(within(advert).getByText('news.article.commercial')).toBeVisible();
    expect(within(advert).getByText('news.categories.misc')).toBeVisible();
  });
  it('says an unread article to a screen reader and not a read one', () => {
    const [first, second] = manyItems();
    renderWithProviders(
      <NewsFeed
        page={{ ...pageData, items: [first!, { ...second!, is_read: true }] }}
        lng="fr"
        layout="list"
      />
    );
    expect(screen.getByRole('link', { name: /^news\.article\.unread\s*Titre 0$/ })).toBeVisible();
    expect(screen.getByRole('link', { name: 'Titre 1' })).toBeVisible();
  });

  it('writes the hour of publication before its date, in the account’s time zone', () => {
    renderWithProviders(
      <NewsFeed
        page={{ ...pageData, items: [{ ...item, published_at: '2026-12-01T13:32:00Z' }] }}
        lng="fr"
        layout="cards"
      />
    );
    const card = screen.getByRole('article', { name: TITLE });
    const moment = card.querySelector('time');
    expect(moment).toHaveTextContent('14:32 1 déc. 2026');
    expect(moment).toHaveAttribute('datetime', '2026-12-01T13:32:00Z');
    expect(within(card).queryByText('news.article.date_unknown')).not.toBeInTheDocument();
  });

  it('gives no hour to an article its publisher dated with a day only', () => {
    renderWithProviders(
      <NewsFeed
        page={{ ...pageData, items: [{ ...item, published_at: '2026-12-01T00:00:00Z' }] }}
        lng="fr"
        layout="list"
      />
    );
    expect(screen.getByText('1 déc. 2026')).toBeVisible();
  });

  it('keeps the exact revision from an icon and offers its source without opening the reader', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValue(
        Response.json({ id: 'kept-copy', origin_revision_id: item.ref.revision_id })
      );
    vi.stubGlobal('fetch', fetch);
    const { user } = renderWithProviders(
      <NewsFeed page={pageData} lng="fr" layout="cards" saveAllowed />
    );
    expect(fetch).not.toHaveBeenCalled();
    expect(screen.getByRole('link', { name: 'news.reader.original_named' })).toHaveAttribute(
      'href',
      `/api/v1/news/articles/${item.id}/source?revision_id=${item.ref.revision_id}`
    );
    const keep = screen.getByRole('button', { name: 'news.reader.keep_named' });
    expect(keep).toHaveAttribute('aria-pressed', 'false');
    await user.click(keep);
    const kept = await screen.findByRole('button', { name: 'news.reader.kept_named' });
    expect(kept).toHaveAttribute('aria-pressed', 'true');
    // The control stays where the keyboard left it, and refuses a second copy.
    expect(kept).toBe(keep);
    await user.click(kept);
    expect(fetch).toHaveBeenCalledOnce();
    expect(fetch.mock.calls[0]?.[1]?.body).toBe(JSON.stringify(item.ref));
  });

  it('refuses a keep the account may not make, in place', async () => {
    const fetch = vi.fn<typeof globalThis.fetch>();
    vi.stubGlobal('fetch', fetch);
    const { user } = renderWithProviders(<NewsFeed page={pageData} lng="fr" layout="list" />);
    const keep = screen.getByRole('button', { name: 'news.reader.keep_named' });
    expect(keep).toHaveAttribute('aria-disabled', 'true');
    await user.click(keep);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('refuses obsolete locale words and does not invent an original-language fallback', () => {
    renderWithProviders(<NewsFeed page={{ ...pageData, language: 'en' }} lng="fr" layout="list" />);
    expect(screen.queryByText(TITLE)).not.toBeInTheDocument();
    expect(screen.getByText('news.feed.language_pending')).toBeVisible();
  });

  it('keeps an article readable and saveable without offering an absent source', () => {
    renderWithProviders(
      <NewsFeed
        page={{ ...pageData, items: [{ ...item, has_source: false }] }}
        lng="fr"
        layout="cards"
        saveAllowed
      />
    );
    expect(
      screen.queryByRole('link', { name: 'news.reader.original_named' })
    ).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: new RegExp(TITLE) })).toBeVisible();
    expect(screen.getByRole('button', { name: 'news.reader.keep_named' })).toBeEnabled();
  });

  it('keeps an untranslated item reachable without exposing a foreign title', () => {
    renderWithProviders(
      <NewsFeed
        page={{
          ...pageData,
          items: [
            { ...item, translation: 'pending', title: 'FOREIGN TITLE', preview: 'FOREIGN LEAD' },
          ],
        }}
        lng="fr"
        layout="list"
      />
    );
    expect(screen.queryByText('FOREIGN TITLE')).not.toBeInTheDocument();
    expect(screen.queryByText('FOREIGN LEAD')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: /news\.translation\.pending/ })).toHaveAttribute(
      'href',
      expect.stringContaining(item.id)
    );
  });

  describe('a figure its translation could not vouch for', () => {
    const SIGN = 'news.article.figures_to_check';
    const holding = (...figures_to_check: NewsListedPart[]): NewsPageData => ({
      ...pageData,
      items: [{ ...item, figures_to_check }],
    });

    it.each(NEWS_LAYOUTS)('is said beside the title that holds it, in %s', layout => {
      renderWithProviders(<NewsFeed page={holding('title')} lng="fr" layout={layout} />);
      // Its words stay what is shown: the sign stands beside them, once.
      const card = screen.getByRole('article', { name: TITLE });
      expect(within(card).getByRole('heading')).toHaveTextContent(TITLE);
      expect(within(card).getAllByText(SIGN)).toHaveLength(1);
      expect(within(card).getByText(SIGN)).toBeVisible();
    });

    it.each(NEWS_LAYOUTS)('is said of the lead shown under a title without one, in %s', layout => {
      renderWithProviders(<NewsFeed page={holding('preview')} lng="fr" layout={layout} />);
      expect(screen.getByText(item.preview ?? '')).toBeVisible();
      expect(screen.getByText(SIGN)).toBeVisible();
    });

    it.each(NEWS_LAYOUTS)(
      'is said once when the title and the lead both hold one, in %s',
      layout => {
        renderWithProviders(
          <NewsFeed page={holding('title', 'preview')} lng="fr" layout={layout} />
        );
        expect(screen.getAllByText(SIGN)).toHaveLength(1);
      }
    );

    it.each(NEWS_LAYOUTS)(
      'says nothing of an article whose figures were all found, in %s',
      layout => {
        renderWithProviders(<NewsFeed page={holding()} lng="fr" layout={layout} />);
        expect(screen.queryByText(SIGN)).not.toBeInTheDocument();
      }
    );

    it.each(NEWS_LAYOUTS)('hides no article of an older API that never says it, in %s', layout => {
      const older = { ...pageData, items: [{ ...item, figures_to_check: undefined }] };
      renderWithProviders(<NewsFeed page={older} lng="fr" layout={layout} />);
      expect(screen.getByRole('link', { name: new RegExp(TITLE) })).toBeVisible();
      expect(screen.queryByText(SIGN)).not.toBeInTheDocument();
    });

    it('says nothing, on a phone, of a lead its row does not show', () => {
      const phone = screenWidth(390);
      try {
        const { rerender } = renderWithProviders(
          <NewsFeed page={holding('preview')} lng="fr" layout="list" />
        );
        expect(screen.queryByText(SIGN)).not.toBeInTheDocument();
        rerender(<NewsFeed page={holding('title')} lng="fr" layout="list" />);
        expect(screen.getByText(SIGN)).toBeVisible();
      } finally {
        phone.restore();
      }
    });
  });

  it('sets an article without a picture on a plate in the magazine, never on the neutral cover', () => {
    // Seven articles fill the front: the bare lead, then a pictured side story.
    const [bare, pictured, ...others] = manyItems();
    const { container } = renderWithProviders(
      <NewsFeed
        page={{ ...pageData, items: [bare!, { ...pictured!, has_image: true }, ...others] }}
        lng="fr"
        layout="magazine"
      />
    );
    const first = screen.getByRole('article', { name: 'Titre 0' });
    expect(first.querySelector('[data-news-plate]')).not.toBeNull();
    expect(first.querySelector('[data-news-cover]')).toBeNull();
    expect(first.querySelector('img')).toBeNull();
    const picture = screen.getByRole('article', { name: 'Titre 1' }).querySelector('img');
    expect(picture).toHaveAttribute('src', expect.stringContaining('revision-1'));
    // A picture that does not load leaves the cover in its frame: no hole, no shift.
    fireEvent.error(picture!);
    expect(
      screen.getByRole('article', { name: 'Titre 1' }).querySelector('[data-news-cover]')
    ).not.toBeNull();
    expect(container.querySelector('[data-news-role="side"] img')).toBeNull();
  });

  it.each(CARD_LAYOUTS)(
    'gives an article without a picture the neutral cover in %s, and none to a pictured one',
    layout => {
      const [bare, pictured] = manyItems();
      const { container } = renderWithProviders(
        <NewsFeed
          page={{ ...pageData, items: [bare!, { ...pictured!, has_image: true }] }}
          lng="fr"
          layout={layout}
        />
      );
      const first = screen.getByRole('article', { name: 'Titre 0' });
      expect(first.querySelector('[data-news-cover="placeholder"]')).not.toBeNull();
      expect(first.querySelector('img')).toBeNull();
      const picture = screen.getByRole('article', { name: 'Titre 1' }).querySelector('img');
      expect(picture).toHaveAttribute('src', expect.stringContaining('revision-1'));
      // A picture that does not load leaves the same cover, never a hole or a notice.
      fireEvent.error(picture!);
      expect(container.querySelectorAll('[data-news-cover="placeholder"]')).toHaveLength(2);
      expect(container.querySelector('img')).toBeNull();
    }
  );

  it('renders hostile markup as literal text with the supplied native block meaning', () => {
    const { container } = renderWithProviders(
      <NewsBlocks view={article.body!} lng="fr" sourceLanguage={article.source_language} />
    );
    expect(container.querySelector('script')).toBeNull();
    expect(screen.getByText('<script>hostile()</script>Texte complet disponible.')).toBeVisible();
    expect(container.querySelector('p')).not.toBeNull();
  });
});
