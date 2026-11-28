import { describe, expect, it } from 'vitest';
import {
  duplicateFrom,
  duplicateSeed,
  eraseItem,
  historyEntries,
  preparationFrom,
  sessionGroups,
} from '../history';
import { projectLocalDays } from '@/lib/timeline-days';
import { focusAssessmentTone } from '@/lib/status-tone';
import {
  intervalRemainingSeconds,
  formatFocusTime,
  intervalDuration,
  formatFocusDuration,
} from '../clock';
import {
  EMPTY_FOCUS_CONTENT,
  type FocusInterval,
  type FocusOutcome,
  type FocusWorkspace,
} from '@/types/focus';

const session = { id: 'root', title: 'Prepare the report' };

it('projects actual work from the server sample only while active, stopping at its deadline', () => {
  const server = '2026-11-17T12:00:00Z';
  const row = interval({
    phase: 'active',
    deadline_at: '2026-11-17T12:01:00Z',
    duration: { elapsed_seconds: 300, planned_seconds: 1500 },
  });
  expect(intervalDuration(row, server, Date.parse(server) + 10000)?.elapsed_seconds).toBe(310);
  expect(intervalDuration(row, server, Date.parse(server) + 3600000)?.elapsed_seconds).toBe(360);
  expect(
    intervalDuration({ ...row, phase: 'paused' }, server, Date.parse(server) + 3600000)
      ?.elapsed_seconds
  ).toBe(300);
  expect(intervalDuration({ ...row, duration: null }, server, Date.parse(server))).toBeNull();
  expect(formatFocusDuration(61.9, 'fr').replace(/\s/g, ' ')).toBe('1 min 1 s');
  expect(formatFocusDuration(0, 'en')).toBe('0 sec');
});

it('keeps paused remaining time stable after reload while an active clock counts down', () => {
  const row = interval({
    phase: 'paused',
    deadline_at: '2026-11-17T12:25:00Z',
    paused_at: '2026-11-17T12:04:30.250Z',
  });
  const later = Date.parse('2026-11-17T15:00:00Z');
  expect(intervalRemainingSeconds(row, later)).toBe(1230);
  expect(formatFocusTime(intervalRemainingSeconds(row, later))).toBe('20:30');
  expect(intervalRemainingSeconds({ ...row, phase: 'active', paused_at: null }, later)).toBe(0);
  expect(intervalRemainingSeconds(interval({ deadline_at: null }), later)).toBe(1200);
});
function interval(overrides: Partial<FocusInterval> = {}): FocusInterval {
  return {
    id: 'step',
    duration: null,
    session,
    created_at: '2026-11-16T11:00:00Z',
    saved: true,
    revision: 3,
    phase: 'stopped',
    reason: 'finished',
    duration_seconds: 1200,
    started_at: null,
    deadline_at: null,
    paused_at: null,
    ended_at: '2026-11-16T12:00:00Z',
    expires_at: '2026-11-18T12:00:00Z',
    ticket_id: 'ticket',
    content: { ...EMPTY_FOCUS_CONTENT, intention: 'Choose examples' },
    ...overrides,
  };
}
function outcome(overrides: Partial<FocusOutcome> = {}): FocusOutcome {
  return {
    id: 'recap',
    duration: null,
    session,
    interval_id: 'step',
    revision: 2,
    created_at: '2026-11-16T12:05:00Z',
    content: {
      ...EMPTY_FOCUS_CONTENT,
      intention: 'Choose examples',
      next_step: 'Write a conclusion',
      self_report: 'progress',
    },
    ticket_id: 'ticket',
    coach: null,
    ...overrides,
  };
}
function workspace(overrides: Partial<FocusWorkspace> = {}): FocusWorkspace {
  return {
    server_now: '2026-11-17T12:00:00Z',
    can_create: true,
    can_coach: false,
    current: null,
    intervals: [],
    outcomes: [],
    attempts: [],
    history_total: 0,
    history_offset: 0,
    history_limit: 20,
    bounds: {
      duration_min: 300,
      duration_max: 5400,
      duration_default: 1500,
      coach_input_chars: 4000,
      coach_wait_seconds: 80,
      resume_seconds: 86400,
      intention_chars: 500,
      note_chars: 1000,
      saved_max: 200,
      poll_seconds: 15,
    },
    ...overrides,
  };
}
const now = Date.parse('2026-11-17T12:00:00Z');

describe('one history of explicitly linked steps', () => {
  it('shows the retained recap once, at its saving date, with its own step title', () => {
    const entries = historyEntries(
      workspace({ intervals: [interval()], outcomes: [outcome()] }),
      now
    );
    expect(entries).toHaveLength(1);
    expect(entries[0]).toMatchObject({
      id: 'recap',
      date: '2026-11-16T12:05:00Z',
      session,
      content: { intention: 'Choose examples' },
    });
    expect(preparationFrom(entries[0], 1500)).toEqual({
      intention: 'Write a conclusion',
      session_title: session.title,
      duration_seconds: 1200,
      ticket_id: 'ticket',
      resume_from: { kind: 'outcome', id: 'recap', revision: 2 },
    });
  });
  it.each([null, 'step'])(
    'retains a recap when its source is erased or expired (%s)',
    interval_id => {
      const entries = historyEntries(
        workspace({
          intervals: [interval({ expires_at: '2026-11-17T11:00:00Z' })],
          outcomes: [outcome({ interval_id })],
        }),
        now
      );
      expect(entries).toHaveLength(1);
      expect(entries[0].interval).toBeUndefined();
      expect(entries[0].session).toEqual(session);
      expect(preparationFrom(entries[0], 900).duration_seconds).toBe(900);
    }
  );
  it('never guesses a relationship from identical titles or includes an erased preparation', () => {
    const entries = historyEntries(
      workspace({
        intervals: [interval({ id: 'erased', content: null }), interval({ id: 'step2' })],
        outcomes: [
          outcome(),
          outcome({
            id: 'unrelated',
            session: { id: 'other', title: session.title },
            interval_id: null,
          }),
        ],
      }),
      now
    );
    const groups = sessionGroups(entries);
    expect(groups).toHaveLength(2);
    expect(groups.find(group => group.session.id === 'root')?.entries.map(row => row.id)).toEqual([
      'recap',
      'step2',
    ]);
    expect(groups.find(group => group.session.id === 'other')?.entries.map(row => row.id)).toEqual([
      'unrelated',
    ]);
    const transient = entries.find(row => row.id === 'step2')!;
    expect(preparationFrom(transient, 900)).toMatchObject({
      intention: 'Choose examples',
      resume_from: { kind: 'interval', id: 'step2', revision: 3 },
    });
  });
});

describe('kept until deleted, and deleted several at once (owner rule 2026-11-18)', () => {
  it('reads a kept session, which publishes no deadline, at any later instant', () => {
    const kept = interval({ expires_at: null });
    const entries = historyEntries(workspace({ intervals: [kept] }), now + 10 * 365 * 86_400_000);
    expect(entries.map(entry => entry.id)).toEqual([kept.id]);
  });

  it('asks the server to delete a session at the revision seen, or a recap alone by its id', () => {
    const session = interval({ id: 'kept-session', revision: 7 });
    const alone = outcome({ id: 'recap-alone', interval_id: null });
    const entries = historyEntries(workspace({ intervals: [session], outcomes: [alone] }), now);
    expect(entries.flatMap(eraseItem)).toEqual(
      expect.arrayContaining([
        { kind: 'interval', id: 'kept-session', revision: 7 },
        { kind: 'outcome', id: 'recap-alone' },
      ])
    );
    expect(entries.flatMap(eraseItem)).toHaveLength(2);
  });
});

describe('a finished session duplicated as a new, independent one', () => {
  const bounds = workspace().bounds;

  it('keeps the same title, planned time and ticket, and names no lineage', () => {
    const entries = historyEntries(
      workspace({ intervals: [interval()], outcomes: [outcome()] }),
      now
    );
    const seed = duplicateFrom(entries[0], bounds);
    // The session's OWN title: the next step belongs to a continuation, not a copy.
    expect(seed).toEqual({
      intention: 'Choose examples',
      duration_seconds: 1200,
      ticket_id: 'ticket',
    });
    expect(seed).not.toHaveProperty('resume_from');
    expect(seed).not.toHaveProperty('session_title');
  });

  it('reads the planned time a kept recap remembers once its source is gone', () => {
    const entries = historyEntries(
      workspace({
        outcomes: [
          outcome({
            interval_id: null,
            duration: { elapsed_seconds: 600, planned_seconds: 2700 },
          }),
        ],
      }),
      now
    );
    expect(duplicateFrom(entries[0], bounds).duration_seconds).toBe(2700);
  });

  it.each([
    [null, 1500, 'nothing remembered: the published default'],
    [1234, 1260, 'a late shared start: whole minutes'],
    [60, 300, 'below the published minimum'],
    [9000, 5400, 'above the published maximum'],
  ])('settles a planned time of %s s at %s s (%s)', (planned, expected, _why) => {
    expect(duplicateSeed('Read', planned, null, bounds)).toEqual({
      intention: 'Read',
      duration_seconds: expected,
      ticket_id: null,
    });
  });
});

describe('civil days match the account timezone', () => {
  it('groups by the account day across UTC midnight without mutating input', () => {
    const rows = [
      { id: 'a', date: '2026-11-16T23:30:00Z' },
      { id: 'b', date: '2026-11-17T00:30:00Z' },
      { id: 'c', date: '2026-11-16T20:00:00Z' },
    ];
    const days = projectLocalDays(
      rows,
      'fr',
      'Asia/Tokyo',
      row => row.date,
      row => row.id
    );
    expect(days.map(day => day.key)).toEqual(['2026-11-17']);
    expect(days[0].items.map(row => row.id)).toEqual(['b', 'a', 'c']);
    expect(rows.map(row => row.id)).toEqual(['a', 'b', 'c']);
  });
  it('keeps the repeated DST hour on one day, ordered by instants', () => {
    const rows = [
      { id: 'a', date: '2026-11-01T05:30:00Z' },
      { id: 'b', date: '2026-11-01T06:30:00Z' },
      { id: 'c', date: '2026-11-01T03:59:00Z' },
    ];
    const days = projectLocalDays(
      rows,
      'en',
      'America/New_York',
      row => row.date,
      row => row.id
    );
    expect(days.map(day => day.key)).toEqual(['2026-11-01', '2026-10-31']);
    expect(days[0].items.map(row => row.id)).toEqual(['b', 'a']);
  });
  it.each([
    ['finished', 'success'],
    ['progress', 'info'],
    ['difficult', 'warning'],
    ['unset', 'secondary'],
  ])('shows the personal assessment %s with %s', (value, tone) => {
    expect(focusAssessmentTone(value)).toBe(tone);
  });
});
