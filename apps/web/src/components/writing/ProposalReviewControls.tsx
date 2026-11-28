'use client';

import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import {
  refusalCode,
  type ProposalDecision,
  type ProposalReviewModel,
} from '@/hooks/useProposalReview';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { ChevronDown, ChevronUp, Eraser } from '@/lib/icons';
import type { ProposalView } from '@/lib/writing/proposal-reader';

const VIEWS: readonly ProposalView[] = ['initial', 'revision', 'final'];
/** What each refusal of a decision says; any other failure says the decision was not applied. */
const DECISION_ERRORS: Record<string, string> = {
  writing_review_unchanged: 'writing.review.unchanged',
  writing_review_unresolved: 'writing.review.unresolved',
  writing_selection_conflict: 'writing.review.stale',
  writing_revision_conflict: 'writing.review.stale',
  writing_proposal_decided: 'writing.review.decided',
  writing_review_too_large: 'writing.review.tooLarge',
  writing_review_export: 'writing.review.exportFailed',
};

/** Whether a press is refused: the attribute says it, the guard enforces it. */
function held(value: boolean) {
  return value || undefined;
}

type Props = { lng: Language; review: ProposalReviewModel };

/** How the reader shows a proposal, and its changes one by one. */
function ProposalViews({ lng, review }: Props) {
  const { t } = useTranslation(lng);
  const { modifying, engine } = review;
  const walkable = (review.view === 'revision' || modifying) && engine.total > 0;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div role="group" aria-label={t('writing.review.views')} className="flex flex-wrap gap-2">
        {VIEWS.map(view => (
          <FilterChip
            key={view}
            size="compact"
            label={t(`writing.review.${view}`)}
            active={review.view === view}
            aria-disabled={held(modifying && view !== 'revision')}
            className="aria-disabled:opacity-60"
            onToggle={() => review.setView(view)}
          />
        ))}
      </div>
      {walkable && (
        <div className="ms-auto flex gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t('writing.review.previous')}
            title={t('writing.review.previous')}
            onClick={review.previous}
          >
            <ChevronUp aria-hidden="true" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t('writing.review.next')}
            title={t('writing.review.next')}
            onClick={review.next}
          >
            <ChevronDown aria-hidden="true" />
          </Button>
        </div>
      )}
    </div>
  );
}

/** While the person modifies a proposal: what the colours say, and one change removed. */
function Modifying({ lng, review }: Props) {
  const { t } = useTranslation(lng);
  const withdrawable = review.engine.withdrawable;
  return (
    <div className="space-y-2">
      <p className="text-sm text-muted-foreground">{t('writing.review.modifying')}</p>
      <Button
        type="button"
        variant="outline"
        size="sm"
        aria-disabled={held(!withdrawable)}
        className="aria-disabled:opacity-60"
        onClick={() => {
          if (withdrawable) review.withdraw();
        }}
      >
        <Eraser aria-hidden="true" />
        {t('writing.review.withdraw')}
      </Button>
    </div>
  );
}

/** Accept and « Modifier »: only for a proposal that changes the document. */
function ChangeActions({
  lng,
  review,
  decide,
}: Props & { decide: (choice: ProposalDecision) => void }) {
  const { t } = useTranslation(lng);
  const { review: material, modifying, deciding, canDecide } = review;
  // « Modifier » edits the proposal in the reader: it waits for the reader to open it.
  const loaded = material !== undefined && review.inReader && review.attached;
  // Leaving « Modifier » is the person's own act: it never waits for a save or a head.
  const editable = modifying ? !deciding : canDecide && loaded && !deciding;
  return (
    <>
      <Button
        type="button"
        isLoading={deciding}
        aria-disabled={held(!canDecide)}
        onClick={() => {
          if (canDecide && !deciding) decide('accept');
        }}
      >
        {t('writing.accept')}
      </Button>
      <Button
        type="button"
        variant="outline"
        aria-disabled={held(!editable)}
        className="aria-disabled:opacity-60"
        onClick={() => {
          if (!editable) return;
          if (modifying) review.cancel();
          else void review.modify();
        }}
      >
        {t(modifying ? 'writing.review.cancelModify' : 'writing.review.modify')}
      </Button>
    </>
  );
}

function refusalOf(error: Error | null): string | null {
  // A decision cancelled by the person is no failure to tell.
  const code = refusalCode(error);
  if (!error || code === 'writing_review_cancelled') return null;
  return DECISION_ERRORS[code ?? ''] ?? 'writing.changeError';
}

/**
 * The review of one pending proposal: how the reader shows it, its changes one by one, and
 * the decision. Shown in the panel on a wide screen, above the document on a phone.
 */
export function ProposalReviewControls({
  lng,
  review,
  onDecided,
}: Props & { onDecided?: () => void }) {
  const { t } = useTranslation(lng);
  const material = review.review;
  const refusal = refusalOf(review.decisionError);
  const decide = (choice: ProposalDecision) => {
    // Focus moves on only once the proposal is decided: a refusal keeps the person here.
    void review.decide(choice).then(decided => decided && onDecided?.());
  };
  return (
    <div className="space-y-3">
      {review.inReader && <ProposalViews lng={lng} review={review} />}
      {review.inReader && review.modifying && <Modifying lng={lng} review={review} />}
      {material?.pending_word_revisions && (
        <p className="text-sm text-muted-foreground">{t('writing.review.foreignRevisions')}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {review.proposal?.summary.has_changes && (
          <ChangeActions lng={lng} review={review} decide={decide} />
        )}
        <Button
          type="button"
          variant="outline"
          aria-disabled={held(review.deciding)}
          className="aria-disabled:opacity-60"
          onClick={() => {
            if (!review.deciding) decide('reject');
          }}
        >
          {t('writing.reject')}
        </Button>
      </div>
      {refusal && <p role="alert">{t(refusal)}</p>}
    </div>
  );
}
