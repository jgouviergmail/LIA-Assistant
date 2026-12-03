/**
 * The « + »'s pickers: each pick becomes an attachment of the message, a COPY made by the
 * source's copy endpoint (the knowledge-space documents, ADR-295; the kept answers and the
 * generated files, 2026-10-24; a drive's files, 2026-12-03). A pick the API refuses is told by its
 * reason and the others still land; the selection is bounded by the room left in the message.
 * The dialog is the pickers' own (`components/pickers/SourcePickerDialog`).
 */

'use client';

import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import {
  SourcePickerDialog,
  type SourceRowsProps,
  type SourceWords,
} from '@/components/pickers/SourcePickerDialog';
import type { AddServerAttachmentOutcome, ServerAttachmentMeta } from '@/hooks/useFileUpload';
import { getApiErrorCode, getApiErrorStatus } from '@/lib/api-error';
import { attachmentMeta, type AttachmentCreated } from '@/lib/attach-sources';

/** The words of a picker that attaches: its button, and what a pick it could not attach says. */
export interface PickerWords extends SourceWords {
  attach: string;
  alreadyAttached: string;
  attachError: string;
}

export interface AttachSourcePickerDialogProps<T> extends SourceRowsProps<T> {
  words: PickerWords;
  /** Attachments the message can still take (the per-message cap minus the strip). */
  remaining: number;
  /** Hand a created attachment to the composer's strip. */
  onAttached: (meta: ServerAttachmentMeta) => AddServerAttachmentOutcome;
  /** The name the strip shows; the created copy's own when absent. */
  nameOf?: (item: T) => string;
  copy: (item: T) => Promise<AttachmentCreated>;
  /**
   * The refusals the copy endpoint names, as i18n keys: by their code, else by their HTTP
   * status (`'413'`) for a door that refuses with none — the upload's own bounds.
   */
  refusals?: Readonly<Record<string, string>>;
}

export function AttachSourcePickerDialog<T>(props: AttachSourcePickerDialogProps<T>) {
  const { remaining, onAttached, copy, refusals, nameOf, ...rows } = props;
  const { t } = useTranslation();
  const { words, labelOf } = rows;

  const attach = async (picked: T[]): Promise<boolean> => {
    let attached = 0;
    for (const item of picked) {
      try {
        const created = await copy(item);
        const outcome = onAttached(attachmentMeta(created, nameOf?.(item)));
        if ('error' in outcome) {
          toast.error(
            outcome.error === 'max_attachments'
              ? t('chat.attachments.max_attachments', { max: outcome.max })
              : t(words.alreadyAttached)
          );
          break;
        }
        attached += 1;
      } catch (err) {
        const code = getApiErrorCode(err) ?? String(getApiErrorStatus(err) ?? '');
        const key = code ? refusals?.[code] : undefined;
        toast.error(t(key ?? words.attachError, { name: labelOf(item) }));
      }
    }
    return attached > 0;
  };

  return (
    <SourcePickerDialog<T> {...rows} act={{ limit: remaining, label: words.attach, run: attach }} />
  );
}
