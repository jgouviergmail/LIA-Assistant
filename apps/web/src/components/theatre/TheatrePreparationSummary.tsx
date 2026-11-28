'use client';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { exchangeLanguageName } from '@/lib/training-preparation';
import type { TrainingAttempt } from '@/types/training';

/**
 * What was prepared, restated beside the rehearsal.
 *
 * Once the form is closed its choices were out of sight: the person had to
 * reopen the editor to recall the resistance they picked or who speaks first.
 * The terms are the form's own labels, so a choice reads the same in both places.
 */
export function TheatrePreparationSummary({
  attempt,
  lng,
}: {
  attempt: Pick<TrainingAttempt, 'preparation' | 'modality'>;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const preparation = attempt.preparation;
  const custom = preparation.scenario === 'custom';
  const choices = [
    ...(custom
      ? []
      : [
          {
            term: t('theatre.scenario'),
            value: t(`theatre.scenarios.${preparation.scenario}`),
          },
        ]),
    {
      term: t('theatre.resistance'),
      value: t(`theatre.resistances.${preparation.resistance}`),
    },
    { term: t('theatre.opener'), value: t(`theatre.openers.${preparation.opener}`) },
    {
      term: t('theatre.modality'),
      value: t(attempt.modality === 'live' ? 'theatre.live.title' : 'theatre.written'),
    },
    // Said only when the exchanges are held in another language than the person's.
    ...(preparation.exchange_language
      ? [
          {
            term: t('theatre.exchange_language'),
            value: exchangeLanguageName(preparation.exchange_language),
          },
        ]
      : []),
  ];
  // Every group is a direct child of the list: a wrapper between the two would
  // leave the terms outside any list for a screen reader.
  return (
    <dl className="flex flex-wrap gap-2">
      {choices.map(choice => (
        <div
          key={choice.term}
          className="flex max-w-full flex-wrap items-baseline gap-x-1.5 rounded-lg border bg-background px-3 py-1.5 text-xs"
        >
          <dt className="text-muted-foreground">{choice.term}</dt>
          <dd className="break-words font-semibold">{choice.value}</dd>
        </div>
      ))}
      {custom && preparation.situation && (
        <div className="basis-full space-y-1 pt-1">
          <dt className="text-xs text-muted-foreground">{t('theatre.situation')}</dt>
          <dd className="max-w-reading whitespace-pre-wrap break-words text-sm leading-relaxed">
            {preparation.situation}
          </dd>
        </div>
      )}
    </dl>
  );
}
