'use client';

import { useRef } from 'react';
import { Copy, Drama, MessageSquare } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { SectionHeader } from '@/components/ui/section-header';
import { Disclosure } from '@/components/ui/disclosure';
import { formatDate } from '@/lib/format';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import { preparationFromAttempt } from '@/lib/training-preparation';
import { trainingRunBusy } from '@/lib/training-run';
import type { TheatrePreparationSeed, TrainingAttempt } from '@/types/training';
import { TheatrePractice } from './TheatrePractice';
import { TheatrePreparationSummary } from './TheatrePreparationSummary';
import { TheatreReview, TheatreReviewNotes } from './TheatreReview';
import { TheatreVoice } from './TheatreVoice';
import { TheatreControls } from './TheatreControls';
import { useTrainingVoice } from '@/hooks/useTrainingVoice';
import { TheatreDelete } from './TheatreDelete';
import { TheatreUsage } from './TheatreUsage';
import { TheatreJourney } from './TheatreJourney';
import { TheatreResearchResults } from './TheatreResearch';
import { TheatreRetention } from './TheatreRetention';
import { useVoiceOnStart } from './useVoiceOnStart';

const PHASE_STEP = { preparing: 0, practising: 1, paused: 1, review: 2, closed: 2 } as const;

interface TheatreAttemptPanelProps {
  theatre: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
  timezone: string;
  onEdit: () => void;
  onRetry: (seed: TheatrePreparationSeed) => void;
  onRemoved: () => void;
}

export function TheatreAttemptPanel({
  theatre,
  attempt,
  lng,
  timezone,
  onEdit,
  onRetry,
  onRemoved,
}: TheatreAttemptPanelProps) {
  const { t } = useTranslation(lng);
  const heading = useRef<HTMLHeadingElement>(null);
  const reviewing = attempt.phase === 'review' || attempt.phase === 'closed';
  // The panel measures its own width: it opens in the dashboard's rail and in a
  // panel of the World, where a wide window says nothing of the room left to it.
  return (
    <div className="@container space-y-5">
      <TheatreJourney step={PHASE_STEP[attempt.phase]} lng={lng} />
      <Card>
        <CardContent className="space-y-5 p-4 sm:p-6">
          <SectionHeader
            level={2}
            icon={Drama}
            title={attempt.preparation.title}
            description={attempt.preparation.goal}
            headingRef={heading}
            className={reviewing ? undefined : 'border-b pb-4'}
            accessory={
              <TheatreDelete
                theatre={theatre}
                attempt={attempt}
                title={attempt.preparation.title}
                lng={lng}
                onRemoved={onRemoved}
              />
            }
          />
          <TheatrePreparationSummary attempt={attempt} lng={lng} />
          <TheatreAttemptActivity
            theatre={theatre}
            attempt={attempt}
            lng={lng}
            reviewing={reviewing}
            onEdit={onEdit}
            onRetry={onRetry}
          />
          <div className="flex flex-wrap items-end justify-between gap-3 border-t pt-4">
            <TheatreUsage
              usage={attempt.usage}
              lng={lng}
              showPersonal={attempt.modality !== 'live' || attempt.phase === 'preparing'}
            />
            {/* A rehearsal kept until its owner deletes it has no deadline to state. */}
            {attempt.expires_at !== null && (
              <p className="text-xs text-muted-foreground">
                {t('theatre.expires', {
                  date: formatDate(attempt.expires_at, lng, {
                    dateStyle: 'short',
                    timeStyle: 'short',
                    timeZone: timezone,
                  }),
                })}
              </p>
            )}
          </div>
        </CardContent>
      </Card>
      {reviewing && (
        // The review is read on the left; the person's own notes and what they
        // keep stand beside it in a wide panel, and follow it in that order in
        // a narrow one. The second row takes what the aside adds, so nothing
        // parts the review from the dialogue under it.
        <div className="grid items-start gap-5 @6xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] @6xl:grid-rows-[auto_1fr]">
          <div className="min-w-0">
            <TheatreReview theatre={theatre} attempt={attempt} lng={lng} timezone={timezone} />
          </div>
          <div className="min-w-0 space-y-5 @6xl:row-span-2">
            <TheatreReviewNotes theatre={theatre} attempt={attempt} lng={lng} />
            <TheatreRetention
              theatre={theatre}
              attempt={attempt}
              lng={lng}
              timezone={timezone}
              onContinue={onRetry}
            />
          </div>
          <Disclosure
            icon={MessageSquare}
            title={t('theatre.review_details.read_dialogue')}
            description={t('theatre.review_details.dialogue_hint')}
            titleClassName="whitespace-normal"
            className="min-w-0"
          >
            <div className="space-y-5 border-t pt-4">
              <TheatrePractice theatre={theatre} attempt={attempt} lng={lng} onRetry={onRetry} />
              <TheatreResearchResults records={attempt.research} lng={lng} />
            </div>
          </Disclosure>
        </div>
      )}
    </div>
  );
}

/**
 * A finished rehearsal run again: a NEW exercise with the same settings, every
 * one of them editable before it starts. Nothing is offered before the end, nor
 * where a new exercise cannot be created.
 */
function TheatreDuplicate({
  theatre,
  attempt,
  lng,
  onRetry,
}: Pick<TheatreAttemptPanelProps, 'theatre' | 'attempt' | 'lng' | 'onRetry'>) {
  const { t } = useTranslation(lng);
  const workspace = theatre.workspace.data!;
  const finished = attempt.phase === 'review' || attempt.phase === 'closed';
  if (!finished || !workspace.can_create) return null;
  return (
    <div className="flex flex-wrap gap-2">
      <Button
        variant="outline"
        className="min-h-11 w-full sm:w-auto"
        disabled={!!workspace.unfinished_live}
        onClick={() => onRetry(preparationFromAttempt(attempt, workspace.live.available))}
      >
        <Copy className="size-4" aria-hidden="true" />
        {t('theatre.duplicate')}
      </Button>
    </div>
  );
}

/** Own practice controls and preserve the voice lifecycle across pause and review. */
function TheatreAttemptActivity({
  theatre,
  attempt,
  lng,
  reviewing,
  onEdit,
  onRetry,
}: Pick<TheatreAttemptPanelProps, 'theatre' | 'attempt' | 'lng' | 'onEdit' | 'onRetry'> & {
  reviewing: boolean;
}) {
  const { t } = useTranslation(lng);
  const workspace = theatre.workspace.data!;
  const canCreate = workspace.can_create && theatre.canWrite;
  const privateConnection = workspace.unfinished_live;
  const voice = useTrainingVoice(
    theatre.ownerId,
    canCreate &&
      attempt.modality === 'live' &&
      attempt.phase === 'practising' &&
      !privateConnection?.revoked,
    theatre.refresh
  );
  const nativeHeld = voice.held || privateConnection?.attempt_id === attempt.id;
  // Starting or resuming a voice rehearsal connects its microphone: one gesture.
  const act = useVoiceOnStart(theatre, attempt, voice);
  return (
    <>
      {!reviewing && (
        <div className="flex flex-wrap items-center gap-2 empty:hidden [&>button]:min-h-11 [&>button]:flex-1 sm:[&>button]:flex-none">
          <TheatreControls
            phase={attempt.phase}
            busy={theatre.commands.status === 'busy'}
            runBusy={trainingRunBusy(theatre)}
            canStart={canCreate}
            nativeHeld={nativeHeld}
            lng={lng}
            onEdit={onEdit}
            onAction={act}
          />
        </div>
      )}
      {attempt.modality === 'live' && attempt.phase !== 'preparing' && (
        <TheatreVoice theatre={theatre} voice={voice} attempt={attempt} lng={lng} />
      )}
      <TheatreDuplicate theatre={theatre} attempt={attempt} lng={lng} onRetry={onRetry} />
      {!reviewing && (
        <>
          {attempt.phase === 'preparing' ? (
            <p className="text-sm text-muted-foreground">
              {t(
                attempt.preparation.opener === 'actor'
                  ? 'theatre.actor_start_hint'
                  : 'theatre.prepared_hint'
              )}
            </p>
          ) : (
            <TheatrePractice theatre={theatre} attempt={attempt} lng={lng} onRetry={onRetry} />
          )}
          <TheatreResearchResults records={attempt.research} lng={lng} />
        </>
      )}
    </>
  );
}
