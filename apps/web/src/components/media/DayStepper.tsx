'use client';

/**
 * The guide's day: one step back, one step forward, or any covered day from the list.
 *
 * Three controls on one row at any width: the days are a native list (the phone's own
 * picker), never a strip to scroll. A step past the guide's first or last day is refused,
 * said (`aria-disabled`), and the arrow keeps the keyboard: a control switched off under a
 * finger loses it. Where the row is shared with another control on a phone (an evening's
 * two parts), the arrows wait for a wider screen (`arrows="wide"`): the list alone names
 * every day, and each label of the row stays whole.
 */

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { NativeSelect } from '@/components/ui/native-select';
import { languageOf } from '@/i18n/settings';
import { ChevronLeft, ChevronRight } from '@/lib/icons';
import { dayLabel } from '@/lib/media/format';
import { cn } from '@/lib/utils';

interface DayStepperProps {
  /** The TV days the guide covers, today first (ISO dates). */
  days: readonly string[];
  /** The day shown. */
  day: string | null;
  onDay: (iso: string) => void;
  /** `wide`: the two arrows are drawn from `sm` only (the list still names every day). */
  arrows?: 'always' | 'wide';
  className?: string;
}

export function DayStepper({ days, day, onDay, arrows = 'always', className }: DayStepperProps) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const index = Math.max(0, day ? days.indexOf(day) : 0);
  const step = (offset: number) => {
    const next = days[index + offset];
    if (next !== undefined) onDay(next);
  };
  const first = index === 0;
  const last = index >= days.length - 1;
  const arrow = cn('shrink-0', arrows === 'wide' && 'hidden sm:inline-flex');
  return (
    <div
      role="group"
      aria-label={t('media.tv.filters.day')}
      className={cn('flex min-w-0 items-center gap-1', className)}
    >
      <Button
        variant="outline"
        size="icon"
        aria-label={t('media.tv.filters.day_previous')}
        aria-disabled={first || undefined}
        onClick={() => step(-1)}
        className={arrow}
      >
        <ChevronLeft aria-hidden="true" />
      </Button>
      <NativeSelect
        aria-label={t('media.tv.filters.day')}
        value={days[index] ?? ''}
        onChange={event => onDay(event.target.value)}
        className="min-w-0 flex-1 sm:w-44 sm:flex-none"
      >
        {days.map((iso, position) => (
          <option key={iso} value={iso}>
            {position === 0 ? t('media.tv.filters.today') : dayLabel(iso, lang)}
          </option>
        ))}
      </NativeSelect>
      <Button
        variant="outline"
        size="icon"
        aria-label={t('media.tv.filters.day_next')}
        aria-disabled={last || undefined}
        onClick={() => step(1)}
        className={arrow}
      >
        <ChevronRight aria-hidden="true" />
      </Button>
    </div>
  );
}
