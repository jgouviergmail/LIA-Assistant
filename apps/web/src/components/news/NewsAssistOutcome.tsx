'use client';

/**
 * One act of the News assistant on screen: its answer once written, and until then where
 * it stands in plain words.
 *
 * Reading an act never starts another: the screen observes it (a bounded number of reads,
 * paused off-screen) and offers a check when that budget is spent. An act that ended without
 * an answer can be asked again once its cost is settled; one whose outcome is unknown can only
 * be REPLACED, and the person is told that this is a second paid act before it leaves.
 */

import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { useNewsAssistResult, type NewsAssistAct } from '@/hooks/useNewsAssist';
import type { Language } from '@/i18n/settings';
import { RefreshCw } from '@/lib/icons';
import { assistPhase, assistRetryable } from '@/lib/news/assist';
import { newsErrorKey } from '@/lib/news/errors';
import { sameLanguage } from '@/lib/language-match';
import type { NewsAssistView } from '@/types/news';
import { NewsAssistAnswer } from './NewsAssistAnswer';
import { NewsFactClaims, NewsFactVerdicts, type NewsFactChain } from './NewsFactCheck';

/** The shape of an answer being written: a few lines of text. */
function WritingSkeleton() {
  return (
    <div className="space-y-2" aria-hidden="true">
      <Skeleton className="h-4 w-11/12" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-4/5" />
    </div>
  );
}

/** What a read act shows: its answer, or where it stands in plain words. */
function OutcomeBody({
  value,
  lng,
  chain,
}: {
  value: NewsAssistView;
  lng: Language;
  chain?: NewsFactChain;
}) {
  const { t } = useTranslation();
  if (!sameLanguage(value.language, lng)) {
    return <InfoBox>{t('news.feed.language_pending')}</InfoBox>;
  }
  const phase = assistPhase(value);
  if (phase === 'ready') {
    // A fact-check's two acts are read in their own shape; every other act is an answer.
    if (value.fact_check) return <NewsFactVerdicts value={value} lng={lng} />;
    if (value.claims) return <NewsFactClaims value={value} lng={lng} chain={chain} />;
    return <NewsAssistAnswer value={value} lng={lng} />;
  }
  if (phase === 'working') {
    return (
      <div className="space-y-2">
        <p role="status" className="text-sm text-muted-foreground">
          {t('news.ai.states.working')}
        </p>
        <WritingSkeleton />
      </div>
    );
  }
  return (
    <p role="status" className="text-sm text-muted-foreground">
      {t(`news.ai.states.${phase}`)}
    </p>
  );
}

/** What may be done about an act that has no answer: read again, ask again, replace. */
function OutcomeControls({
  uncertain,
  retryable,
  checkable,
  checking,
  asking,
  onCheck,
  onRetry,
  onReplace,
}: {
  /** The outcome is unknown: a new act would be a second paid one. */
  uncertain: boolean;
  /** The act ended without an answer and its cost is settled. */
  retryable: boolean;
  /** Reading again may learn something: the observation paused, or the outcome is unknown. */
  checkable: boolean;
  checking: boolean;
  asking: boolean;
  onCheck: () => void;
  onRetry: () => void;
  onReplace: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center gap-2">
      {/* An unknown outcome may be settled later by the server: reading again asks nothing new. */}
      {checkable ? (
        <Button variant="outline" size="sm" isLoading={checking} onClick={onCheck}>
          <RefreshCw aria-hidden="true" />
          {t('news.jobs.check')}
        </Button>
      ) : null}
      {retryable ? (
        <Button variant="outline" size="sm" isLoading={asking} onClick={onRetry}>
          {t('news.jobs.retry')}
        </Button>
      ) : null}
      {uncertain ? (
        <Button variant="outline" size="sm" isLoading={asking} onClick={onReplace}>
          {t('news.jobs.new_request')}
        </Button>
      ) : null}
    </div>
  );
}

export function NewsAssistOutcome({
  act,
  lng,
  active,
  allowed,
  chain,
}: {
  /** The act shown, and the way to ask it again. */
  act: NewsAssistAct;
  lng: Language;
  /** Whether the surface is open: a folded one observes nothing. */
  active: boolean;
  /** Whether a new paid act may be asked now. */
  allowed: boolean;
  /** How a list of claims hands over to its verdicts; absent where no check is offered. */
  chain?: NewsFactChain;
}) {
  const { t } = useTranslation();
  const id = act.asked?.id ?? '';
  const read = useNewsAssistResult(id, lng, active && Boolean(id));
  const region = useRef<HTMLDivElement>(null);
  const { confirm, confirmDialog } = useConfirm();
  if (!act.asked) return null;
  const value = read.data ?? null;
  const uncertain = value !== null && assistPhase(value) === 'uncertain';
  const replace = async () => {
    if (
      await confirm({
        title: t('news.jobs.new_title'),
        description: t('news.jobs.new_help'),
        confirmLabel: t('news.jobs.new_confirm'),
        destructive: false,
      })
    )
      void act.again(true);
  };
  return (
    <div ref={region} tabIndex={-1} className="space-y-3" aria-busy={read.refreshing}>
      <ReadFailure
        reads={[read]}
        message={t(newsErrorKey(read.error))}
        retryLabel={t('common.retry')}
        onRecovered={() => region.current?.focus()}
      />
      {read.loading ? (
        <>
          <LoadingAnnouncement />
          <WritingSkeleton />
        </>
      ) : null}
      {value && !read.error ? <OutcomeBody value={value} lng={lng} chain={chain} /> : null}
      <OutcomeControls
        uncertain={allowed && uncertain}
        retryable={allowed && value !== null && assistRetryable(value)}
        checkable={read.paused || uncertain}
        checking={read.refreshing}
        asking={act.loading}
        onCheck={() =>
          void read.check().catch(() => {
            /* ReadFailure owns the error. */
          })
        }
        onRetry={() => void act.again(false)}
        onReplace={() => void replace()}
      />
      {confirmDialog}
    </div>
  );
}
