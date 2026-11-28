'use client';

import {
  ArrowRight,
  CalendarDays,
  ClipboardList,
  Check,
  Clock,
  TrendingUp,
  HelpCircle,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { focusAssessmentTone } from '@/lib/status-tone';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusContent, FocusDuration as Duration } from '@/types/focus';
import { FocusDuration } from './FocusDuration';

/** One readable record layout for history details and the just-saved recap. */
export function FocusRecord({
  words,
  duration,
  plannedSeconds,
  date,
  timezone,
  lng,
}: {
  words: FocusContent;
  duration: Duration | null;
  plannedSeconds?: number;
  date: string;
  timezone: string | undefined;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <FocusRecordDate date={date} timezone={timezone} lng={lng} />
        <FocusAssessment value={words.self_report} lng={lng} />
      </div>
      <FocusDuration duration={duration} plannedSeconds={plannedSeconds} lng={lng} />
      <dl className="space-y-4">
        {words.recap && (
          <div className="space-y-2">
            <dt className="flex items-center gap-2 text-sm font-medium">
              <ClipboardList className="size-4 shrink-0 text-primary" aria-hidden="true" />
              {t('focus.recap')}
            </dt>
            <dd className="max-w-reading whitespace-pre-wrap break-words text-sm leading-relaxed">
              {words.recap}
            </dd>
          </div>
        )}
        <FocusNextStep text={words.next_step || t('focus.no_next_step')} lng={lng} />
      </dl>
    </div>
  );
}

/**
 * When a record was written. Under a day heading the day is already said, so a
 * row states the hour alone (`timeOnly`); the machine-readable instant is whole.
 */
export function FocusRecordDate({
  date,
  timezone,
  lng,
  timeOnly = false,
}: {
  date: string;
  timezone: string | undefined;
  lng: Language;
  timeOnly?: boolean;
}) {
  const Icon = timeOnly ? Clock : CalendarDays;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
      <Icon className="size-4 shrink-0" aria-hidden="true" />
      <time dateTime={date} className="tabular-nums">
        {new Date(date).toLocaleString(lng, {
          timeZone: timezone,
          dateStyle: timeOnly ? undefined : 'medium',
          timeStyle: 'short',
        })}
      </time>
    </span>
  );
}

/** A record frames its next step as a panel; a history row states it on its own line. */
export function FocusNextStep({
  text,
  lng,
  compact = false,
}: {
  text: string;
  lng: Language;
  compact?: boolean;
}) {
  const { t } = useTranslation(lng);
  if (compact)
    return (
      // The term's baseline is its text's (`items-baseline`), never its icon's
      // bottom edge, so it reads on the line of the step it names.
      <div className="flex min-w-0 flex-col gap-1 sm:flex-row sm:items-baseline sm:gap-2">
        <dt className="flex shrink-0 items-baseline gap-1.5 text-xs text-muted-foreground">
          <ArrowRight className="size-4 shrink-0 self-center" aria-hidden="true" />
          {t('focus.next_step')}
        </dt>
        <dd className="min-w-0 whitespace-pre-wrap break-words text-sm">{text}</dd>
      </div>
    );
  return (
    <div className="space-y-2 rounded-lg border bg-background p-3">
      <dt className="flex items-center gap-2 text-sm font-medium">
        <ArrowRight className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t('focus.next_step')}
      </dt>
      <dd className="max-w-reading whitespace-pre-wrap break-words text-sm leading-relaxed">
        {text}
      </dd>
    </div>
  );
}

export function FocusAssessment({
  value,
  lng,
}: {
  value: FocusContent['self_report'];
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (value === 'unset') return null;
  const Icon = { finished: Check, progress: TrendingUp, difficult: HelpCircle }[value];
  return (
    <Badge variant={focusAssessmentTone(value)} className="max-w-full gap-1.5 whitespace-normal">
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      {t(`focus.reports.${value}`)}
    </Badge>
  );
}
