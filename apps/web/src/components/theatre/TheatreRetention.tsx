'use client';

import { useState } from 'react';
import { Bookmark } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTrainingOutcomes } from '@/hooks/useTrainingOutcomes';
import type { TheatrePreparationSeed, TrainingAttempt } from '@/types/training';
import { selectionFromAttempt } from '@/lib/training-selection';
import { TheatreSelectionDialog } from './TheatreSelectionDialog';
import { TheatreSavedCard, TRAINING_ACTIONS_ROW } from './TheatreSavedCard';
import { TrainingCommandStatus } from './TrainingCommandStatus';
import { TheatreMailExport } from './TheatreMailExport';

/** Retaining a result is a separate explicit choice, independent of asking the coach. */
export function TheatreRetention({
  theatre,
  attempt,
  lng,
  timezone,
  onContinue,
}: {
  theatre: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
  timezone: string;
  onContinue: (seed: TheatrePreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  const outcomes = useTrainingOutcomes(theatre, { kind: 'attempt', id: attempt.id });
  const [editor, setEditor] = useState<{
    attempt: TrainingAttempt;
    savedRevision: number | null;
  } | null>(null);
  const [open, setOpen] = useState(false);
  const bounds = theatre.workspace.data!.bounds;
  const busy = outcomes.query.data === undefined || !!outcomes.query.error || !theatre.canWrite;
  return (
    <div className="space-y-5">
      {outcomes.saved && (
        <TheatreSavedCard
          saved={outcomes.saved}
          outcomes={outcomes}
          theatre={theatre}
          lng={lng}
          onContinue={onContinue}
          showUsage={false}
        />
      )}
      <Card>
        <CardContent className="space-y-4 p-4 sm:p-6">
          <SectionHeader
            level={2}
            icon={Bookmark}
            title={t('theatre.saved.choose')}
            description={t('theatre.saved.choose_hint')}
            className="border-b pb-4"
          />
          {outcomes.query.error && (
            <p role="alert" className="text-sm text-destructive">
              {t('theatre.read_error')}
            </p>
          )}
          <TrainingCommandStatus commands={outcomes.commands} lng={lng} />
          <div className={TRAINING_ACTIONS_ROW}>
            <Button
              aria-disabled={busy}
              onClick={() => {
                if (busy) return;
                if (!editor)
                  setEditor({ attempt, savedRevision: outcomes.saved?.revision ?? null });
                setOpen(true);
              }}
            >
              <Bookmark className="size-4" aria-hidden="true" />
              {t(outcomes.saved ? 'theatre.saved.replace' : 'theatre.saved.choose')}
            </Button>
            <TheatreMailExport
              source={{ kind: 'attempt', value: attempt, timezone }}
              ownerId={theatre.ownerId}
              maxChars={bounds.mail_body_chars}
              lng={lng}
            />
          </div>
        </CardContent>
      </Card>
      {editor && (
        <TheatreSelectionDialog
          initial={selectionFromAttempt(editor.attempt, bounds.saved_quote_chars)}
          open={open}
          onOpenChange={setOpen}
          bounds={bounds}
          commands={outcomes.commands}
          lng={lng}
          onSave={words => {
            void outcomes.save(
              {
                ...words,
                revision: editor.attempt.revision,
                saved_revision: editor.savedRevision,
                feedback_execution_id: editor.attempt.feedback.at(-1)?.execution_id ?? null,
              },
              () => {
                setEditor(null);
                setOpen(false);
              }
            );
          }}
        />
      )}
    </div>
  );
}
