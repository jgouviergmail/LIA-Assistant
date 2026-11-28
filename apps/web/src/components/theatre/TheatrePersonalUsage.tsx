'use client';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatEuro, formatNumber } from '@/lib/format';
import { formatClock } from '@/lib/live/meter-view';
import type { TrainingPersonalUsage } from '@/lib/live/training-usage';

/** The same indicative figures in practice, retained selections and history. */
export function TheatrePersonalUsage({
  rows,
  lng,
  compact = false,
}: {
  rows: readonly TrainingPersonalUsage[];
  lng: Language;
  compact?: boolean;
}) {
  const { t } = useTranslation(lng);
  const known = rows.filter(row => row.euros !== null);
  const tokensKnown = rows.length > 0 && rows.every(row => row.tokens !== null);
  return (
    <div className="space-y-1 text-xs text-muted-foreground" data-testid="training-live-usage">
      <p className="font-medium">{t('theatre.live.personal_title')}</p>
      {!compact && <p>{t('theatre.live.personal_hint')}</p>}
      {rows.length > 0 ? (
        <>
          <p className="tabular-nums">
            {tokensKnown
              ? t('theatre.costs.tokens', {
                  value: formatNumber(
                    rows.reduce((sum, row) => sum + (row.tokens ?? 0), 0),
                    lng
                  ),
                })
              : t('theatre.live.personal_unreported')}
            {' · '}
            {formatClock(Math.floor(rows.reduce((sum, row) => sum + row.seconds, 0)))}
            {' · '}
            {known.length > 0
              ? formatEuro(
                  known.reduce((sum, row) => sum + (row.euros ?? 0), 0),
                  6,
                  lng
                )
              : t('live.meter.cost_unavailable')}
          </p>
          {(known.length < rows.length || rows.some(row => row.partial)) && (
            <p>{t('theatre.live.personal_partial')}</p>
          )}
          {rows.some(row => row.finalized === false) && (
            <p>{t('theatre.live.personal_unfinished')}</p>
          )}
        </>
      ) : (
        <p>{t('theatre.live.personal_empty')}</p>
      )}
    </div>
  );
}
