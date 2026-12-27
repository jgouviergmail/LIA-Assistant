'use client';

/**
 * An article's words being prepared in the reader's language: where the preparation stands,
 * and what it costs.
 *
 * Opening a reader is the explicit request: the preparation starts once, and a re-observation
 * or a remount reuses its command. Text already in the reader's language is kept as it is,
 * for nothing; only what must be translated is paid. A preparation that ended without a text
 * can be asked again once its cost is settled; one whose outcome is unknown can only be
 * replaced, after the person is told that this is a second paid act.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { useAuth } from '@/hooks/useAuth';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { useNewsJob } from '@/hooks/useNewsJob';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import type { Language } from '@/i18n/settings';
import { formatEuro } from '@/lib/format';
import { Languages, RefreshCw } from '@/lib/icons';
import { newsCommand } from '@/lib/news/commands';
import { newsErrorKey } from '@/lib/news/errors';
import { newsJobPresentation } from '@/lib/news/job-presentation';
import type {
  NewsContentRef,
  NewsJob,
  NewsPreparation as Preparation,
  NewsTranslationCommand,
  NewsTranslationPart,
} from '@/types/news';

/** An act of this narrow block: its label wraps, on a phone at the largest text, inside it. */
const ACT = 'h-auto min-h-8 max-w-full whitespace-normal py-1.5 [overflow-wrap:anywhere]';

interface Props {
  reference: NewsContentRef;
  part: NewsTranslationPart;
  preparation: Preparation;
  lng: Language;
  allowed: boolean;
  onReady: () => Promise<void>;
}

/** Opening a reader is the explicit request. Re-observation and remounts reuse its command. */
export function NewsPreparation({ reference, part, preparation, lng, allowed, onReady }: Props) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const ownerId = user?.id;
  const writer = useNewsMutation<NewsTranslationCommand, NewsJob>('POST', false);
  const [submitted, setSubmitted] = useState<string | null>(null);
  const [storageFailed, setStorageFailed] = useState(false);
  const started = useRef(false);
  const jobId = submitted ?? preparation.job_id;
  const identity = `${lng}:${JSON.stringify(reference)}:${part}`;
  const run = writer.run;
  const prepare = useCallback(
    async (retry = false, replaces?: string) => {
      if (!ownerId || !allowed) return;
      let command: string;
      try {
        const act = replaces
          ? `${identity}:replacement:${replaces}`
          : retry
            ? `${identity}:retry:${jobId}`
            : identity;
        command = newsCommand(ownerId, act);
      } catch {
        setStorageFailed(true);
        return;
      }
      setStorageFailed(false);
      const result = await run('/news/translations', {
        ref: reference,
        part,
        command_id: command,
        retry_refused: retry,
        ...(replaces
          ? { replacement: { job_id: replaces, acknowledge_extra_cost: true as const } }
          : {}),
      });
      if (result?.value) setSubmitted(result.value.job_id);
    },
    [ownerId, allowed, identity, run, reference, part, jobId]
  );
  useEffect(() => {
    if (jobId || !allowed || started.current) return;
    // The cancellable mount task survives React's effect rehearsal without sending twice.
    const task = setTimeout(() => {
      started.current = true;
      void prepare();
    }, 0);
    return () => clearTimeout(task);
  }, [jobId, allowed, prepare]);
  const heading = t(`news.reader.prepare_${part}`);
  return (
    // A block of the article's sheet, as LIA's help beside it.
    <section className="space-y-3 rounded-lg border bg-background p-3 sm:p-4" aria-label={heading}>
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Languages className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {heading}
      </h2>
      {!allowed ? <InfoBox>{t('news.settings.unavailable')}</InfoBox> : null}
      {storageFailed ? (
        <InfoBox variant="error" role="alert">
          {t('news.reader.storage_failed')}
        </InfoBox>
      ) : null}
      {writer.error ? (
        <InfoBox variant="error" role="alert">
          {t(newsErrorKey(writer.error))}
        </InfoBox>
      ) : null}
      {jobId ? (
        <NewsJobStatus
          key={jobId}
          id={jobId}
          publication={jobId === preparation.job_id ? preparation.state : 'waiting'}
          lng={lng}
          onReady={onReady}
          onRetry={() => void prepare(true)}
          onReplace={() => void prepare(false, jobId)}
          retrying={writer.loading}
          allowed={allowed}
        />
      ) : (
        <Button
          variant="outline"
          size="sm"
          className={ACT}
          isLoading={writer.loading}
          aria-disabled={!allowed || undefined}
          onClick={() => void prepare()}
        >
          {t('news.reader.prepare')}
        </Button>
      )}
    </section>
  );
}

function NewsJobStatus({
  id,
  publication,
  lng,
  onReady,
  onRetry,
  onReplace,
  retrying,
  allowed,
}: {
  id: string;
  publication: Preparation['state'];
  lng: Language;
  onReady: () => Promise<void>;
  onRetry: () => void;
  onReplace: () => void;
  retrying: boolean;
  allowed: boolean;
}) {
  const { t } = useTranslation();
  const { confirm, confirmDialog } = useConfirm();
  const read = useNewsJob(id, publication === null || publication === 'waiting');
  const statusRef = useRef<HTMLDivElement>(null);
  useHandOnLeave(statusRef);
  const state = read.data?.state;
  const receipt = read.data;
  useEffect(() => {
    if (receipt?.state !== 'succeeded') return;
    void onReady().catch(() => {
      /* The article read exposes its own failure. */
    });
  }, [receipt, onReady]);
  const presentation = newsJobPresentation(read.data, publication);
  const working = state === 'queued' || state === 'running';
  const requestNew = async () => {
    if (
      await confirm({
        title: t('news.jobs.new_title'),
        description: t('news.jobs.new_help'),
        confirmLabel: t('news.jobs.new_confirm'),
        destructive: false,
      })
    )
      onReplace();
  };
  return (
    <div ref={statusRef} tabIndex={-1} className="space-y-3" aria-busy={read.refreshing}>
      <ReadFailure
        reads={[read]}
        message={t(newsErrorKey(read.error))}
        retryLabel={t('common.retry')}
        onRecovered={() => statusRef.current?.focus()}
      />
      {presentation.label ? (
        <p role="status" className="text-sm text-muted-foreground">
          {t(presentation.label)}
        </p>
      ) : null}
      {working ? (
        <div className="space-y-2" aria-hidden="true">
          <Skeleton className="h-4 w-11/12" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </div>
      ) : null}
      {read.data ? <NewsJobCost job={read.data} lng={lng} /> : null}
      {read.data?.replaces_job_id ? (
        <NewsPreviousCost id={read.data.replaces_job_id} lng={lng} />
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        {read.paused ? (
          <Button
            variant="outline"
            size="sm"
            className={ACT}
            isLoading={read.refreshing}
            onClick={() =>
              void read.check().catch(() => {
                /* Error shown above. */
              })
            }
          >
            <RefreshCw aria-hidden="true" />
            {t('news.jobs.check')}
          </Button>
        ) : null}
        {presentation.retryable && allowed ? (
          <Button
            variant="outline"
            size="sm"
            className={ACT}
            isLoading={retrying}
            onClick={onRetry}
          >
            {t('news.jobs.retry')}
          </Button>
        ) : null}
        {state === 'uncertain' && allowed ? (
          <Button
            variant="outline"
            size="sm"
            className={ACT}
            isLoading={retrying}
            onClick={() => void requestNew()}
          >
            {t('news.jobs.new_request')}
          </Button>
        ) : null}
      </div>
      {confirmDialog}
    </div>
  );
}

/**
 * The act a replacement followed: its own cost stays due and stays shown, whatever became of
 * the new one. Read once; never opens that act's own history.
 */
function NewsPreviousCost({ id, lng }: { id: string; lng: Language }) {
  const { t } = useTranslation();
  const read = useNewsJob(id);
  if (!read.data) return null;
  return (
    <div className="space-y-0.5">
      <p className="text-px-10 text-muted-foreground">{t('news.jobs.linked')}</p>
      <NewsJobCost job={read.data} lng={lng} />
    </div>
  );
}

/**
 * What a preparation costs, on one line: what was billed once every call is settled, and
 * until then the most it can cost (its reservation).
 */
function NewsJobCost({ job, lng }: { job: NewsJob; lng: Language }) {
  const { t } = useTranslation();
  const billed = Number(job.usage.billed_eur);
  const reserved = Number(job.reserved_eur);
  if (job.usage.final) {
    // Words already in the reader's language are kept as they are: nothing was spent.
    if (billed === 0) return null;
    return (
      <p className="text-px-10 tabular-nums text-muted-foreground">
        {t('news.jobs.cost', { amount: formatEuro(billed, 6, lng) })}
      </p>
    );
  }
  if (reserved === 0) return null;
  return (
    <p className="text-px-10 tabular-nums text-muted-foreground">
      {t('news.jobs.cost_at_most', { amount: formatEuro(reserved, 6, lng) })}
    </p>
  );
}
