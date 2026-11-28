'use client';

/**
 * The Media card of the home (lot I): tonight on the person's screens.
 *
 * The section's own picks — three broadcasts of tonight's prime time and the cinema's best-rated
 * film — shown as they are (no model, nothing summarised), and the films of the person's list
 * airing in the guide's evening. A broadcast opens ITSELF on the Media page (its dialog, over the
 * prime view or its day: a pick far down the guide's channels is never lost in its pages), the
 * film the cinema's best rated, through the page's own addresses (`mediaSearch`). Hours are the
 * guide's; when its clock is not the reader's and the card shows an hour, it says whose it is.
 * Each source says why it has nothing (ADR-292): a guide being prepared or not published, a
 * cinema showing nothing rated enough or that could not be read (one the instance does not serve
 * says nothing), a list that could not be read; a count the guide cannot give exactly is « at
 * least » (ADR-185). The card reads the one verdict on the section the header and the page share:
 * the operator's switch turned off hides it at once, its cached copy included.
 */

import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { BriefingCard } from '../BriefingCard';
import { CardItemRow } from './CardItemRow';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { Bookmark, Clapperboard, Clock, Star } from '@/lib/icons';
import { homeLanguage } from '@/lib/briefing-tools';
import { mediaAvailable } from '@/lib/media/availability';
import { guideTime, ratingLabel, sameWallClock, zoneName } from '@/lib/media/format';
import { mediaSearch, type MediaLink } from '@/lib/media/url-state';
import type { Language } from '@/i18n/settings';
import type { CardSection, MediaData } from '@/types/briefing';
import type { CinemaFilm, TvBroadcast, TvChannel, TvView } from '@/types/media';

interface MediaCardProps {
  /** Absent from a bundle cached before the card existed. */
  section?: CardSection<MediaData>;
  isRefreshing: boolean;
  onRefresh: () => void;
  staggerIndex?: number;
}

export function MediaCard({ section, isRefreshing, onRefresh, staggerIndex }: MediaCardProps) {
  const { config } = useAppConfig();
  // While the configuration loads, the card's own read stands (it refuses a switched-off one).
  if (!section || (config !== null && !mediaAvailable(config))) return null;
  return (
    <BriefingCard<MediaData>
      titleKey="dashboard.briefing.cards.media.title"
      icon={<Clapperboard className="h-5 w-5" />}
      tone="indigo"
      section={section}
      isRefreshing={isRefreshing}
      onRefresh={onRefresh}
      emptyStateKey="dashboard.briefing.cards.media.empty"
      renderContent={data => <MediaContent data={data} />}
      staggerIndex={staggerIndex}
    />
  );
}

const KEY = 'dashboard.briefing.cards.media';

/** The Media page at one of its own addresses. */
function pageHref(lng: Language, link: MediaLink): string {
  return `/${lng}/dashboard/media${mediaSearch(link)}`;
}

/** The Media page opened on a broadcast: its dialog, over the view it belongs to. */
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

function MediaContent({ data }: { data: MediaData }) {
  const { i18n } = useTranslation();
  const lng = homeLanguage(i18n.language);
  const showsHours = data.broadcasts.length > 0 || data.kept.length > 0;
  return (
    <div className="space-y-3">
      {showsHours ? <ClockNote zone={data.zone} lng={lng} /> : null}
      <GuideNote data={data} />
      {data.broadcasts.length > 0 ? (
        <ul>
          {data.broadcasts.map(pick => (
            <BroadcastRow
              key={`${pick.channel.source_id}:${pick.broadcast.start_at}`}
              broadcast={pick.broadcast}
              channel={pick.channel}
              zone={data.zone}
              lng={lng}
              href={broadcastHref(lng, 'prime', pick.broadcast, data.day)}
            />
          ))}
        </ul>
      ) : null}
      <CinemaRow data={data} lng={lng} />
      <KeptBlock data={data} lng={lng} />
    </div>
  );
}

/** The guide's clock, named only when it is not the reader's. */
function ClockNote({ zone, lng }: { zone: string; lng: Language }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const at = new Date();
  if (sameWallClock(zone, user?.timezone ?? null, at)) return null;
  return (
    <p className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {t('media.tv.zone', { zone: zoneName(zone, lng, at) })}
    </p>
  );
}

/** Why the guide gives no pick: being prepared, not published, or its evening already over. */
function GuideNote({ data }: { data: MediaData }) {
  const { t } = useTranslation();
  if (data.guide_state === 'preparing') {
    return <p className="text-sm text-muted-foreground">{t(`${KEY}.guide_preparing`)}</p>;
  }
  if (data.guide_state === 'unavailable') {
    return <p className="text-sm text-muted-foreground">{t(`${KEY}.guide_unavailable`)}</p>;
  }
  if (data.broadcasts.length === 0) {
    return <p className="text-sm text-muted-foreground">{t(`${KEY}.guide_over`)}</p>;
  }
  return null;
}

function BroadcastRow({
  broadcast,
  channel,
  zone,
  lng,
  href,
}: {
  broadcast: TvBroadcast;
  channel: TvChannel;
  zone: string;
  lng: Language;
  href: string;
}) {
  const { t } = useTranslation();
  const time = guideTime(broadcast.start_at, lng, zone);
  return (
    <CardItemRow
      href={href}
      ariaLabel={t(`${KEY}.open_broadcast`, {
        title: broadcast.title,
        channel: channel.name,
        time,
      })}
      tooltip={broadcast.title}
      contentClassName="block"
    >
      <span className="block text-xs text-muted-foreground tabular-nums">
        {t(`${KEY}.airs`, { channel: channel.name, time })}
      </span>
      <span className="block truncate text-sm font-medium">{broadcast.title}</span>
    </CardItemRow>
  );
}

/**
 * The cinema's best-rated film, set apart from the guide's picks, or why there is none: no film
 * rated by enough people yet, or a cinema that could not be read. A cinema the instance does not
 * serve says nothing: its absence is not this card's to explain.
 */
function CinemaRow({ data, lng }: { data: MediaData; lng: Language }) {
  const { t } = useTranslation();
  if (data.cinema_state === 'disabled') return null;
  return (
    <div className="border-t pt-3">
      {data.film ? (
        <ul>
          <FilmRow film={data.film} lng={lng} />
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          {t(
            data.cinema_state === 'unavailable'
              ? `${KEY}.cinema_unavailable`
              : `${KEY}.cinema_empty`
          )}
        </p>
      )}
    </div>
  );
}

function FilmRow({ film, lng }: { film: CinemaFilm; lng: Language }) {
  const { t } = useTranslation();
  const href = pageHref(lng, { tab: 'cinema', view: 'best_rated' });
  const rating = film.vote_average !== null ? ratingLabel(film.vote_average, lng) : null;
  return (
    <CardItemRow
      href={href}
      // The link's name replaces its content: the rating shown is said too.
      ariaLabel={
        rating === null
          ? t(`${KEY}.open_film`, { title: film.title })
          : t(`${KEY}.open_film_rated`, { title: film.title, rating })
      }
      tooltip={film.title}
      contentClassName="block"
    >
      <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <span>{t(`${KEY}.at_cinema`)}</span>
        {rating !== null ? (
          <span className="inline-flex items-center gap-1 tabular-nums">
            <Star className="h-3.5 w-3.5 fill-current text-primary" aria-hidden="true" />
            {rating}
          </span>
        ) : null}
      </span>
      <span className="block truncate text-sm font-medium">{film.title}</span>
    </CardItemRow>
  );
}

/** The films of the person's list airing tonight, and why there is none when there is none. */
function KeptBlock({ data, lng }: { data: MediaData; lng: Language }) {
  const { t } = useTranslation();
  const heading = useId();
  if (data.kept_state === 'nothing_kept') return null;
  const more = data.kept_found - data.kept.length;
  return (
    <section aria-labelledby={heading} className="space-y-1 border-t pt-3">
      <h4 id={heading} className="flex items-center gap-2 text-xs font-medium text-foreground/90">
        <Bookmark className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        {t(`${KEY}.from_list`)}
      </h4>
      {data.kept_state === 'empty' ? <p className="text-sm">{t(`${KEY}.kept_empty`)}</p> : null}
      {data.kept_state === 'unavailable' ? (
        <p className="text-sm text-muted-foreground">{t(`${KEY}.kept_unavailable`)}</p>
      ) : null}
      {data.kept.length > 0 ? (
        <ul>
          {data.kept.map(airing => (
            <BroadcastRow
              key={`${airing.channel.source_id}:${airing.broadcast.start_at}`}
              broadcast={airing.broadcast}
              channel={airing.channel}
              zone={data.zone}
              lng={lng}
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
