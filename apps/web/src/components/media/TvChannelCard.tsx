'use client';

/**
 * A channel of the guide and what it airs in the view.
 *
 * Where a channel shows a few broadcasts (what airs now, an evening's part), EACH broadcast
 * is a card of its own, all drawn alike (owner, 2026-11-28). Its picture is a 16:9 frame the
 * server composes, so a still is seen WHOLE and a poster whole over its own blurred fill:
 * measured on a real evening, a portrait frame showed 38 % of a still's width and cut the
 * titles drawn on them. On a phone the picture comes first, as wide as the card, the
 * channel and the star laid on it, and the broadcast is said under it: nothing is left
 * empty beside a small picture. From `sm` the picture is flush with the card's edge and as
 * tall as the card, the text beside it. A broadcast on air says so ON its picture (how long
 * is left, how far it has aired): its words stay those of every other card. When live, the
 * card adds what follows. A whole day is the channel's list: its name, then one line a
 * broadcast, what is over folded so that the list opens on what airs. The star keeps the
 * channel among the person's favourites.
 */

import { useId, useState, type CSSProperties } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { CalendarClock, ChevronDown, ChevronUp, Star } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { airedPercent, guideTime, minutesLeft } from '@/lib/media/format';
import { cn } from '@/lib/utils';
import type { TvBroadcast, TvBroadcastBrief, TvChannel, TvChannelSchedule } from '@/types/media';
import { GENRE_ICONS, durationText } from './media-chrome';
import { MediaImage } from './MediaImage';
import { BroadcastFacts, BroadcastTitle, TvBroadcastLine, episodeLine } from './TvBroadcastItem';

interface FavoriteStarProps {
  name: string;
  on: boolean;
  onToggle: () => void;
  className?: string;
}

/** The favourite's star: gold when on, as everywhere a favourite is drawn. */
export function FavoriteStar({ name, on, onToggle, className }: FavoriteStarProps) {
  const { t } = useTranslation();
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-pressed={on}
      aria-label={t(on ? 'media.tv.channel.favorite_remove' : 'media.tv.channel.favorite_add', {
        name,
      })}
      onClick={onToggle}
      className={cn('shrink-0', className)}
    >
      <Star
        className={cn('h-4 w-4', on ? 'fill-amber-400 text-amber-400' : 'text-muted-foreground')}
        aria-hidden="true"
      />
    </Button>
  );
}

interface TvChannelCardProps {
  schedule: TvChannelSchedule;
  zone: string | null;
  nowMs: number;
  layout: 'rich' | 'compact';
  /** Whether a broadcast on air says « live » (not in the live view, which says it once). */
  markOnAir: boolean;
  favorite: boolean;
  onToggleFavorite: (sourceId: string) => void;
  onOpen: (broadcast: TvBroadcast, channelName: string) => void;
}

/** The channel's line of a whole day: its logo, its name (the card's heading) and its star. */
function ChannelLine({
  channel,
  headingId,
  favorite,
  onToggleFavorite,
}: Pick<TvChannelCardProps, 'favorite' | 'onToggleFavorite'> & {
  channel: TvChannel;
  headingId: string;
}) {
  return (
    <header className="flex items-center gap-3">
      <MediaImage
        src={channel.logo_url}
        icon={CalendarClock}
        fit="contain"
        variant="logo"
        className="h-10 w-10 shrink-0 rounded-lg border bg-background"
      />
      <h2 id={headingId} className="min-w-0 flex-1 truncate text-sm font-semibold">
        {channel.name}
      </h2>
      <FavoriteStar
        name={channel.name}
        on={favorite}
        onToggle={() => onToggleFavorite(channel.source_id)}
      />
    </header>
  );
}

/**
 * The channel of a broadcast's card. On a phone it is laid ON the picture's top (its name
 * on a veil, so that it reads over any still), the star at the other corner; from `sm` it
 * is the first line of the text. The veil lets a press through to the card; the star stays
 * above the card's stretched button.
 */
function ChannelOnCard({
  channel,
  headingId,
  favorite,
  onToggleFavorite,
}: Pick<TvChannelCardProps, 'favorite' | 'onToggleFavorite'> & {
  channel: TvChannel;
  headingId: string;
}) {
  return (
    <header className="pointer-events-none absolute inset-x-2 top-2 z-10 flex items-center justify-between gap-2 [grid-area:pic] sm:static sm:inset-auto sm:[grid-area:head]">
      <span className="inline-flex min-w-0 items-center gap-1.5 rounded-lg bg-background/85 py-1 pl-1 pr-2 shadow-[var(--lia-shadow-sm)] backdrop-blur sm:flex-1 sm:bg-transparent sm:p-0 sm:shadow-none sm:backdrop-blur-none">
        <MediaImage
          src={channel.logo_url}
          icon={CalendarClock}
          fit="contain"
          variant="logo"
          className="h-6 w-6 shrink-0 rounded-lg border bg-background"
        />
        <h2 id={headingId} className="min-w-0 truncate text-xs font-medium text-foreground/90">
          {channel.name}
        </h2>
      </span>
      <FavoriteStar
        name={channel.name}
        on={favorite}
        onToggle={() => onToggleFavorite(channel.source_id)}
        // On the picture, a veil under the star; in the text, its box folded into the line.
        className="pointer-events-auto bg-background/85 backdrop-blur sm:-my-2 sm:-mr-2 sm:bg-transparent sm:backdrop-blur-none"
      />
    </header>
  );
}

/**
 * A broadcast on air, said on its picture: what is left of it, and how far it has aired
 * along the picture's foot. The card's words stay the same as any other broadcast's.
 */
function OnAir({
  percent,
  stopIso,
  nowMs,
  said,
}: {
  percent: number;
  stopIso: string;
  nowMs: number;
  /** Whether « live » is said aloud (the live view says it once for the whole list). */
  said: boolean;
}) {
  const { t } = useTranslation();
  return (
    <>
      <span className="absolute bottom-3 left-2 inline-flex max-w-[calc(100%-1rem)] items-center gap-1 rounded-lg bg-background/85 px-1.5 py-0.5 text-[0.6875rem] font-semibold leading-tight shadow-[var(--lia-shadow-sm)] backdrop-blur">
        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-destructive" aria-hidden="true" />
        {said ? <span className="sr-only">{t('media.tv.views.live')}</span> : null}
        <span className="tabular-nums">
          {t('media.tv.broadcast.remaining', {
            duration: durationText(t, minutesLeft(stopIso, nowMs)),
          })}
        </span>
      </span>
      <span
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label={t('media.tv.broadcast.progress', { percent })}
        className="absolute inset-x-0 bottom-0 h-1.5 bg-background/60"
      >
        <span className="block h-full bg-primary" style={{ width: `${percent}%` }} />
      </span>
    </>
  );
}

interface BroadcastCardProps extends Pick<
  TvChannelCardProps,
  'zone' | 'nowMs' | 'markOnAir' | 'favorite' | 'onToggleFavorite'
> {
  channel: TvChannel;
  broadcast: TvBroadcast;
  /** What follows on the channel (the live view), under the broadcast on air. */
  following: TvBroadcastBrief | null;
  onOpen: (broadcast: TvBroadcast) => void;
}

/**
 * Where a card's parts sit. On a phone the picture heads the card, whole and as wide as
 * the card, and the broadcast is said under it; from `sm` the picture is as tall as the
 * card and everything reads beside it, the channel first. A part a broadcast does not have
 * takes no row (so no gap is left for it).
 */
function cardAreas(about: boolean, next: boolean): CSSProperties {
  const phone = ["'pic'", "'title'", about && "'about'", "'facts'", next && "'next'"];
  const wide = [
    "'pic head'",
    "'pic title'",
    about && "'pic about'",
    "'pic facts'",
    next && "'pic next'",
  ];
  return {
    '--media-card-areas': phone.filter(Boolean).join(' '),
    '--media-card-areas-wide': wide.filter(Boolean).join(' '),
  } as CSSProperties;
}

/** One broadcast as a card: every one drawn alike, whatever its moment. */
function BroadcastCard({
  channel,
  broadcast,
  following,
  zone,
  nowMs,
  markOnAir,
  favorite,
  onToggleFavorite,
  onOpen,
}: BroadcastCardProps) {
  const { t, i18n } = useTranslation();
  const headingId = useId();
  const factsId = useId();
  const percent = airedPercent(broadcast.start_at, broadcast.stop_at, nowMs);
  const episode = episodeLine(broadcast, t);
  const about = Boolean(episode || broadcast.synopsis);
  return (
    <section
      aria-labelledby={headingId}
      style={cardAreas(about, following !== null)}
      className="relative grid min-w-0 gap-x-4 gap-y-1.5 overflow-hidden rounded-surface border bg-card p-3 shadow-[var(--lia-shadow-sm)] transition-shadow [grid-template-areas:var(--media-card-areas)] hover:shadow-[var(--lia-shadow-md)] sm:grid-cols-[13.5rem_minmax(0,1fr)] sm:[grid-template-areas:var(--media-card-areas-wide)] xl:grid-cols-[15rem_minmax(0,1fr)]"
    >
      {/* A 16:9 frame the server composes: a still is seen whole, a poster whole over its
          own blurred fill. Flush with the card's edges: its whole width on a phone, its
          whole height from `sm` (where the text decides the height). */}
      <div className="relative -mx-3 -mt-3 mb-1 aspect-video overflow-hidden [grid-area:pic] sm:-my-3 sm:-ml-3 sm:mr-0 sm:aspect-auto sm:min-h-[8.5rem]">
        <MediaImage
          src={broadcast.image_url ?? broadcast.film?.poster_url ?? null}
          icon={GENRE_ICONS[broadcast.genre]}
          variant="hero"
          wideVariant="row"
          className="absolute inset-0"
        />
        {percent !== null ? (
          <OnAir percent={percent} stopIso={broadcast.stop_at} nowMs={nowMs} said={markOnAir} />
        ) : null}
      </div>
      <ChannelOnCard
        channel={channel}
        headingId={headingId}
        favorite={favorite}
        onToggleFavorite={onToggleFavorite}
      />
      <div className="min-w-0 [grid-area:title]">
        <BroadcastTitle broadcast={broadcast} describedBy={factsId} onOpen={onOpen} />
      </div>
      {about ? (
        <div className="flex min-w-0 flex-col gap-0.5 [grid-area:about]">
          {episode ? (
            <span className="block truncate text-xs text-muted-foreground">{episode}</span>
          ) : null}
          {broadcast.synopsis ? (
            <span className="line-clamp-2 text-xs leading-relaxed text-foreground/80">
              {broadcast.synopsis}
            </span>
          ) : null}
        </div>
      ) : null}
      <span id={factsId} className="min-w-0 self-end [grid-area:facts]">
        <BroadcastFacts broadcast={broadcast} zone={zone} />
      </span>
      {following ? (
        <p className="border-t pt-1.5 text-xs text-muted-foreground [grid-area:next]">
          {t('media.tv.broadcast.following', {
            time: guideTime(following.start_at, languageOf(i18n.language), zone),
            title: following.title,
          })}
        </p>
      ) : null}
    </section>
  );
}

/** A channel's whole day: what is over folded behind a line, so that the list opens on what airs. */
function DayLines({
  broadcasts,
  zone,
  nowMs,
  markOnAir,
  onOpen,
}: Pick<TvChannelCardProps, 'zone' | 'nowMs' | 'markOnAir'> & {
  broadcasts: TvBroadcast[];
  onOpen: (broadcast: TvBroadcast) => void;
}) {
  const { t } = useTranslation();
  const [shown, setShown] = useState(false);
  const over = broadcasts.filter(broadcast => Date.parse(broadcast.stop_at) <= nowMs);
  // A day already over (or not begun) has nothing to fold: every line is shown.
  const fold = over.length > 0 && over.length < broadcasts.length;
  const lines = fold && !shown ? broadcasts.slice(over.length) : broadcasts;
  return (
    <div className="mt-2 space-y-0.5">
      {fold ? (
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={shown}
          onClick={() => setShown(current => !current)}
          className="-ml-1 text-muted-foreground"
        >
          {shown ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
          {t('media.tv.channel.earlier', { count: over.length })}
        </Button>
      ) : null}
      {lines.map(broadcast => (
        <TvBroadcastLine
          key={broadcast.start_at}
          broadcast={broadcast}
          zone={zone}
          nowMs={nowMs}
          markOnAir={markOnAir}
          onOpen={onOpen}
        />
      ))}
    </div>
  );
}

export function TvChannelCard({
  schedule,
  zone,
  nowMs,
  layout,
  markOnAir,
  favorite,
  onToggleFavorite,
  onOpen,
}: TvChannelCardProps) {
  const { t, i18n } = useTranslation();
  const headingId = useId();
  const { channel, broadcasts, following } = schedule;
  const open = (item: TvBroadcast) => onOpen(item, channel.name);

  if (layout === 'rich') {
    return (
      <>
        {broadcasts.map((broadcast, index) => (
          <BroadcastCard
            key={broadcast.start_at}
            channel={channel}
            broadcast={broadcast}
            // What follows is said once, under the channel's last broadcast.
            following={index === broadcasts.length - 1 ? following : null}
            zone={zone}
            nowMs={nowMs}
            markOnAir={markOnAir}
            favorite={favorite}
            onToggleFavorite={onToggleFavorite}
            onOpen={open}
          />
        ))}
      </>
    );
  }
  return (
    <section
      aria-labelledby={headingId}
      className="flex min-w-0 flex-col rounded-surface border bg-card p-3 shadow-[var(--lia-shadow-sm)]"
    >
      <ChannelLine
        channel={channel}
        headingId={headingId}
        favorite={favorite}
        onToggleFavorite={onToggleFavorite}
      />
      <DayLines
        broadcasts={broadcasts}
        zone={zone}
        nowMs={nowMs}
        markOnAir={markOnAir}
        onOpen={open}
      />
      {following ? (
        <p className="mt-2 border-t pt-2 text-xs text-muted-foreground">
          {t('media.tv.broadcast.following', {
            time: guideTime(following.start_at, languageOf(i18n.language), zone),
            title: following.title,
          })}
        </p>
      ) : null}
    </section>
  );
}
