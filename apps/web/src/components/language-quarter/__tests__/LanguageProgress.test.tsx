import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get } };
});
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) => {
      if (!vars) return key;
      const shown = Object.entries(vars)
        .filter(([name]) => name !== 'language')
        .map(([name, value]) => `${name}=${String(value)}`)
        .join(',');
      return shown ? `${key}(${shown})` : key;
    },
    i18n: { exists: () => false },
  }),
}));
import type { LanguageLearner, ProgressView } from '@/types/language';
import { LanguageProgress } from '../LanguageProgress';

afterEach(cleanup);

const LEARNER: LanguageLearner = {
  language: 'it',
  level: 'B1',
  explanation_language: 'en',
  variant: 'it-IT',
  goals: '',
  revision: 1,
  created_at: '2026-11-01T10:00:00Z',
  practised_at: '2026-11-19T10:00:00Z',
};

function progress(overrides: Partial<ProgressView> = {}): ProgressView {
  return {
    language: 'it',
    notebook: {
      total: 42,
      by_kind: { word: 30, expression: 12 },
      by_status: { new: 5, learning: 10, review: 15, mature: 9, known: 3 },
      due_now: 7,
    },
    reviews: { last_7_days: 23, last_30_days: 80, recall_rate_30_days: 0.856 },
    weeks: [
      { week_start: '2026-11-09', entries_added: 6, reviews: 20, sessions: 2 },
      { week_start: '2026-11-16', entries_added: 4, reviews: 23, sessions: 3 },
    ],
    sessions: {
      total: 12,
      last_30_days: 5,
      by_activity: { situation: 8, review: 4 },
      objectives_met: 20,
      objectives_total: 31,
    },
    corrections: {
      recent: { conjugation: 1, article: 4 },
      previous: { conjugation: 5, article: 2 },
    },
    level: { current: 'B1', suggestion: null },
    ...overrides,
  };
}

beforeEach(() => {
  vi.resetAllMocks();
});

describe('the progress of one language', () => {
  it('states its headline figures exactly, in the app language', async () => {
    get.mockResolvedValue(progress());
    render(<LanguageProgress lng="en" learner={LEARNER} onLevel={vi.fn()} />);

    expect(await screen.findByText('86%')).toBeInTheDocument();
    expect(screen.getByText('languageQuarter.progress.dueNow(count=7)')).toBeInTheDocument();
    expect(screen.getByText('languageQuarter.progress.reviewsMonth(count=80)')).toBeInTheDocument();
    expect(
      screen.getByText('languageQuarter.progress.outOf(value=20,total=31)')
    ).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith(
      '/language/progress',
      expect.objectContaining({ params: { language: 'it' } })
    );
    // No suggestion, no advice: the level is changed only when the sessions agree.
    expect(
      screen.queryByRole('button', { name: 'languageQuarter.progress.level.change' })
    ).toBeNull();
  });

  it('says a recall rate needs reviews rather than inventing one', async () => {
    get.mockResolvedValue(
      progress({ reviews: { last_7_days: 0, last_30_days: 0, recall_rate_30_days: null } })
    );
    render(<LanguageProgress lng="en" learner={LEARNER} onLevel={vi.fn()} />);

    expect(await screen.findByText('languageQuarter.progress.recallNone')).toBeInTheDocument();
    expect(screen.getByText('—')).toBeInTheDocument();
  });

  it('counts the notebook by memory state, every state named', async () => {
    get.mockResolvedValue(progress());
    render(<LanguageProgress lng="en" learner={LEARNER} onLevel={vi.fn()} />);

    const states = await screen.findByRole('list', { name: 'languageQuarter.progress.byState' });
    const rows = within(states).getAllByRole('listitem');
    expect(rows.map(row => row.textContent)).toEqual([
      'languageQuarter.notebook.states.new5',
      'languageQuarter.notebook.states.learning10',
      'languageQuarter.notebook.states.review15',
      'languageQuarter.notebook.states.mature9',
      'languageQuarter.notebook.states.known3',
    ]);
  });

  it('gives the weeks as a table too, every figure readable without the charts', async () => {
    get.mockResolvedValue(progress());
    render(<LanguageProgress lng="en" learner={LEARNER} onLevel={vi.fn()} />);

    const summary = (await screen.findByText('languageQuarter.progress.weeksTable')).closest(
      'summary'
    );
    const details = summary?.parentElement;
    if (!(details instanceof HTMLDetailsElement)) throw new Error('the weeks table is not folded');
    // What a browser does on a click on the summary: open, then say so.
    details.open = true;
    fireEvent(details, new Event('toggle'));
    const table = screen.getByRole('table', { hidden: true });
    const lastWeek = within(table).getAllByRole('row', { hidden: true })[2];
    expect(
      within(lastWeek)
        .getAllByRole('cell', { hidden: true })
        .map(cell => cell.textContent)
    ).toEqual(['4', '23', '3']);
  });

  it('says which corrections grow rarer and which come back, in words and not in colour alone', async () => {
    get.mockResolvedValue(progress());
    render(<LanguageProgress lng="en" learner={LEARNER} onLevel={vi.fn()} />);

    const trend = await screen.findByRole('list', { name: 'languageQuarter.progress.corrections' });
    const article = within(trend)
      .getByText('languageQuarter.debrief.categories.article')
      .closest('li');
    const conjugation = within(trend)
      .getByText('languageQuarter.debrief.categories.conjugation')
      .closest('li');
    expect(article).toHaveTextContent('languageQuarter.progress.trend.more');
    expect(conjugation).toHaveTextContent('languageQuarter.progress.trend.fewer');
  });

  it('suggests a level change only when the last sessions agree, with the way to make it', async () => {
    get.mockResolvedValue(progress({ level: { current: 'B1', suggestion: 'up' } }));
    const onLevel = vi.fn();
    render(<LanguageProgress lng="en" learner={LEARNER} onLevel={onLevel} />);

    expect(
      await screen.findByText('languageQuarter.progress.level.up(level=B1)')
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.progress.level.change' }));
    expect(onLevel).toHaveBeenCalledOnce();
  });
});
