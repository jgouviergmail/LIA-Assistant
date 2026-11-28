'use client';

import { createContext, useCallback, useContext, type ReactNode } from 'react';

/**
 * The Theatre keys a feature built on the Theatre's components may word its own way: the
 * lifecycle acts, what a session cost, its notes, its history and its deletion.
 */
export type TheatreWord =
  | 'theatre.start'
  | 'theatre.resume'
  | 'theatre.pause'
  | 'theatre.stop'
  | 'theatre.close'
  | 'theatre.costs.title'
  | 'theatre.notes_hint'
  | 'theatre.history_empty'
  | 'theatre.history_hint'
  | 'theatre.open_repetition'
  | 'theatre.by_exercise'
  | 'theatre.duplicate'
  | 'theatre.duplicate_named'
  | 'theatre.delete_notice'
  | 'theatre.bulk_delete_notice';

/** A feature's wording of some Theatre keys; every other key stays the Theatre's. */
export type TheatreWords = Readonly<Partial<Record<TheatreWord, string>>>;

const WordsContext = createContext<TheatreWords>({});

/**
 * Lets a feature hosting the Theatre's components (the Language Quarter) say « session » where
 * the Theatre says « rehearsal »: one door for every shared component, never a prop per screen.
 */
export function TrainingWords({ words, children }: { words: TheatreWords; children: ReactNode }) {
  return <WordsContext.Provider value={words}>{children}</WordsContext.Provider>;
}

/** The translation key of a Theatre word, as the hosting feature words it. */
export function useTrainingWord(): (word: TheatreWord) => string {
  const words = useContext(WordsContext);
  return useCallback((word: TheatreWord) => words[word] ?? word, [words]);
}
