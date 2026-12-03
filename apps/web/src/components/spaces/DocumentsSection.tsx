'use client';

/**
 * The documents of a space with their selection (ADR-259): the rows, the bar
 * once something is selected, the move dialog, the confirmed bulk delete,
 * and the toasts that state what moved, what was deleted and what was left
 * in place — with the reasons, never a silent partial success. A document in a
 * format Rédaction opens offers a copy there (owner request 2026-12-03): its
 * stored original is copied, the space untouched, and the draft opens.
 */

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import { DocumentRow } from '@/components/spaces/DocumentRow';
import { DocumentSelectionBar } from '@/components/spaces/DocumentSelectionBar';
import { MoveDocumentsDialog } from '@/components/spaces/MoveDocumentsDialog';
import { useConfirm } from '@/components/ui/use-confirm';
import { useAppConfig } from '@/hooks/useAppConfig';
import { sourceKey, useOpenInWriting, type WritingSourceFields } from '@/hooks/useOpenInWriting';
import { WRITING_API } from '@/hooks/useWriting';
import { languageOf } from '@/i18n/settings';
import { skippedSentence } from '@/lib/batch-report';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { pageSelectionState, toggleId } from '@/lib/selection';
import type { RAGDocument, RAGDocumentBatchResponse, RAGSpace } from '@/types/rag-spaces';

/** A space's document, as Rédaction's door names it. */
function writingFields(spaceId: string, doc: RAGDocument): WritingSourceFields {
  return { space_id: spaceId, document_id: doc.id };
}

export interface DocumentsSectionProps {
  /** The space the documents belong to. */
  spaceId: string;
  documents: RAGDocument[];
  /** The spaces a document may move to (the current one excluded). */
  otherSpaces: RAGSpace[];
  deleting: boolean;
  moving: boolean;
  bulkDeleting: boolean;
  downloadHref: (documentId: string) => string;
  archiveHref: (documentIds: string[]) => string;
  onDeleteDocument: (documentId: string) => Promise<void>;
  moveDocuments: (ids: string[], targetSpaceId: string) => Promise<RAGDocumentBatchResponse | null>;
  bulkDeleteDocuments: (ids: string[]) => Promise<RAGDocumentBatchResponse | null>;
}

export function DocumentsSection({
  spaceId,
  documents,
  otherSpaces,
  deleting,
  moving,
  bulkDeleting,
  downloadHref,
  archiveHref,
  onDeleteDocument,
  moveDocuments,
  bulkDeleteDocuments,
}: DocumentsSectionProps) {
  const { t, i18n } = useTranslation();
  const { confirm, confirmDialog } = useConfirm();
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const [moveIds, setMoveIds] = useState<string[] | null>(null);
  const { config } = useAppConfig();
  const writing = useOpenInWriting(
    languageOf(i18n.language),
    `${WRITING_API}/from-knowledge-document`
  );
  // The copy reads a space: offered while the spaces' switch is on, in a format Rédaction opens.
  const writingOf = (doc: RAGDocument) =>
    ragSpacesAvailable(config) && writing.canOpen(doc.original_filename)
      ? {
          onOpen: () => void writing.open(writingFields(spaceId, doc)),
          busy: writing.pending === sourceKey(writingFields(spaceId, doc)),
        }
      : undefined;

  const ids = documents.map(doc => doc.id);
  const chosen = ids.filter(id => selected.has(id));
  const pageState = pageSelectionState(ids, selected);

  const submitMove = async (target: string) => {
    if (moveIds === null || moving) return;
    const result = await moveDocuments(moveIds, target);
    setMoveIds(null);
    if (result === null) {
      toast.error(t('common.error'));
      return;
    }
    if (result.done.length > 0) {
      toast.success(t('spaces.documents.moved', { count: result.done.length }));
    }
    if (result.skipped.length > 0) {
      toast.info(skippedSentence(t, 'spaces.documents', result.skipped));
    }
    setSelected(new Set());
  };

  const removeSelected = async () => {
    if (chosen.length === 0 || bulkDeleting) return;
    const ok = await confirm({
      title: t('spaces.documents.confirm_bulk_delete_title'),
      description: t('spaces.documents.confirm_bulk_delete_description', { count: chosen.length }),
      confirmLabel: t('spaces.documents.delete_selected'),
      destructive: true,
    });
    if (!ok) return;
    const result = await bulkDeleteDocuments(chosen);
    if (result === null) {
      toast.error(t('spaces.documents.delete_error'));
      return;
    }
    if (result.done.length > 0) {
      toast.success(t('spaces.documents.bulk_deleted', { count: result.done.length }));
    }
    if (result.skipped.length > 0) {
      toast.info(skippedSentence(t, 'spaces.documents', result.skipped));
    }
    setSelected(new Set());
  };

  return (
    <div className="space-y-3">
      {confirmDialog}
      {chosen.length > 0 && (
        <DocumentSelectionBar
          count={chosen.length}
          pageState={pageState}
          archiveHref={archiveHref(chosen)}
          onSelectAll={() => setSelected(new Set(ids))}
          onClear={() => setSelected(new Set())}
          onMove={() => setMoveIds(chosen)}
          onDelete={() => void removeSelected()}
          deleting={bulkDeleting}
        />
      )}
      <ul className="space-y-2">
        {documents.map(doc => (
          <DocumentRow
            key={doc.id}
            document={doc}
            selected={selected.has(doc.id)}
            onToggle={() => setSelected(toggleId(selected, doc.id))}
            onDelete={id => void onDeleteDocument(id)}
            onMove={id => setMoveIds([id])}
            downloadHref={downloadHref(doc.id)}
            deleting={deleting}
            writing={writingOf(doc)}
          />
        ))}
      </ul>
      <MoveDocumentsDialog
        open={moveIds !== null}
        onOpenChange={open => !open && setMoveIds(null)}
        spaces={otherSpaces}
        count={moveIds?.length ?? 0}
        isMoving={moving}
        onSubmit={target => void submitMove(target)}
      />
    </div>
  );
}
