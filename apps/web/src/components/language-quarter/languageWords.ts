import type { TheatreWords } from '@/components/theatre/TrainingWords';

/**
 * How the Language Quarter words the Theatre's shared components: a conversation starts, pauses
 * and ends; a session (never a rehearsal) has its usage, its notes, its history and its deletion,
 * after which the notebook keeps its words.
 */
export const LANGUAGE_WORDS: TheatreWords = {
  'theatre.start': 'languageQuarter.controls.start',
  'theatre.resume': 'languageQuarter.controls.resume',
  'theatre.pause': 'languageQuarter.controls.pause',
  'theatre.stop': 'languageQuarter.controls.stop',
  'theatre.costs.title': 'languageQuarter.words.usage',
  'theatre.notes_hint': 'languageQuarter.words.notesHint',
  'theatre.history_empty': 'languageQuarter.words.historyEmpty',
  'theatre.history_hint': 'languageQuarter.words.historyHint',
  'theatre.open_repetition': 'languageQuarter.words.open',
  'theatre.by_exercise': 'languageQuarter.words.bySituation',
  'theatre.duplicate': 'languageQuarter.session.again',
  'theatre.duplicate_named': 'languageQuarter.words.againNamed',
  'theatre.delete_notice': 'languageQuarter.words.deleteNotice',
  'theatre.bulk_delete_notice': 'languageQuarter.words.bulkDeleteNotice',
};

/**
 * An exercise set is no conversation: it starts and ends as exercises, and its notes have no
 * partner to be kept from; every other word stays the quarter's, the nested wording replacing
 * the quarter's whole.
 */
export const DRILL_WORDS: TheatreWords = {
  ...LANGUAGE_WORDS,
  'theatre.start': 'languageQuarter.controls.startDrill',
  'theatre.stop': 'languageQuarter.controls.stopDrill',
  'theatre.notes_hint': 'languageQuarter.words.drillNotesHint',
};
