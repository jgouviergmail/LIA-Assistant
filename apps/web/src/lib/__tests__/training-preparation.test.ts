import { describe, expect, it } from 'vitest';

import { EMPTY_TRAINING_PREPARATION, preparationFromAttempt } from '../training-preparation';
import type { TrainingAttempt } from '@/types/training';

type Finished = Pick<TrainingAttempt, 'preparation' | 'source' | 'modality'>;

function finished(overrides: Partial<Finished> = {}): Finished {
  return {
    preparation: {
      ...EMPTY_TRAINING_PREPARATION,
      title: 'Refuse the extra shift',
      goal: 'Say no without apologising',
      context: 'Third request this month',
      scenario: 'custom',
      situation: 'My manager asks on Friday evening',
      opener: 'actor',
      resistance: 'firm',
      documents: [{ name: 'planning.txt', text: 'Week 47 is full.' }],
      research_before: true,
      exchange_language: 'en',
    },
    source: null,
    modality: 'live',
    ...overrides,
  };
}

describe('a finished rehearsal duplicated as a new exercise', () => {
  it('keeps every setting and inherits nothing', () => {
    const source = finished();
    const seed = preparationFromAttempt(source, true);

    expect(seed.preparation).toEqual(source.preparation);
    expect(seed.modality).toBe('live');
    // A new exercise: no passage to resume from, no retained goal to continue.
    expect(seed.checkpoint_id).toBeNull();
    expect(seed.saved_goal).toBeUndefined();
  });

  it('hands the editor its own documents list, never the finished rehearsal own', () => {
    const source = finished();
    const seed = preparationFromAttempt(source, true);

    expect(seed.preparation.documents).not.toBe(source.preparation.documents);
    expect(seed.preparation.documents).toEqual(source.preparation.documents);
  });

  it('opens in writing when the voice can no longer be offered', () => {
    expect(preparationFromAttempt(finished(), false).modality).toBe('written');
    expect(preparationFromAttempt(finished({ modality: 'written' }), false).modality).toBe(
      'written'
    );
  });
});
