/**
 * The tasks card's window (owner, 2026-12-02, « to anticipate »): what is late, today and the
 * coming days stand together; the late tasks the card leaves out are counted right under the
 * ones it shows, with a door to them in « Tools » where the Tools are offered, and the card says
 * the window it reads.
 */
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { CardSection, TaskItem, TasksData } from '@/types/briefing';

import { TasksCard } from '../cards/TasksCard';

const tools = vi.hoisted(() => ({ offered: true }));

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@/lib/chat-deep-link', () => ({ openChatDeepLink: vi.fn() }));
vi.mock('../HomeTools', async importOriginal => ({
  ...(await importOriginal<typeof import('../HomeTools')>()),
  useHomeTools: () => ({
    offered: tools.offered,
    offers: () => tools.offered,
    go: vi.fn(),
    zone: 'Europe/Paris',
  }),
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && Object.keys(opts).length > 0
        ? `${key}|${Object.entries(opts)
            .map(([k, v]) => `${k}=${v}`)
            .join('|')}`
        : key,
    i18n: { language: 'en' },
  }),
}));

function task(title: string, days: number): TaskItem {
  return {
    title,
    due_date_iso: null,
    days_until_due: days,
    overdue: days < 0,
    id: title,
    list_id: 'list-1',
    list_name: null,
  };
}

function section(data: TasksData): CardSection<TasksData> {
  return {
    status: 'ok',
    data,
    generated_at: '2026-12-02T08:00:00Z',
    error_code: null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
  };
}

const props = { isRefreshing: false, onRefresh: vi.fn() };

/** The rows' names, in order, as a reader meets them. */
function rowNames(): string[] {
  const list = screen.getAllByRole('list')[0];
  return within(list)
    .getAllByRole('listitem')
    .map(item => item.textContent ?? '');
}

describe('TasksCard window', () => {
  it('counts the late tasks it leaves out right under the ones it shows, before the week', () => {
    tools.offered = true;
    renderWithProviders(
      <TasksCard
        {...props}
        section={section({
          items: [task('late one', -9), task('late two', -3), task('today', 0), task('soon', 6)],
          overdue_count: 5,
          horizon_days: 7,
        })}
      />
    );

    const rows = rowNames();
    expect(rows).toHaveLength(5);
    expect(rows[0]).toContain('late one');
    expect(rows[1]).toContain('late two');
    expect(rows[2]).toBe('dashboard.briefing.cards.tasks.more_overdue|count=3');
    expect(rows[3]).toContain('today');
    expect(rows[4]).toContain('soon');
  });

  it('opens the late tasks in « Tools » where the Tools are offered', () => {
    tools.offered = true;
    renderWithProviders(
      <TasksCard
        {...props}
        section={section({ items: [task('late', -2)], overdue_count: 4, horizon_days: 7 })}
      />
    );

    expect(
      screen.getByRole('link', { name: 'dashboard.briefing.cards.tasks.more_overdue|count=3' })
    ).toHaveAttribute('href', '/en/dashboard/tools/tasks?view=overdue');
  });

  it('says their count alone where the Tools are off', () => {
    tools.offered = false;
    renderWithProviders(
      <TasksCard
        {...props}
        section={section({ items: [task('late', -2)], overdue_count: 2, horizon_days: 7 })}
      />
    );

    expect(screen.getByText('dashboard.briefing.cards.tasks.more_overdue|count=1')).toBeVisible();
    expect(
      screen.queryByRole('link', { name: /dashboard\.briefing\.cards\.tasks\.more_overdue/ })
    ).not.toBeInTheDocument();
  });

  it('adds no line when every late task is shown', () => {
    tools.offered = true;
    renderWithProviders(
      <TasksCard
        {...props}
        section={section({
          items: [task('late', -2), task('today', 0)],
          overdue_count: 1,
          horizon_days: 7,
        })}
      />
    );

    expect(screen.queryByText(/more_overdue/)).not.toBeInTheDocument();
  });

  it('says the window it reads, and nothing on a payload cached before it was said', () => {
    tools.offered = true;
    const { rerender } = renderWithProviders(
      <TasksCard
        {...props}
        section={section({ items: [task('today', 0)], overdue_count: 0, horizon_days: 7 })}
      />
    );

    expect(screen.getByText('dashboard.briefing.cards.tasks.window|count=7')).toBeVisible();

    rerender(
      <TasksCard {...props} section={section({ items: [task('today', 0)], overdue_count: 0 })} />
    );
    expect(screen.queryByText(/dashboard\.briefing\.cards\.tasks\.window/)).not.toBeInTheDocument();
  });
});
