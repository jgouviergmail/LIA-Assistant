'use client';

import dynamic from 'next/dynamic';
import { memo, useRef, useState, type ComponentProps, type ReactNode, type RefObject } from 'react';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import type { ProposalReviewModel } from '@/hooks/useProposalReview';
import type { WritingDraft } from '@/hooks/useWritingDraft';
import type { NativeWritingDraft } from '@/hooks/useWritingNativeDraft';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { HeldHeight } from './HeldHeight';
import { ProposalReviewControls } from './ProposalReviewControls';
import { WritingEditorContent } from './WritingEditorContent';
import { WritingEditorLayout } from './WritingEditorLayout';
import { WRITING_BESIDE_QUERY } from './WritingTools';

const NativeWordEditor = dynamic(() => import('./NativeWordEditor'), { ssr: false });
const NativeWordProposal = dynamic(() => import('./NativeWordProposal'), { ssr: false });
const TextProposalReader = dynamic(() => import('./TextProposalReader'), { ssr: false });
type DocumentProps = Omit<
  ComponentProps<typeof WritingEditorContent>,
  'nativeEditor' | 'proposalReader' | 'reading'
>;

/** The reader and the document, one over the other in a single cell: neither moves the page. */
const STACK = 'grid min-w-0 [&>*]:col-start-1 [&>*]:row-start-1';

/**
 * A pending proposal in the reader; on a phone its controls stand above it, and once it is
 * decided the focus lands on `onDecided`'s target instead of being dropped with the reader.
 */
function ProposalReader({
  lng,
  review,
  onDecided,
}: {
  lng: Language;
  review: ProposalReviewModel;
  onDecided: () => void;
}) {
  const { t } = useTranslation(lng);
  const beside = useMediaQuery(WRITING_BESIDE_QUERY);
  const Reader = review.review?.format === 'docx' ? NativeWordProposal : TextProposalReader;
  return (
    <section aria-label={t('writing.review.region')} className="min-w-0 space-y-3">
      {!beside && (
        <div className="sticky top-[var(--writing-header-bottom,0px)] z-10 rounded-surface border bg-card p-3">
          <ProposalReviewControls lng={lng} review={review} onDecided={onDecided} />
        </div>
      )}
      <Reader key={review.proposal?.id} lng={lng} review={review} />
    </section>
  );
}

function EditingDocument({
  document,
  native,
  proposal,
  onDecided,
}: {
  document: DocumentProps;
  native: NativeWritingDraft;
  proposal: ProposalReviewModel;
  onDecided: () => void;
}) {
  // The reader opens a proposal under the document, which keeps its place on screen, and
  // takes its place once its own page is laid out (or it has a failure to tell). Hiding the
  // document first made the page shorter than the place the person had scrolled to, and the
  // browser sent the window back to the top.
  const reading = proposal.onScreen;
  // The document stays mounted under a proposal: its Undo, selection and autosave are kept.
  const readOnly = document.readOnly || proposal.awaited;
  const reader = proposal.inReader ? (
    <div className={reading ? 'min-w-0' : 'pointer-events-none invisible min-w-0'}>
      <ProposalReader lng={document.lng} review={proposal} onDecided={onDecided} />
    </div>
  ) : undefined;
  // What changed is shown once the document stands in front again.
  const landing = reading ? null : document.landing;
  const nativeEditor = native.enabled ? (
    <div className={STACK}>
      {reader}
      {/* An accepted proposal, a restored version: the page keeps its length while it reloads. */}
      <HeldHeight holding={!native.ready} hidden={reading} className="min-w-0">
        <NativeWordEditor
          key={native.epoch}
          lng={document.lng}
          snapshot={document.draft.base}
          native={native}
          readOnly={readOnly}
          onSelect={document.onSelect}
          landing={landing}
          onLanded={document.onLanded}
        />
      </HeldHeight>
    </div>
  ) : undefined;
  return (
    <WritingEditorContent
      {...document}
      landing={landing}
      readOnly={readOnly}
      nativeEditor={nativeEditor}
      proposalReader={native.enabled ? undefined : reader}
      reading={!native.enabled && reading}
    />
  );
}

function BackgroundSaveStatus({
  shown,
  draft,
  children,
}: {
  shown: boolean;
  draft: WritingDraft;
  children: ReactNode;
}) {
  if (!shown || (!draft.dirty && draft.status === 'saved')) return null;
  return children;
}

/** The two tabs: they change with the tab chosen, never with the words typed. */
const PaneTabs = memo(function PaneTabs({
  lng,
  editTab,
}: {
  lng: Language;
  editTab: RefObject<HTMLButtonElement | null>;
}) {
  const { t } = useTranslation(lng);
  return (
    <TabsList className="h-auto max-w-full flex-wrap justify-start">
      {(['edit', 'history'] as const).map(value => (
        <TabsTrigger key={value} value={value} ref={value === 'edit' ? editTab : undefined}>
          {t(`writing.${value}`)}
        </TabsTrigger>
      ))}
    </TabsList>
  );
});

/** Document modes own presentation; the workspace remains the revision/decision authority. */
export function WritingDocumentPanes({
  lng,
  document,
  native,
  proposal,
  review,
  history,
}: {
  lng: Language;
  document: DocumentProps;
  native: NativeWritingDraft;
  proposal: ProposalReviewModel;
  review: ReactNode;
  history: ReactNode;
}) {
  const [tab, setTab] = useState('edit');
  // Where the focus waits after a decision taken above the reader: a tab, which opens no
  // keyboard on a phone. An accepted proposal then brings it to what changed in the document.
  const editTab = useRef<HTMLButtonElement>(null);
  const { draft, saveStatus } = document;
  return (
    <Tabs
      value={tab}
      className="min-w-0"
      onValueChange={value => {
        setTab(value);
        if (draft.dirty && draft.status === 'saved') void draft.save();
      }}
    >
      <PaneTabs lng={lng} editTab={editTab} />
      <BackgroundSaveStatus shown={tab === 'history'} draft={draft}>
        {saveStatus}
      </BackgroundSaveStatus>
      <TabsContent value="edit" forceMount className="data-[state=inactive]:hidden">
        <WritingEditorLayout
          lng={lng}
          insertable={draft.base.document.format === 'md'}
          review={review}
          document={
            <EditingDocument
              document={document}
              native={native}
              proposal={proposal}
              onDecided={() => editTab.current?.focus()}
            />
          }
        />
      </TabsContent>
      <TabsContent value="history">{history}</TabsContent>
    </Tabs>
  );
}
