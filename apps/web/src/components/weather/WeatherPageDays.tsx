'use client';

/**
 * The provider's days: each one's name and words, its chance of rain, its range
 * on the window's shared scale, and its sun (from `sm`). A row per day, read as
 * a list; on a phone the sun gives way to the range.
 */

import { CalendarDays } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { languageOf } from '@/i18n/settings';
import { WeatherConditionIcon } from '../dashboard/cards/WeatherIllustration';
import { dayLabel, degrees } from './weather-page-format';
import type { WeatherPageDay } from '@/types/weather-page';

function DayName({ day, todayIso }: { day: WeatherPageDay; todayIso: string }) {
  const { t, i18n } = useTranslation();
  const label = dayLabel(day.date_iso, todayIso, languageOf(i18n.language));
  return (
    <span className="block font-medium text-foreground first-letter:uppercase">
      {'key' in label ? t(`weather_page.${label.key}`) : label.text}
    </span>
  );
}

function RangeBar({ day, low, span }: { day: WeatherPageDay; low: number; span: number }) {
  const start = ((day.temp_min_c - low) / span) * 100;
  const width = Math.max(((day.temp_max_c - day.temp_min_c) / span) * 100, 6);
  return (
    <span
      className="relative block h-1.5 flex-1 overflow-hidden rounded-full bg-muted"
      aria-hidden="true"
    >
      <span
        className="absolute inset-y-0 rounded-full bg-gradient-to-r from-sky-400 to-primary"
        style={{ left: `${start}%`, width: `${Math.min(width, 100 - start)}%` }}
      />
    </span>
  );
}

export function WeatherPageDays({ days, todayIso }: { days: WeatherPageDay[]; todayIso: string }) {
  const { t } = useTranslation();
  const low = Math.min(...days.map(day => day.temp_min_c));
  const span = Math.max(Math.max(...days.map(day => day.temp_max_c)) - low, 1);
  return (
    <section
      aria-labelledby="weather-days"
      className="min-w-0 rounded-surface border border-border bg-card p-4 sm:p-5"
    >
      <header className="mb-3">
        <h2 id="weather-days" className="flex items-center gap-2 text-base font-semibold">
          <CalendarDays className="size-5 shrink-0 text-primary" aria-hidden="true" />
          {t('weather_page.days_title', { count: days.length })}
        </h2>
        <p className="mt-0.5 text-xs text-muted-foreground">{t('weather_page.days_subtitle')}</p>
      </header>
      {days.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted-foreground">
          {t('weather_page.days_unavailable')}
        </p>
      ) : (
        <ul className="divide-y divide-border">
          {days.map(day => (
            <li
              key={day.date_iso}
              className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 py-3 text-sm sm:grid-cols-[minmax(0,10rem)_4.5rem_minmax(0,1fr)_7rem]"
            >
              <div className="min-w-0">
                <DayName day={day} todayIso={todayIso} />
                <span className="block truncate text-xs text-muted-foreground first-letter:uppercase">
                  {day.description || day.condition_code}
                </span>
              </div>
              <div className="flex items-center justify-end gap-1.5 sm:justify-center">
                <WeatherConditionIcon
                  conditionCode={day.condition_code}
                  fallbackEmoji="🌤️"
                  className="size-4"
                />
                <span className="text-xs tabular-nums text-sky-700 dark:text-sky-300">
                  {day.precipitation_percent ? `${day.precipitation_percent}%` : '—'}
                  <span className="sr-only">{` ${t('weather_page.rain_chance')}`}</span>
                </span>
              </div>
              <div className="col-span-2 flex items-center gap-3 sm:col-span-1">
                <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">
                  <span className="sr-only">{t('weather_page.low')} </span>
                  {degrees(day.temp_min_c)}
                </span>
                <RangeBar day={day} low={low} span={span} />
                <span className="w-9 text-xs font-semibold tabular-nums text-foreground">
                  <span className="sr-only">{t('weather_page.high')} </span>
                  {degrees(day.temp_max_c)}
                </span>
              </div>
              <span className="hidden text-right text-xs tabular-nums text-muted-foreground sm:block">
                {day.sunrise_local && day.sunset_local
                  ? `${day.sunrise_local} / ${day.sunset_local}`
                  : ''}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
