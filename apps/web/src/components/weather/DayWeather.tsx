/**
 * DayWeather — one provider day in a single compact line: the condition's glyph, the
 * low and the high, and the chance of rain when there is one.
 *
 * Auxiliary information beside a calendar's day (owner, 2026-11-26): it must disturb
 * the main content as little as possible, so it is small and muted, the high alone in
 * the text's ink and the rain in the weather page's. In a narrow container (a phone's
 * week column, about 92 px) it tightens — a step smaller, no slash, no droplet (the rain
 * keeps its ink, as in the weather page's list of days) — so that one line holds even
 * « -15° -10° 100% » (measured); it wraps, inside its column, only past that. The place
 * and the provider's words are in the tooltip; a screen reader hears the words, the
 * low, the high and the chance with the weather page's own labels. Every figure is
 * stated as the page states it (`weather-page-format`).
 */
import { WeatherConditionIcon } from '@/components/dashboard/cards/WeatherIllustration';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Droplet } from '@/lib/icons';
import { cn } from '@/lib/utils';
import type { WeatherPageDay, WeatherPagePlace } from '@/types/weather-page';

import { degrees, percent } from './weather-page-format';

export interface DayWeatherProps {
  lng: Language;
  /** The provider's day, dated on the place's calendar. */
  day: WeatherPageDay;
  /** Where it was read: its name when resolved, else where it comes from. */
  place: WeatherPagePlace;
  className?: string;
}

export function DayWeather({ lng, day, place, className }: DayWeatherProps) {
  const { t } = useTranslation(lng);
  const where = place.name ?? t(`weather_page.source.${place.source}`);
  const words = day.description.trim();
  const rain = day.precipitation_percent ?? 0;
  return (
    <span
      title={words ? `${where}${t('common.label_separator')}${words}` : where}
      className={cn(
        'inline-flex max-w-full flex-wrap items-center justify-center gap-x-1 text-[11px] leading-4 tabular-nums text-muted-foreground @max-[7rem]:gap-x-0.5 @max-[7rem]:text-[10px] @max-[7rem]:tracking-tighter',
        className
      )}
    >
      <span className="inline-flex items-center gap-0.5 whitespace-nowrap @max-[7rem]:gap-px">
        <WeatherConditionIcon
          conditionCode={day.condition_code}
          className="size-3.5 shrink-0 @max-[7rem]:size-3"
        />
        {words && <span className="sr-only">{`${words} `}</span>}
        <span>
          <span className="sr-only">{`${t('weather_page.low')} `}</span>
          {degrees(day.temp_min_c)}
        </span>
        <span aria-hidden="true" className="@max-[7rem]:hidden">
          /
        </span>
        <span className="font-semibold text-foreground @max-[7rem]:ml-px">
          <span className="sr-only">{` ${t('weather_page.high')} `}</span>
          {degrees(day.temp_max_c)}
        </span>
      </span>
      {rain > 0 && (
        <span className="inline-flex items-center gap-0.5 whitespace-nowrap text-sky-700 dark:text-sky-300">
          <Droplet aria-hidden="true" className="size-3 shrink-0 @max-[7rem]:hidden" />
          {percent(rain)}
          <span className="sr-only">{` ${t('weather_page.rain_chance')}`}</span>
        </span>
      )}
    </span>
  );
}
