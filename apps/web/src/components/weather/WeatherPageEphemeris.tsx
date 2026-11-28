'use client';

/**
 * The day's ephemerides and the last 24 hours: sunrise and sunset, the moon's
 * phase, how the temperature changed, the rain that fell, the chance of a
 * thunderstorm, the wind chill. A value the provider did not give reads « — ».
 */

import { Moon, Sunrise, Sunset } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { languageOf } from '@/i18n/settings';
import { MISSING, degrees, millimetres, percent, signedDegrees } from './weather-page-format';
import type { WeatherPageNow, WeatherPageToday } from '@/types/weather-page';

function Row({ term, value }: { term: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
      <dt className="text-muted-foreground">{term}</dt>
      <dd className="font-medium tabular-nums text-foreground">{value}</dd>
    </div>
  );
}

export function WeatherPageEphemeris({
  today,
  now,
}: {
  today: WeatherPageToday;
  now: WeatherPageNow;
}) {
  const { t, i18n } = useTranslation();
  const locale = languageOf(i18n.language);
  return (
    <section
      aria-labelledby="weather-ephemeris"
      className="min-w-0 rounded-surface border border-border bg-card p-4 sm:p-5"
    >
      <h2 id="weather-ephemeris" className="mb-4 flex items-center gap-2 text-base font-semibold">
        <Moon className="size-5 shrink-0 text-primary" aria-hidden="true" />
        {t('weather_page.ephemeris_title')}
      </h2>
      <div className="grid grid-cols-2 gap-4 border-b border-border pb-4">
        <div>
          <p className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Sunrise className="size-3.5 text-amber-600 dark:text-amber-400" aria-hidden="true" />
            {t('weather_page.sunrise')}
          </p>
          <p className="mt-1 text-lg font-semibold tabular-nums">
            {today.sunrise_local ?? MISSING}
          </p>
        </div>
        <div>
          <p className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Sunset className="size-3.5 text-orange-600 dark:text-orange-400" aria-hidden="true" />
            {t('weather_page.sunset')}
          </p>
          <p className="mt-1 text-lg font-semibold tabular-nums">{today.sunset_local ?? MISSING}</p>
        </div>
      </div>
      <dl className="divide-y divide-border pt-2 text-xs">
        <Row
          term={t('weather_page.moon_phase')}
          value={today.moon_phase ? t(`weather_page.moon.${today.moon_phase}`) : MISSING}
        />
        <Row term={t('weather_page.change_24h')} value={signedDegrees(now.change_24h_c, locale)} />
        <Row
          term={t('weather_page.rain_24h')}
          value={millimetres(now.precipitation_24h_mm, locale)}
        />
        <Row term={t('weather_page.thunderstorm')} value={percent(now.thunderstorm_percent)} />
        <Row term={t('weather_page.wind_chill')} value={degrees(now.wind_chill_c)} />
      </dl>
    </section>
  );
}
