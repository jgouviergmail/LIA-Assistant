'use client';

/**
 * Tonight on screen: kept films first, illustrated TV picks, then a theatrical suggestion.
 * Facts and selection come from the briefing. No extra provider or model read happens here.
 * Every item opens its own record. Cached programmes keep their identity as time advances;
 * the dated evening, live/finished state and source failures remain explicit.
 */
import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { MEDIA_CLOCK_STEP_MS } from '@/components/media/media-chrome';
import { useNow } from '@/components/media/use-now';
import { StreamTonightBlock } from '@/components/media/StreamTonightBlock';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import type { Language } from '@/i18n/settings';
import { Bookmark, Clapperboard, Clock, SlidersHorizontal, Ticket } from '@/lib/icons';
import { homeLanguage } from '@/lib/briefing-tools';
import { mediaAvailable } from '@/lib/media/availability';
import { countryName, sameWallClock, shortDate, zoneName } from '@/lib/media/format';
import { mediaSearch, type MediaLink } from '@/lib/media/url-state';
import type { CardSection, MediaData } from '@/types/briefing';
import type { TvBroadcast, TvView } from '@/types/media';
import { BriefingCard } from '../BriefingCard';
import { DashboardLink } from '../DashboardNavigation';
import { MediaBroadcastRow, MediaFilmRow } from './MediaCardItems';

interface MediaCardProps {
  /** Absent from a bundle cached before the card existed. */
  section?: CardSection<MediaData>;
  isRefreshing: boolean;
  onRefresh: () => void;
  staggerIndex?: number;
}

const KEY = 'dashboard.briefing.cards.media';
const NAV_LINK =
  'inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-primary hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

export function MediaCard({ section, isRefreshing, onRefresh, staggerIndex }: MediaCardProps) {
  const { config } = useAppConfig();
  if (!section || (config !== null && !mediaAvailable(config))) return null;
  return (
    <BriefingCard<MediaData>
      kind="media"
      titleKey={`${KEY}.title`}
      icon={<Clapperboard className="h-5 w-5" />}
      tone="indigo"
      section={section}
      isRefreshing={isRefreshing}
      onRefresh={onRefresh}
      emptyStateKey={`${KEY}.empty`}
      renderContent={data => <MediaContent data={data} />}
      staggerIndex={staggerIndex}
    />
  );
}

function pageHref(lng: Language, link: MediaLink): string {
  return `/${lng}/dashboard/media${mediaSearch(link)}`;
}

function broadcastHref(
  lng: Language,
  view: TvView,
  broadcast: TvBroadcast,
  day: string | null
): string {
  return pageHref(lng, {
    tab: 'tv',
    view,
    day,
    broadcast: { channel: broadcast.channel_id, start: broadcast.start_at },
  });
}

/** Equivalent offsets identify the same airing; another airing of the same film is distinct. */
function sameBroadcast(left: TvBroadcast, right: TvBroadcast): boolean {
  return (
    left.channel_id === right.channel_id && Date.parse(left.start_at) === Date.parse(right.start_at)
  );
}

function MediaContent({ data }: { data: MediaData }) {
  const { t, i18n } = useTranslation();
  const lng = homeLanguage(i18n.language);
  const nowMs = useNow(MEDIA_CLOCK_STEP_MS);
  const heading = useId();
  const picks = data.broadcasts.filter(
    pick => !data.kept.some(kept => sameBroadcast(pick.broadcast, kept.broadcast))
  );
  const showsHours = data.broadcasts.length > 0 || data.kept.length > 0;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {data.day ? <time dateTime={data.day}>{shortDate(data.day, lng)}</time> : null}
        <span>{countryName(data.country, lng)}</span>
      </div>
      {showsHours ? <ClockNote zone={data.zone} lng={lng} nowMs={nowMs} /> : null}
      <KeptBlock data={data} lng={lng} nowMs={nowMs} />
      <GuideNote data={data} />
      {picks.length > 0 ? (
        <section aria-labelledby={heading}>
          <h4 id={heading} className="text-xs font-medium text-muted-foreground">
            {t(
              data.pool === 'favorites'
                ? 'media.ai.tonight.from_favorites'
                : 'media.ai.tonight.from_main'
            )}
          </h4>
          <ul>
            {picks.map((pick, index) => (
              <MediaBroadcastRow
                key={`${pick.channel.source_id}:${pick.broadcast.start_at}`}
                {...pick}
                zone={data.zone}
                lng={lng}
                nowMs={nowMs}
                featured={index === 0 && data.kept.length === 0}
                href={broadcastHref(lng, 'prime', pick.broadcast, data.day)}
              />
            ))}
          </ul>
        </section>
      ) : null}
      <CinemaBlock data={data} lng={lng} />
      <StreamTonightBlock data={data.stream} country={data.country} headingLevel={4} />
      <nav aria-label={t(`${KEY}.explore`)} className="flex flex-wrap gap-1 border-t pt-2">
        <DashboardLink
          className={NAV_LINK}
          href={pageHref(lng, { tab: 'tv', view: 'prime', day: null })}
        >
          <Clapperboard className="size-3.5 shrink-0" aria-hidden="true" />
          {t(`${KEY}.open_guide`)}
        </DashboardLink>
        <DashboardLink
          className={NAV_LINK}
          href={pageHref(lng, { tab: 'cinema', view: 'watchlist' })}
        >
          <Bookmark className="size-3.5 shrink-0" aria-hidden="true" />
          {t('media.cinema.views.watchlist')}
        </DashboardLink>
        <DashboardLink className={NAV_LINK} href={`/${lng}/dashboard/settings?section=media`}>
          <SlidersHorizontal className="size-3.5 shrink-0" aria-hidden="true" />
          {t(`${KEY}.preferences`)}
        </DashboardLink>
      </nav>
    </div>
  );
}

function ClockNote({ zone, lng, nowMs }: { zone: string; lng: Language; nowMs: number }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const at = new Date(nowMs);
  if (sameWallClock(zone, user?.timezone ?? null, at)) return null;
  return (
    <p className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {t('media.tv.zone', { zone: zoneName(zone, lng, at) })}
    </p>
  );
}

function GuideNote({ data }: { data: MediaData }) {
  const { t } = useTranslation();
  const key =
    data.guide_state === 'preparing'
      ? 'guide_preparing'
      : data.guide_state === 'unavailable'
        ? 'guide_unavailable'
        : data.broadcasts.length === 0
          ? 'guide_over'
          : null;
  return key ? <p className="text-sm text-muted-foreground">{t(`${KEY}.${key}`)}</p> : null;
}

function CinemaBlock({ data, lng }: { data: MediaData; lng: Language }) {
  const { t } = useTranslation();
  const heading = useId();
  if (data.cinema_state === 'disabled') return null;
  return (
    <section aria-labelledby={heading} className="border-t pt-3">
      <h4 id={heading} className="flex items-center gap-2 text-xs font-medium">
        <Ticket className="size-3.5 text-primary" aria-hidden="true" />
        {t(`${KEY}.at_cinema`)}
      </h4>
      {data.film ? (
        <ul>
          <MediaFilmRow
            film={data.film}
            lng={lng}
            href={pageHref(lng, { tab: 'cinema', view: 'best_rated', film: data.film.tmdb_id })}
          />
        </ul>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">
          {t(
            data.cinema_state === 'unavailable'
              ? `${KEY}.cinema_unavailable`
              : `${KEY}.cinema_empty`
          )}
        </p>
      )}
    </section>
  );
}

function KeptBlock({ data, lng, nowMs }: { data: MediaData; lng: Language; nowMs: number }) {
  const { t } = useTranslation();
  const heading = useId();
  if (data.kept_state === 'nothing_kept') return null;
  const more = data.kept_found - data.kept.length;
  return (
    <section aria-labelledby={heading} className="space-y-1">
      <h4 id={heading} className="flex items-center gap-2 text-xs font-medium text-foreground/90">
        <Bookmark className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        {t(`${KEY}.from_list`)}
      </h4>
      {data.kept_state === 'empty' ? (
        <p className="text-sm text-muted-foreground">{t(`${KEY}.kept_empty`)}</p>
      ) : null}
      {data.kept_state === 'unavailable' ? (
        <p className="text-sm text-muted-foreground">{t(`${KEY}.kept_unavailable`)}</p>
      ) : null}
      {data.kept.length > 0 ? (
        <ul>
          {data.kept.map((airing, index) => (
            <MediaBroadcastRow
              key={`${airing.channel.source_id}:${airing.broadcast.start_at}`}
              {...airing}
              zone={data.zone}
              lng={lng}
              nowMs={nowMs}
              featured={index === 0}
              href={broadcastHref(lng, 'day', airing.broadcast, data.day)}
            />
          ))}
        </ul>
      ) : null}
      {more > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t(data.kept_exact ? `${KEY}.kept_more` : `${KEY}.kept_at_least`, { count: more })}
        </p>
      ) : null}
    </section>
  );
}
