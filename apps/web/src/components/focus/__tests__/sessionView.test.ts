/**
 * What Focus's « My session » opens on: a new preparation when nothing is under
 * way (owner rule 2026-11-18), the paused session first yet never blocking a new
 * one, and only an open clock locking creation (owner rule 2026-11-19).
 */
import { describe, expect, it } from 'vitest';
import { sessionView } from '../FocusWorkspace';
import type { FocusInterval } from '@/types/focus';

function session(phase: FocusInterval['phase']): FocusInterval {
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
const idle = { preparing: false, seeded: false };

describe('sessionView', () => {
  it('opens on a blank preparation with nothing to cancel when nothing is under way', () => {
    expect(sessionView(undefined, false, idle)).toEqual({
      showPreparation: true,
      createLocked: true,
      cancellable: false,
    });
  });

  it('shows a paused session first, the creation action free', () => {
    expect(sessionView(session('paused'), true, idle)).toEqual({
      showPreparation: false,
      createLocked: false,
      cancellable: true,
    });
  });

  it('prepares a new session over a paused one, which a cancel comes back to', () => {
    expect(sessionView(session('paused'), true, { preparing: true, seeded: false })).toEqual({
      showPreparation: true,
      createLocked: true,
      cancellable: true,
    });
  });

  it.each(['prepared', 'active'] as const)(
    'a %s session holds the clock: no preparation, creation locked',
    phase => {
      expect(sessionView(session(phase), true, { preparing: true, seeded: true })).toEqual({
        showPreparation: false,
        createLocked: true,
        cancellable: true,
      });
    }
  );

  it('shows a session opened from the history, the creation action free', () => {
    expect(sessionView(undefined, true, idle)).toEqual({
      showPreparation: false,
      createLocked: false,
      cancellable: false,
    });
  });

  it('lets a seeded preparation be cancelled back to a blank one', () => {
    expect(sessionView(undefined, false, { preparing: true, seeded: true }).cancellable).toBe(true);
  });
});
