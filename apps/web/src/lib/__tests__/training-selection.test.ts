import { describe, expect, it } from 'vitest';
import { theatreAttempt } from '../../../e2e/fixtures/training';
import {
  selectedWords,
  selectionFromAttempt,
  selectionFromSaved,
  selectionIsValid,
} from '../training-selection';
import { preparationFromSavedGoal } from '../training-preparation';
import type { TrainingSavedOutcome } from '@/types/training';

const attempt = theatreAttempt({
  notes: 'My own notes',
  feedback: [
    {
      execution_id: 'feedback',
      created_at: '2026-11-17T12:00:00Z',
      evidence_ids: ['words'],
      evidence_revision: 2,
      policy_version: 'v1',
      slot: 'theatre_feedback',
      feedback: {
        overall_assessment: 'Clear limit; make the next step precise.',
        observations: [
          {
            evidence_id: 'words',
            quote: 'Friday is already full.',
            criterion: 'boundary',
            comment: 'A clear limit.',
          },
        ],
        alternative: 'I can help on Monday.',
        next_goal: 'Name one available date.',
      },
    },
  ],
});

describe('explicit retained selection', () => {
  it('starts with no words selected, including the global assessment', () => {
    const draft = selectionFromAttempt(attempt, 12);
    expect(selectionIsValid(draft)).toBe(false);
    expect(selectedWords(draft)).toEqual({
      observations: [],
      overall_assessment: '',
      wording: '',
      next_goal: '',
      notes: '',
    });
    draft.words.overall_assessment.selected = true;
    draft.words.overall_assessment.text = ' My edited overall assessment. ';
    expect(selectionIsValid(draft)).toBe(true);
    expect(selectedWords(draft)).toEqual({
      observations: [],
      overall_assessment: 'My edited overall assessment.',
      wording: '',
      next_goal: '',
      notes: '',
    });
  });

  it('keeps comments without quotes by default and refuses invented selected quotations', () => {
    const draft = selectionFromAttempt(attempt, 12);
    draft.observations[0].selected = true;
    expect(selectedWords(draft).observations).toEqual([
      { index: 0, comment: 'A clear limit.', quote: null },
    ]);
    draft.observations[0].keepQuote = true;
    draft.observations[0].quote = 'Friday';
    expect(selectionIsValid(draft)).toBe(true);
    draft.observations[0].quote = 'Sunday';
    expect(selectionIsValid(draft)).toBe(false);
  });

  it('reads legacy feedback without inventing a global assessment', () => {
    const legacy = structuredClone(attempt);
    delete legacy.feedback[0].feedback.overall_assessment;
    expect(selectionFromAttempt(legacy, 12).words.overall_assessment).toEqual({
      selected: false,
      text: '',
    });
  });

  it('continues only the saved goal with fresh preparation and no source documents or dialogue', () => {
    const saved: TrainingSavedOutcome = {
      id: 'saved',
      revision: 3,
      exercise_id: attempt.exercise_id,
      origin_attempt_ref: attempt.id,
      origin_created_at: attempt.created_at,
      origin_modality: 'written',
      created_at: attempt.created_at,
      updated_at: attempt.created_at,
      content: {
        title: 'My selection',
        observations: [],
        overall_assessment: 'Assessment',
        wording: 'Wording',
        next_goal: 'Next goal',
        notes: 'Notes',
      },
      usage: attempt.usage,
    };
    const edit = selectionFromSaved(saved);
    expect(selectedWords(edit).overall_assessment).toBe('Assessment');
    const seed = preparationFromSavedGoal(saved);
    expect(seed).toMatchObject({
      saved_goal: { id: saved.id, revision: 3 },
      preparation: {
        title: 'My selection',
        goal: 'Next goal',
        context: '',
        documents: [],
        research_before: false,
        research_during: false,
      },
    });
  });
});
