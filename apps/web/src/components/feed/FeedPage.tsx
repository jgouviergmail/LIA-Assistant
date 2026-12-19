'use client';

/**
 * The feed (ADR-422): the person's context in ONE list of cards — the most recently added first,
 * mixed so that two cards of a kind rarely follow each other — under the days they were added on.
 *
 * Loading rules (charter): the page opens on the feed its last read left in the browser, and with
 * nothing kept a first load draws the list's geometry with one announcement (ADR-422 amendment
 * 2026-12-19); a re-read keeps the cards on screen (`aria-busy`), and only the person's own
 * refresh turns its control: a read the page makes by itself shows no sign; a failed read is said
 * the application's way (`ReadFailure`: its words and a retry, the keyboard back on the title once
 * it recovers), the previous feed kept in place, and a refresh the person asked that did not land
 * is said too. A milestone marks the person's last
 * visit: the cards above it were added since; the page tells what it showed when the person leaves
 * (`useFeedSeen`). A card removed with the keyboard hands its focus to the card now at its
 * place, or to the empty state's way on (`useFocusKeeper`). Nothing is read on an instance that
 * does not offer the feed.
 *
 * A search narrows the cards to those that say what was typed (`lib/feed/search.ts`, ADR-422
 * amendment 2026-12-17): it reads nothing, the answer being whole; the kinds' chips count what
 * it found, the words found are marked, and an empty result says whether another kind holds a
 * match or the feed's whole depth holds none.
 *
 * A card's link leaves a point; back from the page it opened, the feed comes back to that card
 * with the kind and the words as they were left (`feed-return-trip.ts`, `FeedVisit.tsx`).
 */
import type { TFunction } from 'i18next';
import { useDeferredValue, useMemo, useRef, useState, type MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';

import { useMinuteClock } from '@/components/workbench/calendar/useWallClock';
import { UpdatedAtBadge } from '@/components/dashboard/UpdatedAtBadge';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { HeadingRule } from '@/components/ui/heading-rule';
import { ListSearch } from '@/components/ui/list-toolbar';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { ReadFailure } from '@/components/ui/read-failure';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig, type AppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { useFeed, type UseFeedResult } from '@/hooks/useFeed';
import { useFeedDismissal } from '@/hooks/useFeedDismissal';
import { useFeedSeen } from '@/hooks/useFeedSeen';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useScrollNearEnd } from '@/hooks/useScrollNearEnd';
import { languageOf, type Language } from '@/i18n/settings';
import { feedAvailable } from '@/lib/feed/availability';
import { groupByAddedDay, type FeedDay } from '@/lib/feed/days';
import type { FeedCard as Card, FeedGrounds, FeedKind, FeedResponse } from '@/lib/feed/schemas';
import { foundKeys, searchIndex } from '@/lib/feed/search';
import { feedTargetHref, type TargetContext } from '@/lib/feed/targets';
import { feedCardKey, feedView, type FeedView } from '@/lib/feed/view';
import type { WhenContext } from '@/lib/feed/when';
import { formatNumber } from '@/lib/format';
import { RefreshCw, Rows3 } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';

import { FeedCard } from './FeedCard';
import { FeedFilters } from './FeedFilters';
import { FeedNotices } from './FeedNotices';
import { useBringBack, useFeedLeave, useFeedStart } from './feed-return-trip';

/** How many cards the page draws at once; the next ones are drawn as the list's end nears. */
export const FEED_SLICE = 30;

export function FeedPage({ lng }: { lng: Language }) {
  const { user } = useAuth();
  // An account change starts over: its feed, its removed cards, its filter.
  return <OwnedFeedPage key={user?.id ?? ''} lng={lng} />;
}

function OwnedFeedPage({ lng }: { lng: Language }) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  const offeredNow = feedAvailable(config);
  const read = useFeed(offeredNow);
  const heading = useRef<HTMLHeadingElement>(null);

  if (config && !offeredNow) {
    return <EmptyState icon={Rows3} title={t('feed.title')} description={t('feed.unavailable')} />;
  }
  return (
    <section className="space-y-6">
      <SectionHeader
        title={t('feed.title')}
        icon={Rows3}
        level={1}
        headingRef={heading}
        description={t('feed.subtitle')}
        // On the title's line at every width: the header stays one line on a phone.
        accessory={<FeedHeaderActions read={read} />}
      />
      <ReadFailure
        reads={[read.source]}
        message={t('feed.error')}
        retryLabel={t('common.retry')}
        onRecovered={() => heading.current?.focus()}
      />
      <FeedState read={read} lng={lng} config={config} />
    </section>
  );
}

function FeedHeaderActions({ read }: { read: UseFeedResult }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-3">
      {read.feed?.built_at ? <UpdatedAtBadge generatedAt={read.feed.built_at} /> : null}
      <Button
        variant="outline"
        onClick={() => void read.refresh()}
        // The person's refresh alone: a read the page makes by itself shows no sign.
        isLoading={read.forcing}
        aria-label={t('feed.refresh')}
      >
        <RefreshCw aria-hidden="true" className="size-4" />
        <span className="hidden sm:inline">{t('feed.refresh')}</span>
      </Button>
    </div>
  );
}

interface FeedStateProps {
  read: UseFeedResult;
  lng: Language;
  config: AppConfig | null;
}

/** The read's state: nothing while a failure with nothing to show is said, a first load, or the
 * feed. */
function FeedState({ read, lng, config }: FeedStateProps) {
  if (read.error && !read.feed) return null;
  if (read.loading || !read.feed) {
    return (
      <div data-slot="feed-skeleton" className="space-y-3">
        <LoadingAnnouncement />
        <Skeleton className="h-6 w-40" />
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-28 w-full rounded-surface" />
        ))}
      </div>
    );
  }
  return <FeedBody read={read} feed={read.feed} lng={lng} config={config} />;
}

interface FeedBodyProps extends FeedStateProps {
  feed: FeedResponse;
}

/**
 * What the person chose to see — the kind, the words, how many slices — and what the page shows
 * of it. Back from a card, the page starts where it was left (`feed-return-trip.ts`), and keeps
 * the visit's milestone: the page told the server « seen » when it was left.
 */
function useFeedChoice(feed: FeedResponse, ctx: WhenContext, removed: ReadonlySet<string>) {
  const start = useFeedStart(feed, ctx, FEED_SLICE);
  const [kind, setKind] = useState<FeedKind | null>(start.kind);
  const [query, setQuery] = useState(start.query);
  // The field answers every keystroke; the list follows as soon as the page is free.
  const searched = useDeferredValue(query);
  const [limit, setLimit] = useState(start.limit);
  const seenAt = start.point ? start.point.seenAt : feed.seen_at;
  const offered = useMemo(() => new Set(feed.totals.map(total => total.kind)), [feed]);
  // A kind no longer offered (switched off since) is no choice any more: back to all.
  const chosen = kind !== null && offered.has(kind) ? kind : null;
  // The cards' words are folded once per feed; a keystroke only matches them.
  const words = useMemo(() => searchIndex(feed.cards, ctx), [feed, ctx]);
  const found = useMemo(() => foundKeys(words, searched), [words, searched]);
  const view = useMemo(
    () => feedView(feed.cards, removed, chosen, limit, seenAt, found),
    [feed, removed, chosen, limit, seenAt, found]
  );
  return {
    start,
    chosen,
    setKind,
    query,
    setQuery,
    /** The words searched, or null when nothing is. */
    words: found === null ? null : searched.trim(),
    seenAt,
    view,
    drawMore: () => setLimit(current => current + FEED_SLICE),
  };
}

function FeedBody({ read, feed, lng, config }: FeedBodyProps) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const zone = user?.timezone ?? undefined;
  const language = languageOf(i18n.language);
  const now = useMinuteClock();
  const ctx = useMemo<WhenContext>(() => ({ t, language, zone, now }), [t, language, zone, now]);
  const { removed, dismiss } = useFeedDismissal(user?.id);
  const choice = useFeedChoice(feed, ctx, removed);
  const { view } = choice;
  useFeedSeen(view.shown[0]?.added_at ?? null, feed.seen_at, user?.id);
  const list = useRef<HTMLDivElement>(null);
  useFocusKeeper(list, {
    // No card left at its place: the empty state's own way on.
    fallbacks: () => [list.current?.querySelector<HTMLElement>('a[href], button')],
  });
  useBringBack(choice.start, list, view.shown);
  const open = useFeedLeave({
    shown: view.shown,
    kind: choice.chosen,
    query: choice.query,
    seenAt: choice.seenAt,
  });
  const empty =
    choice.words === null
      ? null
      : emptySearch(t, choice.words, foundAny(view), choice.chosen !== null, feed.depth_days);
  return (
    <div aria-busy={read.refreshing || undefined} className="space-y-6">
      {read.refreshFailure ? (
        <Alert variant="warning">{t(`feed.refresh_${read.refreshFailure}`)}</Alert>
      ) : null}
      <FeedToolbar feed={feed} choice={choice} empty={empty} language={language} />
      <FeedNotices totals={feed.totals} cut={feed.cut} />
      <div ref={list} className="space-y-6">
        <FeedList
          choice={choice}
          feed={feed}
          empty={empty}
          ctx={ctx}
          targets={{ lng, zone, config }}
          onOpen={open}
          onDismiss={dismiss}
        />
      </div>
    </div>
  );
}

type FeedChoice = ReturnType<typeof useFeedChoice>;

interface FeedToolbarProps {
  feed: FeedResponse;
  choice: FeedChoice;
  empty: EmptySearch | null;
  language: Language;
}

/** The search, the kinds, and what the search found. */
function FeedToolbar({ feed, choice, empty, language }: FeedToolbarProps) {
  const { t } = useTranslation();
  return (
    <div className="space-y-3">
      {/* Nothing to search in an empty feed; a search under way keeps its field. */}
      {feed.cards.length > 0 || choice.query ? (
        <ListSearch
          query={choice.query}
          onQuery={choice.setQuery}
          searchLabel={t('feed.search.label')}
          fullWidth
        />
      ) : null}
      <FeedFilters counts={choice.view.counts} value={choice.chosen} onChange={choice.setKind} />
      <FeedSearchCount count={choice.view.matching} empty={empty} language={language} />
    </div>
  );
}

interface FeedListProps {
  choice: FeedChoice;
  feed: FeedResponse;
  empty: EmptySearch | null;
  ctx: WhenContext;
  targets: TargetContext;
  onOpen: FeedDaysProps['onOpen'];
  onDismiss: (card: Card) => void;
}

/** The cards under their days, drawn by slices as the end nears; or why there are none. */
function FeedList({ choice, feed, empty, ctx, targets, onOpen, onDismiss }: FeedListProps) {
  const { view } = choice;
  const days = useMemo(
    () => groupByAddedDay(view.shown, ctx.zone, ctx.language),
    [view.shown, ctx.zone, ctx.language]
  );
  // An infinite scroll (owner request 2026-12-14): the next slice comes as the end nears.
  const more = view.matching > view.shown.length;
  const end = useScrollNearEnd<HTMLDivElement>(choice.drawMore, {
    more,
    drawn: view.shown.length,
  });
  if (view.shown.length === 0) {
    return (
      <FeedEmpty
        filtered={choice.chosen !== null}
        search={empty}
        lng={targets.lng}
        onShowAll={() => choice.setKind(null)}
        onReset={() => {
          choice.setQuery('');
          choice.setKind(null);
        }}
      />
    );
  }
  return (
    <>
      <FeedDays
        days={days}
        firstSeen={view.firstSeen}
        grounds={feed.grounds}
        ctx={ctx}
        query={choice.words ?? ''}
        targets={targets}
        onOpen={onOpen}
        onDismiss={onDismiss}
      />
      {more ? <div ref={end} aria-hidden="true" className="h-px" /> : null}
    </>
  );
}

/**
 * Whether the search found a card of any kind: the kinds are counted before the kind chosen
 * narrows them, so a chosen kind showing nothing while this holds means another kind matched.
 */
function foundAny(view: FeedView): boolean {
  for (const count of view.counts.values()) if (count > 0) return true;
  return false;
}

/** What a search that shows nothing says, and its way on. */
interface EmptySearch {
  text: string;
  /** The kind chosen holds no match while another does: « All » shows it, the words kept. */
  inKind: boolean;
}

/**
 * @param words - The words searched.
 * @param foundSome - Whether the search found a card of any kind (`foundAny`).
 * @param filtered - Whether a kind is chosen.
 * @param depthDays - How many days the feed keeps.
 */
function emptySearch(
  t: TFunction,
  words: string,
  foundSome: boolean,
  filtered: boolean,
  depthDays: number
): EmptySearch {
  const inKind = filtered && foundSome;
  return {
    text: inKind
      ? t('feed.search.empty_kind', { query: words })
      : t('feed.search.empty', { count: depthDays, query: words }),
    inKind,
  };
}

interface FeedSearchCountProps {
  /** How many cards of the choice the search found. */
  count: number;
  /** What an empty search says, when a search runs. */
  empty: EmptySearch | null;
  language: Language;
}

/**
 * How many cards the search found, said as it changes. The region stays in the page while
 * nothing is searched, so its first words are announced; a search that finds nothing is the
 * empty state's to show, the region then saying it to a screen reader alone.
 */
function FeedSearchCount({ count, empty, language }: FeedSearchCountProps) {
  const { t } = useTranslation();
  if (!empty) return <p role="status" className="sr-only" />;
  if (count === 0)
    return (
      <p role="status" className="sr-only">
        {empty.text}
      </p>
    );
  return (
    <p role="status" className="text-sm text-muted-foreground">
      {t('feed.search.count', { count, total: formatNumber(count, language) })}
    </p>
  );
}

interface FeedEmptyProps {
  /** A kind is chosen: nothing matched it, which « All » undoes. */
  filtered: boolean;
  /** What the search that found nothing says, when one runs. */
  search: EmptySearch | null;
  lng: Language;
  onShowAll: () => void;
  /** Takes the search and the kind away. */
  onReset: () => void;
}

function FeedEmpty({ filtered, search, lng, onShowAll, onReset }: FeedEmptyProps) {
  const { t } = useTranslation();
  if (search) {
    return (
      <EmptyState
        variant="page"
        reason="no-match"
        icon={Rows3}
        description={search.text}
        action={
          search.inKind
            ? { label: t('feed.filter.all'), onClick: onShowAll }
            : { label: t('common.filters_reset'), onClick: onReset }
        }
      />
    );
  }
  if (filtered) {
    return (
      <EmptyState
        variant="page"
        reason="no-match"
        icon={Rows3}
        description={t('feed.empty_filtered')}
        action={{ label: t('feed.filter.all'), onClick: onShowAll }}
      />
    );
  }
  return (
    <EmptyState
      variant="page"
      icon={Rows3}
      title={t('feed.empty.title')}
      description={t('feed.empty.description')}
      action={{ label: t('feed.empty.action'), href: settingsSectionHref(lng, 'feed') }}
    />
  );
}

interface FeedDaysProps {
  days: FeedDay[];
  /** The first card the person had already seen: the « last visit » milestone stands above it. */
  firstSeen: Card | null;
  /** Each kind's ground, as the person chose. */
  grounds: FeedGrounds;
  ctx: WhenContext;
  /** The words searched, marked where a card says them; empty when nothing is searched. */
  query: string;
  targets: TargetContext;
  /** A card's link was followed (`useFeedLeave`). */
  onOpen: (card: Card, href: string, event: MouseEvent<HTMLAnchorElement>) => void;
  onDismiss: (card: Card) => void;
}

function FeedDays({
  days,
  firstSeen,
  grounds,
  ctx,
  query,
  targets,
  onOpen,
  onDismiss,
}: FeedDaysProps) {
  return (
    <>
      {days.map(day => (
        <div key={day.key}>
          <h2 className="mb-2 flex items-center gap-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {day.label}
            <HeadingRule />
          </h2>
          <ul className="space-y-3">
            {day.cards.map(card => (
              <FeedRow
                key={feedCardKey(card)}
                card={card}
                markBefore={card === firstSeen}
                grounds={grounds}
                href={feedTargetHref(card.target, targets)}
                ctx={ctx}
                query={query}
                onOpen={onOpen}
                onDismiss={onDismiss}
              />
            ))}
          </ul>
        </div>
      ))}
    </>
  );
}

interface FeedRowProps {
  card: Card;
  markBefore: boolean;
  grounds: FeedGrounds;
  href: string | null;
  ctx: WhenContext;
  query: string;
  onOpen: FeedDaysProps['onOpen'];
  onDismiss: (card: Card) => void;
}

function FeedRow({ card, markBefore, grounds, href, ctx, query, onOpen, onDismiss }: FeedRowProps) {
  const { t } = useTranslation();
  return (
    <>
      {markBefore ? (
        <li
          data-slot="feed-last-visit"
          className="flex items-center gap-3 text-xs font-medium text-primary"
        >
          <HeadingRule className="bg-primary/40" />
          <span className="shrink-0">{t('feed.last_visit')}</span>
          <HeadingRule className="bg-primary/40" />
        </li>
      ) : null}
      <FeedCard
        card={card}
        href={href}
        grounds={grounds}
        ctx={ctx}
        query={query}
        onOpen={href ? event => onOpen(card, href, event) : undefined}
        onDismiss={onDismiss}
      />
    </>
  );
}
