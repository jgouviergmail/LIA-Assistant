'use client';

import { useEffect, useId, useMemo, useRef, useState, type ReactNode, type Ref } from 'react';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import type { ProposalReviewModel } from '@/hooks/useProposalReview';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { History } from '@/lib/icons';
import type { WritingProposal } from '@/types/writing';
import { Disclosure } from '@/components/ui/disclosure';
import { Label } from '@/components/ui/label';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { RetryButton } from '@/components/ui/retry-button';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useConfirm } from '@/components/ui/use-confirm';
import { ProposalReviewControls } from './ProposalReviewControls';
import { WRITING_BESIDE_QUERY } from './WritingTools';

const PROPOSAL_EMOJI = {
  accepted: '✅',
  rejected: '❌',
  pending: '⏳',
  stale: '⏳',
} satisfies Record<WritingProposal['state'] | 'stale', string>;

interface ProposalOption {
  proposal: WritingProposal;
  title: string;
  emoji: string;
  status: string;
  date: string;
}

function ProposalLabel({ option }: { option: ProposalOption }) {
  return (
    <span className="flex w-full min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-start">
      <span className="flex min-w-0 items-center gap-1.5">
        <span className="min-w-0 font-medium">{option.title}</span>
        <span className="shrink-0" aria-hidden="true" title={option.status}>
          {option.emoji}
        </span>
        <span className="sr-only">{option.status}</span>
      </span>
      <time
        dateTime={option.proposal.created_at}
        className="ms-auto shrink-0 whitespace-nowrap text-end text-xs tabular-nums text-muted-foreground"
      >
        {option.date}
      </time>
    </span>
  );
}

/** Ask before dropping what the person changed in a proposal: it exists nowhere else. */
function useDiscardGuard(lng: Language, review: ProposalReviewModel) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const kept = async () =>
    !review.dirty ||
    (await confirm({
      title: t('writing.review.discard'),
      confirmLabel: t('writing.review.discardAction'),
      cancelLabel: t('writing.review.keepAction'),
    }));
  return { kept, confirmDialog };
}

export function WritingReviewPanel({
  lng,
  review,
  children,
}: {
  lng: Language;
  review: ProposalReviewModel;
  children?: (refresh: () => Promise<void>, reveal: (proposal: string) => void) => ReactNode;
}) {
  const { t } = useTranslation(lng);
  const { list } = review;
  const selectId = useId();
  const selectRef = useRef<HTMLButtonElement>(null);
  const card = useRef<HTMLElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const { kept, confirmDialog } = useDiscardGuard(lng, review);
  const options = useMemo(
    () =>
      (list.data ?? []).map((proposal, index, proposals): ProposalOption => {
        const state = proposal.stale ? 'stale' : proposal.state;
        return {
          proposal,
          title: t('writing.proposal', { number: proposals.length - index }),
          emoji: PROPOSAL_EMOJI[state],
          status: t(`writing.proposalState.${state}`),
          date: formatDate(proposal.created_at, lng, { dateStyle: 'short', timeStyle: 'short' }),
        };
      }),
    [list.data, lng, t]
  );
  const latest = options[0];
  // The proposal shown stays shown while others arrive: only a choice, or a proposal the
  // person just asked for, moves the reader (never one being modified).
  const pinned = active ?? review.proposal?.id;
  const selected = options.find(option => option.proposal.id === pinned) ?? latest;
  const pending = options.filter(option => option.proposal.state === 'pending').length;
  const selectLabel = t('writing.chooseProposal');
  const shown = open ? (selected?.proposal ?? null) : null;
  const { open: show } = review;

  useEffect(() => {
    show(shown);
  }, [show, shown]);

  const reveal = (proposal: string) => {
    // A proposal being modified is never swapped for a new one: the badge says it arrived.
    if (review.dirty) return;
    setActive(proposal);
    setOpen(true);
  };

  return (
    <div className="min-w-0 space-y-4">
      {confirmDialog}
      {children?.(list.refetch, reveal)}
      <Disclosure
        title={t('writing.proposalHistory')}
        icon={History}
        meta={!open && latest && <ProposalLabel option={latest} />}
        surface="nested"
        keepMounted
        open={open}
        onOpenChange={next => {
          if (next) setOpen(true);
          else void kept().then(close => close && setOpen(false));
        }}
        badge={
          pending > 0 ? (
            <span role="status">
              <span aria-hidden="true">{pending}</span>
              <span className="sr-only">{t('writing.proposalsToReview', { count: pending })}</span>
            </span>
          ) : undefined
        }
        badgeClassName="bg-primary/10 text-primary"
      >
        <div aria-busy={list.loading} className="space-y-3">
          {list.error && <p role="alert">{t('writing.loadError')}</p>}
          {list.data?.length === 0 && (
            <p className="text-sm text-muted-foreground">{t('writing.noProposals')}</p>
          )}
          {selected && (
            <>
              <div className="space-y-1.5">
                <Label htmlFor={selectId}>{selectLabel}</Label>
                <Select
                  value={selected.proposal.id}
                  onValueChange={value => void kept().then(change => change && setActive(value))}
                  busy={review.deciding}
                >
                  <SelectTrigger
                    id={selectId}
                    ref={selectRef}
                    aria-describedby={`${selectId}-value`}
                    className="h-auto min-h-11 gap-2 [&>span]:line-clamp-none [&>span]:min-w-0 [&>span]:flex-1 [&>svg]:shrink-0"
                  >
                    <SelectValue id={`${selectId}-value`} />
                  </SelectTrigger>
                  <SelectContent
                    aria-label={selectLabel}
                    className="w-[var(--radix-select-trigger-width)]"
                  >
                    {options.map(option => (
                      <SelectItem
                        key={option.proposal.id}
                        value={option.proposal.id}
                        textValue={option.title}
                        className="[&>span:last-child]:min-w-0 [&>span:last-child]:flex-1"
                      >
                        <ProposalLabel option={option} />
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <ReviewCard
                ref={card}
                lng={lng}
                proposal={selected.proposal}
                review={review}
                onDecided={() => {
                  // Focus inside the card returns to the list once its controls go away.
                  if (card.current?.contains(document.activeElement)) selectRef.current?.focus();
                }}
              />
            </>
          )}
        </div>
      </Disclosure>
    </div>
  );
}

interface CardProps {
  lng: Language;
  proposal: WritingProposal;
  review: ProposalReviewModel;
}

/**
 * What a pending proposal shows in the panel until the reader shows it: one wait, from the
 * request for its material to its page laid out under the document, or the failure to read it.
 */
function PendingBody({ lng, proposal, review }: CardProps) {
  const { t } = useTranslation(lng);
  if (!proposal.summary.has_changes) return null;
  if (review.reviewError)
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        {t('writing.review.unavailable')}
        <RetryButton
          type="button"
          size="sm"
          busy={review.reviewReading}
          onRetry={() => void review.retryReview()}
        >
          {t('writing.retry')}
        </RetryButton>
      </div>
    );
  const opening = review.reviewLoading || (review.inReader && !review.onScreen);
  return opening ? <LoadingSpinner spinnerColor="muted" /> : null;
}

/**
 * Where a pending proposal is decided: beside the document on a wide screen; on a phone, above
 * the document when the reader shows it, here otherwise (a note).
 */
function PendingActions({ lng, review, onDecided }: CardProps & { onDecided: () => void }) {
  const { t } = useTranslation(lng);
  const beside = useMediaQuery(WRITING_BESIDE_QUERY);
  if (beside || !review.inReader)
    return <ProposalReviewControls lng={lng} review={review} onDecided={onDecided} />;
  return <p className="text-sm text-muted-foreground">{t('writing.review.inReader')}</p>;
}

function ReviewCard({
  ref,
  lng,
  proposal,
  review,
  onDecided,
}: CardProps & { ref: Ref<HTMLElement>; onDecided: () => void }) {
  // The card always shows the proposal the review holds: the panel opens it first.
  const pending = proposal.state === 'pending' && review.proposal?.id === proposal.id;
  return (
    <article ref={ref} className="space-y-3 border-t pt-4">
      <ReviewContext lng={lng} summary={proposal.summary} />
      {pending && <PendingBody lng={lng} proposal={proposal} review={review} />}
      <CitedSources items={proposal.summary.sources} />
      {pending && (
        <PendingActions lng={lng} proposal={proposal} review={review} onDecided={onDecided} />
      )}
    </article>
  );
}

function ReviewContext({ lng, summary }: { lng: Language; summary: WritingProposal['summary'] }) {
  const { t } = useTranslation(lng);
  const web = summary.source_status.web;
  const knowledge = summary.source_status.knowledge;
  const showWeb = web !== 'not_requested';
  const showKnowledge = knowledge === 'used' || knowledge === 'unavailable';
  return (
    <>
      {summary.partial && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('writing.partialContext')}
        </p>
      )}
      {(showWeb || showKnowledge) && (
        <ul className="space-y-1 text-sm text-muted-foreground">
          {showWeb && (
            <li>
              {t('writing.sourceWeb')} · {t(`writing.sourceState.${web}`)}
            </li>
          )}
          {showKnowledge && (
            <li>
              {t('writing.sourceKnowledge')} · {t(`writing.sourceState.${knowledge}`)}
            </li>
          )}
        </ul>
      )}
      {summary.note && <p className="whitespace-pre-wrap break-words">{summary.note}</p>}
    </>
  );
}

function CitedSources({ items }: { items: WritingProposal['summary']['sources'] }) {
  if (items.length === 0) return null;
  return (
    <ul className="list-inside list-disc space-y-1 text-sm">
      {items.map(item => (
        <li key={item.key}>
          {item.url && /^https?:\/\//i.test(item.url) ? (
            <a
              href={item.url}
              rel="noopener noreferrer"
              target="_blank"
              className="text-primary underline"
            >
              {item.title}
            </a>
          ) : (
            item.title
          )}
        </li>
      ))}
    </ul>
  );
}
