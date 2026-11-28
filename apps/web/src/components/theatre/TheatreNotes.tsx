'use client';

import { useState } from 'react';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { DescribedField } from '@/components/ui/described-field';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TrainingAttempt } from '@/types/training';

/** Own notes remain editable during a refresh; a save acknowledges only the words it submitted. */
export function TheatreNotes({
  theatre,
  attempt,
  lng,
}: {
  theatre: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const [draft, setDraft] = useState<{ text: string; revision: number; dirty: boolean } | null>(
    null
  );
  const busy = theatre.commands.status === 'busy' || !!theatre.workspace.data?.unfinished_run;
  const text =
    draft && (draft.dirty || attempt.revision < draft.revision) ? draft.text : attempt.notes;
  return (
    <form
      className="space-y-3"
      onSubmit={event => {
        event.preventDefault();
        if (!draft?.dirty || busy) return;
        const submitted = draft;
        void theatre.writeNotes(
          { ...attempt, revision: submitted.revision },
          submitted.text,
          receipt => {
            setDraft(
              current =>
                current && { ...current, dirty: current !== submitted, revision: receipt.revision }
            );
          }
        );
      }}
    >
      <DescribedField label={t('theatre.notes')} description={t(say('theatre.notes_hint'))}>
        {hint => (
          <LimitedTextarea
            id={`${hint}-control`}
            aria-describedby={hint}
            rows={3}
            maxLength={theatre.workspace.data!.bounds.notes_chars}
            value={text}
            onChange={event => {
              const text = event.target.value;
              setDraft(current => ({
                text,
                dirty: true,
                revision: current?.dirty
                  ? current.revision
                  : Math.max(current?.revision ?? 0, attempt.revision),
              }));
            }}
          />
        )}
      </DescribedField>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          variant="outline"
          isLoading={theatre.commands.status === 'busy'}
          aria-disabled={!draft?.dirty || busy}
        >
          {t('theatre.save_notes')}
        </Button>
      </div>
    </form>
  );
}
