'use client';

import Link from 'next/link';
import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useWritingDocument } from '@/hooks/useWriting';
import { useWritingDraft } from '@/hooks/useWritingDraft';
import { useWritingNavigation } from '@/hooks/useWritingNavigation';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { needsWordReview, writingAvailable } from '@/lib/writing/availability';
import { firstChange, type WritingLanding } from '@/lib/writing/first-change';
import { sameWritingSelection } from '@/lib/writing/selection';
import { ArrowLeft, FilePenLine } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { SectionHeader } from '@/components/ui/section-header';
import { useConfirm } from '@/components/ui/use-confirm';
import { Skeleton } from '@/components/ui/skeleton';
import type { WritingSelection, WritingSnapshot } from '@/types/writing';
import { WritingSaveStatus } from './WritingSaveStatus';
import { WritingHistory } from './WritingHistory';
import { WritingReviewPanel } from './WritingReviewPanel';
import { WritingAssistForm } from './WritingAssistForm';
import { WritingLifecycle } from './WritingLifecycle';
import { WritingDocumentPanes } from './WritingDocumentPanes';
import { NativeWordLayout } from './NativeWordLayout';
import { WordInsertionContext } from './WordInsertionContext';
import { useWritingInsertion } from '@/hooks/useWritingInsertion';
import { useWritingNativeDraft } from '@/hooks/useWritingNativeDraft';
import { useProposalReview } from '@/hooks/useProposalReview';

export function WritingWorkspace({ lng, id }: { lng: Language; id: string }) {
  const { user } = useAuth();
  return user?.is_active ? (
    <OwnedWorkspace key={`${user.id}:${id}`} owner={user.id} lng={lng} id={id} />
  ) : null;
}

function OwnedWorkspace({ lng, owner, id }: { lng: Language; owner: string; id: string }) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const source = useWritingDocument(id, true, true);
  if (source.data)
    return (
      <WritingEditor
        initial={source.data}
        lng={lng}
        owner={owner}
        canWrite={
          writingAvailable(config) &&
          (source.data.document.format !== 'docx' || config?.features.writing_docx_enabled === true)
        }
      />
    );
  if (source.error)
    return (
      <section className="space-y-2">
        <p role="alert">{t('writing.loadError')}</p>
        <RetryButton
          busy={source.loading || source.refreshing}
          onRetry={() => void source.refetch()}
        >
          {t('writing.retry')}
        </RetryButton>
      </section>
    );
  return (
    <>
      <LoadingAnnouncement />
      <Skeleton className="h-96 w-full rounded-lg" />
    </>
  );
}

function WritingEditor({
  initial,
  owner,
  lng,
  canWrite,
}: {
  initial: WritingSnapshot;
  owner: string;
  lng: Language;
  canWrite: boolean;
}) {
  const { t } = useTranslation(lng);
  const { user } = useAuth();
  const [workspaceBusy, setWorkspaceBusy] = useState(false);
  const [selection, setSelection] = useState<WritingSelection | null>(null);
  // The editor shows a range it could not hand over: said beside « Passage », never silent.
  const [selectionRefused, setSelectionRefused] = useState(false);
  const select = useCallback((value: WritingSelection | null, refused = false) => {
    // Editors say their selection whenever they read it: the same passage is the same state.
    setSelection(previous => (sameWritingSelection(previous, value) ? previous : value));
    setSelectionRefused(refused);
  }, []);
  const { refetchVerified, data: latest } = useWritingDocument(initial.document.id, false, true);
  const editor = useRef<HTMLTextAreaElement>(null);
  const native = useWritingNativeDraft(
    initial.document.format === 'docx' && !!initial.native_editor
  );
  const draft = useWritingDraft(owner, initial, canWrite && !initial.document.archived, native);
  const [nativeSource, setNativeSource] = useState(initial);
  // Where the document shows itself once the version an acceptance wrote is open in it.
  const [landing, setLanding] = useState<WritingLanding | null>(null);
  const layout = useMemo(
    () =>
      nativeSource.word_layout && {
        pictureLabels: {
          image: t('writing.insertion.picture'),
          unavailable: t('writing.insertion.unavailable'),
        },
        paragraphs: nativeSource.word_layout.map((paragraph, index) => ({
          ...paragraph,
          sourceText: nativeSource.word_blocks?.[index]?.text,
        })),
        structure: nativeSource.word_structure,
      },
    [nativeSource, t]
  );
  const { confirm, confirmDialog } = useConfirm();
  const canEdit = canWrite && !draft.base.document.archived;
  const saved = !draft.dirty && draft.status === 'saved' && !workspaceBusy;
  const ready = canEdit && saved;
  const adopt = (snapshot: WritingSnapshot, arrival: WritingLanding | null = null) => {
    if (snapshot.word_layout?.length) setNativeSource(snapshot);
    select(null);
    // A landing belongs to one version: whatever replaces the document drops the one before.
    setLanding(arrival);
    draft.adopt(snapshot);
  };
  const review = useProposalReview({
    head: draft.base,
    ready,
    author: user?.full_name?.trim() || t('writing.review.you'),
    // An accepted proposal opens the document on the start of what it changed.
    onAccepted: snapshot =>
      adopt(snapshot, {
        revision: snapshot.document.revision,
        place: firstChange(draft.base, snapshot),
      }),
  });
  const proposalModified = review.dirty;
  // The question names what following a link would lose.
  const confirmLeave = useCallback(
    () =>
      confirm(
        proposalModified
          ? {
              title: t('writing.review.discard'),
              confirmLabel: t('writing.review.discardAction'),
              cancelLabel: t('writing.review.keepAction'),
            }
          : {
              title: t('writing.leaveDraft'),
              confirmLabel: t('writing.leaveAction'),
              cancelLabel: t('writing.stayAction'),
            }
      ),
    [confirm, t, proposalModified]
  );
  // What the person changed in a proposal holds a link like an unsaved draft.
  useWritingNavigation(draft, confirmLeave, proposalModified);
  const insertion = useWritingInsertion({
    owner,
    draft,
    selection,
    canEdit,
    onApply: snapshot => adopt(snapshot),
    onBusy: setWorkspaceBusy,
  });

  const saveStatus = (
    <WritingSaveStatus
      lng={lng}
      draft={draft}
      canEdit={canEdit}
      latest={latest}
      onReadRemote={() => void refetchVerified()}
      onAdoptRemote={snapshot => {
        adopt(snapshot);
        editor.current?.focus();
      }}
    />
  );

  return (
    <section className="w-full min-w-0 space-y-4 pb-8">
      {confirmDialog}
      <WorkspaceHeader
        lng={lng}
        snapshot={draft.base}
        actions={
          <WritingLifecycle
            lng={lng}
            owner={owner}
            snapshot={draft.base}
            ready={saved}
            canWrite={canWrite}
            onBusy={setWorkspaceBusy}
          />
        }
      />
      <NativeWordLayout.Provider value={layout}>
        <WordInsertionContext.Provider
          value={{
            ...insertion,
            cellLimit: draft.base.word_table_cell_limit ?? 0,
            byteLimit: draft.base.word_image_byte_limit ?? 0,
            message: t('writing.insertion.hint'),
          }}
        >
          <WritingDocumentPanes
            lng={lng}
            native={native}
            document={{
              saveStatus,
              lng,
              draft,
              editor,
              readOnly: !canEdit || workspaceBusy || review.deciding,
              selection,
              onSelect: select,
              landing,
              onLanded: () => setLanding(null),
            }}
            proposal={review}
            review={
              <WritingReviewPanel lng={lng} review={review}>
                {(refresh, reveal) => (
                  <WritingAssistForm
                    lng={lng}
                    head={draft.base}
                    selection={selection}
                    selectionRefused={selectionRefused}
                    ready={ready}
                    waiting={canEdit && !saved}
                    refresh={refresh}
                    reveal={reveal}
                  />
                )}
              </WritingReviewPanel>
            }
            history={
              <WritingHistory
                lng={lng}
                head={draft.base}
                ready={ready}
                onApply={snapshot => adopt(snapshot)}
                onBusy={setWorkspaceBusy}
              />
            }
          />
        </WordInsertionContext.Provider>
      </NativeWordLayout.Provider>
    </section>
  );
}

function WorkspaceHeader({
  lng,
  snapshot,
  actions,
}: {
  lng: Language;
  snapshot: WritingSnapshot;
  actions: ReactNode;
}) {
  const { t } = useTranslation(lng);
  const reviewPending = needsWordReview(snapshot);

  return (
    <>
      <Button variant="ghost" asChild>
        <Link href={`/${lng}/dashboard/writing`}>
          <ArrowLeft aria-hidden="true" />
          {t('writing.back')}
        </Link>
      </Button>
      <SectionHeader
        level={1}
        icon={FilePenLine}
        title={snapshot.document.title}
        actions={actions}
      />
      {reviewPending && (
        <p className="rounded-lg border bg-card p-3 text-sm">{t('writing.wordReviewPending')}</p>
      )}
    </>
  );
}
