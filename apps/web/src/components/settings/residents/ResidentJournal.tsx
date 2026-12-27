'use client';

/**
 * The journal of an account a model lives in (spec 2026-12-22): every session it ran, newest
 * first, as FACTS — how it ended, when, why it started, how long, how many acts. Nothing of
 * what was said, nothing of the notebook.
 *
 * Read only once its fold is opened, a page at a time, the exact total beside it.
 */

import { useState } from 'react';

import {
  Instant,
  RESIDENTS_KEYS,
  type ResidentReading,
} from '@/components/settings/residents/reading';
import { Badge } from '@/components/ui/badge';
import { Pagination } from '@/components/ui/pagination';
import { RetryButton } from '@/components/ui/retry-button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { useResidentSessions } from '@/hooks/useAdminResidents';
import { runDuration } from '@/lib/operations';
import { sessionEndTone } from '@/lib/status-tone';
import type { ResidentAdminRow, ResidentSessionRow } from '@/types/residents';

const KEYS = `${RESIDENTS_KEYS}.journal`;

/** How the session ended; one with no end yet is under way. */
function Ending({
  session,
  reading: { t },
}: {
  session: ResidentSessionRow;
  reading: ResidentReading;
}) {
  if (session.ending === null) return <Badge variant="info">{t(`${KEYS}.running`)}</Badge>;
  return (
    <Badge variant={sessionEndTone(session.ending)}>
      {t(`${RESIDENTS_KEYS}.ending.${session.ending}`)}
    </Badge>
  );
}

function SessionLine({
  session,
  reading,
}: {
  session: ResidentSessionRow;
  reading: ResidentReading;
}) {
  const { t, lng } = reading;
  const { started_at: startedAt, ended_at: endedAt } = session;
  return (
    <li className="space-y-1.5 py-3 first:pt-0 last:pb-0">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm tabular-nums">
        <Ending session={session} reading={reading} />
        <Instant at={startedAt} reading={reading} />
      </p>
      <p className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted-foreground tabular-nums">
        <span>{t(`${RESIDENTS_KEYS}.trigger.${session.trigger}`)}</span>
        {/* The counts are written once the session ends: under way, a zero would be a claim. */}
        {endedAt !== null && (
          <>
            <span>{runDuration(Date.parse(endedAt) - Date.parse(startedAt), lng)}</span>
            <span>{t(`${KEYS}.steps`, { count: session.steps })}</span>
            <span>{t(`${KEYS}.turns`, { count: session.turns })}</span>
            <span>{t(`${KEYS}.cards`, { count: session.cards })}</span>
          </>
        )}
      </p>
    </li>
  );
}

export function ResidentJournal({
  resident,
  reading,
}: {
  resident: ResidentAdminRow;
  reading: ResidentReading;
}) {
  const [page, setPage] = useState(1);
  const query = useResidentSessions(resident, page);
  const { t } = reading;
  const served = query.data;
  const busy = query.loading || query.refreshing;

  const read = () => void query.refetch();

  if (served === undefined && !query.error) {
    return <ListSkeleton rows={3} label={t(`${KEYS}.loading`)} />;
  }
  const failure = query.error && (
    <div className="flex flex-wrap items-center justify-between gap-2" role="alert">
      <p className="min-w-0 flex-1 basis-40 text-sm text-warning">{t(`${KEYS}.load_error`)}</p>
      <RetryButton size="sm" busy={busy} onRetry={read}>
        {t('common.retry')}
      </RetryButton>
    </div>
  );
  return (
    <div className="space-y-3" aria-busy={busy || undefined}>
      {served !== undefined && served.total === 0 && (
        <p className="text-sm text-muted-foreground">{t(`${KEYS}.empty`)}</p>
      )}
      {served !== undefined && served.total > 0 && (
        <>
          <p className="text-xs text-muted-foreground tabular-nums">
            {t(`${KEYS}.total`, { count: served.total })}
          </p>
          <ul className="divide-y" aria-label={t(`${KEYS}.title`)}>
            {served.items.map(session => (
              <SessionLine key={session.id} session={session} reading={reading} />
            ))}
          </ul>
        </>
      )}
      {/* Under the rows it left in place, beside the control that asked for the page. */}
      {failure}
      {served !== undefined && (
        <Pagination
          currentPage={served.page}
          totalPages={Math.ceil(served.total / served.page_size)}
          // A page whose read failed is still the one asked for: asked again, it is read again.
          onPageChange={asked => (asked === page ? read() : setPage(asked))}
          loading={busy}
          className="flex-wrap gap-2"
        />
      )}
    </div>
  );
}
