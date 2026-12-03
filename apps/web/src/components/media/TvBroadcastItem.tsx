'use client';

/**
 * What a broadcast of the guide is said with, the SAME way whatever its moment (owner,
 * 2026-11-28): its title, what it is about, when it starts and ends on the guide's clock,
 * what it is, how long it lasts. A broadcast over, on air or to come reads alike: in a card,
 * « on air » is said on the picture (`TvChannelCard`), never in the words.
 *
 * A card lays these parts out itself (`BroadcastTitle`, `episodeLine`, `BroadcastFacts`);
 * a whole day lists its broadcasts one line each (`TvBroadcastLine`), their hours in one
 * column so that every title starts on the same edge.
 */

import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import { Star } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import {
  airedPercent,
  guideTime,
  minutesBetween,
  minutesLeft,
  ratingLabel,
} from '@/lib/media/format';
import { cn } from '@/lib/utils';
import type { TvBroadcast } from '@/types/media';
import { durationText } from './media-chrome';

/** An episode's own title and its numbering, on one line (empty when the guide gives neither). */
export function episodeLine(broadcast: TvBroadcast, t: TextTranslator): string {
  const { season, episode, subtitle } = broadcast;
  const numbering =
    season !== null && episode !== null
      ? t('media.tv.broadcast.season_episode', { season, episode })
      : episode !== null
        ? t('media.tv.broadcast.episode', { episode })
        : null;
  return [subtitle, numbering].filter(Boolean).join(' · ');
}

/** How far a broadcast on air has aired: a bar, and what is left of it in words. */
export function AiredBar({
  percent,
  stopIso,
  nowMs,
  className,
}: {
  percent: number;
  stopIso: string;
  nowMs: number;
  className?: string;
}) {
  const { t } = useTranslation();
  return (
    <span className={cn('flex items-center gap-2', className)}>
      <span
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label={t('media.tv.broadcast.progress', { percent })}
        className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted"
      >
        <span className="block h-full rounded-full bg-primary" style={{ width: `${percent}%` }} />
      </span>
      <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
        {t('media.tv.broadcast.remaining', {
          duration: durationText(t, minutesLeft(stopIso, nowMs)),
        })}
      </span>
    </span>
  );
}

/** When it airs: its start in the foreground, its end beside it. */
function Times({ broadcast, zone }: { broadcast: TvBroadcast; zone: string | null }) {
  const { i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  return (
    <span className="inline-flex shrink-0 items-baseline gap-1 tabular-nums">
      <time dateTime={broadcast.start_at} className="font-semibold text-foreground">
        {guideTime(broadcast.start_at, lang, zone)}
      </time>
      <span aria-hidden="true">–</span>
      <time dateTime={broadcast.stop_at}>{guideTime(broadcast.stop_at, lang, zone)}</time>
    </span>
  );
}

/**
 * The facts every card states, in one order: its hours, what it is, how long it lasts;
 * then what only some have (a film's rating, a first showing, a rerun).
 */
export function BroadcastFacts({
  broadcast,
  zone,
}: {
  broadcast: TvBroadcast;
  zone: string | null;
}) {
  const { t, i18n } = useTranslation();
  const film = broadcast.film;
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
      <Times broadcast={broadcast} zone={zone} />
      <Badge variant="outline" size="sm">
        {t(`media.tv.genres.${broadcast.genre}`)}
      </Badge>
      <span>{durationText(t, minutesBetween(broadcast.start_at, broadcast.stop_at))}</span>
      {film?.vote_average != null ? (
        <span className="inline-flex items-center gap-1">
          <Star className="h-3.5 w-3.5 fill-current text-primary" aria-hidden="true" />
          {t('media.tv.broadcast.film_rating', {
            rating: ratingLabel(film.vote_average, languageOf(i18n.language)),
          })}
        </span>
      ) : null}
      {broadcast.is_new ? <Badge size="sm">{t('media.tv.broadcast.new')}</Badge> : null}
      {broadcast.is_rerun ? <Badge size="sm">{t('media.tv.broadcast.rerun')}</Badge> : null}
    </span>
  );
}

/**
 * A card's title, its one control: the button stretches over the whole card, picture
 * included (the card is the positioned ancestor). A long title is read whole on a phone
 * (three lines), where a card has little width beside its picture.
 */
export function BroadcastTitle({
  broadcast,
  describedBy,
  onOpen,
}: {
  broadcast: TvBroadcast;
  /** The id of the card's facts, read after the title. */
  describedBy: string;
  onOpen: (broadcast: TvBroadcast) => void;
}) {
  return (
    <span className="block text-[0.9375rem] font-semibold leading-snug">
      <button
        type="button"
        onClick={() => onOpen(broadcast)}
        aria-describedby={describedBy}
        className="line-clamp-3 text-left transition-colors after:absolute after:inset-0 after:rounded-surface hover:text-primary focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring sm:line-clamp-2"
      >
        {broadcast.title}
      </button>
    </span>
  );
}

interface TvBroadcastLineProps {
  broadcast: TvBroadcast;
  zone: string | null;
  nowMs: number;
  /** Whether « live » is said on a broadcast on air (the live view says it once for all). */
  markOnAir: boolean;
  onOpen: (broadcast: TvBroadcast) => void;
}

/** One line of a channel's whole day: its hours, its title, and how far it has aired. */
export function TvBroadcastLine({
  broadcast,
  zone,
  nowMs,
  markOnAir,
  onOpen,
}: TvBroadcastLineProps) {
  const { t } = useTranslation();
  const facts = useId();
  const percent = airedPercent(broadcast.start_at, broadcast.stop_at, nowMs);
  const episode = episodeLine(broadcast, t);
  return (
    // Aligned on the title's FIRST line: a button's baseline is its last line's.
    <article className="relative flex items-start gap-2 rounded-lg px-2 py-1.5 text-sm transition-colors hover:bg-muted/60">
      {/* One column for the hours of every line: « 1:07 – 1:20 » is narrower than
          « 21:00 – 23:25 », and the titles would otherwise start on as many edges. A
          12-hour clock (« 9:00 PM – 11:25 PM ») widens it rather than run onto the title. */}
      <span
        id={facts}
        className="min-w-[5.75rem] shrink-0 whitespace-nowrap text-xs leading-5 text-muted-foreground"
      >
        <Times broadcast={broadcast} zone={zone} />
      </span>
      <span className="min-w-0 flex-1">
        <button
          type="button"
          onClick={() => onOpen(broadcast)}
          aria-describedby={facts}
          className="text-left font-medium transition-colors after:absolute after:inset-0 after:rounded-lg hover:text-primary focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-ring"
        >
          {broadcast.title}
        </button>
        {episode ? (
          <span className="block truncate text-xs text-muted-foreground">{episode}</span>
        ) : null}
        {percent !== null ? (
          <AiredBar percent={percent} stopIso={broadcast.stop_at} nowMs={nowMs} className="mt-1" />
        ) : null}
      </span>
      {markOnAir && percent !== null ? (
        <Badge variant="alert" size="sm" className="shrink-0 self-start">
          {t('media.tv.views.live')}
        </Badge>
      ) : null}
    </article>
  );
}
