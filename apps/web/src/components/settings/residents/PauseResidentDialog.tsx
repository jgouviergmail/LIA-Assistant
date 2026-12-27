'use client';

/**
 * The question asked before an account a model lives in is paused (spec 2026-12-22): what a
 * pause means, and an optional reason, which the archive of the account's data carries too.
 *
 * It closes on the server's answer. A pause nobody confirmed keeps it open with the reason
 * typed, and while the act is on its way nothing closes it.
 */

import { useState } from 'react';

import { RESIDENTS_KEYS, residentName } from '@/components/settings/residents/reading';
import { Button } from '@/components/ui/button';
import { DescribedField } from '@/components/ui/described-field';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { InfoBox } from '@/components/ui/info-box';
import { LimitedTextarea } from '@/components/ui/textarea';
import type { ResidentActOutcome } from '@/hooks/useAdminResidents';
import type { TextTranslator } from '@/i18n/types';
import { Pause, StickyNote } from '@/lib/icons';
import { RESIDENT_PAUSE_NOTE_MAX_CHARS, type ResidentAdminRow } from '@/types/residents';

const KEYS = `${RESIDENTS_KEYS}.pause`;

export function PauseResidentDialog({
  resident,
  t,
  busy,
  onPause,
  onClose,
}: {
  resident: ResidentAdminRow;
  t: TextTranslator;
  /** An act is on its way. */
  busy: boolean;
  onPause: (note: string) => Promise<ResidentActOutcome>;
  onClose: () => void;
}) {
  const [note, setNote] = useState('');
  const [unconfirmed, setUnconfirmed] = useState(false);

  const close = () => {
    if (!busy) onClose();
  };
  const pause = async () => {
    setUnconfirmed(false);
    const outcome = await onPause(note);
    if (outcome === 'done') onClose();
    if (outcome === 'unconfirmed') setUnconfirmed(true);
  };

  return (
    <Dialog open onOpenChange={close}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 leading-snug">
            <Pause className="size-5 shrink-0 text-primary" aria-hidden="true" />
            {t(`${KEYS}.title`, { name: residentName(resident) })}
          </DialogTitle>
          <DialogDescription>{t(`${KEYS}.meaning`)}</DialogDescription>
        </DialogHeader>
        <DescribedField
          icon={StickyNote}
          label={t(`${KEYS}.note`)}
          description={t(`${KEYS}.note_hint`)}
        >
          {hint => (
            <LimitedTextarea
              id={`${hint}-control`}
              aria-describedby={hint}
              rows={3}
              value={note}
              maxLength={RESIDENT_PAUSE_NOTE_MAX_CHARS}
              onChange={event => setNote(event.target.value)}
            />
          )}
        </DescribedField>
        {unconfirmed && (
          <InfoBox variant="error" role="alert" className="text-sm">
            {t(`${RESIDENTS_KEYS}.failed`)}
          </InfoBox>
        )}
        <DialogFooter className="gap-2">
          <Button variant="outline" aria-disabled={busy || undefined} onClick={close}>
            {t('common.cancel')}
          </Button>
          <Button isLoading={busy} onClick={() => void pause()}>
            {t(`${KEYS}.confirm`)}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
