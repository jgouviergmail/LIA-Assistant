'use client';

import { Clock, Timer } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatFocusDuration } from '@/lib/focus/clock';
import type { FocusDuration as Duration } from '@/types/focus';

/**
 * The same labelled measurements in history, an unfinished recap and a kept copy.
 *
 * A record read on its own frames them as a panel; a history row, read among
 * many, states them on one line (`compact`), each term on its value's
 * baseline. The terms and values are the same.
 */
export function FocusDuration({
  duration,
  plannedSeconds,
  lng,
  compact = false,
}: {
  duration: Duration | null;
  plannedSeconds?: number;
  lng: Language;
  compact?: boolean;
}) {
  const { t } = useTranslation(lng);
  const planned = duration?.planned_seconds ?? plannedSeconds;
  // A smaller term centred on a larger value floats above its line: in a row the
  // pair shares the text's baseline, and the icon (which has none) centres on
  // the term's own line instead of lending it the baseline of its bottom edge.
  const measure = cn('min-w-0', compact ? 'flex items-baseline gap-1.5' : 'space-y-1');
  const term = cn(
    'flex text-xs text-muted-foreground',
    compact ? 'items-baseline gap-1.5' : 'items-center gap-2'
  );
  const icon = cn('size-4 shrink-0', compact && 'self-center');
  return (
    <dl
      className={cn(
        'text-sm',
        compact
          ? 'flex flex-wrap items-center gap-x-5 gap-y-1.5'
          : 'grid grid-cols-2 gap-3 rounded-lg border bg-background p-3'
      )}
    >
      <div className={measure}>
        <dt className={term}>
          <Clock className={icon} aria-hidden="true" />
          {t('focus.time_spent')}
        </dt>
        <dd className="font-medium tabular-nums">
          {duration
            ? formatFocusDuration(duration.elapsed_seconds, lng)
            : t('focus.time_unrecorded')}
        </dd>
      </div>
      <div className={measure}>
        <dt className={term}>
          <Timer className={icon} aria-hidden="true" />
          {t('focus.time_planned')}
        </dt>
        <dd className="font-medium tabular-nums">
          {planned === undefined ? t('focus.time_unrecorded') : formatFocusDuration(planned, lng)}
        </dd>
      </div>
    </dl>
  );
}
