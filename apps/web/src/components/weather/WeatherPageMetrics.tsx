'use client';

/**
 * Four tiles of the measures of the hour: wind and gusts, humidity and rain,
 * UV and clouds, pressure and visibility. One per row on a phone, two from
 * `sm`, four from `lg`; each a figure and its context line.
 */

import { Droplets, Eye, Gauge, Navigation, Sun, Wind, type LucideIcon } from '@/lib/icons';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { languageOf } from '@/i18n/settings';
import { degrees, millimetres, percent, speed, uvLevel, MISSING } from './weather-page-format';
import type { WeatherPageNow } from '@/types/weather-page';

function Tile({
  title,
  icon: Icon,
  figure,
  aside,
  children,
}: {
  title: string;
  icon: LucideIcon;
  figure: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0 rounded-surface border border-border bg-card p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2 text-xs font-medium text-muted-foreground">
        <h3 className="min-w-0 break-words">{title}</h3>
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
      </div>
      <div className="mt-3 flex items-baseline justify-between gap-2">
        <p className="text-2xl font-semibold tabular-nums text-foreground">{figure}</p>
        {aside}
      </div>
      <p className="mt-2 break-words text-xs tabular-nums text-muted-foreground">{children}</p>
    </div>
  );
}

function WindAside({ now }: { now: WeatherPageNow }) {
  const { t } = useTranslation();
  if (now.wind_degrees === null) return null;
  // The arrow points where the wind GOES: opposite to where it blows from.
  const heading = (now.wind_degrees + 180) % 360;
  const cardinal = now.wind_cardinal
    ? t(`dashboard.briefing.cards.weather.wind_cardinal.${now.wind_cardinal}`, { defaultValue: '' })
    : '';
  return (
    <span className="inline-flex items-center gap-1.5 text-xs tabular-nums text-muted-foreground">
      <Navigation
        className="size-3.5 text-primary"
        style={{ transform: `rotate(${heading}deg)` }}
        aria-hidden="true"
      />
      {cardinal}
    </span>
  );
}

export function WeatherPageMetrics({ now }: { now: WeatherPageNow }) {
  const { t, i18n } = useTranslation();
  const locale = languageOf(i18n.language);
  const level = uvLevel(now.uv_index);
  return (
    <section
      aria-label={t('weather_page.metrics')}
      className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
    >
      <Tile
        title={t('weather_page.wind_title')}
        icon={Wind}
        figure={speed(now.wind_kmh)}
        aside={<WindAside now={now} />}
      >
        {t('weather_page.gusts', { value: speed(now.gust_kmh ?? now.wind_kmh) })}
      </Tile>
      <Tile
        title={t('weather_page.humidity_title')}
        icon={Droplets}
        figure={percent(now.humidity_percent)}
      >
        {t('weather_page.dew_point_rain', {
          dew: degrees(now.dew_point_c),
          rain: millimetres(now.rain_last_hour_mm, locale),
        })}
      </Tile>
      <Tile
        title={t('weather_page.uv_title')}
        icon={Sun}
        figure={now.uv_index === null ? MISSING : String(Math.round(now.uv_index))}
        aside={
          level && (
            <span className="text-xs font-medium text-muted-foreground">
              {t(`weather_page.uv.${level}`)}
            </span>
          )
        }
      >
        {t('weather_page.cloud_cover', { value: percent(now.cloud_cover_percent) })}
      </Tile>
      <Tile
        title={t('weather_page.pressure_title')}
        icon={Gauge}
        figure={now.pressure_hpa === null ? MISSING : `${Math.round(now.pressure_hpa)} hPa`}
      >
        <span className="inline-flex items-center gap-1.5">
          <Eye className="size-3.5 shrink-0" aria-hidden="true" />
          {t('weather_page.visibility', {
            value: now.visibility_km === null ? MISSING : `${now.visibility_km} km`,
          })}
        </span>
      </Tile>
    </section>
  );
}
