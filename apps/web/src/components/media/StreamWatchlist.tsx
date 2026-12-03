'use client';

/**
 * « My list » in Stream: the works the person keeps, each saying where it can be watched,
 * mixed or under each platform (owner, 2026-12-01).
 *
 * The list is the person's record: it is shown whatever TMDB answers. Where a work can be
 * watched is a separate reading, laid over the rows as it arrives (`useWorklistOffers`):
 * a work whose offers are not read yet says nothing, one the source refused says « not
 * verified », one no followed platform offers says so — three different facts. By platform,
 * the whole list is read (it holds two hundred works at most), never one page of it. The
 * layout's toggle stays in place while a layout loads: it never leaves with the keyboard.
 */

import { useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { EmptyState } from '@/components/ui/empty-state';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useWholeWorklist, useWorklist, useWorklistOffers } from '@/hooks/useMediaWorklist';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { Bookmark } from '@/lib/icons';
import {
  workKey,
  type StreamGrouping,
  type WorkKind,
  type WorkSnapshot,
  type Worklist,
  type WorklistOffer,
} from '@/types/media-stream';
import { useMediaWatchlist } from './MediaWatchlistProvider';
import { PlatformMarks } from './PlatformMark';
import { PlatformGroups, StreamGroupingToggle } from './StreamGrouping';
import { StreamPager } from './StreamListing';
import { SAVED_WORK_GRID, SavedWorkRow } from './SavedWorkRow';
import { WorkWatchToggle } from './StreamWorkCard';

interface StreamWatchlistProps {
  kind: WorkKind | null;
  /** The region whose offers are read: the catalogue's own. */
  country: string;
  visible: boolean;
  grouping: StreamGrouping;
  onGrouping: (grouping: StreamGrouping) => void;
  onOpen: (work: WorkSnapshot) => void;
  onBrowse: () => void;
  onClearKind: () => void;
}

type Offers = ReadonlyMap<string, WorklistOffer>;

/** Where a kept work can be watched, in the words of what is actually known. */
function KeptOffers({ offer }: { offer: WorklistOffer | undefined }) {
  const { t } = useTranslation();
  // Not read yet (the first answer, or a share left pending): nothing is claimed.
  if (!offer || offer.state === 'pending') return null;
  if (offer.state === 'unknown') {
    return <p className="text-xs text-muted-foreground">{t('media.stream.kept.unverified')}</p>;
  }
  if (offer.platforms.length === 0) {
    return <p className="text-xs text-muted-foreground">{t('media.stream.kept.none')}</p>;
  }
  return <PlatformMarks offers={offer.platforms} logos={offer.provider_logos} />;
}

function KeptRow({
  work,
  offers,
  eager,
  scope,
  onOpen,
}: {
  work: WorkSnapshot;
  offers: Offers;
  eager: boolean;
  scope?: string;
  onOpen: (work: WorkSnapshot) => void;
}) {
  return (
    <SavedWorkRow
      work={work}
      eager={eager}
      scope={scope}
      onOpen={() => onOpen(work)}
      bookmark={
        <WorkWatchToggle
          work={work}
          shape="icon"
          scope={scope}
          className="absolute right-2 top-2 z-10"
        />
      }
    >
      <KeptOffers offer={offers.get(workKey(work.ref))} />
    </SavedWorkRow>
  );
}

function ListFailure({ busy, onRetry }: { busy: boolean; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <div role="status" className="space-y-2">
      <p>{t('media.watchlist.error_title')}</p>
      <RetryButton busy={busy} onRetry={onRetry}>
        {t('media.cinema.states.retry')}
      </RetryButton>
    </div>
  );
}

/** The list in the layout shown: one page of it mixed, the whole of it by platform. */
interface KeptList {
  /** The page shown mixed; absent by platform, and while it is first read. */
  page: Worklist | null;
  /** The whole list, by platform; absent mixed, and while it is first read. */
  works: readonly WorkSnapshot[] | null;
  /** How many works match the format; unknown while the list is first read. */
  total: number | undefined;
  failed: boolean;
  loading: boolean;
  refreshing: boolean;
  retry: () => void;
  /** Another page of the mixed layout. */
  turn: (direction: number) => void;
}

function wholeAsList(whole: ReturnType<typeof useWholeWorklist>): KeptList {
  const works = whole.items ?? null;
  const failed = Boolean(whole.error) && !works;
  return {
    page: null,
    works,
    total: whole.total,
    failed,
    loading: !works && !failed,
    refreshing: whole.refreshing,
    retry: () => void whole.refetch(),
    turn: () => undefined,
  };
}

function pageAsList(
  paged: ReturnType<typeof useWorklist>,
  turn: (direction: number, limit: number) => void
): KeptList {
  const page = paged.data ?? null;
  const failed = Boolean(paged.error) && !page;
  return {
    page,
    works: null,
    total: page?.total,
    failed,
    loading: !page && !failed,
    refreshing: paged.refreshing,
    retry: () => void paged.refetch(),
    turn: direction => turn(direction, page?.limit ?? 0),
  };
}

/** Reads the list as the layout needs it; only the layout shown asks the server. */
function useKeptList(
  kind: WorkKind | null,
  grouped: boolean,
  visible: boolean,
  version: number
): KeptList {
  // A page belongs to its format: another format starts on its first page.
  const [paging, setPaging] = useState({ kind, offset: 0 });
  if (paging.kind !== kind) setPaging({ kind, offset: 0 });
  const offset = paging.kind === kind ? paging.offset : 0;
  const paged = useWorklist(offset, version, kind, visible && !grouped);
  const whole = useWholeWorklist(version, kind, visible && grouped);
  if (grouped) return wholeAsList(whole);
  return pageAsList(paged, (direction, limit) =>
    setPaging({ kind, offset: Math.max(0, offset + direction * limit) })
  );
}

/** The layout's toggle, and how many works the list holds under the format shown. */
function ListHead({
  grouping,
  onGrouping,
  kind,
  total,
  maximum,
}: {
  grouping: StreamGrouping;
  onGrouping: (grouping: StreamGrouping) => void;
  kind: WorkKind | null;
  total: number | undefined;
  /** The list's ceiling; unknown until the kept references are read. */
  maximum: number | undefined;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
      <StreamGroupingToggle value={grouping} onChange={onGrouping} />
      {maximum !== undefined && total ? (
        // The MATCHING works under a format, the list's whole consumption otherwise.
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {t(kind ? 'media.stream.watchlist_matches' : 'media.watchlist.count', {
            count: total,
            max: maximum,
          })}
        </p>
      ) : null}
    </div>
  );
}

/** The offers could not be read: the list stays, and says what it could not learn. */
function OffersFailure({ busy, onRetry }: { busy: boolean; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <div role="status" className="flex flex-wrap items-center gap-2 text-sm">
      <span>{t('media.stream.kept.offers_failed')}</span>
      <RetryButton size="sm" busy={busy} onRetry={onRetry}>
        {t('media.cinema.states.retry')}
      </RetryButton>
    </div>
  );
}

function GroupedRows({
  works,
  offers,
  onOpen,
}: {
  works: readonly WorkSnapshot[];
  offers: Offers;
  onOpen: (work: WorkSnapshot) => void;
}) {
  return (
    <PlatformGroups
      items={works}
      standingOf={work => {
        const offer = offers.get(workKey(work.ref));
        return { platforms: offer?.platforms ?? [], known: offer?.state === 'known' };
      }}
      gridClassName={SAVED_WORK_GRID}
      renderItem={(work, group, index) => (
        <KeptRow
          key={`${group}:${workKey(work.ref)}`}
          work={work}
          offers={offers}
          eager={index < 6}
          scope={group}
          onOpen={onOpen}
        />
      )}
    />
  );
}

function PagedRows({
  page,
  offers,
  onOpen,
  onPage,
}: {
  page: Worklist;
  offers: Offers;
  onOpen: (work: WorkSnapshot) => void;
  onPage: (direction: number) => void;
}) {
  return (
    <>
      <div className={SAVED_WORK_GRID}>
        {page.items.map((work, index) => (
          <KeptRow
            key={workKey(work.ref)}
            work={work}
            offers={offers}
            eager={index < 12}
            onOpen={onOpen}
          />
        ))}
      </div>
      {page.total > page.limit || page.offset > 0 ? (
        <StreamPager
          offset={page.offset}
          length={page.items.length}
          total={page.total}
          onPage={onPage}
        />
      ) : null}
    </>
  );
}

/** The list's states, one at a time: failed, first read, empty, then its rows. */
function KeptBody({
  list,
  filtered,
  offers,
  onOpen,
  onBrowse,
  onClearKind,
}: {
  list: KeptList;
  filtered: boolean;
  offers: Offers;
  onOpen: (work: WorkSnapshot) => void;
  onBrowse: () => void;
  onClearKind: () => void;
}) {
  if (list.failed) return <ListFailure busy={list.refreshing} onRetry={list.retry} />;
  if (list.loading) return <Skeleton className="h-40" />;
  if (list.total === 0) {
    return <WatchlistEmpty filtered={filtered} onBrowse={onBrowse} onClearKind={onClearKind} />;
  }
  if (list.works) return <GroupedRows works={list.works} offers={offers} onOpen={onOpen} />;
  if (list.page) {
    return <PagedRows page={list.page} offers={offers} onOpen={onOpen} onPage={list.turn} />;
  }
  return null;
}

export function StreamWatchlist({
  kind,
  country,
  visible,
  grouping,
  onGrouping,
  onOpen,
  onBrowse,
  onClearKind,
}: StreamWatchlistProps) {
  const { t } = useTranslation();
  const { writer, ids } = useMediaWatchlist();
  const list = useKeptList(kind, grouping === 'platform', visible, writer.version);
  const kept = ids.data?.total ?? 0;
  const read = useWorklistOffers(country, writer.version, visible && kept > 0);
  const offers: Offers = useMemo(
    () => new Map((read.data?.items ?? []).map(offer => [workKey(offer.ref), offer])),
    [read.data]
  );
  const region = useRef<HTMLDivElement>(null);
  useFocusKeeper(region, {
    fallbacks: () => [region.current?.querySelector<HTMLElement>('button'), region.current],
  });
  return (
    <div
      ref={region}
      tabIndex={-1}
      role="region"
      aria-label={t('media.cinema.views.watchlist')}
      aria-busy={list.loading || list.refreshing || read.refreshing}
      className="space-y-3"
    >
      {kept > 0 ? (
        <ListHead
          grouping={grouping}
          onGrouping={onGrouping}
          kind={kind}
          total={list.total}
          maximum={ids.data?.maximum}
        />
      ) : null}
      {read.error ? (
        <OffersFailure busy={read.refreshing} onRetry={() => void read.refetch()} />
      ) : null}
      <KeptBody
        list={list}
        filtered={kind !== null}
        offers={offers}
        onOpen={onOpen}
        onBrowse={onBrowse}
        onClearKind={onClearKind}
      />
    </div>
  );
}

/** A filter matching nothing does not mean the person's collection is empty. */
function WatchlistEmpty({
  filtered,
  onBrowse,
  onClearKind,
}: {
  filtered: boolean;
  onBrowse: () => void;
  onClearKind: () => void;
}) {
  const { t } = useTranslation();
  return (
    <EmptyState
      reason={filtered ? 'no-match' : 'no-data'}
      icon={Bookmark}
      description={t(filtered ? 'media.stream.watchlist_no_match' : 'media.stream.watchlist_empty')}
      action={
        filtered
          ? { label: t('media.tv.filters.reset'), onClick: onClearKind }
          : { label: t('media.stream.catalogue'), onClick: onBrowse }
      }
    />
  );
}
