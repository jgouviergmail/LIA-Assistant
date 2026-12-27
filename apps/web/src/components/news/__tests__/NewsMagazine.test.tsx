/** The magazine: one page of the feed composed as a front page on one sheet. */
import { act } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { NewsItem, NewsPageData } from '@/types/news';
import { NewsMagazine } from '../NewsMagazine';
import { item as base, pageData } from './fixtures';
import { screenWidth, type ScreenWidth } from './screen-width';

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));

function article(index: number, patch: Partial<NewsItem> = {}): NewsItem {
  const id = `article-${index}`;
  return {
    ...base,
    id,
    ref: { article_id: id, revision_id: `revision-${index}` },
    title: `Titre ${index}`,
    has_image: true,
    ...patch,
  };
}

const thirty = () => Array.from({ length: 30 }, (_, index) => article(index));

function sheet(items: NewsItem[], patch: Partial<NewsPageData> = {}): NewsPageData {
  return { ...pageData, items, ...patch };
}

const draw = (data: NewsPageData) =>
  renderWithProviders(<NewsMagazine page={data} lng="fr" saveAllowed onOpen={vi.fn()} />);
const names = () => screen.getAllByRole('article').map(node => node.getAttribute('aria-label'));
const modules = () =>
  [...document.querySelectorAll('[data-news-module]')].map(node =>
    node.getAttribute('data-news-module')
  );

let screenSize: ScreenWidth;
beforeEach(() => {
  screenSize = screenWidth(1280);
});
afterEach(() => screenSize.restore());

describe('the News magazine', () => {
  it('draws every article in the feed’s order, on three columns and on four', () => {
    const items = thirty();
    const { unmount } = draw(sheet(items));
    expect(names()).toEqual(items.map(one => one.title));
    expect(modules()).toEqual([
      'front',
      'feature',
      'columns',
      'briefs',
      'feature',
      'columns',
      'briefs',
    ]);
    unmount();
    screenSize.resize(1920);
    draw(sheet(items));
    expect(names()).toEqual(items.map(one => one.title));
    // The page's two last articles join the briefs before them.
    expect(modules()).toEqual(['front', 'feature', 'columns', 'briefs']);
  });

  it('says what an article is filed under over its title, and nothing for one not judged', () => {
    draw(sheet([article(0, { categories: ['economy', 'science'] }), article(1)]));
    const filed = screen.getByRole('article', { name: 'Titre 0' });
    expect(
      within(filed).getByText('news.categories.economy · news.categories.science')
    ).toBeVisible();
    const unjudged = screen.getByRole('article', { name: 'Titre 1' });
    expect(unjudged.querySelector('[data-news-kicker]')).toBeNull();
  });

  it('says a figure to check of the words each story shows, and of no other', () => {
    // Every article holds one in its lead: only the roles with room for it say so.
    draw(sheet(thirty().map(one => ({ ...one, figures_to_check: ['preview'] }))));
    const told = new Map<string | null, boolean[]>();
    for (const story of screen.getAllByRole('article')) {
      const role = story.getAttribute('data-news-role');
      const shown = within(story).queryByText(base.preview ?? '') !== null;
      const said = within(story).queryByText('news.article.figures_to_check') !== null;
      expect(said).toBe(shown);
      told.set(role, [...(told.get(role) ?? []), said]);
    }
    // A stacked headline has no lead, whatever its article holds; every other role shows it.
    expect(new Set(told.get('stack'))).toEqual(new Set([false]));
    expect(new Set(told.get('lead'))).toEqual(new Set([true]));
    expect([...told.keys()].sort()).toEqual([
      'brief',
      'column',
      'feature',
      'lead',
      'side',
      'stack',
    ]);
  });

  it('says a figure to check in a stacked headline whose title holds it', () => {
    draw(sheet(thirty().map(one => ({ ...one, figures_to_check: ['title'] }))));
    for (const story of screen.getAllByRole('article')) {
      expect(within(story).getByText('news.article.figures_to_check')).toBeVisible();
    }
  });

  it('sets on a plate the title of a story whose source has no picture, never on the cover', () => {
    // Index 4 opens the front's closing row: a place that shows a visual.
    const items = thirty().map((one, index) => (index === 4 ? { ...one, has_image: false } : one));
    draw(sheet(items));
    const plated = screen.getByRole('article', { name: 'Titre 4' });
    const plate = plated.querySelector('[data-news-plate]');
    expect(plate).not.toBeNull();
    expect(plate?.querySelector('h2')).toHaveTextContent('Titre 4');
    expect(plated.querySelector('[data-news-cover]')).toBeNull();
    expect(plated.querySelector('img')).toBeNull();
    const pictured = screen.getByRole('article', { name: 'Titre 5' });
    expect(pictured.querySelector('img')).not.toBeNull();
    expect(pictured.querySelector('[data-news-plate]')).toBeNull();
    // A brief has no visual at all, whatever its source declares.
    const brief = screen.getByRole('article', { name: 'Titre 13' });
    expect(brief.querySelector('[data-news-plate], img, [data-news-cover]')).toBeNull();
  });

  it('dates its edition with the instant the selection was taken', () => {
    draw(sheet(thirty(), { snapshot_at: '2026-12-01T23:30:00Z' }));
    const edition = document.querySelector('[data-news-edition] time');
    expect(edition).toHaveAttribute('dateTime', '2026-12-01T23:30:00Z');
    expect(edition).toHaveTextContent('news.magazine.edition');
  });

  it('keeps each article’s acts and says which ones are unread', () => {
    const items = thirty().map((one, index) => ({ ...one, is_read: index % 2 === 1 }));
    draw(sheet(items));
    for (const one of items) {
      const story = screen.getByRole('article', { name: one.title ?? '' });
      expect(within(story).getByRole('button', { name: 'news.reader.keep_named' })).toBeVisible();
      expect(within(story).getByRole('link', { name: 'news.reader.original_named' })).toBeVisible();
      const unread = within(story).queryByText('news.article.unread');
      if (one.is_read) expect(unread).toBeNull();
      else expect(unread).not.toBeNull();
    }
  });

  it('draws a lead whose words are still being prepared with its state words', () => {
    draw(sheet([article(0, { translation: 'pending', title: null }), ...thirty().slice(1)]));
    const lead = screen.getByRole('article', { name: 'news.translation.pending' });
    expect(lead).toHaveAttribute('data-news-role', 'lead');
    expect(within(lead).getByRole('heading', { level: 2 })).toHaveTextContent(
      'news.translation.pending'
    );
  });

  it('hands the keyboard back to the same article when its sheet changes columns', () => {
    draw(sheet(thirty()));
    const link = () => screen.getByRole('link', { name: /Titre 9$/ });
    const place = () => link().closest('[data-news-module]')?.getAttribute('data-news-module');
    // On three columns the tenth article closes the first feature; on four it is in the front.
    expect(place()).toBe('feature');
    act(() => link().focus());
    act(() => screenSize.resize(1920));
    expect(place()).toBe('front');
    expect(link()).toHaveFocus();
  });
});
