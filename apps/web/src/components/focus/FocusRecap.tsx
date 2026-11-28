'use client';

import { useAuth } from '@/hooks/useAuth';
import { useState } from 'react';
import { Check, ArrowRight, Copy, Save } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { InfoBox } from '@/components/ui/info-box';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusController } from '@/hooks/useFocus';
import { duplicateSeed } from '@/lib/focus/history';
import type { FocusInterval, FocusPreparationSeed } from '@/types/focus';
import { FocusWords } from './FocusWords';
import { FocusCoach, focusCoachOffered } from './FocusCoach';
import { FocusStage } from './FocusStage';
import { FocusRecord } from './FocusRecord';
import { FocusDuration } from './FocusDuration';

/** The person's recap owns its draft; adopting a suggestion never replaces their notes. */
export function FocusRecap({
  interval,
  focus,
  lng,
  onResume,
}: {
  interval: FocusInterval;
  focus: FocusController;
  lng: Language;
  onResume: (seed: FocusPreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  const { user } = useAuth();
  const saved = focus.data!.outcomes.find(row => row.interval_id === interval.id);
  const [draft, setDraft] = useState(interval.content!);
  const [baseRevision, setBaseRevision] = useState(interval.revision);
  const busy = ['busy', 'uncertain'].includes(focus.status);
  const stale = !saved && baseRevision !== interval.revision;
  const words = saved?.content ?? draft;
  // Words typed and not kept yet would leave with a duplicate: it is offered
  // once the recap is kept, or while nothing was written.
  const untouched = JSON.stringify(draft) === JSON.stringify(interval.content);
  const adopt = (next_step: string) => {
    if (saved) void focus.updateOutcome(saved.id, saved.revision, { ...saved.content, next_step });
    else setDraft({ ...draft, next_step });
  };
  return (
    <FocusStage
      step={2}
      lng={lng}
      aside={
        focusCoachOffered(focus, interval) && (
          <FocusCoach
            interval={interval}
            focus={focus}
            lng={lng}
            onNextStep={adopt}
            contextText={[words.intention, words.recap, words.next_step]
              .filter(Boolean)
              .join('\n\n')}
          />
        )
      }
    >
      <Card>
        <CardContent className="space-y-5 p-4 sm:p-6">
          <SectionHeader
            level={2}
            icon={Check}
            title={t('focus.reflect_title')}
            description={t('focus.reflect_hint')}
            className="border-b pb-4"
          />
          <p className="break-words text-xl font-semibold leading-snug">
            {words.intention || t('focus.untitled')}
          </p>
          {saved ? (
            <div className="space-y-4">
              <InfoBox role="status" className="flex items-start gap-2 text-sm">
                <Check className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
                {t('focus.saved_confirmation')}
              </InfoBox>
              <FocusRecord
                words={words}
                duration={saved.duration}
                plannedSeconds={interval.duration_seconds}
                date={saved.created_at}
                timezone={user?.timezone}
                lng={lng}
              />
            </div>
          ) : (
            <form
              className="space-y-5"
              onSubmit={event => {
                event.preventDefault();
                if (busy || stale) return;
                void focus
                  .command({ ...interval, revision: baseRevision }, 'save', draft)
                  .then(ok => {
                    if (ok) setBaseRevision(baseRevision + 1);
                  });
              }}
            >
              <FocusDuration
                duration={interval.duration}
                plannedSeconds={interval.duration_seconds}
                lng={lng}
              />
              <FocusWords
                lng={lng}
                value={draft}
                onChange={setDraft}
                intentionMax={focus.data!.bounds.intention_chars}
                noteMax={focus.data!.bounds.note_chars}
                recapOnly
              />
              {stale && (
                <InfoBox variant="warning" role="status" className="space-y-3 text-sm">
                  <p>{t('focus.stale')}</p>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      setDraft(interval.content!);
                      setBaseRevision(interval.revision);
                    }}
                  >
                    {t('focus.reload_words')}
                  </Button>
                </InfoBox>
              )}
              <div className="border-t pt-4">
                <Button
                  type="submit"
                  className="min-h-11 w-full sm:w-auto"
                  isLoading={busy}
                  disabled={stale}
                >
                  <Save className="size-4" aria-hidden="true" />
                  {t('focus.keep')}
                </Button>
              </div>
            </form>
          )}
          {focus.data!.can_create && (saved || untouched) && (
            <div className="flex flex-wrap gap-2 border-t pt-4">
              {saved && (
                <Button
                  className="min-h-11 w-full sm:w-auto"
                  disabled={busy}
                  onClick={() =>
                    onResume({
                      intention: words.next_step || words.intention,
                      session_title: saved.session.title,
                      resume_from: { kind: 'outcome', id: saved.id, revision: saved.revision },
                      duration_seconds: interval.duration_seconds,
                      ticket_id: saved.ticket_id,
                    })
                  }
                >
                  <ArrowRight className="size-4" aria-hidden="true" />
                  {t('focus.prepare_next_step')}
                </Button>
              )}
              <Button
                variant="outline"
                className="min-h-11 w-full sm:w-auto"
                disabled={busy}
                onClick={() =>
                  onResume(
                    duplicateSeed(
                      words.intention,
                      interval.duration_seconds,
                      (saved ?? interval).ticket_id,
                      focus.data!.bounds
                    )
                  )
                }
              >
                <Copy className="size-4" aria-hidden="true" />
                {t('focus.duplicate')}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </FocusStage>
  );
}
