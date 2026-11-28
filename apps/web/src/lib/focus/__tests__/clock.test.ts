/**
 * The one open clock (owner rule 2026-11-19): a prepared or running session holds
 * it; a paused one waits beside a new session and never blocks one.
 */
import { describe, expect, it } from 'vitest';
import { holdsOpenClock } from '../clock';
import type { FocusInterval } from '@/types/focus';

function interval(phase: FocusInterval['phase']): FocusInterval {
  return {
    duration: { elapsed_seconds: 0, planned_seconds: 1500 },
    created_at: '2026-11-19T09:00:00Z',
    saved: false,
    session: { id: 'session', title: 'Write' },
    id: 'interval',
    revision: 1,
    phase,
    reason: null,
    duration_seconds: 1500,
    started_at: null,
    deadline_at: null,
    paused_at: null,
    ended_at: null,
    expires_at: null,
    ticket_id: null,
    content: { intention: 'Write', recap: '', next_step: '', self_report: 'unset' },
  };
}

describe('holdsOpenClock', () => {
  it.each(['prepared', 'active'] as const)('a %s session holds the clock', phase => {
    expect(holdsOpenClock(interval(phase))).toBe(true);
  });

  it.each(['paused', 'ended', 'stopped', 'discarded'] as const)(
    'a %s session leaves it free',
    phase => {
      expect(holdsOpenClock(interval(phase))).toBe(false);
    }
  );

  it('no session leaves it free', () => {
    expect(holdsOpenClock(null)).toBe(false);
    expect(holdsOpenClock(undefined)).toBe(false);
  });
});
