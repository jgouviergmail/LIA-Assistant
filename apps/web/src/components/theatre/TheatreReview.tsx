'use client';

import { History, NotebookPen, Sparkles } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Disclosure } from '@/components/ui/disclosure';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TrainingAttempt } from '@/types/training';
import { TheatreNotes } from './TheatreNotes';
import { TheatreFeedbackReport } from './TheatreFeedbackReport';

interface ReviewProps {
  theatre: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
}

/** Explicit written coaching over acknowledged text; proposed words remain clearly labelled. */
export function TheatreReview({
  theatre,
  attempt,
  lng,
  timezone,
}: ReviewProps & { timezone: string }) {
  const { t } = useTranslation(lng);
  const workspace = theatre.workspace.data!;
  const busy =
    theatre.run.status === 'busy' || !!workspace.unfinished_run || !!workspace.unfinished_live;
  const quotable = attempt.evidence.some(
    piece => piece.speaker === 'person' && (!piece.live || piece.live.status === 'complete')
  );
  const latest = attempt.feedback.at(-1);
  const previous = attempt.feedback.slice(0, -1).toReversed();
  return (
    <Card>
      <CardContent className="@container space-y-5 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={Sparkles}
          title={t('theatre.review')}
          description={t('theatre.review_scope')}
          className="border-b pb-4"
        />
        {latest ? (
          <TheatreFeedbackReport record={latest} lng={lng} timezone={timezone} latest />
        ) : (
          <p className="max-w-reading text-sm leading-relaxed text-muted-foreground">
            {t('theatre.review_details.empty')}
          </p>
        )}
        {previous.length > 0 && (
          <Disclosure
            icon={History}
            title={t('theatre.review_details.previous_reviews')}
            description={t('theatre.review_details.previous_hint')}
            surface="nested"
            titleClassName="whitespace-normal"
          >
            <div className="space-y-5 border-t pt-4">
              {previous.map(record => (
                <div key={record.execution_id} className="rounded-lg border bg-card p-4">
                  <TheatreFeedbackReport record={record} lng={lng} timezone={timezone} />
                </div>
              ))}
            </div>
          </Disclosure>
        )}
        {attempt.phase === 'review' && (
          <div className="flex flex-wrap items-center gap-3 border-t pt-4">
            <Button
              variant={latest ? 'outline' : 'default'}
              className="h-auto min-h-11 whitespace-normal"
              isLoading={theatre.run.status === 'busy'}
              disabled={!workspace.feedback.available || !quotable || !theatre.canWrite}
              aria-disabled={busy}
              onClick={() => {
                if (!busy) void theatre.run.ask(attempt, 'feedback', workspace.feedback);
              }}
            >
              <Sparkles className="size-4 shrink-0" aria-hidden="true" />
              {t(latest ? 'theatre.review_details.ask_again' : 'theatre.ask_coach')}
            </Button>
            <p className="min-w-0 flex-1 basis-48 text-xs text-muted-foreground">
              {t('theatre.platform_cost')}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * The person's own notes on a rehearsal, a card of their own: beside the review
 * once the window has the room, so reading and noting happen in one glance.
 */
export function TheatreReviewNotes({ theatre, attempt, lng }: ReviewProps) {
  const { t } = useTranslation(lng);
  return (
    <Card>
      <CardContent className="space-y-5 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={NotebookPen}
          title={t('theatre.review_details.personal_space')}
          className="border-b pb-4"
        />
        <TheatreNotes key={attempt.id} theatre={theatre} attempt={attempt} lng={lng} />
      </CardContent>
    </Card>
  );
}
