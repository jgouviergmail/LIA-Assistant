'use client';

/**
 * Rédaction's imports from what the person already holds (owner request 2026-12-03): a document
 * of a knowledge space, a file of their drive — the chat's own sources (`components/pickers`),
 * the same steps, the same doors (the spaces' read here and handed to their source, ADR-280; the
 * drive's read by its source). Here ONE pick opens a COPY as a draft, and only a name Rédaction
 * opens can be picked (`writingOpens`, the import's own formats); any other is listed with its
 * reason. What the pick becomes is the library's: the dialog closes and the library imports it,
 * says a refusal, offers to try again, and opens the draft.
 */
import { driveFileId, useDriveSource } from '@/components/pickers/drive-source';
import { originalMissing, useKnowledgeSource } from '@/components/pickers/knowledge-source';
import { SourcePickerDialog, type SourceWords } from '@/components/pickers/SourcePickerDialog';
import { useAppConfig } from '@/hooks/useAppConfig';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { writingOpens } from '@/lib/writing/availability';
import type { WorkbenchDriveItem } from '@/lib/workbench/types';
import type { AttachableDocument } from '@/types/rag-spaces';

/** What a pick of each source names at Rédaction's door. */
export type WritingImportPick =
  | { source: 'knowledge'; space_id: string; document_id: string }
  | { source: 'drive'; file_id: string };

const OPEN = 'writing.importFrom.open';
const NOT_OPENED = 'writing.importFrom.not_opened';

const KNOWLEDGE_WORDS: SourceWords = {
  title: 'writing.importFrom.knowledge_title',
  description: 'writing.importFrom.knowledge_description',
  searchPlaceholder: 'chat.knowledge_picker.search_placeholder',
  searchLabel: 'chat.knowledge_picker.search_label',
  loading: 'chat.knowledge_picker.loading',
  empty: 'chat.knowledge_picker.empty',
  emptySearch: 'chat.knowledge_picker.empty_search',
  error: 'chat.knowledge_picker.error',
  moreHint: 'chat.knowledge_picker.more_hint',
};

/** Inside one space: its search and its emptiness are its own. */
const SPACE_WORDS: SourceWords = {
  ...KNOWLEDGE_WORDS,
  searchLabel: 'chat.knowledge_picker.search_in_space_label',
  empty: 'chat.knowledge_picker.empty_space',
};

const DRIVE_WORDS: SourceWords = {
  title: 'writing.importFrom.drive_title',
  description: 'writing.importFrom.drive_description',
  searchPlaceholder: 'chat.drive_picker.search_placeholder',
  searchLabel: 'chat.drive_picker.search_label',
  loading: 'chat.drive_picker.loading',
  empty: 'chat.drive_picker.empty',
  emptySearch: 'chat.drive_picker.empty_search',
  error: 'chat.drive_picker.error',
  // A drive states no total: the hint that quotes one is never drawn.
  moreHint: 'chat.knowledge_picker.more_hint',
};

interface PickerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** The one pick, handed to the library that imports it. */
  onPick: (pick: WritingImportPick) => void;
}

/** One pick, handed on; the dialog closes whatever becomes of it — the library says that. */
function oneAct<T>(handOn: (item: T) => void) {
  return {
    limit: 1,
    label: OPEN,
    run: async ([item]: T[]) => {
      if (item !== undefined) handOn(item);
      return true;
    },
  };
}

export function WritingKnowledgePicker({ open, onOpenChange, onPick }: PickerProps) {
  const { config, error } = useAppConfig(open);
  const { inSpace, ...source } = useKnowledgeSource(open, onOpenChange, {
    open: config ? ragSpacesAvailable(config) : null,
    failed: Boolean(error),
  });
  return (
    <SourcePickerDialog<AttachableDocument>
      {...source}
      open={open}
      words={inSpace ? SPACE_WORDS : KNOWLEDGE_WORDS}
      unavailableOf={doc =>
        originalMissing(doc) ?? (writingOpens(doc.original_filename, config) ? null : NOT_OPENED)
      }
      act={oneAct((doc: AttachableDocument) =>
        onPick({ source: 'knowledge', space_id: doc.space_id, document_id: doc.id })
      )}
    />
  );
}

export function WritingDrivePicker({ open, onOpenChange, onPick }: PickerProps) {
  const source = useDriveSource(open, onOpenChange);
  const { config } = useAppConfig(open);
  return (
    <SourcePickerDialog<WorkbenchDriveItem>
      {...source}
      open={open}
      words={DRIVE_WORDS}
      unavailableOf={item =>
        item.downloadable && writingOpens(item.name, config) ? null : NOT_OPENED
      }
      act={oneAct((item: WorkbenchDriveItem) =>
        onPick({ source: 'drive', file_id: driveFileId(item) ?? item.id })
      )}
    />
  );
}
