/**
 * The « + » offers the person's own documents — every knowledge space, active or not.
 *
 * The chat's search reads the ACTIVE spaces alone, so a document of a paused
 * space was unreachable from a question. This picker opens on the person's
 * spaces (a paused one is named and badged, never hidden), each with the
 * number of its indexed documents — exactly the rows its step lists, a lost
 * original among them (listed with its reason, never ticked), so the count
 * promises no attachability it cannot vouch for; choosing one lists ITS
 * documents, searched within it, and « All spaces » goes back. Typing before
 * choosing searches every space at once. Each pick becomes an attachment
 * through the copy endpoint — a COPY for this turn, the space untouched — and
 * the selection is kept from one space to the next. The dialog is the
 * pickers' own (`AttachSourcePickerDialog`).
 */

'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronLeft, ChevronRight, FileText, Library } from '@/lib/icons';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import {
  AttachSourcePickerDialog,
  PickerReadError,
  PickerSkeleton,
  type PickerWords,
} from './AttachSourcePickerDialog';
import { useAppConfig, type AppConfig } from '@/hooks/useAppConfig';
import { useAttachableDocuments } from '@/hooks/useAttachableDocuments';
import { useAttachableSpaces, type AttachableSpacesState } from '@/hooks/useAttachableSpaces';
import type { AddServerAttachmentOutcome, ServerAttachmentMeta } from '@/hooks/useFileUpload';
import apiClient from '@/lib/api-client';
import type { AttachmentCreated } from '@/lib/attach-sources';
import { formatFileSize } from '@/lib/format';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import type { AttachableDocument, RAGSpace } from '@/types/rag-spaces';

/** What the operator's switch says, read where the reads are made (ADR-280). */
type Door = 'unknown' | 'failed' | 'off' | 'on';

/**
 * The spaces' door, read by the dialog itself: nothing is read before the
 * configuration is known, an unreadable one is said, and a switch turned off
 * since the « + » was drawn stops every read.
 */
function doorOf(config: AppConfig | null, error: unknown): Door {
  if (config) return ragSpacesAvailable(config) ? 'on' : 'off';
  return error ? 'failed' : 'unknown';
}

/** Why the dialog reads nothing: the configuration not known yet, unreadable, or the spaces off. */
function ClosedDoor({ door }: { door: Exclude<Door, 'on'> }) {
  const { t } = useTranslation();
  if (door === 'unknown') {
    return <PickerSkeleton label={t('chat.knowledge_picker.spaces_loading')} shape="open" />;
  }
  if (door === 'failed') return <PickerReadError text={t('chat.knowledge_picker.spaces_error')} />;
  return (
    <EmptyState
      icon={Library}
      description={t('chat.knowledge_picker.unavailable')}
      className="px-6"
    />
  );
}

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

/**
 * A document whose stored original is gone stays searched, never attachable
 * (ADR-395). Only an explicit `false` says so: an answer that did not carry
 * the fact never greys a document out on a guess.
 */
function unavailableReason(doc: AttachableDocument): string | null {
  return doc.original_available === false ? 'chat.knowledge_picker.original_missing' : null;
}

interface KnowledgeDocumentPickerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Attachments the message can still take (the per-message cap minus the strip). */
  remaining: number;
  /** Hand a created attachment to the composer's strip. */
  onAttached: (meta: ServerAttachmentMeta) => AddServerAttachmentOutcome;
}

function PausedBadge() {
  const { t } = useTranslation();
  return (
    // Two words that never part: it is the name beside it that gives way.
    <Badge variant="outline" className="h-4 shrink-0 whitespace-nowrap px-1 text-px-10 font-normal">
      {t('chat.knowledge_picker.inactive_badge')}
    </Badge>
  );
}

/** A document's facts; its space is named only where several spaces are listed. */
function DocumentMeta({ doc, withSpace }: { doc: AttachableDocument; withSpace: boolean }) {
  const { i18n } = useTranslation();
  return (
    <>
      {withSpace && (
        <>
          <span className="truncate">{doc.space_name}</span>
          {!doc.space_is_active && <PausedBadge />}
          <span aria-hidden="true">·</span>
        </>
      )}
      <span>{formatFileSize(doc.file_size, i18n.language)}</span>
    </>
  );
}

interface SpaceListProps {
  state: AttachableSpacesState;
  onOpen: (space: RAGSpace) => void;
  /** The space the person came back from: its button takes the focus once. */
  returnTo: string | null;
  onReturned: () => void;
}

/** The first step: the person's spaces, each opening its documents. */
function SpaceList({ state, onOpen, returnTo, onReturned }: SpaceListProps) {
  const { t } = useTranslation();
  const buttons = useRef(new Map<string, HTMLButtonElement>());

  useEffect(() => {
    if (returnTo === null) return;
    const button = buttons.current.get(returnTo);
    if (!button) return;
    button.focus();
    onReturned();
  }, [returnTo, state.spaces, onReturned]);

  // The same three states as the rows of the next step, from the same pieces.
  if (state.loading) {
    return <PickerSkeleton label={t('chat.knowledge_picker.spaces_loading')} shape="open" />;
  }
  if (state.error) {
    return <PickerReadError text={t('chat.knowledge_picker.spaces_error')} />;
  }
  if (state.spaces.length === 0) {
    return (
      <EmptyState
        icon={Library}
        description={t('chat.knowledge_picker.no_spaces')}
        className="px-6"
      />
    );
  }
  return (
    <ul aria-label={t('chat.knowledge_picker.spaces_label')} className="divide-y">
      {state.spaces.map(space => (
        <li key={space.id}>
          <button
            type="button"
            ref={button => {
              if (button) buttons.current.set(space.id, button);
              else buttons.current.delete(space.id);
            }}
            onClick={() => onOpen(space)}
            className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm transition-colors hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
          >
            <Library className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            <span className="min-w-0 flex-1">
              <span className="block truncate">{space.name}</span>
              <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                <span>
                  {t('chat.knowledge_picker.space_documents', {
                    count: space.ready_document_count,
                  })}
                </span>
                {!space.is_active && <PausedBadge />}
              </span>
            </span>
            <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** The second step's way back, and the space the list is narrowed to. */
function SpaceToolbar({ space, onBack }: { space: RAGSpace; onBack: () => void }) {
  const { t } = useTranslation();
  const back = useRef<HTMLButtonElement>(null);
  // The space's button that was pressed is gone: the focus lands on the way back.
  useEffect(() => back.current?.focus(), []);
  return (
    // The space keeps a readable width: on a narrow phone it goes under the way
    // back rather than shrinking to one letter beside it.
    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      <Button
        ref={back}
        type="button"
        variant="ghost"
        size="sm"
        onClick={onBack}
        className="-ml-2"
      >
        <ChevronLeft aria-hidden="true" />
        {t('chat.knowledge_picker.all_spaces')}
      </Button>
      <span className="flex min-w-32 flex-1 items-center gap-1.5">
        <Library className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 truncate text-sm font-medium">{space.name}</span>
        {!space.is_active && <PausedBadge />}
      </span>
    </div>
  );
}

export function KnowledgeDocumentPickerDialog(props: KnowledgeDocumentPickerDialogProps) {
  const { onOpenChange } = props;
  const [needle, setNeedle] = useState('');
  const [space, setSpace] = useState<RAGSpace | null>(null);
  const [returnTo, setReturnTo] = useState<string | null>(null);
  // The operator's switch, read where the reads are made (ADR-280): the
  // dashboard's seed answers at once, a fresh read at each opening follows a
  // switch turned off since — then nothing is read, and the dialog says why.
  const { config, error } = useAppConfig(props.open);
  const door = doorOf(config, error);
  const live = props.open && door === 'on';
  // The spaces come first; typing before choosing one searches them all.
  const browsing = space === null && needle.trim() === '';
  const spaces = useAttachableSpaces(live && space === null);
  const page = useAttachableDocuments(needle, live && !browsing, space?.id ?? null);

  const openSpace = (picked: RAGSpace) => {
    setNeedle('');
    setSpace(picked);
  };
  const backToSpaces = () => {
    setNeedle('');
    setReturnTo(space?.id ?? null);
    setSpace(null);
  };
  const returned = useCallback(() => setReturnTo(null), []);
  const changeOpen = useCallback(
    (isOpen: boolean) => {
      if (!isOpen) {
        setSpace(null);
        setReturnTo(null);
      }
      onOpenChange(isOpen);
    },
    [onOpenChange]
  );

  return (
    <AttachSourcePickerDialog<AttachableDocument>
      {...props}
      onOpenChange={changeOpen}
      icon={Library}
      itemIcon={FileText}
      words={space ? SPACE_WORDS : WORDS}
      needle={needle}
      onNeedleChange={setNeedle}
      page={page}
      searchKey={space?.id ?? 'every-space'}
      toolbar={space ? <SpaceToolbar space={space} onBack={backToSpaces} /> : undefined}
      stage={
        door !== 'on' ? (
          <ClosedDoor door={door} />
        ) : browsing ? (
          <SpaceList state={spaces} onOpen={openSpace} returnTo={returnTo} onReturned={returned} />
        ) : undefined
      }
      idOf={doc => doc.id}
      labelOf={doc => doc.original_filename}
      nameOf={doc => doc.original_filename}
      metaOf={doc => <DocumentMeta doc={doc} withSpace={space === null} />}
      copy={doc =>
        apiClient.post<AttachmentCreated>('/attachments/from-knowledge-document', {
          space_id: doc.space_id,
          document_id: doc.id,
        })
      }
      refusals={REFUSAL_KEYS}
      unavailableOf={unavailableReason}
    />
  );
}
