/**
 * RemindersSettings — the screen the domain refused until 2026-09-06.
 *
 * The reversal is deliberate and its contract is pinned here: creating,
 * editing and deleting a reminder, plus the two things the reversal did NOT
 * change — an empty list means "nothing is coming", never "nothing was ever
 * sent", and a poll must never unmount the section under the reader.
 *
 * The last class is the point of the whole recurrence programme: this screen
 * mounts `RecurrenceEditor` with a reminder's own ceilings and nothing else.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { SLIDE_START, slideFinger } from '@/__tests__/finger-slide';
import { act, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { handOff, setHandoffOwner } from '@/lib/workbench/handoff';
import type { Reminder } from '@/hooks/useReminders';
import type { RecurrenceSpec } from '@/types/recurrence';

const { useReminders } = vi.hoisted(() => ({ useReminders: vi.fn() }));
vi.mock('@/hooks/useReminders', () => ({ useReminders }));
const account = vi.hoisted(() => ({ id: 'owner', timezone: 'Pacific/Auckland' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));
const sources = vi.hoisted(() => ({
  keep: vi.fn(),
  shown: new Map<string, { id: string; record_id: string }[]>(),
}));
vi.mock('@/hooks/useRecordSources', () => ({
  useKeepRecordSource: () => sources.keep,
  useRecordSources: () => sources.shown,
}));
vi.mock('@/components/workbench/RecordSourceBadges', () => ({
  RecordSourceBadges: ({ sources: shown }: { sources: readonly unknown[] }) =>
    shown.length > 0 ? <span>{`${shown.length} source(s)`}</span> : null,
}));

import { RemindersSettings } from '../RemindersSettings';

function spec(over: Partial<RecurrenceSpec> = {}): RecurrenceSpec {
  return {
    freq: 'daily',
    interval: 1,
    anchor_date: '2026-09-06',
    byweekday: [],
    bymonthday: [],
    nth_weekday: null,
    bymonth: [],
    times: { mode: 'at', at: [{ hour: 8, minute: 0 }], step_minutes: null, start: null, end: null },
    end: { kind: 'never', on_date: null, after_count: null },
    ...over,
  };
}

function reminder(over: Partial<Reminder> = {}): Reminder {
  return {
    id: 'r1',
    content: 'prendre les vitamines',
    trigger_at: '2026-09-07T06:00:00Z',
    user_timezone: 'Europe/Paris',
    recurrence: spec(),
    schedule_display: 'Tous les jours, à 08:00',
    times_of_day: ['08:00'],
    runs_per_day: 1,
    next_occurrences: ['2026-09-07T06:00:00Z'],
    created_at: '2026-09-01T10:00:00Z',
    ...over,
  };
}

type Hook = ReturnType<typeof import('@/hooks/useReminders').useReminders>;

function hook(over: Partial<Hook> = {}): Hook {
  return {
    reminders: [],
    total: 0,
    loading: false,
    initialLoading: false,
    error: null,
    refetch: vi.fn(),
    createReminder: vi.fn().mockResolvedValue(reminder()),
    updateReminder: vi.fn().mockResolvedValue(reminder()),
    deleteReminder: vi.fn().mockResolvedValue(undefined),
    creating: false,
    updating: false,
    deleting: false,
    ...over,
  };
}

beforeEach(() => {
  account.id = 'owner';
  vi.clearAllMocks();
  sources.shown = new Map();
  useReminders.mockReturnValue(hook());
});
afterEach(() => setHandoffOwner(null));

describe('a reminder proposed from selected text', () => {
  it('preserves the open draft and receives a pending proposal only after closing it', async () => {
    setHandoffOwner('owner');
    const { user } = renderWithProviders(<RemindersSettings lng="en" />);
    await user.click(screen.getByRole('button', { name: /reminders.create/ }));
    await user.type(screen.getByLabelText('reminders.field_content'), 'My unfinished reminder');
    act(() => {
      handOff('owner', {
        kind: 'reminder',
        reminder: { content: 'New proposal', recurrence: null },
      });
    });
    expect(screen.getByLabelText('reminders.field_content')).toHaveValue('My unfinished reminder');
    expect(toast.info).toHaveBeenCalledOnce();
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));
    await waitFor(() =>
      expect(screen.getByLabelText('reminders.field_content')).toHaveValue('New proposal')
    );
  });

  it('claims a save once and retires its late result when the account changes', async () => {
    setHandoffOwner('owner');
    let finish: (value: Reminder) => void = () => undefined;
    const createReminder = vi.fn(
      () =>
        new Promise<Reminder>(resolve => {
          finish = resolve;
        })
    );
    useReminders.mockReturnValue(hook({ createReminder }));
    const view = renderWithProviders(<RemindersSettings lng="en" />);
    act(() => {
      handOff('owner', {
        kind: 'reminder',
        reminder: { content: 'Private reminder', recurrence: spec() },
      });
    });
    const save = await screen.findByRole('button', { name: 'common.save' });
    await view.user.dblClick(save);
    expect(createReminder).toHaveBeenCalledTimes(1);
    await view.user.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(screen.getByRole('dialog')).toBeVisible();
    act(() => {
      account.id = 'another';
      setHandoffOwner('another');
    });
    view.rerender(<RemindersSettings lng="en" />);
    await act(async () => finish(reminder()));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('opens the native form without saving or inventing a missing time', async () => {
    setHandoffOwner('owner');
    const state = hook();
    useReminders.mockReturnValue(state);
    renderWithProviders(<RemindersSettings lng="en" />);
    act(() => {
      handOff('owner', { kind: 'reminder', reminder: { content: 'Call Ana', recurrence: null } });
    });
    expect(await screen.findByRole('dialog')).toBeVisible();
    expect(screen.getByLabelText('reminders.field_content')).toHaveValue('Call Ana');
    expect(screen.getByRole('button', { name: 'common.save' })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
    expect(screen.getByLabelText('recurrence.anchor_label')).toHaveValue(
      new Intl.DateTimeFormat('en-CA', {
        timeZone: account.timezone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).format(new Date())
    );
    expect(state.createReminder).not.toHaveBeenCalled();
  });
  it('keeps a complete proposed schedule until the person explicitly saves', async () => {
    setHandoffOwner('owner');
    const state = hook();
    useReminders.mockReturnValue(state);
    const { user } = renderWithProviders(<RemindersSettings lng="en" />);
    const schedule = spec({ freq: 'once', anchor_date: '2030-11-12' });
    act(() => {
      handOff('owner', {
        kind: 'reminder',
        reminder: { content: 'Call Ana', recurrence: schedule },
      });
    });
    expect(await screen.findByRole('dialog')).toBeVisible();
    expect(state.createReminder).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'common.save' }));
    expect(state.createReminder).toHaveBeenCalledWith({
      content: 'Call Ana',
      original_message: 'Call Ana',
      recurrence: schedule,
    });
  });
});

describe('the list', () => {
  it('says nothing is COMING, not that nothing was ever sent', () => {
    renderWithProviders(<RemindersSettings lng="fr" />);
    // A reminder is deleted the moment it has no future, so an empty list can
    // only mean the future is empty.
    expect(screen.getByText('reminders.empty')).toBeInTheDocument();
    expect(screen.getByText('reminders.empty_hint')).toBeInTheDocument();
  });

  it('shows the sentence the SERVER composed, never one built here', () => {
    useReminders.mockReturnValue(hook({ reminders: [reminder()], total: 1 }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    expect(screen.getByText('Tous les jours, à 08:00')).toBeInTheDocument();
  });

  it('states how many times a day a busy reminder fires', () => {
    useReminders.mockReturnValue(hook({ reminders: [reminder({ runs_per_day: 3 })], total: 1 }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    expect(screen.getByText('recurrence.summary_per_day')).toBeInTheDocument();
  });

  it('does not repeat the per-day line for a once-a-day reminder', () => {
    useReminders.mockReturnValue(hook({ reminders: [reminder()], total: 1 }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    expect(screen.queryByText('recurrence.summary_per_day')).not.toBeInTheDocument();
  });

  it('spins on the FIRST load only', () => {
    useReminders.mockReturnValue(hook({ initialLoading: true }));
    const { container } = renderWithProviders(<RemindersSettings lng="fr" />);
    expect(container.querySelector('[aria-busy]')).toBeInTheDocument();
    expect(screen.queryByText('reminders.empty')).not.toBeInTheDocument();
  });

  it('keeps the populated list mounted while a refresh runs', () => {
    // `loading` true with data present is a REFRESH. Swapping the list for a
    // spinner here would unmount every row under the reader.
    useReminders.mockReturnValue(
      hook({ reminders: [reminder()], total: 1, loading: true, initialLoading: false })
    );
    renderWithProviders(<RemindersSettings lng="fr" />);

    expect(screen.getByText('prendre les vitamines')).toBeInTheDocument();
  });
});

describe('deleting', () => {
  it('warns that a repeating reminder is a SERIES', async () => {
    const user = userEvent.setup();
    useReminders.mockReturnValue(hook({ reminders: [reminder()], total: 1 }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: 'common.delete' }));

    // Deleting removes every future occurrence, not just the next one.
    expect(await screen.findByText('reminders.delete_series_confirm')).toBeInTheDocument();
  });

  it('says simply "this will be deleted" for a single occurrence', async () => {
    const user = userEvent.setup();
    useReminders.mockReturnValue(
      hook({ reminders: [reminder({ recurrence: spec({ freq: 'once' }) })], total: 1 })
    );
    renderWithProviders(<RemindersSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: 'common.delete' }));

    expect(await screen.findByText('reminders.delete_confirm')).toBeInTheDocument();
  });

  it('asks before it acts', async () => {
    const user = userEvent.setup();
    const deleteReminder = vi.fn().mockResolvedValue(undefined);
    useReminders.mockReturnValue(hook({ reminders: [reminder()], total: 1, deleteReminder }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: 'common.delete' }));
    expect(deleteReminder).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'common.delete', hidden: false }));
    await waitFor(() => expect(deleteReminder).toHaveBeenCalledWith('r1'));
  });

  it.each([
    ['left', -160],
    ['right', 160],
  ])('asks the same question of a reminder a finger slides %s (2026-12-05)', async (_way, by) => {
    const user = userEvent.setup();
    const deleteReminder = vi.fn().mockResolvedValue(undefined);
    useReminders.mockReturnValue(hook({ reminders: [reminder()], total: 1, deleteReminder }));
    renderWithProviders(<RemindersSettings lng="fr" />);
    const surface = screen
      .getByText('prendre les vitamines')
      .closest('[data-swipe-surface]') as HTMLElement;

    slideFinger(surface, SLIDE_START.x + by);
    expect(await screen.findByText('reminders.delete_title')).toBeInTheDocument();
    expect(deleteReminder).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'common.delete', hidden: false }));
    await waitFor(() => expect(deleteReminder).toHaveBeenCalledWith('r1'));
  });
});

describe('creating', () => {
  it('refuses to save an empty reminder without disabling the control', async () => {
    const user = userEvent.setup();
    const createReminder = vi.fn();
    useReminders.mockReturnValue(hook({ createReminder }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: /reminders.create/ }));
    const save = await screen.findByRole('button', { name: 'common.save' });

    // `aria-disabled`, never `disabled`: the latter blurs a focused control
    // and drops it from the tab order.
    expect(save).toHaveAttribute('aria-disabled', 'true');
    await user.click(save);
    expect(createReminder).not.toHaveBeenCalled();
  });

  it('sends the recurrence the editor produced', async () => {
    const user = userEvent.setup();
    const createReminder = vi.fn().mockResolvedValue(reminder());
    useReminders.mockReturnValue(hook({ createReminder }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: /reminders.create/ }));
    await user.type(screen.getByLabelText('reminders.field_content'), 'appeler le medecin');
    await user.click(screen.getByRole('button', { name: 'common.save' }));

    await waitFor(() => expect(createReminder).toHaveBeenCalled());
    const payload = createReminder.mock.calls[0][0];
    expect(payload.content).toBe('appeler le medecin');
    // The column is NOT NULL and the notification prompt reads it: a reminder
    // created here has no conversation behind it, so it says what was typed.
    expect(payload.original_message).toBe('appeler le medecin');
    expect(payload.recurrence).toBeTruthy();
    // NO `trigger_at`: the API derives the armed instant from the recurrence.
    // Sending both would be a second authority on when the reminder fires —
    // the card announcing one time and the notification arriving at another
    // (measured 2026-09-06, before the schema refused it).
    expect(payload.trigger_at).toBeUndefined();
  });
});

describe('the generic editor is reused, not copied', () => {
  // The screen's code: the board the settings and the Tools both mount.
  const SOURCE = readFileSync(
    join(process.cwd(), 'src/components/reminders/RemindersBoard.tsx'),
    'utf8'
  );

  it('mounts the SAME editor the routines mount', () => {
    expect(SOURCE).toContain("from '@/components/recurrence/RecurrenceEditor'");
    expect(SOURCE).toContain('<RecurrenceEditor');
  });

  it('injects a REMINDER ceiling, not the routines one', () => {
    // 48 a day against a routine's 12: same engine, different caller. This is
    // what `RecurrenceLimits` exists for.
    expect(SOURCE).toMatch(/maxTimesPerDay:\s*48/);
    expect(SOURCE).toMatch(/minStepMinutes:\s*5/);
  });

  it('declares no recurrence field of its own', () => {
    // A weekday picker or a clock select copied into this file would mean the
    // editor was the routines' editor wearing a different name.
    for (const forbidden of ['WeekdayPicker', 'ClockSelect', 'MonthDayPicker', 'byweekday']) {
      expect(SOURCE).not.toContain(forbidden);
    }
  });

  it('opens its dialog constrained in dvh and scrolling inside', () => {
    // The editor is tall; without this the save button is unreachable on a
    // phone — the defect found on the routines' dialog on 2026-09-06.
    const dialog = SOURCE.match(/<DialogContent className="([^"]*)"/)?.[1] ?? '';
    expect(dialog).toContain('overflow-y-auto');
    expect(dialog).toMatch(/max-h-\[\d+dvh\]/);
  });
});

describe('a cap is stated, never applied in silence', () => {
  it('says how many it could show when the page is smaller than the total', () => {
    // Reminders have no per-user ceiling, so a busy account can hold more than
    // one page. Rendering an exact total of 120 above 100 rows without saying
    // so is the defect ADR-185 names.
    useReminders.mockReturnValue(
      hook({ reminders: [reminder(), reminder({ id: 'r2' })], total: 120 })
    );
    renderWithProviders(<RemindersSettings lng="fr" />);

    expect(screen.getByText('reminders.settings.capped')).toBeInTheDocument();
  });

  it('stays quiet when the page holds everything', () => {
    useReminders.mockReturnValue(hook({ reminders: [reminder()], total: 1 }));
    renderWithProviders(<RemindersSettings lng="fr" />);

    expect(screen.queryByText('reminders.settings.capped')).not.toBeInTheDocument();
  });
});

describe('the mail a reminder came from', () => {
  it('is kept as its source once a reminder handed from a mail is saved', async () => {
    // Owner, 2026-11-25: what a mail makes shows its « Source », recorded at the save.
    setHandoffOwner('owner');
    const { user } = renderWithProviders(<RemindersSettings lng="en" />);
    act(() => {
      handOff('owner', {
        kind: 'reminder',
        reminder: { content: 'Buy flowers', recurrence: spec() },
        source: { message_id: 'm-1' },
      });
    });

    await user.click(await screen.findByRole('button', { name: 'common.save' }));

    await waitFor(() =>
      expect(sources.keep).toHaveBeenCalledWith(
        { kind: 'reminder', container: '', id: 'r1' },
        'created',
        { message_id: 'm-1' }
      )
    );
  });

  it('is never kept for a reminder made by hand, and each row shows its own', async () => {
    sources.shown = new Map([['r1', [{ id: 's1', record_id: 'r1' }]]]);
    useReminders.mockReturnValue(
      hook({ reminders: [reminder(), reminder({ id: 'r2', content: 'arroser' })], total: 2 })
    );
    const { user } = renderWithProviders(<RemindersSettings lng="en" />);

    expect(screen.getAllByText('1 source(s)')).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: /reminders.create/ }));
    await user.type(screen.getByLabelText('reminders.field_content'), 'By hand');
    await user.click(screen.getByRole('button', { name: 'common.save' }));

    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(sources.keep).not.toHaveBeenCalled();
  });
});
