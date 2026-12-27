/** The home previews only ready words, gives exact counts and opens immutable records. */
import { fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { pageData, item } from '@/components/news/__tests__/fixtures';
import type { CardSection, NewsBrief, NewsBriefPoint, NewsData } from '@/types/briefing';
import type { NewsItem } from '@/types/news';
import { NewsCard } from '../NewsCard';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) =>
      values ? `${key}:${JSON.stringify(values)}` : key,
    i18n: { language: 'fr' },
  }),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'Europe/Paris' } }) }));

const KEY = 'dashboard.briefing.cards.news';
const QUIET_SOURCES = { total: 4, paused: 0, unavailable: 0, unread: 0, last_success_at: null };

function section(over: Partial<NewsData> = {}): CardSection<NewsData> {
  return {
    status: 'ok',
    generated_at: '2026-12-01T10:00:00Z',
    error_code: null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
    data: {
      page: { ...pageData, total: 102, unread: 81, unsearchable: 0 },
      collection: 'active',
      sources: QUIET_SOURCES,
      ...over,
    },
  };
}

/** A brief whose points rest on no article still listed, unless one is given whole. */
function brief(points: (string | NewsBriefPoint)[], over: Partial<NewsBrief> = {}): NewsBrief {
  return {
    language: 'fr',
    created_at: '2026-12-01T06:05:00Z',
    points: points.map(point =>
      typeof point === 'string' ? { text: point, ref: null, has_image: false } : point
    ),
    ...over,
  };
}

function articles(count: number): NewsItem[] {
  return Array.from({ length: count }, (_, index) => ({
    ...item,
    id: `article-${index}`,
    ref: { article_id: `article-${index}`, revision_id: `revision-${index}` },
    title: `Titre ${index}`,
    source_label: `Source ${index}`,
    published_at: '2026-12-01T13:32:00Z',
    has_image: index === 0,
  }));
}

const onRefresh = vi.fn();
const props = { isRefreshing: false, onRefresh };
beforeEach(() => onRefresh.mockClear());

describe('the passive News card', () => {
  it('survives an old bundle without inventing counts', () => {
    const { container } = renderWithProviders(<NewsCard {...props} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('opens on how many articles wait, a link to exactly those', () => {
    renderWithProviders(<NewsCard {...props} section={section()} />);
    const unread = screen.getByRole('link', { name: /^81.*news\.unread.*"count":81/ });
    expect(unread).toHaveAttribute('href', '/fr/dashboard/news?read=unread');
    // A quiet collection says nothing about itself.
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /refresh/i }));
    expect(onRefresh).toHaveBeenCalledOnce();
  });

  it('draws the newest articles as the feed does, each opening its immutable record', () => {
    const items = articles(3);
    const { container } = renderWithProviders(
      <NewsCard {...props} section={section({ page: { ...pageData, items } })} />
    );
    const rows = items.map(entry => screen.getByRole('link', { name: entry.title ?? '' }));
    expect(rows.map(row => row.getAttribute('href'))).toEqual(
      items.map(entry => `/fr/dashboard/news/${entry.id}?revision=${entry.ref.revision_id}`)
    );
    // Who published it and when is read after the title: the hour first.
    expect(rows[0]).toHaveAccessibleDescription('Source 0 14:32 1 déc. 2026');
    // The first carries its picture; an article without one wears the neutral cover.
    expect(rows[0]!.querySelector('img')).toHaveAttribute(
      'src',
      expect.stringContaining('revision-0')
    );
    expect(rows[1]!.querySelector('img')).toBeNull();
    expect(rows[1]!.querySelector('[data-news-cover="placeholder"]')).not.toBeNull();
    expect(container.querySelectorAll('[data-news-cover="placeholder"]').length).toBe(3);
    // Listing an article never marks it read: the card holds no control of that kind.
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /mark_read/ })).not.toBeInTheDocument();
  });

  it('says a figure to check beside the title that holds it, and describes its link with it', () => {
    const SIGN = 'news.article.figures_to_check';
    const [plain, doubtful, lead] = articles(3);
    const items: NewsItem[] = [
      plain!,
      { ...doubtful!, figures_to_check: ['title'] },
      // The card shows no lead: a figure to check there is said where the lead is read.
      { ...lead!, figures_to_check: ['preview'] },
    ];
    renderWithProviders(
      <NewsCard {...props} section={section({ page: { ...pageData, items } })} />
    );
    const row = screen.getByRole('link', { name: 'Titre 1' });
    expect(within(row).getByText(SIGN)).toBeVisible();
    // The title names the link: what is said of it is read after it, with the source and hour.
    expect(row).toHaveAccessibleDescription(`Source 1 14:32 1 déc. 2026 ${SIGN}`);
    expect(screen.getAllByText(SIGN)).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Titre 0' })).toHaveAccessibleDescription(
      'Source 0 14:32 1 déc. 2026'
    );
  });

  it('shows the articles an older API lists without a word on their figures', () => {
    const items: NewsItem[] = [{ ...articles(1)[0]!, figures_to_check: undefined }];
    renderWithProviders(
      <NewsCard {...props} section={section({ page: { ...pageData, items } })} />
    );
    expect(screen.getByRole('link', { name: 'Titre 0' })).toHaveAccessibleDescription(
      'Source 0 14:32 1 déc. 2026'
    );
    expect(screen.queryByText('news.article.figures_to_check')).not.toBeInTheDocument();
  });

  it('shows the first points of LIA’s newest brief, and says how many the feed still holds', () => {
    const view = section({ brief: brief(['Premier point.', 'Deuxième point.', 'Troisième.']) });
    renderWithProviders(<NewsCard {...props} section={view} />);
    const essentials = screen.getByRole('region', { name: 'news.ai.essentials' });
    expect(within(essentials).getByText('Premier point.')).toBeVisible();
    expect(within(essentials).getByText('Deuxième point.')).toBeVisible();
    expect(within(essentials).queryByText('Troisième.')).not.toBeInTheDocument();
    expect(within(essentials).getByRole('link', { name: /brief_more.*"count":1/ })).toHaveAttribute(
      'href',
      '/fr/dashboard/news'
    );
    // A retained record says when it was written.
    expect(within(essentials).getByText('1 déc. 2026, 07:05')).toHaveAttribute(
      'datetime',
      '2026-12-01T06:05:00Z'
    );
  });

  it('draws each point beside the picture of its article, which the point opens', () => {
    const pictured: NewsBriefPoint = {
      text: 'La banque centrale maintient son taux.',
      ref: { article_id: 'article-9', revision_id: 'revision-9' },
      has_image: true,
    };
    const view = section({ brief: brief([pictured, 'Un point dont l’article est parti.']) });
    renderWithProviders(<NewsCard {...props} section={view} />);
    const essentials = screen.getByRole('region', { name: 'news.ai.essentials' });
    const rows = within(essentials).getAllByRole('listitem');
    expect(rows).toHaveLength(2);
    // The point's words are the link: its article, at the revision the brief read.
    expect(within(rows[0]!).getByRole('link', { name: pictured.text })).toHaveAttribute(
      'href',
      '/fr/dashboard/news/article-9?revision=revision-9'
    );
    expect(rows[0]!.querySelector('img')).toHaveAttribute(
      'src',
      expect.stringContaining('revision-9')
    );
    // An article that left: the words stay, nothing is linked, the neutral cover stands in.
    expect(within(rows[1]!).queryByRole('link')).not.toBeInTheDocument();
    expect(rows[1]!.querySelector('img')).toBeNull();
    expect(rows[1]!.querySelector('[data-news-cover="placeholder"]')).not.toBeNull();
  });

  it('offers the feed, not a count, under a brief shown whole', () => {
    renderWithProviders(
      <NewsCard {...props} section={section({ brief: brief(['Seul point.']) })} />
    );
    const essentials = screen.getByRole('region', { name: 'news.ai.essentials' });
    expect(within(essentials).getByRole('link', { name: `${KEY}.brief_open` })).toBeVisible();
  });

  it.each([
    ['none was written', null],
    ['it is written in another language', brief(['Point.'], { language: 'en' })],
    ['it holds no point', brief([])],
  ])('draws no brief when %s', (_reason, value) => {
    renderWithProviders(<NewsCard {...props} section={section({ brief: value })} />);
    expect(screen.queryByRole('region', { name: 'news.ai.essentials' })).not.toBeInTheDocument();
    expect(screen.queryByText('Point.')).not.toBeInTheDocument();
  });

  it('says what the collection could not do, one sentence each, only when there is something to say', () => {
    const view = section({
      collection: 'paused',
      page: { ...pageData, total: 102, unread: 81, unsearchable: 20 },
      sources: {
        total: 4,
        paused: 1,
        unavailable: 2,
        unread: 1,
        last_success_at: '2026-12-01T09:30:00Z',
      },
    });
    renderWithProviders(<NewsCard {...props} section={view} />);
    const notes = within(screen.getByRole('status'))
      .getAllByRole('listitem')
      .map(note => note.textContent);
    expect(notes).toEqual([
      `${KEY}.paused`,
      `${KEY}.unavailable:{"count":2}`,
      `${KEY}.waiting:{"count":1}`,
      `${KEY}.unprepared:{"count":20}`,
    ]);
    expect(screen.getByText('1 déc. 2026, 10:30')).toHaveAttribute(
      'datetime',
      '2026-12-01T09:30:00Z'
    );
  });

  it('never calls « in preparation » what only the person can retry', () => {
    // Production, 2026-12-13: 103 unprepared titles, 98 of them refusals nothing would retry.
    const view = section({
      page: { ...pageData, total: 102, unread: 81, unsearchable: 103, untranslatable: 98 },
    });
    renderWithProviders(<NewsCard {...props} section={view} />);
    const notes = within(screen.getByRole('status'))
      .getAllByRole('listitem')
      .map(note => note.textContent);
    expect(notes).toEqual([`${KEY}.unprepared:{"count":5}`, `${KEY}.untranslatable:{"count":98}`]);
  });

  it('ends on the three ways into News', () => {
    renderWithProviders(<NewsCard {...props} section={section()} />);
    const ways = within(screen.getByRole('navigation', { name: `${KEY}.explore` })).getAllByRole(
      'link'
    );
    expect(ways.map(way => [way.textContent, way.getAttribute('href')])).toEqual([
      [`${KEY}.open`, '/fr/dashboard/news'],
      [`${KEY}.saved`, '/fr/dashboard/news?view=saved'],
      [`${KEY}.sources`, expect.stringContaining('news')],
    ]);
  });

  it('never draws a title from an obsolete language or unresolved translation', () => {
    const view = section({
      page: { ...pageData, language: 'en' },
      brief: brief(['Point.']),
    });
    renderWithProviders(<NewsCard {...props} section={view} />);
    expect(screen.queryByText(item.title!)).not.toBeInTheDocument();
    expect(screen.queryByText('Point.')).not.toBeInTheDocument();
    expect(screen.getByText('news.feed.language_pending')).toBeVisible();
    expect(screen.getByRole('navigation', { name: `${KEY}.explore` })).toBeVisible();
  });

  it('lists an article only once its words are ready in the reader’s language', () => {
    const [ready, pending] = articles(2);
    const view = section({
      page: {
        ...pageData,
        items: [ready!, { ...pending!, translation: 'pending', title: 'FOREIGN TITLE' }],
      },
    });
    renderWithProviders(<NewsCard {...props} section={view} />);
    expect(screen.getByRole('link', { name: 'Titre 0' })).toBeVisible();
    expect(screen.queryByText('FOREIGN TITLE')).not.toBeInTheDocument();
  });
});
