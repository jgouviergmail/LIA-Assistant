'use client';

/**
 * The jobs' agenda (ADR-046 amendment 2026-12-04): every background job the
 * platform runs, how often, and when it runs next — as the scheduler's LEADER
 * published them, since only its running scheduler knows the next runs.
 *
 * Read-only: a schedule is the code's and the settings', never a click's. The
 * list reads like an agenda, soonest first; a paused job comes last. When no
 * leader published within the snapshot's lifetime, that is said — no job runs
 * then — rather than a schedule that no longer holds.
 */
import { useMemo, type ReactNode } from 'react';

import { useNow } from '@/components/media/use-now';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useAuth } from '@/hooks/useAuth';
import { useSchedulerAgenda } from '@/hooks/useSchedulerAgenda';
import { useTranslation } from '@/i18n/client';
import { languageOf, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { accountTimezone } from '@/lib/account-timezone';
import { formatDate } from '@/lib/format';
import { CalendarClock, RefreshCw, RotateCcw } from '@/lib/icons';
import {
  agendaOrder,
  cadenceText,
  nextRunRelative,
  type AgendaJob,
  type CadenceContext,
  type SchedulerAgenda,
} from '@/lib/scheduler-agenda';
import type { BaseSettingsProps } from '@/types/settings';

const JOBS = 'settings.admin.scheduler';

/** An instant as an administrator reads it: day and time, in their zone. */
const DATE_TIME: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'medium' };

/** How often « in 5 minutes » is re-said while the agenda is open. */
const RELATIVE_STEP_MS = 30_000;

function NextRun({ job, context, now }: { job: AgendaJob; context: CadenceContext; now: Date }) {
  const { t, lng } = context;
  if (job.next_run_at === null) {
    return <Badge variant="secondary">{t(`${JOBS}.paused`)}</Badge>;
  }
  const relative = nextRunRelative(job.next_run_at, now, lng);
  return (
    <span className="text-xs text-muted-foreground tabular-nums">
      {t(`${JOBS}.next`)}{' '}
      <time dateTime={job.next_run_at}>
        {formatDate(job.next_run_at, lng, { ...DATE_TIME, timeZone: context.readerZone })}
      </time>
      {' · '}
      {relative ?? t(`${JOBS}.due`)}
    </span>
  );
}

function JobRow({ job, context, now }: { job: AgendaJob; context: CadenceContext; now: Date }) {
  const { t } = context;
  return (
    <li className="flex flex-col gap-1 rounded-lg border p-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <div className="min-w-0">
        <p className="text-sm font-medium">
          {t(`${JOBS}.jobs.${job.id}`, { defaultValue: job.id })}
        </p>
        <p className="font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">{job.id}</p>
      </div>
      <div className="flex min-w-0 flex-col gap-1 sm:items-end sm:text-right">
        <p className="text-sm">{cadenceText(job, context)}</p>
        <NextRun job={job} context={context} now={now} />
      </div>
    </li>
  );
}

function Published({
  agenda,
  t,
  lng,
  readerZone,
}: {
  agenda: SchedulerAgenda;
  t: TextTranslator;
  lng: Language;
  readerZone: string;
}) {
  return (
    <p className="text-xs text-muted-foreground">
      {t(`${JOBS}.published`, { count: agenda.jobs.length })}{' '}
      <time dateTime={agenda.published_at}>
        {formatDate(agenda.published_at, lng, { ...DATE_TIME, timeZone: readerZone })}
      </time>
    </p>
  );
}

function AgendaBody({ agenda, context }: { agenda: SchedulerAgenda; context: CadenceContext }) {
  const jobs = useMemo(() => agendaOrder(agenda.jobs), [agenda.jobs]);
  // « In 5 minutes » follows the clock while the agenda is open; the next runs
  // themselves are re-read on « Refresh ».
  const now = new Date(useNow(RELATIVE_STEP_MS));
  return (
    <ul className="space-y-2" aria-label={context.t(`${JOBS}.list_label`)}>
      {jobs.map(job => (
        <JobRow key={job.id} job={job} context={context} now={now} />
      ))}
    </ul>
  );
}

export default function AdminSchedulerAgendaSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { user } = useAuth();
  const query = useSchedulerAgenda();
  const language = languageOf(lng);
  const readerZone = accountTimezone(user);
  const answer = query.data;

  let body: ReactNode;
  if (answer === undefined && query.error) {
    body = (
      <div className="flex flex-col items-center gap-2">
        <EmptyState icon={CalendarClock} description={t(`${JOBS}.load_error`)} />
        <RetryButton size="sm" busy={query.loading} onRetry={() => void query.refetch()}>
          <RotateCcw className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
          {t(`${JOBS}.retry`)}
        </RetryButton>
      </div>
    );
  } else if (answer === undefined) {
    body = (
      <>
        <LoadingAnnouncement />
        <div className="space-y-2">
          {[0, 1, 2].map(index => (
            <Skeleton key={index} className="h-16 w-full rounded-lg" />
          ))}
        </div>
      </>
    );
  } else if (answer.agenda === null) {
    body = (
      <InfoBox variant="warning">
        {t(`${JOBS}.not_published`, { seconds: answer.publish_interval_seconds })}
      </InfoBox>
    );
  } else {
    body = (
      <div className="space-y-3">
        <Published agenda={answer.agenda} t={t} lng={language} readerZone={readerZone} />
        <AgendaBody
          agenda={answer.agenda}
          context={{ t, lng: language, schedulerZone: answer.agenda.timezone, readerZone }}
        />
      </div>
    );
  }

  return (
    <SettingsSection
      value="admin-scheduler"
      title={t('settings.admin.scheduler.title')}
      description={t('settings.admin.scheduler.description')}
      icon={CalendarClock}
    >
      <div className="space-y-3" aria-busy={query.refreshing || undefined}>
        {/* A refresh that failed keeps the last agenda on screen, and says it failed. */}
        {answer !== undefined && query.error && (
          <InfoBox variant="warning">{t(`${JOBS}.load_error`)}</InfoBox>
        )}
        {answer !== undefined && (
          <div className="flex justify-end">
            <Button
              variant="outline"
              size="sm"
              isLoading={query.refreshing}
              onClick={() => void query.refetch()}
            >
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
              {t(`${JOBS}.refresh`)}
            </Button>
          </div>
        )}
        {body}
      </div>
    </SettingsSection>
  );
}
