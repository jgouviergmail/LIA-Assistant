'use client';

import { formatEuro, formatNumber } from '@/lib/format';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import type { TrainingUsage } from '@/types/training';
import { savedPersonalUsage } from '@/lib/live/training-usage';
import { TheatrePersonalUsage } from './TheatrePersonalUsage';

/**
 * One repetition's native recorded amount; cache tokens already belong to its input.
 *
 * A history row states the figures alone (`compact`): among many rows the title
 * repeated on each is noise for the eye, so it stays for the ear only. The
 * figures and the reserves about them are always printed.
 */
export function TheatreUsage({
  usage,
  lng,
  compact = false,
  showPersonal = true,
}: {
  usage: TrainingUsage;
  lng: Language;
  compact?: boolean;
  showPersonal?: boolean;
}) {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const unresolved = usage.pending_runs > 0 || usage.unavailable_runs > 0;
  const showAmount = usage.recorded_runs > 0 || !unresolved;
  return (
    <div className="space-y-1 text-xs text-muted-foreground">
      <p className={compact ? 'sr-only' : 'font-medium'}>{t(say('theatre.costs.title'))}</p>
      {showAmount && (
        <p className="tabular-nums">
          <span>
            {t('theatre.costs.tokens', {
              value: formatNumber(usage.prompt_tokens + usage.completion_tokens, lng),
            })}
          </span>
          {' · '}
          <span>{formatEuro(Number(usage.cost_eur), 6, lng)}</span>
        </p>
      )}
      {usage.unavailable_runs > 0 && <p>{t('theatre.costs.incomplete')}</p>}
      {usage.pending_runs > 0 && <p>{t('theatre.costs.pending')}</p>}
      {showPersonal && !!usage.personal_live?.length && (
        <TheatrePersonalUsage
          rows={usage.personal_live.map(savedPersonalUsage)}
          lng={lng}
          compact={compact}
        />
      )}
    </div>
  );
}
