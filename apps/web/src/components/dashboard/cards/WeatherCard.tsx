'use client';
import { DashboardLink, useDashboardRoute } from '../DashboardNavigation';

import {
  CloudDrizzle,
  CloudLightning,
  CloudRain,
  CloudSun,
  Droplets,
  Flower2,
  Gauge,
  Leaf,
  Snowflake,
  Sun,
  Sunrise,
  Sunset,
  Wind,
} from '@/lib/icons';
import { useRouter } from 'next/navigation';
import type { ComponentType } from 'react';
import { useTranslation } from 'react-i18next';
import { BriefingCard } from '../BriefingCard';
import { WeatherConditionIcon, WeatherIllustration } from './WeatherIllustration';
import { WeatherHourlyChart } from './WeatherHourlyChart';
import { WeatherOfficialAlerts } from './WeatherOfficialAlerts';
import { formatDate } from '@/lib/format';
import { languageOf } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import type {
  AirQuality,
  CardSection,
  DailyForecastItem,
  ForecastAlert,
  ForecastAlertKind,
  PollenItem,
  WeatherData,
} from '@/types/briefing';
import type { TextTranslator } from '@/i18n/types';

type LucideIcon = ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;

const FORECAST_ALERT_ICON: Record<ForecastAlertKind, LucideIcon> = {
  rain: CloudRain,
  thunderstorm: CloudLightning,
  snow: Snowflake,
  drizzle: CloudDrizzle,
};

/**
 * Build the wind line, or `null` when the provider sent no speed.
 *
 * `wind_direction_cardinal` is a CODE (N/NE/E/SE/S/SW/W/NW), not a label:
 * German writes "O" for Ost where English writes "E", and the Romance
 * languages write "O" for Ouest/Oeste/Ovest where English writes "W".
 * Printing it raw showed a French reader "15 km/h W" for a westerly wind.
 * A code the locale has no entry for resolves to the empty default and the
 * bearing is simply dropped — a raw code is worse than no bearing at all.
 */
function windLabelFor(
  data: Pick<WeatherData, 'wind_speed_kmh' | 'wind_direction_cardinal'>,
  t: TextTranslator
): string | null {
  if (data.wind_speed_kmh === null) return null;
  const cardinal = data.wind_direction_cardinal
    ? t(`dashboard.briefing.cards.weather.wind_cardinal.${data.wind_direction_cardinal}`, {
        defaultValue: '',
      })
    : '';
  const speed = `${Math.round(data.wind_speed_kmh)} km/h`;
  return cardinal ? `${speed} ${cardinal}` : speed;
}

interface WeatherCardProps {
  section: CardSection<WeatherData>;
  isRefreshing: boolean;
  onRefresh: () => void;
  staggerIndex?: number;
}

export function WeatherCard({ section, isRefreshing, onRefresh, staggerIndex }: WeatherCardProps) {
  const router = useRouter();
  const navigate = useDashboardRoute(router.push);
  const { i18n } = useTranslation();
  const lng = (i18n.language || 'fr').split('-')[0];
  return (
    <BriefingCard<WeatherData>
      kind="weather"
      titleKey="dashboard.briefing.cards.weather.title"
      icon={<CloudSun className="h-5 w-5" />}
      tone="sky"
      section={section}
      isRefreshing={isRefreshing}
      onRefresh={onRefresh}
      emptyStateKey="dashboard.briefing.cards.weather.empty"
      onErrorCta={() => navigate(`/${lng}/dashboard/settings?section=connectors`)}
      renderContent={data => <WeatherContent data={data} pageHref={`/${lng}/dashboard/weather`} />}
      staggerIndex={staggerIndex}
      bodyClassName="[container-type:size]"
    />
  );
}

function rounded(value: number | null | undefined): number | null {
  return value === null || value === undefined ? null : Math.round(value);
}

/** The temperature, the condition with today's range, and the feels-like. */
function WeatherSummary({ data }: { data: WeatherData }) {
  const { t } = useTranslation();
  const low = rounded(data.temperature_min_c);
  const high = rounded(data.temperature_max_c);
  const feels = rounded(data.feels_like_c);
  return (
    <>
      <p className="my-1 text-[clamp(2rem,16cqw,3.75rem)] font-medium leading-none tracking-[-0.04em] tabular-nums text-foreground">
        {t('dashboard.briefing.cards.weather.temp', { value: Math.round(data.temperature_c) })}
      </p>
      <div className="space-y-1">
        <p className="break-words text-xs leading-relaxed text-foreground [overflow-wrap:anywhere]">
          <span className="capitalize">{data.description}</span>
          {low !== null && high !== null && (
            <span className="ml-2 whitespace-nowrap text-muted-foreground tabular-nums">
              {`${low}° / ${high}°`}
            </span>
          )}
        </p>
        {feels !== null && (
          <p className="whitespace-nowrap text-xs text-muted-foreground tabular-nums">
            {t('dashboard.briefing.cards.weather.feels_like', { value: feels })}
          </p>
        )}
      </div>
    </>
  );
}

/** The measures of the hour: wind, rain, the change to come, the sun, the air. */
function WeatherDetails({ data }: { data: WeatherData }) {
  const { t } = useTranslation();
  const popPct =
    data.precipitation_probability === null
      ? null
      : Math.round(data.precipitation_probability * 100);
  // Enrichment fields (2026-08, 2026-11-20) read defensively: the briefing
  // caches sections for up to an hour and a rolling deploy can serve a payload
  // predating these fields.
  return (
    <>
      <MetricsRow windLabel={windLabelFor(data, t)} popPct={popPct} alert={data.forecast_alert} />
      <SunRow sunrise={data.sunrise_local ?? null} sunset={data.sunset_local ?? null} />
      <EnvironmentRow airQuality={data.air_quality ?? null} pollen={data.pollen ?? []} />
    </>
  );
}

/** What comes next: the 24 hours, then the days. */
function WeatherOutlook({ data }: { data: WeatherData }) {
  const hours = data.hourly_forecast ?? [];
  return (
    <>
      {hours.length > 1 && (
        <div className="w-full border-t border-border pt-2">
          <WeatherHourlyChart points={hours} />
        </div>
      )}
      {data.daily_forecast.length > 0 && (
        <div className="w-full border-t border-border pt-2">
          <DailyForecastStrip days={data.daily_forecast} />
        </div>
      )}
    </>
  );
}

/** The reading itself: the place, the figure and its details, the days ahead. */
function WeatherReading({ data, preview = false }: { data: WeatherData; preview?: boolean }) {
  return (
    <>
      <div className={cn('flex flex-col gap-3', preview && 'min-h-[calc(100cqh-2.5rem)]')}>
        {data.location_city && (
          <p className="break-words text-sm text-muted-foreground">{data.location_city}</p>
        )}
        <div className="grid flex-1 grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] items-center gap-2">
          <div className="min-w-0 space-y-2">
            <WeatherSummary data={data} />
            <WeatherDetails data={data} />
          </div>
          <WeatherIllustration
            conditionCode={data.condition_code}
            fallbackEmoji={data.icon_emoji}
          />
        </div>
        <AdditionalMeasures data={data} />
      </div>
      <WeatherOutlook data={data} />
    </>
  );
}

/**
 * The card's weather. With `pageHref` (the dashboard home), the reading is ONE link
 * to the weather page, named for where it leads (no visible door: owner request
 * 2026-11-21); the official alerts stay outside it, their source links never
 * nested in another. Without (the world's panel), it is the reading alone.
 */
export function WeatherContent({ data, pageHref }: { data: WeatherData; pageHref?: string }) {
  const { t } = useTranslation();
  return (
    <div className="@container w-full space-y-3 text-left">
      <WeatherOfficialAlerts data={data.official_alerts} todayIso={data.today_iso ?? null} />
      {pageHref ? (
        <DashboardLink
          href={pageHref}
          aria-label={t('dashboard.briefing.cards.weather.open_page')}
          className="-m-1.5 block space-y-3 rounded-lg p-1.5 transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <WeatherReading data={data} preview />
        </DashboardLink>
      ) : (
        <div className="space-y-3">
          <WeatherReading data={data} />
        </div>
      )}
    </div>
  );
}

/** Supplied current measures only: cached payloads can predate these fields. */
function AdditionalMeasures({ data }: { data: WeatherData }) {
  const { t } = useTranslation();
  const measures = [
    {
      value: data.humidity_percent,
      unit: '%',
      label: 'dashboard.briefing.cards.weather.humidity',
      icon: Droplets,
    },
    {
      value: data.pressure_hpa,
      unit: ' hPa',
      label: 'dashboard.briefing.cards.weather.pressure',
      icon: Gauge,
    },
    { value: data.uv_index, unit: '', label: 'dashboard.briefing.cards.weather.uv', icon: Sun },
  ].filter(measure => measure.value != null);
  if (!measures.length) return null;
  return (
    <dl className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted-foreground">
      {measures.map(({ value, unit, label, icon: Icon }) => (
        <div key={label} className="inline-flex items-center gap-1.5">
          <Icon className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <dt>{t(label)}</dt>
          <dd className="whitespace-nowrap tabular-nums">
            {Math.round(value ?? 0)}
            {unit}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Wind + rain probability + forecast alert, in one compact row. */
function MetricsRow({
  windLabel,
  popPct,
  alert,
}: {
  windLabel: string | null;
  popPct: number | null;
  alert: ForecastAlert | null;
}) {
  if (windLabel === null && popPct === null && alert === null) return null;

  return (
    <div className="flex flex-wrap items-center justify-start gap-x-4 gap-y-2 text-xs text-muted-foreground">
      {windLabel !== null && (
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <Wind className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <span className="tabular-nums">{windLabel}</span>
        </span>
      )}
      {popPct !== null && (
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <Droplets className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <span className="tabular-nums">{popPct}%</span>
        </span>
      )}
      {alert && <ForecastAlertBadge alert={alert} />}
    </div>
  );
}

/** Today's sunrise and sunset, on the person's clock. */
function SunRow({ sunrise, sunset }: { sunrise: string | null; sunset: string | null }) {
  const { t } = useTranslation();
  if (sunrise === null && sunset === null) return null;
  return (
    <div className="flex flex-wrap items-center justify-start gap-x-4 gap-y-2 text-xs text-muted-foreground">
      {sunrise !== null && (
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <Sunrise className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <span className="sr-only">{t('dashboard.briefing.cards.weather.sunrise')}</span>
          <span className="tabular-nums">{sunrise}</span>
        </span>
      )}
      {sunset !== null && (
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <Sunset className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <span className="sr-only">{t('dashboard.briefing.cards.weather.sunset')}</span>
          <span className="tabular-nums">{sunset}</span>
        </span>
      )}
    </div>
  );
}

/**
 * Air quality + pollen (2026-08) — same compact metrics language as the wind
 * row, so the card gains a signal without gaining a section. Rendering lives
 * in its own component: the parent already carries the hero, the metrics row
 * and the forecast strip.
 */
function EnvironmentRow({
  airQuality,
  pollen,
}: {
  airQuality: AirQuality | null;
  pollen: PollenItem[];
}) {
  const { t } = useTranslation();
  if (airQuality === null && pollen.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center justify-start gap-x-4 gap-y-2 text-xs text-muted-foreground">
      {airQuality !== null && (
        <span
          className="inline-flex min-w-0 items-center gap-1.5"
          data-testid="weather-air-quality"
          title={t('dashboard.briefing.cards.weather.air_quality')}
        >
          <Leaf className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 break-words [overflow-wrap:anywhere]">
            {airQualityLabel(airQuality)}
          </span>
        </span>
      )}
      {pollen.length > 0 && (
        <span
          className="inline-flex min-w-0 items-center gap-1.5"
          data-testid="weather-pollen"
          title={t('dashboard.briefing.cards.weather.pollen')}
        >
          <Flower2 className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 break-words [overflow-wrap:anywhere]">
            {pollenLabel(pollen)}
          </span>
        </span>
      )}
    </div>
  );
}

/**
 * Air-quality line: the provider's own localized category, prefixed by the
 * index value when the chosen index carries one, and suffixed by the index
 * name. Never re-derives a label from the number (Google's universal index is
 * inverted vs EPA), and never invents a number a national index omitted.
 */
function airQualityLabel(air: AirQuality): string {
  const head = air.value !== null ? `${air.value} · ${air.category}` : air.category;
  return air.index_label ? `${head} (${air.index_label})` : head;
}

/** Pollen line: "Graminées Élevé, Ambroisie Faible" — categories verbatim. */
function pollenLabel(pollen: PollenItem[]): string {
  return pollen.map(item => [item.name, item.category].filter(Boolean).join(' ')).join(', ');
}

function ForecastAlertBadge({ alert }: { alert: ForecastAlert }) {
  const { t } = useTranslation();
  const Icon = FORECAST_ALERT_ICON[alert.kind];
  const label = t('dashboard.briefing.cards.weather.forecast_alert', {
    context: alert.kind,
    time: alert.time,
  });
  return (
    <span className="inline-flex items-center gap-1 font-medium text-muted-foreground">
      <Icon className="size-3.5 shrink-0 text-primary" aria-hidden={true} />
      <span className="tabular-nums">{label}</span>
    </span>
  );
}

/** The week's span, so each day's range bar sits on one shared scale. */
function weekSpan(days: DailyForecastItem[]): { low: number; span: number } {
  const low = Math.min(...days.map(day => day.temp_min_c));
  const high = Math.max(...days.map(day => day.temp_max_c));
  return { low, span: Math.max(high - low, 1) };
}

function DayRange({ day, low, span }: { day: DailyForecastItem; low: number; span: number }) {
  const start = ((day.temp_min_c - low) / span) * 100;
  const width = Math.max(((day.temp_max_c - day.temp_min_c) / span) * 100, 4);
  return (
    <span className="relative block h-1 w-full rounded-full bg-muted" aria-hidden="true">
      <span
        className="absolute inset-y-0 rounded-full bg-sky-500/70 dark:bg-sky-400/70"
        style={{ left: `${start}%`, width: `${Math.min(width, 100 - start)}%` }}
      />
    </span>
  );
}

function DailyForecastStrip({ days }: { days: DailyForecastItem[] }) {
  const { t, i18n } = useTranslation();
  const locale = languageOf(i18n.language);
  const { low, span } = weekSpan(days);

  return (
    <ul
      className="grid gap-1.5"
      style={{ gridTemplateColumns: `repeat(${Math.min(days.length, 5)}, minmax(0, 1fr))` }}
      role="list"
    >
      {days.map(day => {
        // date_iso is 'YYYY-MM-DD' in user TZ; appending T00:00 keeps the
        // intended day stable when interpreted as local time.
        const localized = formatDate(`${day.date_iso}T00:00`, locale, { weekday: 'short' });
        const rain = day.precipitation_percent ?? null;
        return (
          <li key={day.date_iso} className="flex min-w-0 flex-col items-center gap-1.5 text-center">
            <time dateTime={day.date_iso} className="text-xs capitalize text-muted-foreground">
              {localized}
            </time>
            <WeatherConditionIcon
              conditionCode={day.condition_code}
              fallbackEmoji={day.icon_emoji}
            />
            <span className="text-xs font-semibold text-foreground tabular-nums">
              {Math.round(day.temp_max_c)}°
            </span>
            <DayRange day={day} low={low} span={span} />
            <span className="text-xs text-muted-foreground tabular-nums">
              {Math.round(day.temp_min_c)}°
            </span>
            {rain !== null && (
              <span className="text-[11px] text-sky-700 tabular-nums dark:text-sky-300">
                <span aria-hidden="true">{rain}%</span>
                <span className="sr-only">
                  {t('dashboard.briefing.cards.weather.day_rain', { value: rain })}
                </span>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
