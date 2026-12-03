'use client';

/**
 * One document of a knowledge space (ADR-259): a named checkbox for the
 * selection, the file's facts, its indexing state, and its actions ONE way
 * (ADR-208, `RowActions`) — a copy opened in Rédaction where it opens that
 * format (owner request 2026-12-03), download as a real link, move (uploads only:
 * Drive keeps its own files in sync and a meeting owns its minutes), delete
 * red at rest — except on a kept answer, whose record is the bookmark and
 * whose projection goes with it (2026-09-16 design). Nothing is revealed by
 * hover. A document whose stored original is gone (ADR-395) says so — a
 * warning badge and the remedy — and offers no download that could only fail.
 * A document whose words were pictures says what OCR read and cost, beside the
 * embedding, and how many of its pages could not be read (2026-11-26).
 */

import {
  Bookmark,
  ClipboardList,
  Coins,
  FilePenLine,
  FileText,
  FileType2,
  FileWarning,
  FolderInput,
  HardDriveDownload,
  Mail,
  ScanSearch,
  Trash2,
  type LucideIcon,
} from '@/lib/icons';
import { Download } from '@/lib/icons';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { Checkbox } from '@/components/ui/checkbox';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { languageOf } from '@/i18n/settings';
import { formatDate, formatEuro, formatFileSize, formatNumber } from '@/lib/format';
import { ORIGINAL_RECOVERY_KEYS, SOURCE_TYPE_LABEL_KEYS } from '@/lib/rag-spaces/source-types';
import type { RAGDocument, RAGDocumentSourceType } from '@/types/rag-spaces';

import { DocumentProcessingStatus } from './DocumentProcessingStatus';
import { documentFailureKey } from '@/lib/rag-spaces/document-errors';

export interface DocumentRowProps {
  document: RAGDocument;
  selected: boolean;
  onToggle: () => void;
  onDelete: (documentId: string) => void;
  onMove: (documentId: string) => void;
  /** The download endpoint of this document's file. */
  downloadHref: string;
  deleting?: boolean;
  /**
   * Opens a copy of the document in Rédaction (owner request 2026-12-03), where its format is
   * one Rédaction opens; `busy` while this one is being opened.
   */
  writing?: { onOpen: () => void; busy: boolean };
}

function getFileIcon(contentType: string) {
  if (contentType === 'application/pdf') {
    return <FileType2 className="h-4 w-4 text-muted-foreground" aria-hidden="true" />;
  }
  return <FileText className="h-4 w-4 text-muted-foreground" aria-hidden="true" />;
}

/** Only an upload may move: the other sources are owned by another system. */
export function isMovable(document: Pick<RAGDocument, 'source_type'>): boolean {
  return document.source_type === 'upload';
}

/** A kept answer's document is removed with its bookmark, never by hand. */
export function isDeletable(document: Pick<RAGDocument, 'source_type'>): boolean {
  return document.source_type !== 'bookmark';
}

/** The glyph of each kind another surface manages; an upload is the default and carries none. */
const SOURCE_BADGE_ICONS: Partial<Record<RAGDocumentSourceType, LucideIcon>> = {
  drive: HardDriveDownload,
  meeting: ClipboardList,
  mail: Mail,
  bookmark: Bookmark,
};

function SourceBadge({ document: doc }: { document: RAGDocument }) {
  const { t } = useTranslation();
  const Icon = SOURCE_BADGE_ICONS[doc.source_type];
  if (!Icon) return null;
  return (
    <Badge variant="outline" size="sm" icon={<Icon className="h-2.5 w-2.5" />} className="shrink-0">
      {t(SOURCE_TYPE_LABEL_KEYS[doc.source_type])}
    </Badge>
  );
}

/** One fact of the line, kept whole: the line wraps between facts, never inside one. */
function Fact({ children, first = false }: { children: ReactNode; first?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      {!first && <span aria-hidden="true">·</span>}
      {children}
    </span>
  );
}

/** The file's facts, written in the app's language — never the browser's. */
function Facts({ document: doc }: { document: RAGDocument }) {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const ready = doc.status === 'ready';
  const embedded = ready && doc.embedding_tokens > 0;
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
      <Fact first>{formatFileSize(doc.file_size, lng)}</Fact>
      {ready && (
        <Fact>
          {t('spaces.documents.chunk_count', {
            count: doc.chunk_count,
            formatted: formatNumber(doc.chunk_count, lng),
          })}
        </Fact>
      )}
      {embedded && (
        <Fact>
          <Coins className="h-3 w-3" aria-hidden="true" />
          {t('spaces.documents.embedding_tokens', {
            count: doc.embedding_tokens,
            formatted: formatNumber(doc.embedding_tokens, lng),
          })}
        </Fact>
      )}
      {embedded && doc.embedding_cost_eur > 0 && (
        <span className="whitespace-nowrap">({formatEuro(doc.embedding_cost_eur, 6, lng)})</span>
      )}
      {ready && <OcrFacts document={doc} />}
      <Fact>{formatDate(doc.created_at, lng)}</Fact>
    </div>
  );
}

/** What reading the document's pictures read and cost — nothing when no page was a picture. */
function OcrFacts({ document: doc }: { document: RAGDocument }) {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const pages = doc.ocr_pages ?? 0;
  const tokens = doc.ocr_tokens ?? 0;
  const cost = doc.ocr_cost_eur ?? 0;
  const unread = doc.ocr_unread_pages ?? 0;
  return (
    <>
      {pages > 0 && (
        <Fact>
          <ScanSearch className="h-3 w-3" aria-hidden="true" />
          {t('spaces.documents.ocr_pages', { count: pages, formatted: formatNumber(pages, lng) })}
        </Fact>
      )}
      {tokens > 0 && (
        <Fact>
          <Coins className="h-3 w-3" aria-hidden="true" />
          {t('spaces.documents.ocr_tokens', {
            count: tokens,
            formatted: formatNumber(tokens, lng),
          })}
        </Fact>
      )}
      {cost > 0 && <span className="whitespace-nowrap">({formatEuro(cost, 6, lng)})</span>}
      {unread > 0 && (
        <Fact>
          <FileWarning className="h-3 w-3 text-warning" aria-hidden="true" />
          {t('spaces.documents.ocr_unread', {
            count: unread,
            formatted: formatNumber(unread, lng),
          })}
        </Fact>
      )}
    </>
  );
}

export function DocumentRow({
  document: doc,
  selected,
  onToggle,
  onDelete,
  onMove,
  downloadHref,
  deleting,
  writing,
}: DocumentRowProps) {
  const { t } = useTranslation();
  const name = doc.original_filename;
  // A failure the vocabulary names is explained in the person's language,
  // remedy included; a legacy or unknown one stays the badge's title.
  const failureKey = documentFailureKey(doc);
  // The stored original is gone (ADR-395): the passages still serve the
  // search, the file can no longer be downloaded — said, never offered.
  const originalLost = doc.original_available === false;
  // What brings a missing file back depends on what the document copies: a
  // synced copy is synchronised, a rendering is written again, an upload is
  // added again — never « upload it again » for a copy a source manages.
  const recovery = t(ORIGINAL_RECOVERY_KEYS[doc.source_type]);
  // Rédaction copies the stored original: it is offered beside the download, never without it.
  const actions: RowAction[] = originalLost
    ? []
    : [
        ...(writing
          ? [
              {
                key: 'writing',
                label: t('writing.openInWriting'),
                icon: FilePenLine,
                onSelect: writing.onOpen,
                loading: writing.busy,
              },
            ]
          : []),
        {
          key: 'download',
          label: t('spaces.documents.download'),
          icon: Download,
          href: downloadHref,
          onSelect: () => undefined,
        },
      ];
  if (isMovable(doc)) {
    actions.push({
      key: 'move',
      label: t('spaces.documents.move'),
      icon: FolderInput,
      onSelect: () => onMove(doc.id),
    });
  }
  if (isDeletable(doc)) {
    actions.push({
      key: 'delete',
      label: t('common.delete'),
      icon: Trash2,
      tone: 'destructive',
      onSelect: () => onDelete(doc.id),
      loading: deleting,
    });
  }

  return (
    <li
      aria-label={name}
      className="flex items-center gap-2 rounded-lg border bg-card p-2 pr-3 transition-colors sm:gap-3"
    >
      {/* 44 px touch target around the native 16 px box: the label is part of
          the target, and its (visually hidden) text is the checkbox's name. */}
      <label className="flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center">
        <Checkbox checked={selected} onChange={onToggle} />
        <span className="sr-only">{t('spaces.documents.select_row', { name })}</span>
      </label>
      {/* Decorative (the name carries the extension): a phone gives its room to the name. */}
      <div className="hidden shrink-0 rounded-lg bg-muted p-2 sm:block">
        {getFileIcon(doc.content_type)}
      </div>
      <div className="min-w-0 flex-1">
        {/* The badges wrap UNDER a long name instead of squeezing it to one letter. */}
        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
          <p className="min-w-0 max-w-full truncate text-sm font-medium">{name}</p>
          <SourceBadge document={doc} />
          {originalLost && (
            <Badge
              variant="warning"
              size="sm"
              icon={<FileWarning className="h-2.5 w-2.5" />}
              className="shrink-0"
            >
              {t('spaces.documents.original_missing')}
            </Badge>
          )}
        </div>
        <Facts document={doc} />
        {failureKey && (
          <p className="mt-1 text-xs text-muted-foreground">{t(failureKey, { recovery })}</p>
        )}
        {doc.status === 'ready' && (doc.ocr_unread_pages ?? 0) > 0 && (
          <p className="mt-1 text-xs text-muted-foreground">
            {t('spaces.documents.ocr_unread_hint')}
          </p>
        )}
        {originalLost && !failureKey && (
          <p className="mt-1 text-xs text-muted-foreground">
            {t('spaces.documents.original_missing_hint', { recovery })}
          </p>
        )}
      </div>
      <DocumentProcessingStatus status={doc.status} errorMessage={doc.error_message} />
      <RowActions actions={actions} menuLabel={t('spaces.documents.row_actions', { name })} />
    </li>
  );
}
