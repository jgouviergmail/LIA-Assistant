import { describe, expect, it } from 'vitest';

import type { LanguageCatalog, LanguageLearner } from '@/types/language';
import type { TrainingWorkspace } from '@/types/training';
import { currentLearner, editedLearner, workspaceView, type Setup } from '../workspace';

function learner(language: LanguageLearner['language'], revision = 1): LanguageLearner {
  return {
    language,
    level: 'B1',
    explanation_language: 'fr',
    variant: language,
    goals: '',
    revision,
    created_at: '2026-11-19T10:00:00Z',
    practised_at: null,
  };
}

const CATALOG: LanguageCatalog = {
  languages: ['it', 'es'],
  levels: ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'],
  variants: {
    fr: ['fr-FR'],
    en: ['en-GB'],
    es: ['es-ES'],
    de: ['de-DE'],
    it: ['it-IT'],
    'zh-CN': ['zh-CN'],
  },
  venues: [],
  residents: [],
};

// The view only checks the workspace was read; its content is the space's business.
const WORKSPACE = { can_create: true } satisfies Partial<TrainingWorkspace>;

function state(overrides: Partial<Parameters<typeof workspaceView>[0]> = {}) {
  const learners = [learner('it'), learner('es')];
  return {
    people: { learners, goals_chars: 600 },
    catalog: CATALOG,
    workspace: WORKSPACE,
    learner: learners[0],
    failed: false,
    setup: null,
    ...overrides,
  };
}

describe('the learner shown', () => {
  it('is the one chosen, else the first, and none before any is learned', () => {
    const learners = [learner('it'), learner('es')];

    expect(currentLearner(learners, 'es')?.language).toBe('es');
    expect(currentLearner(learners, 'de')?.language).toBe('it');
    expect(currentLearner([], 'it')).toBeNull();
    expect(currentLearner(undefined, null)).toBeNull();
  });
});

describe('the profile a form changes', () => {
  it('is read from the list as it stands now, and is gone once removed', () => {
    const setup: Setup = { mode: 'edit', language: 'it' };

    expect(editedLearner([learner('it', 5)], setup)?.revision).toBe(5);
    expect(editedLearner([learner('es')], setup)).toBeUndefined();
    expect(editedLearner([learner('it')], { mode: 'add' })).toBeUndefined();
  });
});

describe('what the quarter shows', () => {
  it('waits for the profiles and the catalogue, and says a failed read instead', () => {
    expect(workspaceView(state({ people: undefined })).kind).toBe('loading');
    expect(workspaceView(state({ catalog: undefined })).kind).toBe('loading');
    expect(workspaceView(state({ people: undefined, failed: true })).kind).toBe('unavailable');
  });

  it('opens the profile form at first use, whatever the workspace', () => {
    const first = workspaceView(
      state({ people: { learners: [], goals_chars: 600 }, learner: null, workspace: undefined })
    );

    expect(first.kind).toBe('setup');
  });

  it('opens it to add a language or change one that still exists', () => {
    expect(workspaceView(state({ setup: { mode: 'add' } })).kind).toBe('setup');
    expect(workspaceView(state({ setup: { mode: 'edit', language: 'es' } })).kind).toBe('setup');
    expect(workspaceView(state({ setup: { mode: 'edit', language: 'de' } })).kind).toBe('space');
  });

  it('shows the learner space once the workspace is read, with what it reads', () => {
    expect(workspaceView(state({ workspace: undefined })).kind).toBe('loading');

    const view = workspaceView(state());
    expect(view).toEqual(
      expect.objectContaining({
        kind: 'space',
        learner: expect.objectContaining({ language: 'it' }),
      })
    );
  });
});
