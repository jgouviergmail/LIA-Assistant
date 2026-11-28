'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import { holdsOpenClock } from '@/lib/focus/clock';
import type { Language } from '@/i18n/settings';
import { duplicateSeed } from '@/lib/focus/history';
import type { FocusOutcome, FocusPreparationSeed } from '@/types/focus';
import type { FocusController } from '@/hooks/useFocus';
import { FocusWords } from './FocusWords';
import { FocusRecord } from './FocusRecord';
import { ArrowRight, Copy, Pencil, Check, X } from '@/lib/icons';

export function FocusSavedRecap({
  row,
  focus,
  lng,
  onResume,
  timezone,
}: {
  timezone: string;
  row: FocusOutcome;
  focus: FocusController;
  lng: Language;
  onResume: (seed: FocusPreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(row.content);
  const [baseRevision, setBaseRevision] = useState(row.revision);
  const stale = editing && baseRevision !== row.revision;
  const busy = focus.status === 'busy' || focus.status === 'uncertain';
  return (
    <article className="space-y-5">
      {editing ? (
        <FocusWords
          lng={lng}
          recapOnly
          value={draft}
          onChange={setDraft}
          intentionMax={focus.data!.bounds.intention_chars}
          noteMax={focus.data!.bounds.note_chars}
        />
      ) : (
        <>
          <h3 className="font-medium break-words">
            {row.content.intention || t('focus.untitled')}
          </h3>
          <FocusRecord
            words={row.content}
            duration={row.duration}
            plannedSeconds={
              focus.data!.intervals.find(interval => interval.id === row.interval_id)
                ?.duration_seconds
            }
            date={row.created_at}
            timezone={timezone}
            lng={lng}
          />
        </>
      )}
      {row.coach && (
        <blockquote className="space-y-2 border-l-2 border-primary/30 pl-3 text-sm leading-relaxed">
          <p className="whitespace-pre-wrap break-words">{row.coach.suggestion}</p>
          <p className="whitespace-pre-wrap break-words">{row.coach.next_step}</p>
        </blockquote>
      )}
      {stale && (
        <p role="alert" className="text-sm text-destructive">
          {t('focus.saved_stale')}
        </p>
      )}
      <div className="flex flex-wrap gap-2 border-t pt-4">
        <Button
          variant="outline"
          onClick={() => {
            setDraft(row.content);
            setBaseRevision(row.revision);
            setEditing(!editing);
          }}
        >
          {editing ? (
            <X className="size-4" aria-hidden="true" />
          ) : (
            <Pencil className="size-4" aria-hidden="true" />
          )}
          {t(editing ? 'focus.cancel_edit' : 'focus.edit')}
        </Button>
        {editing && (
          <Button
            aria-disabled={busy || stale}
            onClick={() => {
              if (!busy && !stale)
                void focus.updateOutcome(row.id, baseRevision, draft).then(ok => {
                  if (ok) setEditing(false);
                });
            }}
          >
            <Check className="size-4" aria-hidden="true" />
            {t('focus.update_words')}
          </Button>
        )}
        <SavedNextMoves row={row} focus={focus} lng={lng} busy={busy} onResume={onResume} />
      </div>
    </article>
  );
}

/**
 * What a kept recap leads to: its next step, a continuation of the same
 * session, or the same session again, a new and independent one.
 */
function SavedNextMoves({
  row,
  focus,
  lng,
  busy,
  onResume,
}: {
  row: FocusOutcome;
  focus: FocusController;
  lng: Language;
  busy: boolean;
  onResume: (seed: FocusPreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  const data = focus.data!;
  // Only an open clock blocks a new preparation; a paused session waits beside it.
  const blocked = busy || holdsOpenClock(data.current) || !data.can_create;
  const source = data.intervals.find(interval => interval.id === row.interval_id);
  return (
    <>
      <Button
        variant="outline"
        disabled={blocked}
        onClick={() =>
          onResume({
            intention: row.content.next_step || row.content.intention,
            session_title: row.session.title,
            resume_from: { kind: 'outcome', id: row.id, revision: row.revision },
            duration_seconds: data.bounds.duration_default,
            ticket_id: row.ticket_id,
          })
        }
      >
        <ArrowRight className="size-4" aria-hidden="true" />
        {t('focus.prepare_next_step')}
      </Button>
      <Button
        variant="outline"
        disabled={blocked}
        onClick={() =>
          onResume(
            duplicateSeed(
              row.content.intention,
              source?.duration_seconds ?? row.duration?.planned_seconds,
              row.ticket_id,
              data.bounds
            )
          )
        }
      >
        <Copy className="size-4" aria-hidden="true" />
        {t('focus.duplicate')}
      </Button>
    </>
  );
}
