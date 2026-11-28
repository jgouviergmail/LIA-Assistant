'use client';

/**
 * The TV guide of the person's country: the views, the filters, the channels
 * and what they air, and the details of a broadcast.
 *
 * A guide not read yet is « on its way » and is read again on its own; a
 * country no source serves says so. A change of view or filter keeps the
 * previous answer in view, dimmed, until the new one lands. The list grows by
 * slices of channels, each its own read, and states how many it holds. With the
 * section's AI, a search in plain words sets the filters, shown and editable, and a
 * pick of tonight's card opens its broadcast here (`MediaOpenRequest`).
 */

import { useEffect, useId, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { EmptyState } from '@/components/ui/empty-state';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { Skeleton } from '@/components/ui/skeleton';
import { useAuth } from '@/hooks/useAuth';
import {
  RICH_VIEWS,
  guideParams,
  useMediaPreferences,
  useTvGuide,
  type TvGuideFilters,
} from '@/hooks/useMedia';
import {
  CalendarClock,
  Clock,
  Hourglass,
  MapPin,
  RefreshCw,
  Search,
  Settings,
  Star,
} from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';
import { languageOf } from '@/i18n/settings';
import { countryName, sameWallClock, zoneName } from '@/lib/media/format';
import { cn } from '@/lib/utils';
import type { SearchAnswer, TvBroadcast, TvChannelSchedule, TvGuide, TvView } from '@/types/media';
import { useLatest } from '@/hooks/useAssistCall';
import { searchedTvChoices } from './ai/apply-search';
import { AskToggle } from './ai/AskToggle';
import { PlainWordsSearch } from './ai/PlainWordsSearch';
import { ExternalLinkText } from './ExternalLinkText';
import {
  MEDIA_CLOCK_STEP_MS,
  MEDIA_PREPARING_RETRIES_MAX,
  MEDIA_PREPARING_RETRY_MS,
} from './media-chrome';
import type { MediaOpenRequest } from './open-request';
import { TvBroadcastDialog } from './TvBroadcastDialog';
import { TvChannelCard } from './TvChannelCard';
import { TvFilters, type TvFilterState } from './TvFilters';
import { TvGridFrame, TvGridRows, gridScale } from './TvGrid';
import { TvGuideSlice } from './TvGuideSlice';
import { useBroadcastReminders } from './use-broadcast-reminders';
import { useFavoriteChannels } from './use-favorite-channels';
import { useMediaPreferencesWriter } from './use-media-preferences-writer';
import { useNow } from './use-now';

interface TvPanelProps {
  initialView: TvView | null;
  initialDay: string | null;
  /** The view or the day changed: the page's address follows. */
  onLinkChange: (view: TvView | null, day: string | null) => void;
  /** Whether the section's AI is offered: its controls are drawn only then. */
  ai?: boolean;
  /** What the page adds to the AI corner, above the search in plain words (tonight's question). */
  assist?: ReactNode;
  /** A broadcast another part of the page asks this panel to open. */
  request?: MediaOpenRequest | null;
}

type DialogTarget = NonNullable<Parameters<typeof TvBroadcastDialog>[0]['target']>;

function isFiltered(state: TvFilterState): boolean {
  return (
    state.onlyFavorites ||
    state.channels.length > 0 ||
    state.genres.length > 0 ||
    state.slices.length > 0 ||
    state.search.trim().length > 0
  );
}

/**
 * Read a guide being prepared again, a bounded number of times.
 *
 * @returns Whether the reads on its own are spent: the person may then ask again.
 */
function usePreparingRetry(
  state: TvGuide['state'] | undefined,
  refetch: () => Promise<void>
): boolean {
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (state !== 'preparing' || tries >= MEDIA_PREPARING_RETRIES_MAX) return;
    const timer = window.setTimeout(() => {
      setTries(count => count + 1);
      void refetch();
    }, MEDIA_PREPARING_RETRY_MS);
    return () => window.clearTimeout(timer);
  }, [state, tries, refetch]);
  return tries >= MEDIA_PREPARING_RETRIES_MAX;
}

function GuideMeta({ guide }: { guide: TvGuide }) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const lang = languageOf(i18n.language);
  const at = new Date(guide.now);
  const zoneNote = guide.zone && !sameWallClock(guide.zone, user?.timezone ?? null, at);
  return (
    // One glyph per fact, spaced: no separator left at the start or the end of a line.
    <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
      <span className="inline-flex items-center gap-1">
        <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {countryName(guide.country, lang)}
      </span>
      {zoneNote && guide.zone ? (
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {t('media.tv.zone', { zone: zoneName(guide.zone, lang, at) })}
        </span>
      ) : null}
      {guide.source ? (
        <ExternalLinkText href={guide.source.url}>
          {t('media.tv.source', { name: guide.source.name })}
        </ExternalLinkText>
      ) : null}
    </p>
  );
}

function CardsSkeleton({ count }: { count: number }) {
  return (
    <>
      {Array.from({ length: count }, (_, index) => (
        // A card's own height: its picture above its words on a phone, beside them from `sm`.
        <Skeleton key={index} className="h-[20.5rem] rounded-surface sm:h-40" />
      ))}
    </>
  );
}

function RowsSkeleton({ count }: { count: number }) {
  return (
    <>
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="border-b p-2">
          <Skeleton className="h-12 w-full" />
        </div>
      ))}
    </>
  );
}

function SliceFailure({
  retry,
  retrying,
  row,
}: {
  retry: () => void;
  retrying: boolean;
  row: boolean;
}) {
  const { t } = useTranslation();
  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-3 p-3 text-sm',
        // In the grid a row is a TV day wide: the notice keeps to its own width, in view.
        row ? 'sticky left-0 w-max border-b' : 'justify-between rounded-surface border bg-card'
      )}
    >
      <span>{t('media.tv.states.error_title')}</span>
      <RetryButton size="sm" busy={retrying} onRetry={retry}>
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        {t('media.tv.states.retry')}
      </RetryButton>
    </div>
  );
}

interface GuideUnreadProps {
  guide: TvGuide | undefined;
  /** A guide still being prepared once the reads on its own are spent. */
  exhausted: boolean;
  /** A read of the guide is on its way: its Retry says so and refuses another. */
  retrying: boolean;
  onRetry: () => void;
}

function GuideUnread({ guide, exhausted, retrying, onRetry }: GuideUnreadProps) {
  const { t, i18n } = useTranslation();
  const retry = {
    label: t('media.tv.states.retry'),
    icon: RefreshCw,
    onClick: onRetry,
    busy: retrying,
  };
  if (guide?.state === 'preparing') {
    return (
      <EmptyState
        icon={Hourglass}
        title={t('media.tv.states.preparing_title')}
        description={t('media.tv.states.preparing')}
        action={exhausted ? retry : undefined}
      />
    );
  }
  if (guide?.state === 'unavailable') {
    // The way out: the section where the country is chosen.
    return (
      <EmptyState
        variant="page"
        icon={CalendarClock}
        title={t('media.tv.states.unavailable_title')}
        description={t('media.tv.states.unavailable')}
        action={{
          label: t('media.tv.states.choose_country'),
          icon: Settings,
          href: settingsSectionHref(languageOf(i18n.language), 'media'),
        }}
      />
    );
  }
  return (
    <EmptyState
      variant="page"
      icon={CalendarClock}
      title={t('media.tv.states.error_title')}
      description={t('media.tv.states.error')}
      action={retry}
    />
  );
}

/** What the panel asks the API, from what the person chose. */
function guideFilters(state: TvFilterState, favorites: readonly string[]): TvGuideFilters {
  return {
    view: state.view,
    day: state.day,
    genres: state.genres,
    slices: state.slices,
    channels: state.onlyFavorites ? favorites : state.channels.map(channel => channel.source_id),
    search: state.search,
  };
}

/** What the person chose, and the address following the view and the day. */
function useGuideChoices(
  initialView: TvView | null,
  initialDay: string | null,
  onLinkChange: TvPanelProps['onLinkChange']
) {
  const [state, setState] = useState<TvFilterState>({
    view: initialView,
    day: initialDay,
    search: '',
    onlyFavorites: false,
    channels: [],
    genres: [],
    slices: [],
  });
  const change = (patch: Partial<TvFilterState>) => {
    const next = { ...state, ...patch };
    setState(next);
    if ('view' in patch || 'day' in patch) onLinkChange(next.view, next.day);
  };
  const reset = () =>
    change({ search: '', onlyFavorites: false, channels: [], genres: [], slices: [] });
  // An answer lands seconds after it was asked: on the choices as they are THEN.
  const latest = useLatest(state);
  const applySearch = (answer: SearchAnswer, shownView: TvView | null) => {
    if (!answer.tv) return;
    const current = latest.current;
    const next = searchedTvChoices(current, answer.tv, shownView);
    setState(next);
    if (next.view !== current.view || next.day !== current.day) onLinkChange(next.view, next.day);
  };
  return { state, change, reset, applySearch };
}

type Favorites = ReturnType<typeof useFavoriteChannels>;

/** The panel's reads: the first slice of channels, read again while being prepared. */
function useGuideReads(state: TvFilterState, favorites: Favorites) {
  const filters = guideFilters(state, favorites.list);
  // « My favourites » with none: nothing to read, and nothing to wait for.
  const noFavorites = state.onlyFavorites && favorites.ready && favorites.list.length === 0;
  const readable = !noFavorites && (!state.onlyFavorites || favorites.ready);
  const first = useTvGuide(filters, 0, readable);
  const exhausted = usePreparingRetry(first.data?.state, first.refetch);
  // Further slices belong to ONE request: another view or filter starts again from one.
  const requestKey = JSON.stringify(guideParams(filters, 0));
  const [more, setMore] = useState({ key: requestKey, slices: 0 });
  const extraSlices = more.key === requestKey ? more.slices : 0;
  return {
    filters,
    noFavorites,
    first,
    exhausted,
    extraSlices,
    showMore: () => setMore({ key: requestKey, slices: extraSlices + 1 }),
  };
}

type GuideReads = ReturnType<typeof useGuideReads>;

/** What the filters need of the last answer (none until a guide is ready). */
function filterFacts(state: TvFilterState, guide: TvGuide | undefined) {
  const ready = guide?.state === 'ready' ? guide : null;
  return {
    ready,
    shownView: state.view ?? guide?.view ?? null,
    days: ready ? ready.days : [],
    genresAvailable: ready ? ready.genres_available : false,
  };
}

function GuideEmpty({ filtered, onReset }: { filtered: boolean; onReset: () => void }) {
  const { t } = useTranslation();
  return filtered ? (
    <EmptyState
      reason="no-match"
      icon={Search}
      description={t('media.tv.states.no_match')}
      action={{ label: t('media.tv.filters.reset'), onClick: onReset }}
    />
  ) : (
    <EmptyState reason="no-data" icon={CalendarClock} description={t('media.tv.states.empty')} />
  );
}

interface GuideContentProps {
  reads: GuideReads;
  state: TvFilterState;
  nowMs: number;
  favorites: Favorites;
  onReset: () => void;
  onOpen: (broadcast: TvBroadcast, channelName: string) => void;
}

/** The one thing the panel shows for its state: a notice, a placeholder, or the guide. */
function GuideContent({ reads, state, nowMs, favorites, onReset, onOpen }: GuideContentProps) {
  const { t } = useTranslation();
  const { first } = reads;
  const guide = first.data;
  if (reads.noFavorites) {
    return (
      <EmptyState
        reason="no-match"
        icon={Star}
        description={t('media.tv.filters.no_favorites')}
        action={{ label: t('media.tv.filters.reset'), onClick: onReset }}
      />
    );
  }
  if (guide === undefined && first.loading) return <CardsSkeletonGrid />;
  if (!guide || first.error || guide.state !== 'ready') {
    return (
      <GuideUnread
        guide={first.error ? undefined : guide}
        exhausted={reads.exhausted}
        retrying={first.loading || first.refreshing}
        onRetry={() => void first.refetch()}
      />
    );
  }
  if (guide.channels.length === 0) {
    return <GuideEmpty filtered={isFiltered(state)} onReset={onReset} />;
  }
  return (
    <GuideBody
      guide={guide}
      filters={reads.filters}
      extraSlices={reads.extraSlices}
      nowMs={nowMs}
      favorites={favorites.set}
      onToggleFavorite={favorites.toggle}
      onOpen={onOpen}
      onMore={reads.showMore}
    />
  );
}

/** A read under way: said once on a first load, and the content held, dimmed, on a change. */
function GuideStatus({ reads, children }: { reads: GuideReads; children: ReactNode }) {
  const { first } = reads;
  const firstLoad = first.data === undefined && first.loading;
  return (
    <>
      {firstLoad ? <LoadingAnnouncement /> : null}
      <div
        aria-busy={first.loading || first.refreshing}
        className={cn('transition-opacity', first.loading && !firstLoad && 'opacity-60')}
      >
        {children}
      </div>
    </>
  );
}

/**
 * The broadcast dialog's target: the one the panel opened, or a request it has not closed.
 *
 * Derived during render: a request is shown until its own number is closed.
 */
function useDialogTarget(request: MediaOpenRequest | null | undefined) {
  const [opened, setOpened] = useState<DialogTarget | null>(null);
  const [closed, setClosed] = useState<number | null>(null);
  const asked = request?.kind === 'broadcast' && request.id !== closed ? request : null;
  const target: DialogTarget | null = asked ? { ref: asked.ref, seen: asked.seen } : opened;
  const close = () => (asked ? setClosed(asked.id) : setOpened(null));
  return { target, zone: asked?.zone ?? null, setOpened, close };
}

export function TvPanel({
  initialView,
  initialDay,
  onLinkChange,
  ai = false,
  assist = null,
  request = null,
}: TvPanelProps) {
  const { state, change, reset, applySearch } = useGuideChoices(
    initialView,
    initialDay,
    onLinkChange
  );
  const preferences = useMediaPreferences();
  const writer = useMediaPreferencesWriter(preferences, 'media.tv.channel.favorite_failed');
  const favorites = useFavoriteChannels(writer);
  const reads = useGuideReads(state, favorites);
  const nowMs = useNow(MEDIA_CLOCK_STEP_MS);
  const dialog = useDialogTarget(request);
  // Owned here, beyond the dialog: a reminder on its way survives the dialog closing.
  const reminders = useBroadcastReminders(writer.shown?.reminder_lead_minutes ?? null, nowMs);
  const facts = filterFacts(state, reads.first.data);
  // The view shown when the answer lands, which may not be the one shown when it was asked.
  const shownView = useLatest(facts.shownView);
  const open = (broadcast: TvBroadcast, channelName: string) =>
    dialog.setOpened({
      ref: { channel: broadcast.channel_id, start: broadcast.start_at },
      seen: { preview: broadcast, channelName },
    });
  // The search in plain words waits behind its button: kept mounted, so what it last said stays.
  const askId = useId();
  const [asking, setAsking] = useState(false);
  return (
    <div className="space-y-3">
      <TvFilters
        state={state}
        shownView={facts.shownView}
        days={facts.days}
        genresAvailable={facts.genresAvailable}
        favoritesReady={favorites.ready}
        preferredGenres={writer.shown?.favorite_tv_genres}
        onChange={change}
        beside={
          ai ? (
            <AskToggle
              open={asking}
              controls={askId}
              onToggle={() => setAsking(current => !current)}
            />
          ) : null
        }
      />
      {ai ? (
        <div
          id={askId}
          hidden={!asking}
          className="space-y-3 rounded-surface border bg-card p-3 shadow-[var(--lia-shadow-sm)]"
        >
          {assist}
          <PlainWordsSearch tab="tv" onAnswer={answer => applySearch(answer, shownView.current)} />
        </div>
      ) : null}
      <GuideStatus reads={reads}>
        <GuideContent
          reads={reads}
          state={state}
          nowMs={nowMs}
          favorites={favorites}
          onReset={reset}
          onOpen={open}
        />
      </GuideStatus>
      {/* Where the guide comes from closes the list: the first screen is the programmes'. */}
      {facts.ready ? <GuideMeta guide={facts.ready} /> : null}
      <TvBroadcastDialog
        target={dialog.target}
        zone={facts.ready?.zone ?? dialog.zone}
        reminders={reminders}
        ai={ai}
        onClose={dialog.close}
      />
    </div>
  );
}

function CardsSkeletonGrid() {
  return (
    <div className="grid gap-3 lg:grid-cols-2 2xl:grid-cols-3" aria-hidden="true">
      <CardsSkeleton count={6} />
    </div>
  );
}

interface GuideBodyProps {
  guide: TvGuide;
  filters: TvGuideFilters;
  extraSlices: number;
  nowMs: number;
  favorites: ReadonlySet<string>;
  onToggleFavorite: (sourceId: string) => void;
  onOpen: (broadcast: TvBroadcast, channelName: string) => void;
  onMore: () => void;
}

function GuideBody({
  guide,
  filters,
  extraSlices,
  nowMs,
  favorites,
  onToggleFavorite,
  onOpen,
  onMore,
}: GuideBodyProps) {
  const { t } = useTranslation();
  const offsets = Array.from({ length: extraSlices }, (_, index) => (index + 1) * guide.limit);
  const shown = Math.min(guide.total_channels, guide.limit * (extraSlices + 1));
  const moreButton =
    shown < guide.total_channels ? (
      <div className="flex justify-center">
        <Button variant="outline" onClick={onMore}>
          {t('media.tv.more_channels', { shown, total: guide.total_channels })}
        </Button>
      </div>
    ) : null;

  if (guide.view === 'grid') {
    const scale = gridScale(guide.window_start, guide.window_end, guide.zone, nowMs);
    const rows = (schedules: TvChannelSchedule[]) => (
      <TvGridRows
        schedules={schedules}
        scale={scale}
        favorites={favorites}
        onToggleFavorite={onToggleFavorite}
        onOpen={onOpen}
      />
    );
    return (
      <div className="space-y-3">
        <TvGridFrame scale={scale}>
          {rows(guide.channels)}
          {offsets.map(offset => (
            <TvGuideSlice
              key={offset}
              filters={filters}
              offset={offset}
              render={rows}
              placeholder={<RowsSkeleton count={4} />}
              renderFailure={(retry, retrying) => (
                <SliceFailure retry={retry} retrying={retrying} row />
              )}
            />
          ))}
        </TvGridFrame>
        {moreButton}
      </div>
    );
  }

  // A whole day lists a channel's broadcasts one line each.
  const layout = RICH_VIEWS.has(guide.view) ? 'rich' : 'compact';
  const cards = (schedules: TvChannelSchedule[]) =>
    schedules.map(schedule => (
      <TvChannelCard
        key={schedule.channel.source_id}
        schedule={schedule}
        zone={guide.zone}
        nowMs={nowMs}
        layout={layout}
        markOnAir={guide.view !== 'live'}
        favorite={favorites.has(schedule.channel.source_id)}
        onToggleFavorite={onToggleFavorite}
        onOpen={onOpen}
      />
    ));
  return (
    <div className="space-y-3">
      <div className="grid gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        {cards(guide.channels)}
        {offsets.map(offset => (
          <TvGuideSlice
            key={offset}
            filters={filters}
            offset={offset}
            render={cards}
            placeholder={<CardsSkeleton count={4} />}
            renderFailure={(retry, retrying) => (
              <SliceFailure retry={retry} retrying={retrying} row={false} />
            )}
          />
        ))}
      </div>
      {moreButton}
    </div>
  );
}
