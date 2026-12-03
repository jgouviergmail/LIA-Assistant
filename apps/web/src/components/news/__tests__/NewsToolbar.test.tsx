import { useState } from 'react';
import { fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { newsFiltersFrom, newsFiltersParams } from '@/lib/news/navigation';
import {
  NEWS_LAYOUT_DEFAULT,
  newsLayoutDrawn,
  newsLayoutsOffered,
  type NewsLayout,
} from '@/lib/news/presentation';
import type { NewsSource, NewsTopic } from '@/types/news';
import { NewsBarAct, NewsBarSlot } from '../NewsBarSlot';
import { NewsLayoutSwitch } from '../NewsLayoutSwitch';
import { NewsToolbar } from '../NewsToolbar';

/** The « Filters » button, whose name ends with the count it carries; never an applied chip. */
const FILTERS = /^common\.filters(?!_)/;
const SOURCE_A = '11111111-1111-4111-8111-111111111111';
const SOURCE_B = '22222222-2222-4222-8222-222222222222';
const TOPIC = '33333333-3333-4333-8333-333333333333';

function source(id: string, label: string): NewsSource {
  return {
    id,
    source_id: id,
    version: 1,
    label,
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
  };
}

function topic(id: string, label: string, enabled = true): NewsTopic {
  return {
    id,
    version: 1,
    rules: { enabled, label, include: [], exclude: [], subscription_ids: [] },
  };
}

const SOURCES = [source(SOURCE_A, 'Le Quotidien'), source(SOURCE_B, 'Public Science')];
const TOPICS = [
  topic(TOPIC, 'Énergie'),
  topic('44444444-4444-4444-8444-444444444444', 'Off', false),
];

/** The bar over real state: what it writes is read back as the address it would make. */
function Toolbar({
  query = '',
  categories = false,
  curated = false,
}: {
  query?: string;
  categories?: boolean;
  curated?: boolean;
}) {
  const [filters, setFilters] = useState(newsFiltersFrom(new URLSearchParams(query)));
  const [acts, setActs] = useState<HTMLElement | null>(null);
  return (
    <>
      <NewsToolbar
        filters={filters}
        onFilters={patch => setFilters(current => ({ ...current, ...patch }))}
        search=""
        onSearch={() => {}}
        searchLimit={100}
        sources={SOURCES}
        topics={TOPICS}
        categoriesOffered={categories}
        favourites={[]}
        curated={curated}
        actsRef={setActs}
        reset={() =>
          setFilters(current => ({
            ...newsFiltersFrom(new URLSearchParams()),
            view: current.view,
          }))
        }
      />
      <output aria-label="address">{newsFiltersParams(filters).toString()}</output>
      {/* What the articles shown offer is drawn by their selection, into the bar's place. */}
      <NewsBarSlot.Provider value={acts}>
        <NewsBarAct>
          <button type="button">sum up</button>
        </NewsBarAct>
      </NewsBarSlot.Provider>
    </>
  );
}

/** The layouts over real state, as the page's head holds them. */
/** The switch as the page draws it: the layouts the screen offers, the one it draws pressed. */
function Layouts({ wide = true }: { wide?: boolean }) {
  const [layout, setLayout] = useState<NewsLayout>(NEWS_LAYOUT_DEFAULT);
  const drawn = newsLayoutDrawn(layout, wide);
  return (
    <>
      <NewsLayoutSwitch layout={drawn} layouts={newsLayoutsOffered(wide)} onLayout={setLayout} />
      <output aria-label="layout">{drawn}</output>
    </>
  );
}

const address = () => screen.getByLabelText('address').textContent;
const openFilters = async (user: ReturnType<typeof renderWithProviders>['user']) => {
  await user.click(screen.getByRole('button', { name: FILTERS }));
  return screen.getByRole('region', { name: 'common.filters' });
};
const applied = () => screen.queryByRole('group', { name: 'common.filters_applied_label' });

describe('the News feed bar', () => {
  it('holds, in this order, the search, what the articles shown offer and the filters', () => {
    renderWithProviders(<Toolbar />);
    const search = screen.getByRole('searchbox', { name: 'news.filters.search' });
    const act = screen.getByRole('button', { name: 'sum up' });
    const filters = screen.getByRole('button', { name: FILTERS });
    // One row for the three (owner, 2026-12-02): the act drawn by the selection stands
    // between the two, in the bar's own order — the keyboard's too.
    const following = Node.DOCUMENT_POSITION_FOLLOWING;
    expect(search.compareDocumentPosition(act) & following).toBeTruthy();
    expect(act.compareDocumentPosition(filters) & following).toBeTruthy();
    expect(act.parentElement?.parentElement).toBe(filters.parentElement);
    // How the list is drawn is no longer the bar's: it stands in the page's head.
    expect(screen.queryByRole('group', { name: 'news.layout.label' })).toBeNull();
  });

  it('draws the list three ways, a choice of its own', async () => {
    const { user } = renderWithProviders(<Layouts />);
    const layouts = screen.getByRole('group', { name: 'news.layout.label' });
    const pressed = () =>
      within(layouts)
        .getAllByRole('button')
        .filter(button => button.getAttribute('aria-pressed') === 'true')
        .map(button => button.getAttribute('aria-label'));
    expect(within(layouts).getAllByRole('button')).toHaveLength(3);
    expect(pressed()).toEqual(['news.layout.cards']);
    await user.click(within(layouts).getByRole('button', { name: 'news.layout.magazine' }));
    expect(pressed()).toEqual(['news.layout.magazine']);
    expect(screen.getByLabelText('layout')).toHaveTextContent('magazine');
    await user.click(within(layouts).getByRole('button', { name: 'news.layout.list' }));
    expect(screen.getByLabelText('layout')).toHaveTextContent('list');
  });

  it('offers the magazine on a wide screen only, and keeps the keyboard when it leaves', async () => {
    const { user, rerender } = renderWithProviders(<Layouts />);
    const layouts = screen.getByRole('group', { name: 'news.layout.label' });
    const magazine = within(layouts).getByRole('button', { name: 'news.layout.magazine' });
    await user.click(magazine);
    expect(magazine).toHaveFocus();
    // The window narrows under the person's hand: the magazine is no longer offered.
    rerender(<Layouts wide={false} />);
    expect(within(layouts).getAllByRole('button')).toHaveLength(2);
    expect(within(layouts).queryByRole('button', { name: 'news.layout.magazine' })).toBeNull();
    expect(screen.getByLabelText('layout')).toHaveTextContent('cards');
    // The keyboard is handed to the switch, never dropped on the page.
    await vi.waitFor(() => expect(layouts.contains(document.activeElement)).toBe(true));
  });

  it('keeps its filters folded, and offers none of the retired ones once open', async () => {
    const { user } = renderWithProviders(<Toolbar />);
    expect(screen.queryByRole('region', { name: 'common.filters' })).not.toBeInTheDocument();
    expect(applied()).not.toBeInTheDocument();
    const toggle = screen.getByRole('button', { name: FILTERS });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    const panel = await openFilters(user);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(toggle).toHaveAttribute('aria-controls', panel.id);
    const groups = within(panel)
      .getAllByRole('group')
      .map(group => group.getAttribute('aria-label'));
    expect(groups).toEqual([
      'news.filters.read',
      'news.filters.period',
      'news.filters.sources',
      'news.filters.topics',
    ]);
    // Only the subjects the person follows are offered.
    expect(within(panel).getByRole('button', { name: 'Énergie' })).toBeVisible();
    expect(within(panel).queryByRole('button', { name: 'Off' })).not.toBeInTheDocument();
    expect(within(panel).getByLabelText('news.filters.language')).toBeVisible();
    await user.click(toggle);
    expect(screen.queryByRole('region', { name: 'common.filters' })).not.toBeInTheDocument();
  });

  it('narrows by reading, source and subject, and shows each applied filter as a chip', async () => {
    const { user } = renderWithProviders(<Toolbar />);
    const panel = await openFilters(user);
    await user.click(within(panel).getByRole('button', { name: 'news.filters.reads.unread' }));
    await user.click(within(panel).getByRole('button', { name: 'Public Science' }));
    await user.click(within(panel).getByRole('button', { name: 'Énergie' }));
    expect(address()).toBe(`read=unread&source=${SOURCE_B}&topic=${TOPIC}`);
    expect(
      within(panel).getByRole('button', { name: 'news.filters.reads.unread' })
    ).toHaveAttribute('aria-pressed', 'true');
    const chips = within(applied()!).getAllByRole('button');
    expect(chips.map(chip => chip.textContent)).toEqual([
      'news.filters.reads.unread',
      'Public Science',
      'Énergie',
      'common.filters_reset',
    ]);
    // The button says how many are applied.
    expect(screen.getByRole('button', { name: FILTERS })).toHaveTextContent('3');
    // A chip takes its own filter away, and only that one.
    await user.click(chips[1]!);
    expect(address()).toBe(`read=unread&topic=${TOPIC}`);
    await user.click(within(applied()!).getByRole('button', { name: 'common.filters_reset' }));
    expect(address()).toBe('');
    expect(applied()).not.toBeInTheDocument();
  });

  it('names a period in one press, and takes two dates only when asked', async () => {
    const { user } = renderWithProviders(<Toolbar />);
    const panel = await openFilters(user);
    const period = within(panel).getByRole('group', { name: 'news.filters.period' });
    expect(within(panel).queryByLabelText('news.filters.from')).not.toBeInTheDocument();
    await user.click(within(period).getByRole('button', { name: 'news.filters.periods.week' }));
    expect(address()).toBe('period=week');
    expect(within(applied()!).getByText('news.filters.periods.week')).toBeVisible();
    // « Dates » with no date yet narrows nothing: the named period stays applied.
    await user.click(within(period).getByRole('button', { name: 'news.filters.periods.custom' }));
    expect(address()).toBe('period=week');
    const from = within(panel).getByLabelText('news.filters.from');
    const to = within(panel).getByLabelText('news.filters.to');
    fireEvent.change(from, { target: { value: '2026-11-03' } });
    expect(address()).toBe('from=2026-11-03');
    // The last day typed is INCLUDED: the address carries the first day excluded.
    fireEvent.change(to, { target: { value: '2026-11-09' } });
    expect(address()).toBe('from=2026-11-03&before=2026-11-10');
    expect(to).toHaveValue('2026-11-09');
    expect(to).toHaveAttribute('min', '2026-11-03');
    expect(from).toHaveAttribute('max', '2026-11-09');
    expect(within(applied()!).getByText('news.filters.between')).toBeVisible();
    await user.click(within(period).getByRole('button', { name: 'news.filters.periods.today' }));
    expect(address()).toBe('period=today');
    expect(within(panel).queryByLabelText('news.filters.from')).not.toBeInTheDocument();
  });

  it('reads the two dates of an address back as the days a reader typed', async () => {
    const { user } = renderWithProviders(<Toolbar query="from=2026-11-03&before=2026-11-10" />);
    const panel = await openFilters(user);
    expect(within(panel).getByLabelText('news.filters.from')).toHaveValue('2026-11-03');
    expect(within(panel).getByLabelText('news.filters.to')).toHaveValue('2026-11-09');
    expect(
      within(panel).getByRole('button', { name: 'news.filters.periods.custom' })
    ).toHaveAttribute('aria-pressed', 'true');
  });

  it('filters by original language from a list, and by the articles put aside', async () => {
    const { user } = renderWithProviders(<Toolbar />);
    const panel = await openFilters(user);
    const language = within(panel).getByLabelText('news.filters.language');
    expect(
      within(language).getByRole('option', { name: 'news.filters.languages_all' })
    ).toBeVisible();
    await user.selectOptions(language, 'en');
    await user.click(within(panel).getByRole('button', { name: 'news.filters.hidden' }));
    expect(address()).toBe('hidden=1&language=en');
    // The language is named in the reader's own language on its chip.
    expect(within(applied()!).getByText('Anglais')).toBeVisible();
  });

  it('keeps a language an address names even when the list does not offer it', async () => {
    const { user } = renderWithProviders(<Toolbar query="language=sv" />);
    const panel = await openFilters(user);
    expect(within(panel).getByLabelText('news.filters.language')).toHaveValue('sv');
  });

  it('never offers a reading or a put-aside filter on kept copies', async () => {
    const { user } = renderWithProviders(<Toolbar query="view=saved" />);
    const panel = await openFilters(user);
    expect(
      within(panel).queryByRole('group', { name: 'news.filters.read' })
    ).not.toBeInTheDocument();
    expect(
      within(panel).queryByRole('button', { name: 'news.filters.hidden' })
    ).not.toBeInTheDocument();
    expect(within(panel).getByRole('group', { name: 'news.filters.period' })).toBeVisible();
  });

  it('narrows by what the articles are filed under, where the instance files them', async () => {
    const { user } = renderWithProviders(<Toolbar categories />);
    await user.click(screen.getByRole('button', { name: FILTERS }));
    const group = screen.getByRole('group', { name: 'news.filters.categories' });
    expect(within(group).getAllByRole('button')).toHaveLength(14);
    // Chosen in any order, kept in the order a reader is offered them.
    await user.click(within(group).getByRole('button', { name: 'news.categories.sport' }));
    await user.click(within(group).getByRole('button', { name: 'news.categories.politics' }));
    expect(address()).toBe('category=politics&category=sport');
    expect(within(applied()!).getByText('news.categories.politics')).toBeVisible();
    await user.click(within(group).getByRole('button', { name: 'news.categories.sport' }));
    expect(address()).toBe('category=politics');
  });

  it('offers neither where the instance files nothing and the account sets nothing aside', async () => {
    const { user } = renderWithProviders(<Toolbar />);
    await user.click(screen.getByRole('button', { name: FILTERS }));
    expect(
      screen.queryByRole('group', { name: 'news.filters.categories' })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'news.filters.set_aside' })
    ).not.toBeInTheDocument();
  });

  it('keeps a category of the address drawn where none is offered, so that it can leave', async () => {
    const { user } = renderWithProviders(<Toolbar query="category=sport" />);
    await user.click(screen.getByRole('button', { name: FILTERS }));
    const group = screen.getByRole('group', { name: 'news.filters.categories' });
    await user.click(within(group).getByRole('button', { name: 'news.categories.sport' }));
    expect(address()).toBe('');
  });

  it('shows the advertising set aside when the account sets some aside', async () => {
    const { user } = renderWithProviders(<Toolbar curated />);
    await user.click(screen.getByRole('button', { name: FILTERS }));
    await user.click(screen.getByRole('button', { name: 'news.filters.set_aside' }));
    expect(address()).toBe('aside=1');
    expect(within(applied()!).getByText('news.filters.set_aside')).toBeVisible();
  });

  it('carries neither a category nor the advertising set aside into what was kept', async () => {
    renderWithProviders(<Toolbar query="view=saved&category=sport&aside=1" categories curated />);
    expect(address()).toBe('view=saved');
    expect(applied()).not.toBeInTheDocument();
  });
  it('says a filter whose source was removed, and lets it be taken away', async () => {
    const gone = '55555555-5555-4555-8555-555555555555';
    const { user } = renderWithProviders(<Toolbar query={`source=${gone}`} />);
    const chip = within(applied()!).getByText('news.filters.removed');
    await user.click(chip);
    expect(address()).toBe('');
  });

  it('hands the keyboard to the filters’ button when the last applied filter leaves', async () => {
    const { user } = renderWithProviders(<Toolbar query="read=unread" />);
    const chip = within(applied()!).getAllByRole('button')[0]!;
    chip.focus();
    await user.keyboard('{Enter}');
    expect(applied()).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: FILTERS })).toHaveFocus();
  });
});
