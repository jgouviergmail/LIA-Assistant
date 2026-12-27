'use client';

/**
 * The words of the tour, set for the page.
 *
 * The six files hold plain text, so that anybody can edit a sentence. What a
 * page owes a sentence is added here, once: in French a sign stays with the
 * word it follows, an hour and a temperature stay in one piece (the guide's own
 * rule, `lib/user-guide/typography.ts`), and an apostrophe between two letters
 * is drawn as the typographic one — whatever the file it came from, so that a
 * sentence of the tour and a label of the application read alike beside each
 * other.
 */
import { useCallback } from 'react';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslationOptions } from '@/i18n/types';
import { typeset } from '@/lib/user-guide/typography';

import { useTour } from './tour-context';

/** An apostrophe is one between two letters; a quote or a measure is not. */
const APOSTROPHE = /(\p{L})'(?=\p{L})/gu;

/**
 * @param lng - The language being read.
 * @param text - A sentence as the translation files hold it.
 * @returns The sentence as the page draws it.
 */
export function polish(lng: Language, text: string): string {
  return typeset(lng, text).replace(APOSTROPHE, '$1’');
}

export interface TourText {
  /** The application's translator, for a name or a label drawn as the application draws it. */
  t: ReturnType<typeof useTranslation>['t'];
  /** A sentence of the tour, set for the page. */
  say: (key: string, options?: TextTranslationOptions) => string;
}

/** The translator of the step being drawn, in the tour's language. */
export function useTourText(): TourText {
  const { lng } = useTour();
  const { t } = useTranslation(lng);
  const say = useCallback(
    (key: string, options?: TextTranslationOptions) =>
      polish(lng, options === undefined ? t(key) : t(key, options)),
    [lng, t]
  );
  return { t, say };
}
