'use client';

/**
 * The page's opening: the place, the conditions in the provider's words, the
 * temperature as the focal figure over today's four facts (range, chance of
 * rain, sunrise, sunset) — and, when the authorities issued any, a door to their
 * alerts.
 *
 * The sky's mood is a day or night wash; the condition is written beside its
 * glyph, so no drawing repeats it (owner request 2026-11-20: a decorative sky
 * behind the figure crowded it). Mobile-first: the readout stacks under the
 * place, and stands to its right from `lg`.
 */

import {
  CloudRain,
  MapPin,
  Sunrise,
  Sunset,
  Thermometer,
  TriangleAlert,
  type LucideIcon,
} from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { cn } from '@/lib/utils';
import { WeatherConditionIcon } from '../dashboard/cards/WeatherIllustration';
import { degrees, percent } from './weather-page-format';
import type { WeatherPageData } from '@/types/weather-page';

/** The ALERTS anchor the hero's chip leads to. */
export const WEATHER_ALERTS_ANCHOR = 'weather-alerts';

function AlertsChip({ count }: { count: number }) {
  const { t } = useTranslation();
  if (count === 0) return null;
  return (
    <a
      href={`#${WEATHER_ALERTS_ANCHOR}`}
      className="inline-flex items-center gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-1.5 text-xs font-medium text-warning hover:bg-warning/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <TriangleAlert className="size-4 shrink-0" aria-hidden="true" />
      {t('weather_page.alerts_count', { count })}
    </a>
  );
}

interface TodayFact {
  key: string;
  Icon: LucideIcon;
  tone: string;
  label: string;
  value: string;
}

/**
 * Today's four facts, each a named tile: two per row on a phone, four on a tablet;
 * beside the figure, two per row until `xl` leaves the place its room, then four.
 * A fact the provider did not give is not stated (never a lone dash).
 */
function TodayFacts({ data }: { data: WeatherPageData }) {
  const { t } = useTranslation();
  const { today, now } = data;
  const facts: TodayFact[] = [
    {
      key: 'range',
      Icon: Thermometer,
      tone: 'text-primary',
      label: t('weather_page.range_label'),
      // One known bound keeps its place (« — / 13° »); none, and the fact is not stated.
      value:
        today.temp_min_c === null && today.temp_max_c === null
          ? ''
          : `${degrees(today.temp_min_c)} / ${degrees(today.temp_max_c)}`,
    },
    {
      key: 'rain',
      Icon: CloudRain,
      tone: 'text-sky-600 dark:text-sky-400',
      label: t('weather_page.rain_label'),
      value: now.precipitation_percent === null ? '' : percent(now.precipitation_percent),
    },
    {
      key: 'sunrise',
      Icon: Sunrise,
      tone: 'text-amber-600 dark:text-amber-400',
      label: t('weather_page.sunrise'),
      value: today.sunrise_local ?? '',
    },
    {
      key: 'sunset',
      Icon: Sunset,
      tone: 'text-orange-600 dark:text-orange-400',
      label: t('weather_page.sunset'),
      value: today.sunset_local ?? '',
    },
  ];
  return (
    <dl className="grid w-full grid-cols-2 gap-2 sm:grid-cols-4 lg:w-auto lg:grid-cols-2 xl:grid-cols-4">
      {facts
        .filter(fact => fact.value)
        .map(({ key, Icon, tone, label, value }) => (
          <div
            key={key}
            className="min-w-0 rounded-lg border border-border bg-background/70 px-3 py-2 backdrop-blur-sm"
          >
            <dt className="flex items-center gap-1.5 text-[11px] leading-tight text-muted-foreground">
              <Icon className={cn('size-3.5 shrink-0', tone)} aria-hidden="true" />
              <span className="min-w-0 break-words">{label}</span>
            </dt>
            <dd className="mt-1 whitespace-nowrap text-sm font-semibold tabular-nums text-foreground">
              {value}
            </dd>
          </div>
        ))}
    </dl>
  );
}

export function WeatherPageHero({ data }: { data: WeatherPageData }) {
  const { t } = useTranslation();
  const { now, place } = data;
  return (
    <section
      aria-labelledby="weather-place"
      className={cn(
        'relative overflow-hidden rounded-surface border border-border bg-card p-5 sm:p-6',
        now.is_day
          ? 'bg-gradient-to-br from-sky-500/15 via-card to-card'
          : 'bg-gradient-to-br from-indigo-500/20 via-card to-card'
      )}
    >
      <div className="relative flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0 space-y-3">
          <p className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <MapPin className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
            {t(`weather_page.source.${place.source}`)}
          </p>
          <h2
            id="weather-place"
            className="break-words text-2xl font-bold tracking-tight text-foreground sm:text-3xl [overflow-wrap:anywhere]"
          >
            {place.name ?? t('weather_page.place_unknown')}
          </h2>
          {/* The words wrap BESIDE their icon: a long description never leaves
              the glyph alone on a line of its own on a phone. */}
          <p className="flex items-start gap-2.5 text-sm text-foreground">
            <span className="mt-0.5 shrink-0">
              <WeatherConditionIcon
                conditionCode={now.condition_code}
                fallbackEmoji="🌤️"
                night={!now.is_day}
              />
            </span>
            <span className="min-w-0 break-words">
              <span className="first-letter:uppercase">
                {now.description || now.condition_code}
              </span>
              {now.feels_like_c !== null && (
                <span className="whitespace-nowrap text-muted-foreground">
                  <span aria-hidden="true"> · </span>
                  {t('weather_page.feels_like', { value: degrees(now.feels_like_c) })}
                </span>
              )}
            </span>
          </p>
          <AlertsChip count={data.official_alerts.alerts.length} />
        </div>
        <div className="flex flex-col gap-4 lg:shrink-0 lg:items-end">
          <p className="text-6xl font-semibold leading-none tracking-tight tabular-nums text-foreground sm:text-7xl">
            {now.temperature_c === null ? degrees(null) : `${Math.round(now.temperature_c)}°C`}
          </p>
          <TodayFacts data={data} />
        </div>
      </div>
    </section>
  );
}
