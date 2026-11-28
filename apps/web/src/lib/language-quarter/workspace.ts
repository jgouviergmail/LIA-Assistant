/**
 * What the Language Quarter shows, decided from what it has read (ADR-396): the profile form at
 * first use and while a language is added or changed, the learner's space once everything it
 * reads is in, a skeleton during a first read, and the failure alone when a read failed.
 */
import type { LanguageCatalog, LanguageLearner, LanguageLearners } from '@/types/language';
import type { PracticeLanguage } from '@/types/training';

/** The profile form the person opened, if any. */
export type Setup = { mode: 'add' } | { mode: 'edit'; language: PracticeLanguage } | null;

/** The screen to show, carrying what it reads once it was read. */
export type WorkspaceView<W> =
  | { kind: 'loading' | 'unavailable' }
  | { kind: 'setup'; people: LanguageLearners; catalog: LanguageCatalog }
  | {
      kind: 'space';
      people: LanguageLearners;
      catalog: LanguageCatalog;
      workspace: W;
      learner: LanguageLearner;
    };

/**
 * The learner shown: the one chosen, else the first; none before the person learns any.
 *
 * @param learners - Every profile, once read.
 * @param chosen - The language the person last chose.
 * @returns The profile to show, or null.
 */
export function currentLearner(
  learners: LanguageLearner[] | undefined,
  chosen: PracticeLanguage | null
): LanguageLearner | null {
  if (!learners?.length) return null;
  return learners.find(learner => learner.language === chosen) ?? learners[0];
}

/**
 * The profile a settings form changes, read from the list as it stands now (its revision
 * included); none once it was removed, here or elsewhere.
 *
 * @param learners - Every profile.
 * @param setup - The form opened.
 * @returns The profile, or undefined.
 */
export function editedLearner(
  learners: LanguageLearner[],
  setup: Setup
): LanguageLearner | undefined {
  if (setup?.mode !== 'edit') return undefined;
  return learners.find(learner => learner.language === setup.language);
}

function formOpen(setup: Setup, learners: LanguageLearner[]): boolean {
  if (!setup) return false;
  return setup.mode === 'add' || editedLearner(learners, setup) !== undefined;
}

/**
 * The screen to show.
 *
 * @param state - What was read (the profiles with their bounds), whether a read failed, and the
 *   form opened.
 * @returns The view, with the reads it renders.
 */
export function workspaceView<W>(state: {
  people: LanguageLearners | undefined;
  catalog: LanguageCatalog | undefined;
  workspace: W | undefined;
  learner: LanguageLearner | null;
  failed: boolean;
  setup: Setup;
}): WorkspaceView<W> {
  const { people, catalog, workspace, learner } = state;
  const waiting: WorkspaceView<W> = { kind: state.failed ? 'unavailable' : 'loading' };
  if (!people || !catalog) return waiting;
  if (!learner || formOpen(state.setup, people.learners)) return { kind: 'setup', people, catalog };
  if (workspace === undefined) return waiting;
  return { kind: 'space', people, catalog, workspace, learner };
}
