'use client';

/**
 * The whole grid: one row per channel, the TV day along the width, every
 * broadcast at its place on the guide's clock, and a line where « now » is.
 *
 * The rows scroll sideways under a channel column that stays put; the grid
 * opens on the present when the day holds it. A broadcast is a native button
 * naming its time and its title, so the grid reads and moves by the keyboard.
 *
 * `TvGridFrame` draws the scroller, the hours and the line; `TvGridRows` the
 * rows of one slice of channels, so that every slice a longer list reads lands
 * in the SAME frame (one scroll, one line of « now »).
 */

import { useEffect, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { CalendarClock, Clock } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { guideTime, isOnAir } from '@/lib/media/format';
import { cn } from '@/lib/utils';
import type { TvBroadcast, TvChannelSchedule } from '@/types/media';
import { FavoriteStar } from './TvChannelCard';
import { MediaImage } from './MediaImage';

/** One minute of airtime is four pixels: an hour is 240 px, a TV day 5 760 px. */
const PX_PER_MINUTE = 4;
const TICK_MINUTES = 30;
const TICK_PX = TICK_MINUTES * PX_PER_MINUTE;
const MINUTE_MS = 60_000;
/** How much of the past stays in view, at least, when the grid opens on the present. */
const NOW_LEAD_PX = 96;

/** The window a grid draws and the clock it reads. */
export interface GridScale {
  startMs: number;
  endMs: number;
  zone: string | null;
  nowMs: number;
}

export function gridScale(
  windowStart: string,
  windowEnd: string,
  zone: string | null,
  nowMs: number
): GridScale {
  return { startMs: Date.parse(windowStart), endMs: Date.parse(windowEnd), zone, nowMs };
}

function px(fromMs: number, toMs: number): number {
  return ((toMs - fromMs) / MINUTE_MS) * PX_PER_MINUTE;
}

function ticks(startMs: number, endMs: number): number[] {
  const out: number[] = [];
  for (let at = startMs; at < endMs; at += TICK_MINUTES * MINUTE_MS) out.push(at);
  return out;
}

function GridBroadcast({
  broadcast,
  scale,
  onOpen,
}: {
  broadcast: TvBroadcast;
  scale: GridScale;
  onOpen: (broadcast: TvBroadcast) => void;
}) {
  const { i18n } = useTranslation();
  const from = Math.max(Date.parse(broadcast.start_at), scale.startMs);
  const to = Math.min(Date.parse(broadcast.stop_at), scale.endMs);
  const onAir = isOnAir(broadcast.start_at, broadcast.stop_at, scale.nowMs);
  return (
    <button
      type="button"
      onClick={() => onOpen(broadcast)}
      style={{ left: px(scale.startMs, from), width: Math.max(px(from, to) - 2, 6) }}
      className={cn(
        'absolute inset-y-1 overflow-hidden rounded-lg border px-2 py-1 text-left text-xs transition-colors hover:border-primary/50 focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        onAir ? 'border-primary/40 bg-primary/10' : 'bg-background'
      )}
    >
      <span className="block truncate tabular-nums text-muted-foreground">
        {guideTime(broadcast.start_at, languageOf(i18n.language), scale.zone)}
      </span>
      <span className="block truncate font-medium">{broadcast.title}</span>
    </button>
  );
}

interface TvGridRowsProps {
  schedules: TvChannelSchedule[];
  scale: GridScale;
  favorites: ReadonlySet<string>;
  onToggleFavorite: (sourceId: string) => void;
  onOpen: (broadcast: TvBroadcast, channelName: string) => void;
}

export function TvGridRows({
  schedules,
  scale,
  favorites,
  onToggleFavorite,
  onOpen,
}: TvGridRowsProps) {
  const width = px(scale.startMs, scale.endMs);
  return (
    <>
      {schedules.map(({ channel, broadcasts }) => (
        <section key={channel.source_id} aria-label={channel.name} className="flex border-b">
          <div className="sticky left-0 z-20 flex w-[var(--media-grid-col)] shrink-0 items-center gap-2 border-r bg-card px-2">
            {/* On a phone the column is the logo's (the row's name is the channel's, said to
                a screen reader): the timeline keeps the width. From `sm`, the name beside it. */}
            <MediaImage
              src={channel.logo_url}
              icon={CalendarClock}
              fit="contain"
              variant="logo"
              className="h-9 w-9 shrink-0 rounded-lg border bg-background"
            />
            {/* Two lines rather than one cut: « France 2 » and « France 3 » must stay apart, and
                a long word breaks where its language allows. */}
            <span className="hidden min-w-0 flex-1 text-xs leading-tight font-semibold break-words hyphens-auto sm:line-clamp-2">
              {channel.name}
            </span>
            <FavoriteStar
              name={channel.name}
              on={favorites.has(channel.source_id)}
              onToggle={() => onToggleFavorite(channel.source_id)}
            />
          </div>
          <div className="relative h-16" style={{ width }}>
            {broadcasts.map(broadcast => (
              <GridBroadcast
                key={broadcast.start_at}
                broadcast={broadcast}
                scale={scale}
                onOpen={item => onOpen(item, channel.name)}
              />
            ))}
          </div>
        </section>
      ))}
    </>
  );
}

export function TvGridFrame({ scale, children }: { scale: GridScale; children: ReactNode }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const scroller = useRef<HTMLDivElement>(null);
  const width = px(scale.startMs, scale.endMs);
  const nowInView = scale.startMs <= scale.nowMs && scale.nowMs < scale.endMs;
  const nowLeft = px(scale.startMs, scale.nowMs);

  // On the half-hour mark before « now » less the lead: the first label is read whole.
  const nowScroll = Math.max(0, Math.floor((nowLeft - NOW_LEAD_PX) / TICK_PX) * TICK_PX);
  const jumpToNow = () => scroller.current?.scrollTo({ left: nowScroll, behavior: 'smooth' });
  // Open on the present once per window; the minute that passes never moves the view.
  const opened = useRef<number | null>(null);
  useEffect(() => {
    if (opened.current === scale.startMs) return;
    opened.current = scale.startMs;
    // Opening is instant: the grid appears where « now » is, it does not travel there.
    if (nowInView && scroller.current) scroller.current.scrollLeft = nowScroll;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- opening a window is the event, not the clock
  }, [scale.startMs]);

  return (
    <div className="space-y-2">
      {nowInView ? (
        <div className="flex justify-end">
          <Button variant="outline" size="sm" onClick={jumpToNow}>
            <Clock className="h-4 w-4" aria-hidden="true" />
            {t('media.tv.jump_now')}
          </Button>
        </div>
      ) : null}
      <div
        ref={scroller}
        role="region"
        aria-label={t('media.tv.grid_label')}
        className="overflow-x-auto rounded-surface border bg-card [--media-grid-col:5.75rem] sm:[--media-grid-col:11rem]"
      >
        {/* The channel column's width is ONE value, read by the column, the rows' total
            width and the line of « now ». */}
        <div className="relative" style={{ width: `calc(var(--media-grid-col) + ${width}px)` }}>
          <div className="flex border-b bg-card">
            <div className="sticky left-0 z-30 w-[var(--media-grid-col)] shrink-0 border-r bg-card" />
            <div className="relative h-8" style={{ width }} aria-hidden="true">
              {ticks(scale.startMs, scale.endMs).map(at => (
                <span
                  key={at}
                  className="absolute top-0 flex h-full items-center border-l pl-1.5 text-xs tabular-nums text-muted-foreground"
                  style={{ left: px(scale.startMs, at) }}
                >
                  {guideTime(new Date(at).toISOString(), lang, scale.zone)}
                </span>
              ))}
            </div>
          </div>
          {children}
          {nowInView ? (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-0 z-10 w-0.5 bg-destructive"
              style={{ left: `calc(var(--media-grid-col) + ${nowLeft}px)` }}
            />
          ) : null}
        </div>
      </div>
    </div>
  );
}
