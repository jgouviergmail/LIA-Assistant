/**
 * A language session's preparation, as the API stores it (ADR-396): the profile carries the
 * session; the Theatre's own fields keep the empty defaults the API requires of a language
 * session; the title and the goal are the words the history shows, held to their bounds.
 */
import { fitText } from '@/lib/fit-text';
import { EMPTY_TRAINING_PREPARATION } from '@/lib/training-preparation';
import type { CatalogueChoice } from '@/components/language-quarter/LanguageCatalogue';
import type {
  CefrLevel,
  CorrectionMode,
  CustomSituation,
  ImmersionProfile,
  LanguageCatalog,
  LanguageLearner,
  ReviewTarget,
} from '@/types/language';
import type { TrainingAttempt, TrainingPreparation } from '@/types/training';

/** What the person chose to practise. */
export type ActivityChoice =
  | { activity: 'situation'; situation: string }
  | { activity: 'custom'; custom: CustomSituation }
  | { activity: 'encounter'; npc: string }
  | { activity: 'review'; targets: ReviewTarget[] }
  | { activity: 'drill'; focus: string; targets: ReviewTarget[] };

/** How the session is held, chosen at preparation. */
export interface SessionSettings {
  level: CefrLevel;
  corrections: CorrectionMode;
}

/** The frozen profile of a session: the learner's language, the person's choice, nothing else. */
export function immersionFor(
  learner: LanguageLearner,
  choice: ActivityChoice,
  settings: SessionSettings
): ImmersionProfile {
  return {
    language: learner.language,
    variant: learner.variant,
    level: settings.level,
    explanation: learner.explanation_language,
    activity: choice.activity,
    situation: choice.activity === 'situation' ? choice.situation : null,
    custom: choice.activity === 'custom' ? choice.custom : null,
    npc: choice.activity === 'encounter' ? choice.npc : null,
    corrections: settings.corrections,
    review_targets:
      choice.activity === 'review' || choice.activity === 'drill' ? choice.targets : [],
    focus: choice.activity === 'drill' ? choice.focus : '',
    goals: learner.goals,
  };
}

/** A preparation the API accepts for a language session. */
export function languagePreparation(
  fields: {
    title: string;
    goal: string;
    opener: TrainingPreparation['opener'];
    immersion: ImmersionProfile;
  },
  bounds: { title_chars: number; goal_chars: number }
): TrainingPreparation {
  return {
    ...EMPTY_TRAINING_PREPARATION,
    title: fitText(fields.title.trim(), bounds.title_chars),
    goal: fitText(fields.goal.trim(), bounds.goal_chars),
    opener: fields.opener,
    immersion: fields.immersion,
  };
}

/*
 * A session's preparation opened again in its form (owner request 2026-11-24): to change it before
 * the session starts, or to prepare a new session with its settings, a little changed or not,
 * without typing anything again.
 *
 * The form opens on the session's own choice and settings: its situation of the catalogue (or the
 * person's own situation, the character, the exercise set's focus, the words it brings back), its
 * level, how it is corrected, in writing or aloud, who opens. The language profile (variant,
 * explanation language, goals) stays the learner's, as at every preparation.
 */

/** What a form opens with, taken from a session as it was prepared. */
export interface PreparationDraft {
  level: CefrLevel;
  corrections: CorrectionMode;
  modality: 'written' | 'live';
  opener: TrainingPreparation['opener'];
  custom: CustomSituation | null;
  npc: string | null;
  focus: string;
  targets: ReviewTarget[];
}

/** A form opened on a session: the session it edits before its start, or none for a new one. */
export interface PreparedForm {
  choice: CatalogueChoice;
  draft: PreparationDraft;
  /** The session edited; null when the form prepares a new session from its settings. */
  editing: string | null;
  /** Whether the edited session already holds a paid card or exercise set. */
  prepared: boolean;
  /** The session the settings come from: it keys the form. */
  from: string;
}

/** The catalogue's entry for a profile; null for a situation the catalogue no longer holds. */
function choiceOf(profile: ImmersionProfile, catalog: LanguageCatalog): CatalogueChoice | null {
  switch (profile.activity) {
    case 'situation': {
      for (const venue of catalog.venues) {
        const situation = venue.situations.find(entry => entry.id === profile.situation);
        if (situation) return { activity: 'situation', situation, venue: venue.id };
      }
      return null;
    }
    case 'encounter':
      return { activity: 'encounter', npc: profile.npc ?? undefined };
    default:
      return { activity: profile.activity };
  }
}

/**
 * The form a session opens again in.
 *
 * @param attempt - The session.
 * @param catalog - The catalogue, to find a situation's place.
 * @param options - Whether the form edits the session (else it prepares a new one), and whether
 *   a voice session can open: a new session keeps the voice only where it can still open; an
 *   edited one keeps its own mode, which the form shows.
 * @returns The form, or null for a session with no profile or a situation the catalogue lost.
 */
export function preparedForm(
  attempt: Pick<TrainingAttempt, 'id' | 'preparation' | 'modality' | 'card' | 'drill'>,
  catalog: LanguageCatalog,
  options: { edit: boolean; liveAvailable: boolean }
): PreparedForm | null {
  const profile = attempt.preparation.immersion;
  if (!profile) return null;
  const choice = choiceOf(profile, catalog);
  if (!choice) return null;
  const spoken = attempt.modality === 'live' && (options.edit || options.liveAvailable);
  return {
    choice,
    draft: {
      level: profile.level,
      corrections: profile.corrections,
      modality: spoken ? 'live' : 'written',
      opener: attempt.preparation.opener,
      custom: profile.custom,
      npc: profile.npc,
      focus: profile.focus,
      targets: profile.review_targets,
    },
    editing: options.edit ? attempt.id : null,
    prepared: options.edit && Boolean(attempt.card || attempt.drill),
    from: attempt.id,
  };
}
