/**
 * The reminders inside « Tools »: the reminders' own board, in the Tools' frame.
 *
 * What the board does (create, edit, delete, a mail's hand-over) is proven where it lives
 * (`components/settings/__tests__/RemindersSettings.test.tsx`). Here: what the frame changes —
 * the page's heading, and the leading act drawn once, in the tool's header.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import type { Reminder } from '@/hooks/useReminders';

import { WorkbenchActionsSlot } from '../../WorkbenchToolHeader';
import { RemindersTool } from '../RemindersTool';

type Hook = ReturnType<typeof import('@/hooks/useReminders').useReminders>;

const { useReminders } = vi.hoisted(() => ({ useReminders: vi.fn() }));
vi.mock('@/hooks/useReminders', () => ({ useReminders }));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/hooks/useRecordSources', () => ({
  useKeepRecordSource: () => vi.fn(),
  useRecordSources: () => new Map(),
}));
// The mails a reminder came from are another screen's subject: no source is shown here.
vi.mock('@/components/workbench/RecordSourceBadges', () => ({ RecordSourceBadges: () => null }));

const REMINDER: Reminder = {
  id: 'r1',
  content: 'prendre les vitamines',
  trigger_at: '2026-12-03T07:00:00Z',
  user_timezone: 'Europe/Paris',
  recurrence: {
    freq: 'daily',
    interval: 1,
    anchor_date: '2026-12-02',
    byweekday: [],
    bymonthday: [],
    nth_weekday: null,
    bymonth: [],
    times: { mode: 'at', at: [{ hour: 8, minute: 0 }], step_minutes: null, start: null, end: null },
    end: { kind: 'never', on_date: null, after_count: null },
  },
  schedule_display: 'Tous les jours, à 08:00',
  times_of_day: ['08:00'],
  runs_per_day: 1,
  next_occurrences: ['2026-12-03T07:00:00Z'],
  created_at: '2026-12-01T10:00:00Z',
};

function hook(over: Partial<Hook> = {}): Hook {
  return {
    reminders: [REMINDER],
    total: 1,
    loading: false,
    initialLoading: false,
    error: null,
    refetch: vi.fn(),
    createReminder: vi.fn().mockResolvedValue(REMINDER),
    updateReminder: vi.fn().mockResolvedValue(REMINDER),
    deleteReminder: vi.fn().mockResolvedValue(undefined),
    creating: false,
    updating: false,
    deleting: false,
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  useReminders.mockReturnValue(hook());
});

describe('the reminders inside « Tools »', () => {
  it('names the page for the outline and shows what is coming', () => {
    renderWithProviders(<RemindersTool lng="en" />);
    expect(
      screen.getByRole('heading', { level: 1, name: 'reminders.settings.title' })
    ).toBeInTheDocument();
    expect(screen.getByText('prendre les vitamines')).toBeInTheDocument();
    expect(screen.getByText('Tous les jours, à 08:00')).toBeInTheDocument();
  });

  it('draws the leading act once, and it opens the reminders’ own form', async () => {
    const { user } = renderWithProviders(<RemindersTool lng="en" />);
    // The tool's header carries it: the list does not repeat it beside its count.
    const create = screen.getAllByRole('button', { name: /reminders\.create/ });
    expect(create).toHaveLength(1);
    await user.click(create[0]);
    expect(await screen.findByLabelText('reminders.field_content')).toBeVisible();
  });

  it('puts that act at the end of the rail’s row once the frame offers the place', () => {
    const slot = document.createElement('div');
    document.body.append(slot);
    try {
      renderWithProviders(
        <WorkbenchActionsSlot.Provider value={slot}>
          <RemindersTool lng="en" />
        </WorkbenchActionsSlot.Provider>
      );
      expect(slot).toContainElement(screen.getByRole('button', { name: /reminders\.create/ }));
    } finally {
      slot.remove();
    }
  });

  it('still invites to a first reminder when nothing is coming', () => {
    useReminders.mockReturnValue(hook({ reminders: [], total: 0 }));
    renderWithProviders(<RemindersTool lng="en" />);
    expect(screen.getByText('reminders.empty')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /reminders\.create/ })).toHaveLength(1);
  });
});
