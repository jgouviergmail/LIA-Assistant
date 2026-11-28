/**
 * What Theatre's practice tab opens on (owner rule 2026-11-18): with no rehearsal
 * opened it opens on a blank exercise wherever one may be created, and the
 * header's creation action is locked while a form is open or a Live rehearsal is
 * unfinished.
 */
import { describe, expect, it } from 'vitest';
import { practiceView } from '../TheatreWorkspace';
import type { TrainingLiveStatus } from '@/types/training';

const live: TrainingLiveStatus = {
  session_id: 'session',
  attempt_id: 'attempt',
  generation: 1,
  phase: 'running',
  revoked: false,
  closed_at: null,
};
const idle = { savedId: null, selected: null, preparing: false, editing: false };
const open = { can_create: true, unfinished_live: null };

describe('practiceView', () => {
  it('opens on a blank exercise when nothing is opened, the header locked meanwhile', () => {
    expect(practiceView(open, idle)).toEqual({ blank: true, createLocked: true });
  });

  it.each([
    ['a rehearsal is opened', { ...idle, selected: 'attempt' }],
    ['a kept selection is read', { ...idle, savedId: 'kept' }],
  ])('shows what was opened when %s, the header free', (_, state) => {
    expect(practiceView(open, state)).toEqual({ blank: false, createLocked: false });
  });

  it.each([
    ['a seeded exercise is prepared', { ...idle, selected: 'attempt', preparing: true }],
    ['an exercise is edited', { ...idle, selected: 'attempt', editing: true }],
  ])('locks the header while %s', (_, state) => {
    expect(practiceView(open, state).createLocked).toBe(true);
  });

  it('opens no form where none may be created', () => {
    expect(practiceView({ can_create: false, unfinished_live: null }, idle)).toEqual({
      blank: false,
      createLocked: false,
    });
    expect(practiceView(undefined, idle)).toEqual({ blank: false, createLocked: false });
  });

  it('opens no form while a Live rehearsal is unfinished, the header locked', () => {
    expect(practiceView({ can_create: true, unfinished_live: live }, idle)).toEqual({
      blank: false,
      createLocked: true,
    });
  });
});
