'use client';

import { useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { PageSizeChoice } from '@/components/ui/page-size-choice';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { languageOf, type Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { Film } from '@/lib/icons';
import type { TextTranslator } from '@/i18n/types';
import type { useMediaStream } from '@/hooks/useMediaStream';
import type { StreamPage, StreamPagination, StreamView, WorkSnapshot } from '@/types/media-stream';
import { workKey } from '@/types/media-stream';
import { StreamWorkCard } from './StreamWorkCard';
import { POSTER_GRID } from './poster-layout';

/** State codes are translated by a closed mapping; provider/internal errors are never shown. */
export function streamStateKey(reason: string | null | undefined): string {
  if (reason === 'country_unsupported') return 'media.stream.states.country_unsupported';
  if (reason === 'generation_expired' || reason === 'origin_revision_expired')
    return 'media.stream.states.expired';
  if (reason === 'cooldown') return 'media.stream.states.cooldown';
  if (reason === 'not_configured' || reason === 'disabled')
    return 'media.stream.states.unavailable';
  return 'media.stream.states.deferred';
}

export function StreamPager({
  offset,
  length,
  total,
  onPage,
  size,
  span = length,
}: {
  offset: number;
  length: number;
  total: number;
  onPage: (direction: -1 | 1) => void;
  /** The page length's choice, where the list offers one: it stands between count and turns. */
  size?: ReactNode;
  /**
   * The positions of the listing this page covers, where they are not its cards: a platform's
   * catalogue page stands on the source's positions even when it set a work aside.
   */
  span?: number;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm">
      <span>
        {t('media.stream.count', {
          start: span ? offset + 1 : 0,
          end: span ? offset + span : 0,
          total,
        })}
      </span>
      {size}
      <div className="flex gap-2">
        {offset > 0 ? (
          <Button
            {...focusKeyProps('stream-page', 'previous')}
            variant="outline"
            onClick={() => onPage(-1)}
          >
            {t('media.stream.previous')}
          </Button>
        ) : null}
        {span > 0 && offset + span < total ? (
          <Button
            {...focusKeyProps('stream-page', 'next')}
            variant="outline"
            onClick={() => onPage(1)}
          >
            {t('media.stream.next')}
          </Button>
        ) : null}
      </div>
    </div>
  );
}

/** The positions of the source's listing a platform's catalogue page stands on. */
function pageSpan(page: StreamPage): number {
  return page.catalogue_exhaustive
    ? Math.max(0, Math.min(page.limit, page.total - page.offset))
    : page.items.length;
}

/**
 * What the list on screen holds. A selection says its rule in the figures the server applies
 * (never the page's own) and that it is a selection; one platform's catalogue says that it is
 * the source's own listing. Then how fresh the offers are.
 */
function SelectionNote({
  view,
  page,
  fresh,
}: {
  view: StreamView;
  page: StreamPage | null | undefined;
  fresh: boolean;
}) {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const rules = page?.rules;
  const held = page?.catalogue_exhaustive
    ? t('media.stream.catalogue_note')
    : `${
        rules
          ? `${t(`media.stream.selection_rules.${view}`, {
              months: formatNumber(rules.recent_months, lng),
              votes: formatNumber(
                view === 'gems' ? rules.gems_min_votes : rules.best_min_votes,
                lng
              ),
              rating: formatNumber(rules.gems_min_rating, lng),
            })} `
          : ''
      }${t('media.stream.selection_note')}`;
  return (
    <p className="min-w-0 flex-1 text-xs leading-relaxed text-muted-foreground">
      {held}
      {page ? ` · ${t(fresh ? 'media.stream.fresh' : 'media.stream.stale')}` : ''}
    </p>
  );
}

export function StreamListing({
  read,
  view,
  pageSize,
  pageSizes,
  onPageSize,
  onOpen,
  onPage,
  onRefresh,
}: {
  read: ReturnType<typeof useMediaStream>;
  /** The selection shown: what the note under the bar explains. */
  view: StreamView;
  pageSize: number;
  pageSizes: readonly number[];
  onPageSize: (size: number) => void;
  onOpen: (work: WorkSnapshot) => void;
  onPage: (page: StreamPagination) => void;
  onRefresh: () => void;
}) {
  const { t, i18n } = useTranslation();
  const page = read.data?.page;
  // Nothing to show yet: a first read, or a page a job is reading (every page of a platform's
  // catalogue is, the first time anyone opens it).
  const arriving =
    !page && (read.loading || (read.data?.status === 'preparing' && !read.pollingExhausted));
  const region = useRef<HTMLDivElement>(null);
  useFocusKeeper(region, {
    fallbacks: () => [region.current?.querySelector<HTMLElement>('button'), region.current],
  });
  return (
    <div
      ref={region}
      tabIndex={-1}
      className="space-y-3"
      aria-busy={read.loading || read.refreshing}
    >
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <SelectionNote view={view} page={page} fresh={read.fresh} />
        <RetryButton
          size="sm"
          className="shrink-0"
          busy={read.verifying || read.refreshing}
          onRetry={onRefresh}
        >
          {t('media.stream.verify')}
        </RetryButton>
      </div>
      <StreamNotices read={read} />
      {arriving ? (
        <div className={POSTER_GRID}>
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="aspect-[2/3]" />
          ))}
        </div>
      ) : null}
      {page?.items.length === 0 ? (
        <EmptyState reason="no-match" icon={Film} description={t('media.stream.states.empty')} />
      ) : null}
      {page ? (
        <>
          {/* One list in the selection's own order. Grouping a page by platform showed a
              platform the few works that page happened to hold (owner, 2026-12-02): who wants
              one platform chooses it in the filters. */}
          <div className={POSTER_GRID}>
            {page.items.map(({ work }, index) => (
              <StreamWorkCard
                key={workKey(work.ref)}
                work={work}
                eager={index < 6}
                onOpen={onOpen}
              />
            ))}
          </div>
          <StreamPager
            offset={page.offset}
            length={page.items.length}
            span={pageSpan(page)}
            total={page.total}
            size={
              <PageSizeChoice
                label={t('media.stream.page_size')}
                size={pageSize}
                sizes={pageSizes}
                lng={languageOf(i18n.language)}
                onSize={onPageSize}
                selectProps={focusKeyProps('stream-page', 'size')}
              />
            }
            onPage={direction =>
              onPage({
                generation: page.generation,
                origin_revision: page.origin_revision,
                offset: Math.max(0, page.offset + direction * page.limit),
              })
            }
          />
        </>
      ) : null}
    </div>
  );
}

/** One live notice groups the source facts without repeating an identical refusal. */
function StreamNotices({ read }: { read: ReturnType<typeof useMediaStream> }) {
  const { t, i18n } = useTranslation();
  const messages: string[] = [];
  const failed = Boolean(read.error || read.refreshError);
  if (failed) messages.push(t('media.stream.states.error'));
  if (read.data?.status === 'preparing') {
    messages.push(t(preparingKey(read.pollingExhausted, Boolean(read.data.platform_window))));
  } else if (read.data && read.data.status !== 'ready') {
    messages.push(t(streamStateKey(read.data.reason)));
  }
  if (read.refreshState?.reason) messages.push(t(streamStateKey(read.refreshState.reason)));
  messages.push(...sourceNotes(read.data?.page, t, languageOf(i18n.language)));
  if (!messages.length) return null;
  return (
    <InfoBox role="status" variant={failed ? 'error' : 'default'} className="space-y-1 text-sm">
      {[...new Set(messages)].map(message => (
        <p key={message}>{message}</p>
      ))}
    </InfoBox>
  );
}

/** What is being prepared is named: a selection, or one page of a platform's catalogue. */
function preparingKey(waitEnded: boolean, catalogue: boolean): string {
  if (waitEnded) return 'media.stream.states.wait_ended';
  return catalogue ? 'media.stream.states.reading_catalogue' : 'media.stream.states.preparing';
}

/** Coverage belongs to the shown snapshot, independently of a later refresh's outcome. */
function sourceNotes(
  page: StreamPage | null | undefined,
  t: TextTranslator,
  lng: Language
): string[] {
  if (!page) return [];
  const messages: string[] = [];
  if (page.failed_sources.length) messages.push(t('media.stream.states.partial'));
  if (page.origin_unread)
    messages.push(t('media.cinema.origin_unread', { count: page.origin_unread }));
  if (page.set_aside) messages.push(t('media.stream.set_aside', { count: page.set_aside }));
  if (page.catalogue_cut)
    messages.push(t('media.stream.catalogue_cut', { total: formatNumber(page.total, lng) }));
  return messages;
}
