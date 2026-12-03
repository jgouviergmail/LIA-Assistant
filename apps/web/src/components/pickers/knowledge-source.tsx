'use client';

/**
 * The person's knowledge spaces as a picker's source — every space, active or not (ADR-295).
 *
 * The chat's search reads the ACTIVE spaces alone, so a document of a paused space was
 * unreachable from a question. A picker of this source opens on the person's spaces (a paused one
 * is named and badged, never hidden), each with the number of its indexed documents — exactly the
 * rows its step lists, a lost original among them (listed with its reason, never ticked); choosing
 * one lists ITS documents, searched within it, and « All spaces » goes back. Typing before choosing
 * searches every space at once. The spaces' door is read by the picker that mounts the source and
 * handed down (`SpacesDoor`, ADR-280): nothing is read before the configuration is known, an
 * unreadable one is said, and a switch turned off since the dialog was offered stops every read.
 *
 * Shared by the chat's « + » (each pick attached as a COPY) and Rédaction (one document opened as
 * a draft, owner request 2026-12-03): what a picker DOES with a document is its own.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronLeft, ChevronRight, FileText, Library } from '@/lib/icons';

import { PickerReadError, PickerSkeleton } from '@/components/pickers/SourcePickerDialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { useAttachableDocuments } from '@/hooks/useAttachableDocuments';
import { useAttachableSpaces, type AttachableSpacesState } from '@/hooks/useAttachableSpaces';
import type { NeedlePageState } from '@/hooks/useNeedlePage';
import { formatFileSize } from '@/lib/format';
import type { AttachableDocument, RAGSpace } from '@/types/rag-spaces';

/**
 * The operator's switch of the spaces, as the picker mounting the source read it (ADR-280): the
 * module that calls a route the switch closes reads its door, and hands the verdict down.
 */
export interface SpacesDoor {
  /** `ragSpacesAvailable(config)`, or null while the configuration is not known. */
  open: boolean | null;
  /** The configuration could not be read. */
  failed: boolean;
}

type Door = 'unknown' | 'failed' | 'off' | 'on';

function doorOf({ open, failed }: SpacesDoor): Door {
  if (open !== null) return open ? 'on' : 'off';
  return failed ? 'failed' : 'unknown';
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
export function DocumentMeta({ doc, withSpace }: { doc: AttachableDocument; withSpace: boolean }) {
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
      <Button ref={back} type="button" variant="ghost" size="sm" onClick={onBack} className="-ml-2">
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

/** What a picker of the spaces shows; its words, and what it does with a pick, are its own. */
export interface KnowledgeSource {
  /** Whether the person is inside one space (its own search and emptiness words). */
  inSpace: boolean;
  needle: string;
  onNeedleChange: (needle: string) => void;
  page: NeedlePageState<AttachableDocument>;
  searchKey: string;
  toolbar: ReactNode;
  stage: ReactNode;
  /** The dialog's open state, told to the source so a closing forgets the space. */
  onOpenChange: (open: boolean) => void;
  icon: typeof Library;
  itemIcon: typeof FileText;
  idOf: (doc: AttachableDocument) => string;
  labelOf: (doc: AttachableDocument) => string;
  metaOf: (doc: AttachableDocument) => ReactNode;
}

/**
 * @param open - Whether the dialog is open: nothing is read while it is closed.
 * @param onOpenChange - The dialog's own open state, told after the source forgot its step.
 * @param spacesDoor - The spaces' switch as the caller read it at this opening: a switch turned
 *   off since the dialog was offered reads nothing, and the dialog says why.
 * @returns The source's pieces, for `SourcePickerDialog` or `AttachSourcePickerDialog`.
 */
export function useKnowledgeSource(
  open: boolean,
  onOpenChange: (open: boolean) => void,
  spacesDoor: SpacesDoor
): KnowledgeSource {
  const [needle, setNeedle] = useState('');
  const [space, setSpace] = useState<RAGSpace | null>(null);
  const [returnTo, setReturnTo] = useState<string | null>(null);
  const door = doorOf(spacesDoor);
  const live = open && door === 'on';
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

  return {
    inSpace: space !== null,
    needle,
    onNeedleChange: setNeedle,
    page,
    searchKey: space?.id ?? 'every-space',
    toolbar: space ? <SpaceToolbar space={space} onBack={backToSpaces} /> : undefined,
    stage:
      door !== 'on' ? (
        <ClosedDoor door={door} />
      ) : browsing ? (
        <SpaceList state={spaces} onOpen={openSpace} returnTo={returnTo} onReturned={returned} />
      ) : undefined,
    onOpenChange: changeOpen,
    icon: Library,
    itemIcon: FileText,
    idOf: doc => doc.id,
    labelOf: doc => doc.original_filename,
    metaOf: doc => <DocumentMeta doc={doc} withSpace={space === null} />,
  };
}

/**
 * A document whose stored original is gone stays searched, never picked (ADR-395). Only an
 * explicit `false` says so: an answer that did not carry the fact never greys a document out on
 * a guess.
 */
export function originalMissing(doc: AttachableDocument): string | null {
  return doc.original_available === false ? 'chat.knowledge_picker.original_missing' : null;
}
