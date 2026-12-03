'use client';

/**
 * The « News » destination: the person's sources read in their language.
 *
 * Laid out as the Media section is (owner, 2026-12-01): the title and the views share ONE
 * line, the page's sentence waits for a wider screen, and the first screen is the articles'.
 * The views — everything, the person's subjects, their categories where the instance files
 * articles under some, what they kept — are the address's, with what narrows them
 * (`lib/news/navigation`); how the list is drawn, and how many articles a page holds, are the
 * device's. With the section's AI, LIA's readings of the feed stand above the bar, folded or
 * not as the person left them.
 *
 * The articles a view selects are `NewsPageSelection`'s: their page, their counts and the
 * way back from an article.
 */

import Link from 'next/link';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import { useRef, useState, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { SectionHeader } from '@/components/ui/section-header';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { InfoBox } from '@/components/ui/info-box';
import { ReadFailure } from '@/components/ui/read-failure';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Bookmark, FolderTree, Newspaper, SlidersHorizontal, Tags } from '@/lib/icons';
import { accountTimezone } from '@/lib/account-timezone';
import type { CapabilityConfig } from '@/lib/capability-availability';
import { newsCategoriesOffered } from '@/lib/news/categories';
import { NewsUsageToday } from './NewsUsageToday';
import { newsErrorKey } from '@/lib/news/errors';
import {
  NEWS_VIEWS,
  newsFiltersFrom,
  newsFiltersParams,
  newsQueryFor,
  newsSettingsHref,
  type NewsFilters,
  type NewsView,
} from '@/lib/news/navigation';
import {
  NEWS_LAYOUTS,
  NEWS_LAYOUT_DEFAULT,
  NEWS_LAYOUT_KEY,
  NEWS_MAGAZINE_QUERY,
  NEWS_PAGE_SIZES,
  NEWS_PAGE_SIZE_DEFAULT,
  NEWS_PAGE_SIZE_KEY,
  newsLayoutDrawn,
  newsLayoutsOffered,
  newsPageSize,
  newsPageSizes,
  type NewsLayout,
} from '@/lib/news/presentation';
import {
  newsRecordsAvailable,
  newsAvailable,
  newsAiAvailable,
  newsAiRecordsAvailable,
} from '@/lib/news/availability';
import { useAuth } from '@/hooks/useAuth';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useDeviceChoice } from '@/hooks/useDeviceChoice';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { useNewsLimits, useNewsPreferences, useNewsSources, useNewsTopics } from '@/hooks/useNews';
import { languageOf } from '@/i18n/settings';
import type { Language } from '@/i18n/settings';
import type { NewsLimits, NewsPreferences, NewsQuery, NewsSource, NewsTopic } from '@/types/news';
import { NewsBarSlot } from './NewsBarSlot';
import { NewsFeedInsights } from './NewsFeedInsights';
import { NewsFeedSkeleton } from './NewsFeedSkeleton';
import { NewsLayoutSwitch } from './NewsLayoutSwitch';
import { NewsPageSelection, type NewsPageSelectionProps } from './NewsPageSelection';
import { NewsToolbar } from './NewsToolbar';
import { useNewsVisit } from './NewsVisit';

const VIEW_ICONS = {
  all: Newspaper,
  topics: Tags,
  categories: FolderTree,
  saved: Bookmark,
} as const;

/** The views offered: « my categories » only where articles are filed under categories. */
function viewsOffered(categories: boolean): readonly NewsView[] {
  return NEWS_VIEWS.filter(view => view !== 'categories' || categories);
}

/** The page's address for a set of filters. */
function newsPageHref(lng: Language, filters: NewsFilters): string {
  const query = newsFiltersParams(filters).toString();
  return `/${lng}/dashboard/news${query ? `?${query}` : ''}`;
}

/** The server's query for what the page selects; none while a date interval cannot be read. */
function selectionQuery(
  filters: NewsFilters,
  search: string,
  timezone: string,
  limit: number
): NewsQuery | null {
  try {
    return { ...newsQueryFor(filters, search, timezone), limit };
  } catch {
    // The filter form stays available to repair its date interval.
    return null;
  }
}

/** The page's length: the device's choice among the sizes the server serves. */
function usePageSize(longest: number | undefined) {
  const [choice, setChoice] = useDeviceChoice(
    NEWS_PAGE_SIZE_KEY,
    NEWS_PAGE_SIZES,
    NEWS_PAGE_SIZE_DEFAULT
  );
  const bound = longest ?? Number(NEWS_PAGE_SIZE_DEFAULT);
  return {
    size: newsPageSize(choice, bound),
    sizes: newsPageSizes(bound),
    choose: (size: number) => {
      const named = NEWS_PAGE_SIZES.find(value => Number(value) === size);
      if (named) setChoice(named);
    },
  };
}

/**
 * The title, the views, how the list is drawn and the way to the settings, on one line where
 * it holds.
 */
function NewsPageHead({
  lng,
  views,
  headingRef,
  layout,
  layouts,
  onLayout,
}: {
  lng: Language;
  views: readonly NewsView[];
  headingRef: RefObject<HTMLHeadingElement | null>;
  /** How the list is drawn; left out while there is no list to draw. */
  layout?: NewsLayout;
  /** The layouts this screen offers. */
  layouts: readonly NewsLayout[];
  onLayout: (layout: NewsLayout) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="space-y-1.5">
      {/* One line where it holds. Where it does not, the ROW gives way and no label is cut or
          pushed off screen: on a phone the layouts and the settings stand beside the title
          and the views take the whole line under them, wrapping themselves when four names
          are too many for it; from `sm` up the views, the layouts and the settings stand
          together at the line's end, or on the next one. Read in this order whatever the
          width: title, views, layouts, settings (owner, 2026-12-02: the layouts before the
          settings, both setting the page up rather than narrowing it). */}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
        <SectionHeader
          level={1}
          title={t('navigation.news')}
          icon={Newspaper}
          headingRef={headingRef}
          className="mr-auto shrink-0"
        />
        <TabsList
          aria-label={t('news.feed.views')}
          className="order-last h-auto min-h-10 w-full flex-wrap justify-start sm:order-none sm:ml-auto sm:w-auto sm:max-w-full"
        >
          {views.map(view => {
            const Icon = VIEW_ICONS[view];
            return (
              <TabsTrigger key={view} value={view} className="min-h-8 gap-1.5 px-3">
                {/* The words alone on a phone: its width is the views' names'. */}
                <Icon className="hidden h-4 w-4 shrink-0 sm:block" aria-hidden="true" />
                {t(`news.feed.${view}`)}
              </TabsTrigger>
            );
          })}
        </TabsList>
        {/* Together on one line; under an enlarged text at the narrowest width the settings
            take the next one, never the screen's edge. */}
        <div className="flex max-w-full flex-wrap items-center justify-end gap-2">
          {layout ? (
            <NewsLayoutSwitch layout={layout} layouts={layouts} onLayout={onLayout} />
          ) : null}
          <Button variant="outline" size="icon" asChild className="shrink-0">
            <Link
              href={newsSettingsHref(lng)}
              aria-label={t('news.feed.settings')}
              title={t('news.feed.settings')}
            >
              <SlidersHorizontal aria-hidden="true" />
            </Link>
          </Button>
        </div>
      </div>
      <p className="hidden text-sm leading-relaxed text-muted-foreground sm:block">
        {t('news.feed.description')}
      </p>
    </div>
  );
}

/** The articles' place: an unreadable interval says so, a first read draws the list's shape. */
function NewsSelection({
  query,
  loading,
  sources,
  limits,
  topics,
  preferences,
  aiRecords,
  layout,
  ...selection
}: Omit<
  NewsPageSelectionProps,
  'query' | 'queryKey' | 'configured' | 'withoutTopics' | 'withoutCategories' | 'pointLimit'
> & {
  query: NewsQuery | null;
  loading: boolean;
  sources: NewsSource[] | null | undefined;
  limits: NewsLimits | null | undefined;
  /** The account's subjects; unknown while they load or when their read failed. */
  topics: NewsTopic[] | null | undefined;
  /** The account's choices; unknown while they load or when their read failed. */
  preferences: NewsPreferences | null | undefined;
  /** Whether the section's AI records are published: « a point » is offered with them. */
  aiRecords: boolean;
}) {
  const { t } = useTranslation();
  if (!query) {
    return (
      <InfoBox variant="error" role="alert">
        {t('news.filters.invalid_dates')}
      </InfoBox>
    );
  }
  if (loading) {
    return (
      <>
        <LoadingAnnouncement />
        <NewsFeedSkeleton layout={layout} />
      </>
    );
  }
  if (!sources || !limits) return null;
  return (
    <NewsPageSelection
      // A page's length is not the selection's identity: it changes in place, and the pager
      // keeps the keyboard.
      key={JSON.stringify({ ...query, limit: undefined })}
      {...selection}
      query={query}
      queryKey={JSON.stringify(query)}
      layout={layout}
      configured={sources.length > 0}
      withoutTopics={
        selection.filters.view === 'topics' &&
        Array.isArray(topics) &&
        !topics.some(topic => topic.rules.enabled)
      }
      withoutCategories={
        // A category the address names is a selection of its own: only « my categories »
        // alone, with none chosen, has nothing to match.
        selection.filters.view === 'categories' &&
        selection.filters.categories.length === 0 &&
        preferences?.favourite_categories.length === 0
      }
      // Every article the page shows whose words are ready: the page's length decides how
      // many, never a figure of the act's own (owner, 2026-12-02).
      pointLimit={aiRecords ? limits.point_articles : undefined}
    />
  );
}

/**
 * What the page reads of the account beside its limits and its choices, and what those four
 * reads say together: whether the view asked for can be drawn yet, whether the categories are
 * offered, whether advertising is set aside.
 */
function useNewsPageReads(
  limits: ReturnType<typeof useNewsLimits>,
  preferences: ReturnType<typeof useNewsPreferences>,
  view: NewsView
) {
  const sources = useNewsSources(true);
  const topics = useNewsTopics(true);
  // A view waits for the read it is drawn from, with the two every view needs.
  const ownRead =
    (view === 'topics' && topics.loading) || (view === 'categories' && preferences.loading);
  return {
    sources,
    topics,
    all: [sources, topics, limits, preferences],
    loading: sources.loading || limits.loading || ownRead,
    categoriesOffered: newsCategoriesOffered(limits.data, preferences.data),
    curated: Boolean(preferences.data?.curation_enabled),
  };
}

/** What the page shows once the section is offered: LIA's readings, the bar, the articles. */
function NewsPageBody({
  config,
  lng,
  limits,
  preferences,
  filters,
  layout,
  onApply,
  onReset,
  headingRef,
}: {
  config: CapabilityConfig;
  lng: Language;
  /** Read by the page, which draws its views from them too. */
  limits: ReturnType<typeof useNewsLimits>;
  preferences: ReturnType<typeof useNewsPreferences>;
  filters: NewsFilters;
  layout: NewsLayout;
  onApply: (filters: NewsFilters) => void;
  onReset: () => void;
  headingRef: RefObject<HTMLHeadingElement | null>;
}) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const visit = useNewsVisit();
  const read = useNewsPageReads(limits, preferences, filters.view);
  const { sources, topics } = read;
  const aiRecords = newsAiRecordsAvailable(config);
  const page = usePageSize(limits.data?.page_size);
  // The bar's place for what the articles shown offer: published by the bar, read by the
  // selection (`NewsBarSlot`). A state, so that the selection draws once the bar is there.
  const [barActs, setBarActs] = useState<HTMLElement | null>(null);
  return (
    <>
      <ReadFailure
        reads={read.all}
        message={t(newsErrorKey(read.all.find(one => one.error)?.error))}
        retryLabel={t('common.retry')}
        onRecovered={() => headingRef.current?.focus()}
      />
      {aiRecords && filters.view !== 'saved' ? (
        <NewsFeedInsights
          key={`${user?.id}:${lng}`}
          lng={lng}
          topics={topics.data ?? []}
          comparisonLimit={limits.data?.comparison_articles}
          dayHours={limits.data?.assist_day_hours}
          allowed={newsAiAvailable(config)}
        />
      ) : null}
      {limits.data ? (
        <NewsToolbar
          filters={filters}
          onFilters={patch => onApply({ ...filters, ...patch })}
          search={visit.search}
          onSearch={visit.setSearch}
          searchLimit={limits.data.search_characters}
          sources={sources.data ?? []}
          topics={topics.data ?? []}
          categoriesOffered={read.categoriesOffered}
          favourites={preferences.data?.favourite_categories ?? []}
          curated={read.curated}
          actsRef={setBarActs}
          reset={onReset}
        />
      ) : null}
      <NewsBarSlot.Provider value={barActs}>
        <NewsSelection
          query={selectionQuery(filters, visit.search, accountTimezone(user), page.size)}
          loading={read.loading}
          sources={sources.data}
          limits={limits.data}
          topics={topics.data}
          preferences={preferences.data}
          onSetAside={() => onApply({ ...filters, set_aside: true })}
          pageSize={page.size}
          pageSizes={page.sizes}
          onPageSize={page.choose}
          aiRecords={aiRecords}
          filters={filters}
          lng={lng}
          layout={layout}
          onReset={onReset}
          aiAllowed={newsAiAvailable(config)}
          saveAllowed={newsAvailable(config)}
        />
      </NewsBarSlot.Provider>
      {/* A record: what News spent today, with the switches of what it does on its own. */}
      <NewsUsageToday lng={lng} preferences={preferences} />
    </>
  );
}

export function NewsPage() {
  const { t } = useTranslation();
  const lng = languageOf(useParams<{ lng: string }>().lng);
  const { config } = useAppConfig();
  const visit = useNewsVisit();
  const router = useRouter();
  const params = useSearchParams();
  const filters = newsFiltersFrom(new URLSearchParams(params.toString()));
  const [chosen, setLayout] = useDeviceChoice(NEWS_LAYOUT_KEY, NEWS_LAYOUTS, NEWS_LAYOUT_DEFAULT);
  // The magazine is the desk's: a narrow screen draws the cards, and the choice waits for a
  // wider window (owner, 2026-12-03).
  const wide = useMediaQuery(NEWS_MAGAZINE_QUERY);
  const layout = newsLayoutDrawn(chosen, wide);
  const heading = useRef<HTMLHeadingElement>(null);
  // Read here: the views the head offers depend on them, as the body's filters do.
  const records = config !== null && newsRecordsAvailable(config);
  const limits = useNewsLimits(records);
  const preferences = useNewsPreferences(records);
  const views = viewsOffered(
    // A view the address already names stays drawn: its tab is where the reader stands.
    filters.view === 'categories' || newsCategoriesOffered(limits.data, preferences.data)
  );
  const apply = (next: NewsFilters) => router.replace(newsPageHref(lng, next), { scroll: false });
  const reset = () => {
    visit.setSearch('');
    apply({ ...newsFiltersFrom(new URLSearchParams()), view: filters.view });
  };
  const chooseView = (value: string) => {
    const view: NewsView = NEWS_VIEWS.find(known => known === value) ?? 'all';
    if (view === 'categories') {
      // « My categories » opens on the favourites alone: no filter follows into it, and
      // the favourites are the categories it shows as chosen (owner, 2026-12-02).
      visit.setSearch('');
      apply({ ...newsFiltersFrom(new URLSearchParams()), view });
      return;
    }
    // What was kept has no reading state and no label: those filters do not follow into it.
    const kept = view === 'saved';
    apply({
      ...filters,
      view,
      read: kept ? 'all' : filters.read,
      hidden: kept ? false : filters.hidden,
      categories: kept ? [] : filters.categories,
      set_aside: kept ? false : filters.set_aside,
    });
  };
  return (
    <Tabs
      value={filters.view}
      onValueChange={chooseView}
      className="min-w-0 space-y-3 pb-10 sm:space-y-4"
    >
      <NewsPageHead
        lng={lng}
        views={views}
        headingRef={heading}
        // Offered with the list it draws: a section not served has none.
        layout={records ? layout : undefined}
        layouts={newsLayoutsOffered(wide)}
        onLayout={setLayout}
      />
      {/* The views share one panel: what a tab controls is this region, whichever is chosen. */}
      <TabsContent value={filters.view} className="mt-0 space-y-3 sm:space-y-4">
        {config === null ? (
          <>
            <LoadingAnnouncement />
            <NewsFeedSkeleton layout={layout} />
          </>
        ) : !newsRecordsAvailable(config) ? (
          <InfoBox>{t('news.settings.unavailable')}</InfoBox>
        ) : (
          <NewsPageBody
            config={config}
            lng={lng}
            limits={limits}
            preferences={preferences}
            filters={filters}
            layout={layout}
            onApply={apply}
            onReset={reset}
            headingRef={heading}
          />
        )}
      </TabsContent>
    </Tabs>
  );
}
