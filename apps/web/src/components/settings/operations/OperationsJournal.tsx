'use client';

/**
 * The runs' journal of the Operations screen (ADR-408).
 *
 * Every run of the Claude CLI on a host, newest first, as FACTS: what it was
 * for, on which host, how it ended and why, when, how long, how many commands.
 * The exact total is always said — a page never passes for the whole. A run's
 * words are read only once its row is opened (`OperationsRun`).
 *
 * « Open only » keeps the runs no verdict closed yet: the ones an alert speaks
 * of, and the only ones an administrator may have to close.
 */

import { useRef, useState, type ReactNode } from 'react';

import { OperationsRun } from '@/components/settings/operations/OperationsRun';
import { Badge } from '@/components/ui/badge';
import { Disclosure } from '@/components/ui/disclosure';
import { FilterChip } from '@/components/ui/filter-chip';
import { FormSection } from '@/components/ui/form-section';
import { Pagination } from '@/components/ui/pagination';
import { RetryButton } from '@/components/ui/retry-button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { useOperationsRuns } from '@/hooks/useAdminOperations';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { languageOf, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';
import { ScrollText } from '@/lib/icons';
import { isOpenRun, runDuration, type RunLine } from '@/lib/operations';
import { lifecycleTone } from '@/lib/status-tone';

const KEYS = 'settings.admin.operations.journal';

/** A page of the journal: enough to read at a glance on a phone. */
const PAGE_SIZE = 20;

/** An instant as an administrator reads it: day and time, in their zone. */
const DATE_TIME: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'short' };

interface Reading {
  t: TextTranslator;
  lng: Language;
  readerZone: string;
}

/** What a folded row says of its run: its state, then its facts on one line. */
function RunFacts({ run, reading: { t, lng, readerZone } }: { run: RunLine; reading: Reading }) {
  const language = languageOf(lng);
  return (
    <span className="block space-y-1">
      <span className="flex flex-wrap items-center gap-1.5">
        <Badge variant={lifecycleTone(run.status)}>
          {t(`${KEYS}.status.${run.status}`, { defaultValue: run.status })}
        </Badge>
        <span className="font-mono text-xs [overflow-wrap:anywhere]">{run.server}</span>
        {!isOpenRun(run) && !run.told && <Badge variant="warning">{t(`${KEYS}.untold`)}</Badge>}
        {isOpenRun(run) && run.followed && <Badge variant="info">{t(`${KEYS}.followed`)}</Badge>}
      </span>
      <span className="flex flex-wrap gap-x-2 gap-y-0.5 text-xs text-muted-foreground tabular-nums">
        <time dateTime={run.created_at}>
          {formatDate(run.created_at, language, { ...DATE_TIME, timeZone: readerZone })}
        </time>
        {run.duration_ms !== null && <span>{runDuration(run.duration_ms, language)}</span>}
        {/* A count is a claim: of a run still open nothing is known yet, so none is made. */}
        {!isOpenRun(run) && <span>{t(`${KEYS}.commands`, { count: run.commands_count })}</span>}
        {run.denied_count > 0 && <span>{t(`${KEYS}.refused`, { count: run.denied_count })}</span>}
      </span>
      {run.reason !== null && <span className="block text-sm">{run.reason}</span>}
    </span>
  );
}

function RunRow({
  run,
  reading,
  onClosed,
}: {
  run: RunLine;
  reading: Reading;
  onClosed: () => void;
}) {
  const row = useRef<HTMLLIElement>(null);
  // Closed under « open only », the row leaves with the button that closed it: the
  // keyboard goes to what is drawn in its place, never to the page.
  useHandOnLeave(row);
  const { t } = reading;
  return (
    <li ref={row}>
      <Disclosure
        title={t(`${KEYS}.kind.${run.kind}`, { defaultValue: run.kind })}
        meta={<RunFacts run={run} reading={reading} />}
        surface="nested"
      >
        <OperationsRun id={run.id} t={t} onClosed={onClosed} />
      </Disclosure>
    </li>
  );
}

export function OperationsJournal({
  t,
  lng,
  readerZone,
  revision,
  onClosed,
}: {
  t: TextTranslator;
  lng: Language;
  readerZone: string;
  /** Bumped by whoever knows a run was added or closed: the page is read again in place. */
  revision: number;
  /** A decision was taken on a run: what else counts the runs reads them again. */
  onClosed: () => void;
}) {
  const [page, setPage] = useState(1);
  const [openOnly, setOpenOnly] = useState(false);
  const query = useOperationsRuns({ page, pageSize: PAGE_SIZE, openOnly, revision });
  const served = query.data;
  const reading: Reading = { t, lng, readerZone };

  let body: ReactNode;
  if (served === undefined && query.error) {
    body = (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">{t(`${KEYS}.load_error`)}</p>
        <RetryButton size="sm" busy={query.refreshing} onRetry={() => void query.refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else if (served === undefined) {
    body = <ListSkeleton rows={3} label={t(`${KEYS}.loading`)} />;
  } else if (served.items.length === 0) {
    body = (
      <p className="text-sm text-muted-foreground">
        {t(openOnly ? `${KEYS}.empty_open` : `${KEYS}.empty`)}
      </p>
    );
  } else {
    body = (
      <>
        <ul className="space-y-2">
          {served.items.map(run => (
            <RunRow key={run.id} run={run} reading={reading} onClosed={onClosed} />
          ))}
        </ul>
        <Pagination
          currentPage={served.page}
          totalPages={served.total_pages}
          onPageChange={setPage}
          loading={query.loading || query.refreshing}
        />
      </>
    );
  }

  return (
    <FormSection icon={ScrollText} title={t(`${KEYS}.title`)}>
      <div className="space-y-3" aria-busy={query.refreshing || undefined}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          {/* The exact total of what the page is taken from — never the page's own count. */}
          <p className="text-xs text-muted-foreground tabular-nums">
            {served !== undefined && t(`${KEYS}.total`, { count: served.total })}
          </p>
          <FilterChip
            label={t(`${KEYS}.open_only`)}
            active={openOnly}
            size="compact"
            onToggle={() => {
              setOpenOnly(current => !current);
              // Another list: its first page.
              setPage(1);
            }}
          />
        </div>
        {served !== undefined && query.error && (
          <p className="text-sm text-warning">{t(`${KEYS}.load_error`)}</p>
        )}
        {body}
      </div>
    </FormSection>
  );
}
