'use client';

import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { ChevronDown, ChevronUp } from '@/lib/icons';
import { cn } from '@/lib/utils';

/**
 * The walk through what a version changed: what the two colours mean, which change the walk
 * stands on, and the step to the one before or after (round the text: past the last, the
 * first). On a phone the legend takes a line of its own, where it was squeezed into a column
 * a few words wide.
 */
export function ChangeWalk({
  lng,
  at,
  total,
  onStep,
  legend,
  className,
}: {
  lng: Language;
  /** The change the walk stands on, counted from zero. */
  at: number;
  total: number;
  onStep: (by: 1 | -1) => void;
  /** What the marks mean, when they are not the revisions' green and red. */
  legend?: string;
  className?: string;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className={cn('flex flex-wrap items-center gap-x-3 gap-y-1', className)}>
      <p className="min-w-0 basis-full text-xs text-muted-foreground sm:flex-1 sm:basis-0">
        {legend ?? t('writing.changesLegend')}
      </p>
      <p role="status" className="ms-auto text-xs tabular-nums text-muted-foreground">
        {t('writing.changePosition', {
          current: formatNumber(at + 1, lng),
          total: formatNumber(total, lng),
        })}
      </p>
      <div className="flex gap-1">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={t('writing.review.previous')}
          title={t('writing.review.previous')}
          onClick={() => onStep(-1)}
        >
          <ChevronUp aria-hidden="true" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={t('writing.review.next')}
          title={t('writing.review.next')}
          onClick={() => onStep(1)}
        >
          <ChevronDown aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
