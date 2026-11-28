'use client';

import { useId } from 'react';
import { ListChecks, MessageSquareQuote, Sparkles, Target } from '@/lib/icons';
import { formatDate } from '@/lib/format';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TrainingFeedback } from '@/types/training';

/** Keep the person's exact words distinct from the coach's reading and proposed words. */
export function TheatreFeedbackReport({
  record,
  lng,
  timezone,
  latest = false,
}: {
  record: TrainingFeedback;
  lng: Language;
  timezone: string;
  latest?: boolean;
}) {
  const { t } = useTranslation(lng);
  const id = useId();
  return (
    <section aria-labelledby={id} className="min-w-0 space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 id={id} className="text-base font-semibold">
          {t(latest ? 'theatre.review_details.latest' : 'theatre.review_details.previous')}
        </h3>
        <time dateTime={record.created_at} className="text-xs text-muted-foreground">
          {formatDate(record.created_at, lng, {
            dateStyle: 'medium',
            timeStyle: 'short',
            timeZone: timezone,
          })}
        </time>
      </div>
      {record.omitted_turns ? (
        <p className="text-xs text-muted-foreground">
          {t('theatre.window.review', { count: record.omitted_turns })}
        </p>
      ) : null}
      {record.feedback.overall_assessment && (
        <section
          aria-labelledby={`${id}-overall`}
          className="space-y-3 rounded-lg border bg-background p-4 sm:p-5"
        >
          <div className="space-y-1.5">
            <h4 id={`${id}-overall`} className="flex items-center gap-2 text-base font-semibold">
              <Sparkles className="size-4 shrink-0 text-primary" aria-hidden="true" />
              {t('theatre.review_details.overall_assessment')}
            </h4>
            <p className="text-xs text-muted-foreground">
              {t('theatre.review_details.overall_hint')}
            </p>
          </div>
          <p className="max-w-reading whitespace-pre-wrap break-words text-base leading-relaxed">
            {record.feedback.overall_assessment}
          </p>
        </section>
      )}
      <div className="grid items-start gap-4 @3xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section
          aria-labelledby={`${id}-alternative`}
          className="min-w-0 space-y-3 rounded-lg border bg-background p-4 sm:p-5"
        >
          <h4 id={`${id}-alternative`} className="flex items-start gap-2 text-sm font-semibold">
            <MessageSquareQuote className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('theatre.alternative')}
          </h4>
          <p className="max-w-reading whitespace-pre-wrap break-words text-base leading-relaxed">
            {record.feedback.alternative}
          </p>
        </section>
        <section
          aria-labelledby={`${id}-goal`}
          className="min-w-0 space-y-3 rounded-lg border bg-background p-4 sm:p-5"
        >
          <h4 id={`${id}-goal`} className="flex items-start gap-2 text-sm font-semibold">
            <Target className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('theatre.next_goal')}
          </h4>
          <p className="whitespace-pre-wrap break-words text-base leading-relaxed">
            {record.feedback.next_goal}
          </p>
        </section>
      </div>
      {record.feedback.observations.length > 0 && (
        <section aria-labelledby={`${id}-observations`} className="min-w-0 space-y-3">
          <h4 id={`${id}-observations`} className="flex items-center gap-2 text-sm font-semibold">
            <ListChecks className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('theatre.review_details.observations')}
          </h4>
          <ol className="space-y-3">
            {record.feedback.observations.map((observation, index) => (
              <li
                key={`${observation.evidence_id}-${index}`}
                className="min-w-0 space-y-4 rounded-lg border bg-background p-4 sm:p-5"
              >
                <h5 className="text-base font-semibold">
                  {t(`theatre.criteria.${observation.criterion}`)}
                </h5>
                <div className="grid items-start gap-4 @3xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] @3xl:gap-6">
                  <figure className="min-w-0 space-y-2">
                    <figcaption className="text-xs font-medium text-muted-foreground">
                      {t('theatre.review_details.your_words')}
                    </figcaption>
                    <blockquote className="border-l-2 border-primary/30 pl-3 text-sm leading-relaxed whitespace-pre-wrap break-words">
                      {observation.quote}
                    </blockquote>
                  </figure>
                  <div className="min-w-0 space-y-2">
                    <p className="text-xs font-medium text-muted-foreground">
                      {t('theatre.review_details.coach_reading')}
                    </p>
                    <p className="max-w-reading text-sm leading-relaxed whitespace-pre-wrap break-words">
                      {observation.comment}
                    </p>
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </section>
      )}
    </section>
  );
}
