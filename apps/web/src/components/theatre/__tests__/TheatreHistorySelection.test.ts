import { describe, expect, it } from 'vitest';
import { theatreEraseItem } from '../TheatreHistorySelection';
import type { TrainingWorkspace } from '@/types/training';

type Entry = TrainingWorkspace['history'][number];

function entry(overrides: Partial<Entry> = {}): Entry {
  return {
    id: 'rehearsal',
    revision: 3,
    usage: {
      recorded_runs: 0,
      pending_runs: 0,
      unavailable_runs: 0,
      prompt_tokens: 0,
      completion_tokens: 0,
      cached_tokens: 0,
      cost_eur: '0',
    },
    exercise_id: 'exercise',
    phase: 'closed',
    created_at: '2026-11-18T10:00:00Z',
    title: 'Protect Friday',
    kind: 'attempt',
    saved_outcome_id: null,
    saved_revision: null,
    expires_at: null,
    ...overrides,
  };
}

describe('theatreEraseItem — what deleting one history entry asks of the server', () => {
  it('deletes a rehearsal at the revision seen, never its saved selection with it', () => {
    expect(theatreEraseItem(entry({ saved_outcome_id: 'kept', saved_revision: 2 }))).toEqual([
      { kind: 'attempt', id: 'rehearsal', revision: 3 },
    ]);
  });

  it('deletes a saved selection alone by its own id and revision', () => {
    expect(
      theatreEraseItem(entry({ kind: 'saved', saved_outcome_id: 'kept', saved_revision: 2 }))
    ).toEqual([{ kind: 'saved', id: 'kept', revision: 2 }]);
  });

  it('asks nothing for a saved entry that names no selection', () => {
    expect(theatreEraseItem(entry({ kind: 'saved' }))).toEqual([]);
  });
});
