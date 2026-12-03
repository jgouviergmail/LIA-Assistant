/**
 * The « + » offers the person's own documents — every knowledge space, active or not.
 *
 * The source — the spaces, paused ones badged, then a space's documents, or a search across
 * them all — is shared with Rédaction (`components/pickers/knowledge-source`). Here each pick
 * becomes an attachment through the copy endpoint — a COPY for this turn, the space untouched —
 * and the selection is kept from one space to the next. The spaces' door is read here, where the
 * copy endpoint is called, and handed to the source (ADR-280): the dashboard's seed answers at
 * once, a fresh read at each opening follows a switch turned off since.
 */

'use client';

import { originalMissing, useKnowledgeSource } from '@/components/pickers/knowledge-source';
import { AttachSourcePickerDialog, type PickerWords } from './AttachSourcePickerDialog';
import { useAppConfig } from '@/hooks/useAppConfig';
import type { AddServerAttachmentOutcome, ServerAttachmentMeta } from '@/hooks/useFileUpload';
import apiClient from '@/lib/api-client';
import type { AttachmentCreated } from '@/lib/attach-sources';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import type { AttachableDocument } from '@/types/rag-spaces';

const WORDS: PickerWords = {
  title: 'chat.knowledge_picker.title',
  description: 'chat.knowledge_picker.description',
  searchPlaceholder: 'chat.knowledge_picker.search_placeholder',
  searchLabel: 'chat.knowledge_picker.search_label',
  loading: 'chat.knowledge_picker.loading',
  empty: 'chat.knowledge_picker.empty',
  emptySearch: 'chat.knowledge_picker.empty_search',
  error: 'chat.knowledge_picker.error',
  moreHint: 'chat.knowledge_picker.more_hint',
  remaining: 'chat.knowledge_picker.remaining',
  attach: 'chat.knowledge_picker.attach',
  alreadyAttached: 'chat.knowledge_picker.already_attached',
  attachError: 'chat.knowledge_picker.attach_error',
};

/** Inside one space: its search and its emptiness are its own. */
const SPACE_WORDS: PickerWords = {
  ...WORDS,
  searchLabel: 'chat.knowledge_picker.search_in_space_label',
  empty: 'chat.knowledge_picker.empty_space',
};

/** The refusals the copy endpoint names, in the reader's words. */
const REFUSAL_KEYS: Record<string, string> = {
  document_not_ready: 'chat.knowledge_picker.not_ready',
  // The original was erased after the list was read (ADR-395).
  document_file_missing: 'chat.knowledge_picker.file_missing',
};

interface KnowledgeDocumentPickerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Attachments the message can still take (the per-message cap minus the strip). */
  remaining: number;
  /** Hand a created attachment to the composer's strip. */
  onAttached: (meta: ServerAttachmentMeta) => AddServerAttachmentOutcome;
}

export function KnowledgeDocumentPickerDialog(props: KnowledgeDocumentPickerDialogProps) {
  const { config, error } = useAppConfig(props.open);
  const { inSpace, ...source } = useKnowledgeSource(props.open, props.onOpenChange, {
    open: config ? ragSpacesAvailable(config) : null,
    failed: Boolean(error),
  });
  return (
    <AttachSourcePickerDialog<AttachableDocument>
      {...source}
      open={props.open}
      remaining={props.remaining}
      onAttached={props.onAttached}
      words={inSpace ? SPACE_WORDS : WORDS}
      nameOf={doc => doc.original_filename}
      copy={doc =>
        apiClient.post<AttachmentCreated>('/attachments/from-knowledge-document', {
          space_id: doc.space_id,
          document_id: doc.id,
        })
      }
      refusals={REFUSAL_KEYS}
      unavailableOf={originalMissing}
    />
  );
}
