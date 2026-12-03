/**
 * The « + » offers the person's own files — the Tools' Files, their drive (owner request
 * 2026-12-03).
 *
 * The source — the top of the drive, a folder opening in the list, a search across the whole
 * drive, the Tools' door and the drive's presence read where the reads are made — is shared with
 * Rédaction (`components/pickers/drive-source`). A file the chat reads is offered: a picture, a
 * document whose name the instance publishes (`/config` → `attachments`), a Google document whose
 * first export is one; any other is listed with its reason, never ticked. Each pick is read whole
 * through the Tools' download and enters the chat as an upload of the person's
 * (`/workbench/files/to-chat`) — a COPY for this turn, the drive untouched. The dialog is the
 * pickers' own (`AttachSourcePickerDialog`).
 */

'use client';

import { driveFileId, useDriveSource } from '@/components/pickers/drive-source';
import { AttachSourcePickerDialog, type PickerWords } from './AttachSourcePickerDialog';
import { useAppConfig } from '@/hooks/useAppConfig';
import type { AddServerAttachmentOutcome, ServerAttachmentMeta } from '@/hooks/useFileUpload';
import apiClient from '@/lib/api-client';
import type { AttachmentCreated } from '@/lib/attach-sources';
import { attachmentFormats, type AttachmentFormats } from '@/lib/attachment-formats';
import { capabilityAvailable } from '@/lib/capability-availability';
import { workbenchAvailable } from '@/lib/workbench/availability';
import type { WorkbenchDriveItem } from '@/lib/workbench/types';

const WORDS: PickerWords = {
  title: 'chat.drive_picker.title',
  description: 'chat.drive_picker.description',
  searchPlaceholder: 'chat.drive_picker.search_placeholder',
  searchLabel: 'chat.drive_picker.search_label',
  loading: 'chat.drive_picker.loading',
  empty: 'chat.drive_picker.empty',
  emptySearch: 'chat.drive_picker.empty_search',
  error: 'chat.drive_picker.error',
  // A drive states no total: the hint that quotes one is never drawn.
  moreHint: 'chat.knowledge_picker.more_hint',
  remaining: 'chat.drive_picker.remaining',
  attach: 'chat.drive_picker.attach',
  alreadyAttached: 'chat.drive_picker.already_attached',
  attachError: 'chat.drive_picker.attach_error',
};

/**
 * The refusals of the copy, in the reader's words: the drive's download names its own (the
 * Tools' codes); the upload's bounds refuse by their status alone (past the attachments' size,
 * a type the chat does not read once its bytes are seen).
 */
const REFUSAL_KEYS: Record<string, string> = {
  too_large: 'chat.drive_picker.too_large',
  not_supported_by_provider: 'chat.drive_picker.attach_error',
  '413': 'chat.drive_picker.too_large',
  '415': 'chat.drive_picker.not_read_named',
};

/** The extension a name ends on, lower-cased with its dot; `''` for none. */
function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(dot).toLowerCase() : '';
}

/**
 * Why the chat cannot take a file of the drive, as an i18n key; null when it can. A picture by
 * its type, a document by its name, a Google document by the format it first exports to — the
 * upload door still decides on the bytes.
 */
export function chatRefusalOf(item: WorkbenchDriveItem, formats: AttachmentFormats): string | null {
  if (!item.downloadable) return 'chat.drive_picker.not_downloadable';
  const exported = item.formats[0];
  const readable =
    item.mime_type.startsWith('image/') ||
    formats.document_extensions.includes(extensionOf(item.name)) ||
    (exported !== undefined && formats.document_extensions.includes(`.${exported}`));
  return readable ? null : 'chat.drive_picker.not_read';
}

interface DriveFilePickerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Attachments the message can still take (the per-message cap minus the strip). */
  remaining: number;
  /** Hand a created attachment to the composer's strip. */
  onAttached: (meta: ServerAttachmentMeta) => AddServerAttachmentOutcome;
}

export function DriveFilePickerDialog(props: DriveFilePickerDialogProps) {
  const source = useDriveSource(props.open, props.onOpenChange);
  const { config } = useAppConfig(props.open);
  const formats = attachmentFormats(config);
  // The copy is a read of the Tools AND an upload: both switches close it (ADR-280).
  const offered = workbenchAvailable(config) && capabilityAvailable(config, 'attachments', true);
  return (
    <AttachSourcePickerDialog<WorkbenchDriveItem>
      {...source}
      open={props.open}
      remaining={offered ? props.remaining : 0}
      onAttached={props.onAttached}
      words={WORDS}
      // The strip shows the copy's own name: a Google document's carries its export's extension.
      copy={item =>
        apiClient.post<AttachmentCreated>('/workbench/files/to-chat', {
          file_id: driveFileId(item) ?? item.id,
        })
      }
      refusals={REFUSAL_KEYS}
      unavailableOf={item => chatRefusalOf(item, formats)}
    />
  );
}
