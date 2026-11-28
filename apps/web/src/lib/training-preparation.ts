import { languageNames } from '@/i18n/settings';
import type {
  TheatrePreparationSeed,
  TrainingAttempt,
  TrainingExchangeLanguage,
  TrainingPreparation,
  TrainingSavedOutcome,
} from '@/types/training';

/** A fresh exercise contains no inherited dialogue, documents, source or research consent. */
export const EMPTY_TRAINING_PREPARATION: TrainingPreparation = {
  title: '',
  goal: '',
  context: '',
  scenario: 'boundary',
  situation: '',
  opener: 'person',
  resistance: 'balanced',
  documents: [],
  research_before: false,
  research_during: false,
  exchange_language: null,
};

/**
 * The languages the counterpart may speak, as the API names them (its six
 * canonical codes — Chinese is `zh-CN` there, `zh` in this application's URLs).
 */
export const EXCHANGE_LANGUAGES: readonly TrainingExchangeLanguage[] = [
  'fr',
  'en',
  'es',
  'de',
  'it',
  'zh-CN',
];

const EXCHANGE_LANGUAGE_NAMES: Record<TrainingExchangeLanguage, string> = {
  fr: languageNames.fr.native,
  en: languageNames.en.native,
  es: languageNames.es.native,
  de: languageNames.de.native,
  it: languageNames.it.native,
  'zh-CN': languageNames.zh.native,
};

/** A language under its own name (« Français », « English »…), whatever the reader's. */
export function exchangeLanguageName(code: TrainingExchangeLanguage): string {
  return EXCHANGE_LANGUAGE_NAMES[code];
}

/**
 * A finished rehearsal run again as a NEW exercise: the same settings, nothing
 * inherited (no passage to resume from, no retained goal), every field editable
 * before the start. The voice mode is kept only where it can still open.
 */
export function preparationFromAttempt(
  attempt: Pick<TrainingAttempt, 'preparation' | 'source' | 'modality'>,
  liveAvailable: boolean
): TheatrePreparationSeed {
  return {
    preparation: { ...attempt.preparation, documents: [...attempt.preparation.documents] },
    source: attempt.source,
    checkpoint_id: null,
    modality: attempt.modality === 'live' && !liveAvailable ? 'written' : attempt.modality,
  };
}

export function preparationFromSavedGoal(saved: TrainingSavedOutcome): TheatrePreparationSeed {
  return {
    preparation: {
      ...EMPTY_TRAINING_PREPARATION,
      title: saved.content.title,
      goal: saved.content.next_goal,
      documents: [],
    },
    source: null,
    checkpoint_id: null,
    modality: 'written',
    saved_goal: { id: saved.id, revision: saved.revision },
  };
}
