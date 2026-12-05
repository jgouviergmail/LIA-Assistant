/**
 * The jobs' agenda in the administration (ADR-046 amendment 2026-12-04).
 *
 * What the screen owes an administrator:
 * - every published job, soonest first, by its label, with its cadence and its
 *   next run in THEIR zone; a paused job last, said paused;
 * - no agenda published is said — no job runs then — never an empty list;
 * - a failed read is said, with a retry; a refresh keeps the list on screen.
 */
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { queryResult } from '@/__tests__/api-mocks';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import type { SchedulerAgendaResponse } from '@/lib/scheduler-agenda';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options && 'count' in options ? `${key}#${String(options.count)}` : key,
  }),
}));

vi.mock('@/components/settings/SettingsSection', () => ({
  SettingsSection: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'Asia/Tokyo' } }) }));

const agendaHook = vi.fn<() => UseApiQueryResult<SchedulerAgendaResponse>>();
vi.mock('@/hooks/useSchedulerAgenda', () => ({ useSchedulerAgenda: () => agendaHook() }));

import AdminSchedulerAgendaSection from '@/components/settings/AdminSchedulerAgendaSection';

const ANSWER: SchedulerAgendaResponse = {
  publish_interval_seconds: 60,
  agenda: {
    published_at: '2026-12-04T12:00:00Z',
    timezone: 'UTC',
    jobs: [
      {
        id: 'weekly_job',
        trigger: 'cron',
        interval_seconds: null,
        jitter_seconds: null,
        cron: {
          year: '*',
          month: '*',
          day: '*',
          week: '*',
          day_of_week: 'sun',
          hour: '3',
          minute: '0',
          second: '0',
        },
        run_at: null,
        next_run_at: '2026-12-06T03:00:00Z',
      },
      {
        id: 'paused_job',
        trigger: 'interval',
        interval_seconds: 300,
        jitter_seconds: null,
        cron: null,
        run_at: null,
        next_run_at: null,
      },
      {
        id: 'frequent_job',
        trigger: 'interval',
        interval_seconds: 300,
        jitter_seconds: 45,
        cron: null,
        run_at: null,
        next_run_at: '2026-12-04T12:04:00Z',
      },
    ],
  },
};

function answered(
  over: Partial<UseApiQueryResult<SchedulerAgendaResponse>> = {}
): UseApiQueryResult<SchedulerAgendaResponse> {
  return queryResult<SchedulerAgendaResponse>({ data: ANSWER, ...over });
}

const LABELS = 'settings.admin.scheduler.jobs';

describe('AdminSchedulerAgendaSection', () => {
  beforeEach(() => {
    agendaHook.mockReset();
  });

  it('lists every job soonest first, by its label, a paused one last and said paused', () => {
    agendaHook.mockReturnValue(answered());
    render(<AdminSchedulerAgendaSection lng="en" />);

    const list = screen.getByRole('list', { name: 'settings.admin.scheduler.list_label' });
    const rows = within(list).getAllByRole('listitem');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent(`${LABELS}.frequent_job`);
    expect(rows[1]).toHaveTextContent(`${LABELS}.weekly_job`);
    expect(rows[2]).toHaveTextContent(`${LABELS}.paused_job`);
    expect(within(rows[0]).getByText(/every_minutes#5/)).toHaveTextContent(/jitter#45/);
    expect(within(rows[2]).getByText('settings.admin.scheduler.paused')).toBeVisible();
    // The exact count published, and when.
    expect(screen.getByText(/settings\.admin\.scheduler\.published#3/)).toBeVisible();
  });

  it('shows a next run in the reader zone, not the scheduler one', () => {
    agendaHook.mockReturnValue(answered());
    render(<AdminSchedulerAgendaSection lng="en" />);

    // 12:04 UTC is 21:04 in Tokyo, the account's zone.
    const next = screen.getByText(
      (_, element) => element?.getAttribute('datetime') === '2026-12-04T12:04:00Z'
    );
    expect(next.textContent).toMatch(/9:04:00\s?PM/);
  });

  it('says no agenda was published, with how often the leader publishes it', () => {
    agendaHook.mockReturnValue(answered({ data: { agenda: null, publish_interval_seconds: 60 } }));
    render(<AdminSchedulerAgendaSection lng="en" />);

    expect(screen.getByText('settings.admin.scheduler.not_published')).toBeVisible();
    expect(screen.queryByRole('list')).toBeNull();
  });

  it('says a failed read, and retries it', async () => {
    const refetch = vi.fn(async () => undefined);
    agendaHook.mockReturnValue(answered({ data: undefined, error: new Error('boom'), refetch }));
    render(<AdminSchedulerAgendaSection lng="en" />);

    expect(screen.getByText('settings.admin.scheduler.load_error')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'settings.admin.scheduler.retry' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('keeps the last agenda on screen when a refresh fails, and says it failed', () => {
    agendaHook.mockReturnValue(answered({ error: new Error('boom') }));
    render(<AdminSchedulerAgendaSection lng="en" />);

    expect(screen.getByRole('list')).toBeVisible();
    expect(screen.getByText('settings.admin.scheduler.load_error')).toBeVisible();
  });

  it('keeps the agenda on screen while a refresh reads it again', () => {
    agendaHook.mockReturnValue(answered({ refreshing: true }));
    render(<AdminSchedulerAgendaSection lng="en" />);

    expect(screen.getByRole('list')).toBeVisible();
    expect(screen.getByRole('list').closest('[aria-busy="true"]')).not.toBeNull();
  });
});
