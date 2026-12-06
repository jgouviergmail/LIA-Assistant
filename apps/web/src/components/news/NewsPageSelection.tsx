'use client';

/**
 * The articles a News view selects, a page at a time.
 *
 * A change in the feed never moves the list under the reader: it is announced, and applied
 * when asked. Coming back from an article finds the page, the scroll and the keyboard where
 * they were left. The counts are the whole selection's, never the page's — and what a
 * selection leaves out is said: the articles no category can match yet, the advertising the
 * account's curation set aside.
 */

import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { PageSizeChoice } from '@/components/ui/page-size-choice';
import { ReadFailure } from '@/components/ui/read-failure';
import { focusIsLost, focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useNewsAssistAct } from '@/hooks/useNewsAssist';
import { useNewsFeed } from '@/hooks/useNewsFeed';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { FolderTree, Newspaper, RefreshCw, Tags } from '@/lib/icons';
import { newsErrorKey } from '@/lib/news/errors';
import { newsQueryHasNarrowing, newsSettingsHref, type NewsFilters } from '@/lib/news/navigation';
import type { NewsLayout } from '@/lib/news/presentation';
import type { NewsPageData, NewsQuery } from '@/types/news';
import { NewsBarAct } from './NewsBarSlot';
import { NewsFeed } from './NewsFeed';
import { NewsFeedSkeleton } from './NewsFeedSkeleton';
import { NewsPointButton, NewsPointPanel, pointSelection } from './NewsPointRequest';
import { useNewsVisit } from './NewsVisit';

export interface NewsPageSelectionProps {
  query: NewsQuery;
  queryKey: string;
  filters: NewsFilters;
  lng: Language;
  layout: NewsLayout;
  configured: boolean;
  /** « My topics » is asked and the account follows none: there is nothing to match yet. */
  withoutTopics: boolean;
  /** « My categories » is asked and the account chose none: there is nothing to match yet. */
  withoutCategories: boolean;
  /** Shows the advertising the account's curation set aside. */
  onSetAside: () => void;
  /** How many articles a page holds, the sizes offered (smallest first) and the choice of one. */
  pageSize: number;
  pageSizes: readonly number[];
  onPageSize: (size: number) => void;
  onReset: () => void;
  /** How many articles « a point » reads; left out when the section's AI is not published. */
  pointLimit?: number;
  aiAllowed: boolean;
  saveAllowed: boolean;
}

/** Coming back from an article: the scroll and the keyboard where they were left, once. */
function useReturnRestoration(loading: boolean, data: NewsPageData | null, queryKey: string) {
  const { returned } = useNewsVisit();
  const restored = useRef(false);
  useEffect(() => {
    if (restored.current || loading || !data || returned?.query !== queryKey) return;
    const frame = requestAnimationFrame(() => {
      restored.current = true;
      window.scrollTo({ top: returned.scroll, behavior: 'instant' });
      if (focusIsLost())
        document.getElementById(`news-link-${returned.article}`)?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [loading, data, returned, queryKey]);
}

/** The feed changed while it was read: said, and applied only when asked. */
function FeedChanged({ busy, onRefresh }: { busy: boolean; onRefresh: () => void }) {
  const { t } = useTranslation();
  return (
    <InfoBox>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span>{t('news.feed.changed')}</span>
        <Button variant="outline" size="sm" onClick={onRefresh} isLoading={busy}>
          <RefreshCw aria-hidden="true" />
          {t('news.feed.refresh')}
        </Button>
      </div>
    </InfoBox>
  );
}

/** How many articles the selection holds. */
function FeedCount({ page, saved, lng }: { page: NewsPageData; saved: boolean; lng: Language }) {
  const { t } = useTranslation();
  return (
    <p className="text-sm text-muted-foreground" role="status">
      {t(saved ? 'news.feed.count_saved' : 'news.feed.count', {
        count: page.total,
        total: formatNumber(page.total, lng),
        unread: formatNumber(page.unread, lng),
      })}
    </p>
  );
}

/**
 * The advertising the account's curation set aside, and the way to see it: ONE button, « Show 17
 * ads », at the end of the count's line (owner, 2026-12-05); the sentence it replaced is its
 * tooltip.
 */
function SetAsideShow({
  page,
  lng,
  onSetAside,
}: {
  page: NewsPageData;
  lng: Language;
  onSetAside: () => void;
}) {
  const { t } = useTranslation();
  if (page.set_aside === 0) return null;
  const words = { count: page.set_aside, total: formatNumber(page.set_aside, lng) };
  return (
    <Button
      {...focusKeyProps('news-page', 'set-aside')}
      variant="outline"
      size="sm"
      title={t('news.feed.set_aside', words)}
      onClick={onSetAside}
      className="ml-auto"
    >
      {t('news.feed.set_aside_show', words)}
    </Button>
  );
}

/**
 * What the selection leaves out, said under its count: the readable articles no category can
 * match yet (under a category selection alone: elsewhere they are in the list).
 */
function FeedUnlabelled({
  page,
  byCategory,
  lng,
}: {
  page: NewsPageData;
  /** Whether the selection reads categories: only then does « not filed yet » leave one out. */
  byCategory: boolean;
  lng: Language;
}) {
  const { t } = useTranslation();
  const unlabelled = byCategory ? page.unlabelled : 0;
  if (unlabelled === 0) return null;
  return (
    <p className="text-sm text-muted-foreground">
      {t('news.feed.unlabelled', {
        count: unlabelled,
        total: formatNumber(unlabelled, lng),
      })}
    </p>
  );
}

/** Nothing kept yet is not a filter that matched nothing: each says its own way out. */
function FeedEmpty({
  library,
  lng,
  onReset,
}: {
  /** The kept articles, unfiltered: the library itself is empty. */
  library: boolean;
  lng: Language;
  onReset: () => void;
}) {
  const { t } = useTranslation();
  if (library) {
    return (
      <EmptyState
        variant="page"
        icon={Newspaper}
        reason="no-data"
        title={t('news.feed.no_saved')}
        description={t('news.feed.no_saved_help')}
        action={{ label: t('news.feed.all'), href: `/${lng}/dashboard/news` }}
      />
    );
  }
  return (
    <EmptyState
      variant="page"
      icon={Newspaper}
      reason="no-match"
      title={t('news.feed.empty')}
      description={t('news.feed.empty_help')}
      action={{ label: t('common.filters_reset'), onClick: onReset }}
    />
  );
}

/** Where the page stands in the selection, its length, and the ways to the pages beside it. */
function FeedPager({
  page,
  pages,
  failed,
  lng,
  size,
  sizes,
  onSize,
  onPrevious,
  onNext,
}: {
  page: NewsPageData;
  /** How many pages were turned to reach this one, itself included. */
  pages: number;
  failed: boolean;
  lng: Language;
  size: number;
  sizes: readonly number[];
  onSize: (size: number) => void;
  onPrevious: () => void;
  onNext: (cursor: string) => void;
}) {
  const { t } = useTranslation();
  const next = page.next_cursor;
  // Nothing to turn, and nothing the shortest page would turn either: no pager.
  if (pages <= 1 && !next && page.total <= sizes[0]) return null;
  const first = (pages - 1) * size;
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm">
      <span className="tabular-nums text-muted-foreground">
        {t('news.feed.range', {
          start: formatNumber(page.items.length ? first + 1 : 0, lng),
          end: formatNumber(first + page.items.length, lng),
          total: formatNumber(page.total, lng),
        })}
      </span>
      <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
        {sizes.length > 1 ? (
          <PageSizeChoice
            label={t('news.feed.page_size')}
            size={size}
            sizes={sizes}
            lng={lng}
            onSize={onSize}
            selectProps={focusKeyProps('news-page', 'size')}
          />
        ) : null}
        <div className="flex gap-2">
          {pages > 1 ? (
            <Button
              {...focusKeyProps('news-page', 'previous')}
              variant="outline"
              onClick={onPrevious}
            >
              {t('news.feed.previous')}
            </Button>
          ) : null}
          {next && !failed ? (
            <Button
              {...focusKeyProps('news-page', 'next')}
              variant="outline"
              onClick={() => onNext(next)}
            >
              {t('news.feed.next')}
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

/** Nothing to select from yet: a first source, subject or category — each with its way there. */
const UNCONFIGURED = {
  sources: {
    icon: Newspaper,
    title: 'news.feed.no_sources',
    description: 'news.feed.no_sources_help',
    action: 'news.feed.add_source',
  },
  topics: {
    icon: Tags,
    title: 'news.feed.no_topics',
    description: 'news.feed.no_topics_help',
    action: 'news.topics.add',
  },
  categories: {
    icon: FolderTree,
    title: 'news.feed.no_categories',
    description: 'news.feed.no_categories_help',
    action: 'news.feed.choose_categories',
  },
} as const;

/** What the view cannot select from yet, the first that applies; none when it can read. */
function missingFor({
  configured,
  saved,
  withoutTopics,
  withoutCategories,
}: {
  configured: boolean;
  saved: boolean;
  withoutTopics: boolean;
  withoutCategories: boolean;
}): keyof typeof UNCONFIGURED | null {
  if (!configured && !saved) return 'sources';
  if (withoutTopics) return 'topics';
  return withoutCategories ? 'categories' : null;
}

function FeedUnconfigured({ missing, lng }: { missing: keyof typeof UNCONFIGURED; lng: Language }) {
  const { t } = useTranslation();
  const words = UNCONFIGURED[missing];
  return (
    <EmptyState
      variant="page"
      icon={words.icon}
      title={t(words.title)}
      description={t(words.description)}
      action={{ label: t(words.action), href: newsSettingsHref(lng) }}
    />
  );
}

/** The pages turned to reach the one shown: a stack of cursors, found again on the way back. */
function usePageTurns(queryKey: string, pageSize: number) {
  const visit = useNewsVisit();
  const [cursors, setCursors] = useState<(string | null)[]>(() =>
    visit.returned?.query === queryKey ? visit.returned.cursors : [null]
  );
  // A page of another length starts over: a cursor continues the length it was cut at.
  const [sizeRead, setSizeRead] = useState(pageSize);
  if (sizeRead !== pageSize) {
    setSizeRead(pageSize);
    setCursors([null]);
  }
  return {
    cursors,
    restart: () => setCursors([null]),
    back: () => setCursors(current => current.slice(0, -1)),
    forward: (cursor: string) => setCursors(current => [...current, cursor]),
  };
}

/** A page once read: its count and what may be asked of it, its articles, or why none. */
function FeedArticles({
  page,
  query,
  queryKey,
  cursors,
  ownerId,
  saved,
  lng,
  layout,
  point,
  pointLimit,
  aiAllowed,
  saveAllowed,
  onReset,
  onSetAside,
}: Pick<
  NewsPageSelectionProps,
  | 'query'
  | 'queryKey'
  | 'lng'
  | 'layout'
  | 'pointLimit'
  | 'aiAllowed'
  | 'saveAllowed'
  | 'onReset'
  | 'onSetAside'
> & {
  page: NewsPageData;
  cursors: (string | null)[];
  ownerId: string | null | undefined;
  saved: boolean;
  point: ReturnType<typeof useNewsAssistAct>;
}) {
  const visit = useNewsVisit();
  return (
    <>
      {/* The count at the line's start, the advertising set aside at its end. */}
      {page.total > 0 || page.set_aside > 0 ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          {page.total > 0 ? <FeedCount page={page} saved={saved} lng={lng} /> : null}
          <SetAsideShow page={page} lng={lng} onSetAside={onSetAside} />
        </div>
      ) : null}
      {/* « Sum up » reads these articles and is this selection's act; it is drawn on the
          bar's line, between the search and the filters (owner, 2026-12-02). */}
      {page.total > 0 && pointLimit !== undefined ? (
        <NewsBarAct>
          <NewsPointButton
            act={point}
            refs={pointSelection(page.items, pointLimit)}
            allowed={aiAllowed}
          />
        </NewsBarAct>
      ) : null}
      <FeedUnlabelled
        page={page}
        byCategory={Boolean(query.categories?.length || query.my_categories)}
        lng={lng}
      />
      <NewsPointPanel act={point} lng={lng} allowed={aiAllowed} />
      <NewsFeed
        key={`${ownerId}:${lng}:${JSON.stringify(cursors)}`}
        page={page}
        lng={lng}
        layout={layout}
        saveAllowed={saveAllowed}
        onOpen={article =>
          visit.setReturned({
            href: window.location.pathname + window.location.search,
            query: queryKey,
            cursors,
            scroll: window.scrollY,
            article,
          })
        }
      />
      {page.total === 0 ? (
        <FeedEmpty library={saved && !newsQueryHasNarrowing(query)} lng={lng} onReset={onReset} />
      ) : null}
    </>
  );
}

export function NewsPageSelection({
  query,
  queryKey,
  filters,
  lng,
  layout,
  configured,
  withoutTopics,
  withoutCategories,
  onSetAside,
  pageSize,
  pageSizes,
  onPageSize,
  onReset,
  pointLimit,
  aiAllowed,
  saveAllowed,
}: NewsPageSelectionProps) {
  const { t } = useTranslation();
  const turns = usePageTurns(queryKey, pageSize);
  const saved = filters.view === 'saved';
  const missing = missingFor({ configured, saved, withoutTopics, withoutCategories });
  const read = useNewsFeed({ ...query, cursor: turns.cursors.at(-1) }, lng, missing === null);
  const point = useNewsAssistAct(lng);
  const heading = useRef<HTMLHeadingElement>(null);
  const region = useRef<HTMLElement>(null);
  // The pager's controls leave at the list's ends and while a page is read: the keyboard goes
  // back to the one it held, else to the one that stays.
  useFocusKeeper(region, {
    fallbacks: () => [region.current?.querySelector<HTMLElement>('[data-focus-key^="news-page:"]')],
  });
  const page = read.data ?? null;
  useReturnRestoration(read.loading, page, queryKey);
  const refresh = () => {
    if (turns.cursors.length > 1) {
      read.acknowledgeChange();
      turns.restart();
    } else void read.refresh();
  };
  if (missing) return <FeedUnconfigured missing={missing} lng={lng} />;
  return (
    <section ref={region} className="space-y-3" aria-busy={read.refreshing}>
      <h2 ref={heading} tabIndex={-1} className="sr-only">
        {t('news.feed.results')}
      </h2>
      {read.changed ? <FeedChanged busy={read.refreshing} onRefresh={refresh} /> : null}
      <ReadFailure
        reads={[read]}
        message={t(newsErrorKey(read.error))}
        retryLabel={t('common.retry')}
        onRecovered={() => heading.current?.focus()}
      />
      {read.error ? (
        <Button variant="outline" onClick={refresh}>
          {t('news.feed.restart')}
        </Button>
      ) : null}
      {read.loading ? (
        <>
          <LoadingAnnouncement />
          <NewsFeedSkeleton layout={layout} />
        </>
      ) : !read.error && page ? (
        <FeedArticles
          page={page}
          query={query}
          queryKey={queryKey}
          cursors={turns.cursors}
          ownerId={read.ownerId}
          saved={saved}
          lng={lng}
          layout={layout}
          point={point}
          pointLimit={pointLimit}
          aiAllowed={aiAllowed}
          saveAllowed={saveAllowed}
          onReset={onReset}
          onSetAside={onSetAside}
        />
      ) : null}
      {page ? (
        <FeedPager
          page={page}
          pages={turns.cursors.length}
          failed={Boolean(read.error)}
          lng={lng}
          size={pageSize}
          sizes={pageSizes}
          onSize={onPageSize}
          onPrevious={turns.back}
          onNext={turns.forward}
        />
      ) : null}
    </section>
  );
}
