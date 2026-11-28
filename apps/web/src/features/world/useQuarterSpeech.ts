'use client';
/**
 * What the language quarter says in the World (ADR-396): its signs, its people's names and their
 * greetings, in the language the person practises — the one the language workspace shows, chosen
 * there or in the World — else in the interface's own. Read from the server's cast; nothing is
 * written but the language chosen, kept with the dashboard's language draft.
 */
import { useMemo } from 'react';
import {
  useDraftLanguage,
  useLanguageDraftIfAny,
} from '@/components/language-quarter/LanguageDraftProvider';
import { useLanguageLearners, useQuarter } from '@/hooks/useLanguageLearning';
import type { Language } from '@/i18n/settings';
import { currentLearner } from '@/lib/language-quarter/workspace';
import type { QuarterView } from '@/types/language';
import type { PracticeLanguage } from '@/types/training';
import type { TextTranslator } from '@/i18n/types';
import { isResident, type FolkId, type FolkWords, type QuarterSpeech } from './quarter-folk';

/** The practised language an interface language stands for: the same one, Chinese as Mandarin. */
export function practiceLanguageOf(lng: Language): PracticeLanguage {
  return lng === 'zh' ? 'zh-CN' : lng;
}

/** The server's cast as the World reads it: a sign per venue, words per character. */
export function quarterSpeechOf(view: QuarterView): QuarterSpeech {
  const people: Partial<Record<FolkId, FolkWords>> = {};
  for (const venue of view.venues)
    people[`keeper.${venue.id}`] = { name: venue.keeper.name, greeting: venue.keeper.greeting };
  for (const resident of view.residents)
    people[`resident.${resident.role}`] = { name: resident.name, greeting: resident.greeting };
  return {
    language: view.language,
    signs: Object.fromEntries(view.venues.map(venue => [venue.id, venue.sign])),
    people,
  };
}

/**
 * What the World offers beside a character of the quarter: a conversation with them, by the name
 * the quarter gives them; before it has words, what a resident does (a keeper, its venue).
 */
export function talkLabel(id: FolkId, speech: QuarterSpeech | null, t: TextTranslator): string {
  const name = speech?.people[id]?.name;
  if (name) return t('world.quarter_folk.talk', { name });
  return isResident(id)
    ? t('languageQuarter.residents.' + id.slice('resident.'.length))
    : t('languageQuarter.venues.' + id.slice('keeper.'.length));
}

/** Which language the quarter speaks, among those the person learns, and how to change it. */
export interface QuarterLanguageChoice {
  readonly language: PracticeLanguage;
  /** The regional variant its voice reads with: the person's own where they learn it. */
  readonly variant: string;
  /** Every language the person learns: the quarter may speak any of them. */
  readonly languages: readonly PracticeLanguage[];
  choose(language: PracticeLanguage): void;
}

export function useQuarterSpeech(lng: Language): {
  speech: QuarterSpeech | null;
  choice: QuarterLanguageChoice;
} {
  const draft = useLanguageDraftIfAny();
  const chosen = useDraftLanguage(draft);
  const learners = useLanguageLearners().learners.data?.learners;
  const learner = currentLearner(learners, chosen);
  const language = learner?.language ?? practiceLanguageOf(lng);
  const variant = learner?.variant || language;
  const view = useQuarter(language).data;
  // Only the answer for the language asked speaks: a late one for another never does.
  const speech = useMemo(
    () => (view?.language === language ? quarterSpeechOf(view) : null),
    [view, language]
  );
  const languages = useMemo(() => learners?.map(item => item.language) ?? [], [learners]);
  const choice = useMemo<QuarterLanguageChoice>(
    () => ({
      language,
      variant,
      languages,
      choose: next => draft?.update({ language: next }),
    }),
    [language, variant, languages, draft]
  );
  return { speech, choice };
}
