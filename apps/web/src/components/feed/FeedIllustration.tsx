'use client';

/**
 * A card's picture in the feed (ADR-422) — decoration: the card's words carry its meaning, so
 * every picture is hidden from assistive technologies.
 *
 * Each kind of picture is drawn by the section it belongs to: an article's by News
 * (`NewsIllustration`, its neutral cover when the publisher gave none), a day's weather by the
 * dashboard's scene; a proxied picture through the API's origin (`apiImageProps`); a day of
 * health as its week, the day itself in the theme's colour.
 */
import { WeatherIllustration } from '@/components/dashboard/cards/WeatherIllustration';
import { NewsIllustration } from '@/components/news/NewsIllustration';
import type { FeedIllustration as Picture } from '@/lib/feed/schemas';
import { cn } from '@/lib/utils';
import { apiImageProps } from '@/lib/utils/api-resource-url';
import type { NewsContentRef } from '@/types/news';

type NewsPicture = Extract<Picture, { type: 'news' }>;
type HealthPicture = Extract<Picture, { type: 'health_series' }>;

/** The article's reference as News reads it: a revision of an article, or a kept copy. */
function articleRef(ref: NewsPicture['data']['ref']): NewsContentRef | null {
  if (ref.article_id && ref.revision_id) {
    return { article_id: ref.article_id, revision_id: ref.revision_id, saved_id: null };
  }
  if (ref.saved_id) return { saved_id: ref.saved_id, article_id: null, revision_id: null };
  return null;
}

function ProxiedImage({ url, className }: { url: string; className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- a proxied API picture read with the session: the optimizer's server-side fetch carries no cookie
    <img
      {...apiImageProps(url)}
      alt=""
      loading="lazy"
      className={cn('h-full w-full object-cover', className)}
    />
  );
}

/** A day of health as its week: one bar per day's steps, the card's own day in the theme. */
function HealthWeek({ data }: { data: HealthPicture['data'] }) {
  const highest = Math.max(1, ...data.days.map(day => day.steps ?? 0));
  return (
    <span className="flex h-full w-full items-end justify-between gap-1 px-3 pb-2 pt-3">
      {data.days.map(day => (
        <span
          key={day.date}
          data-focus={day.date === data.focus || undefined}
          className={cn(
            'w-full rounded-sm',
            day.date === data.focus ? 'bg-primary' : 'bg-primary/25'
          )}
          style={{ height: `${Math.max(6, ((day.steps ?? 0) / highest) * 100)}%` }}
        />
      ))}
    </span>
  );
}

/**
 * @param picture - The card's picture.
 * @param className - The frame: its ratio, its width, its corners.
 */
export function FeedIllustration({ picture, className }: { picture: Picture; className?: string }) {
  const frame = cn('relative block overflow-hidden bg-muted', className);
  switch (picture.type) {
    case 'image':
      return (
        <span aria-hidden="true" className={frame}>
          <ProxiedImage url={picture.url} />
        </span>
      );
    case 'news': {
      const reference = articleRef(picture.data.ref);
      return reference ? (
        <NewsIllustration
          reference={reference}
          available={picture.data.available}
          className={className}
        />
      ) : null;
    }
    case 'weather':
      return (
        <span aria-hidden="true" className={cn(frame, 'flex items-center justify-center p-2')}>
          <WeatherIllustration conditionCode={picture.data.condition} fallbackEmoji="" />
        </span>
      );
    case 'health_series':
      return (
        <span aria-hidden="true" className={frame} data-slot="feed-health-week">
          <HealthWeek data={picture.data} />
        </span>
      );
    case 'platforms':
      return picture.url ? (
        <span aria-hidden="true" className={frame}>
          <ProxiedImage url={picture.url} />
          {picture.data.logos.length > 0 ? (
            <span className="absolute bottom-1.5 left-1.5 flex gap-1">
              {picture.data.logos.slice(0, 3).map(logo => (
                <ProxiedImage
                  key={logo}
                  url={logo}
                  className="h-6 w-6 rounded-lg bg-background object-contain p-0.5 shadow-sm"
                />
              ))}
            </span>
          ) : null}
        </span>
      ) : null;
  }
}
