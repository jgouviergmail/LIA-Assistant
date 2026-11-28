'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { Save } from '@/lib/icons';
import type { WritingDraft } from '@/hooks/useWritingDraft';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { WritingSnapshot } from '@/types/writing';
import { WritingTextarea } from './WritingTextarea';

export function WritingSaveStatus({
  lng,
  draft,
  canEdit,
  latest,
  onReadRemote,
  onAdoptRemote,
}: {
  lng: Language;
  draft: WritingDraft;
  canEdit: boolean;
  latest?: WritingSnapshot;
  onReadRemote: () => void;
  onAdoptRemote: (snapshot: WritingSnapshot) => void;
}) {
  const { t } = useTranslation(lng);
  const status = draft.status === 'saved' && draft.dirty ? 'pending' : draft.status;
  const canRetry = canEdit && ['error', 'quota', 'invalid'].includes(status);
  const conflict = canEdit && status === 'conflict';
  const remote =
    conflict && latest && latest.document.revision > draft.base.document.revision ? latest : null;

  return (
    <>
      <div className="ms-auto flex min-h-9 min-w-0 flex-wrap items-center justify-end gap-2">
        <p role="status" className="text-end text-sm text-muted-foreground">
          {t(canEdit ? `writing.status.${status}` : 'writing.readOnly')}
        </p>
        {canEdit && status === 'pending' && (
          <Button
            type="button"
            size="icon"
            className="size-8 shrink-0"
            variant="outline"
            aria-label={t('writing.saveNow')}
            title={t('writing.saveNow')}
            onClick={() => void draft.save()}
          >
            <Save aria-hidden="true" />
          </Button>
        )}
        <SaveRetry label={t('writing.retry')} draft={draft} failed={canRetry} />
        {conflict && (
          <Button variant="outline" size="sm" onClick={onReadRemote}>
            {t('writing.readRemote')}
          </Button>
        )}
      </div>
      {remote && (
        <aside
          className="col-span-full space-y-2 rounded-surface border bg-card p-4"
          aria-label={t('writing.remote')}
        >
          <WritingTextarea value={remote.text} label={t('writing.remote')} readOnly rows={5} />
          <Button variant="outline" onClick={() => onAdoptRemote(remote)}>
            {t('writing.useRemote')}
          </Button>
        </aside>
      )}
    </>
  );
}

/**
 * The Retry of a failed save. A save under way ends the failure; the Retry that started one
 * stays, busy, until that save lands or fails again: removed under the press, it would hand the
 * keyboard on before anything was answered.
 */
function SaveRetry({
  label,
  draft,
  failed,
}: {
  label: string;
  draft: WritingDraft;
  /** The last save failed, and trying again can succeed. */
  failed: boolean;
}) {
  const [retrying, setRetrying] = useState(false);
  const saving = draft.status === 'saving';
  if (!failed && !(retrying && saving)) return null;
  return (
    <RetryButton
      size="sm"
      busy={saving}
      onRetry={() => {
        setRetrying(true);
        void draft.save().finally(() => setRetrying(false));
      }}
    >
      {label}
    </RetryButton>
  );
}
