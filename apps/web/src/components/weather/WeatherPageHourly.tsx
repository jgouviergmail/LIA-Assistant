'use client';

/**
 * The next 24 hours: a readout of the chosen hour, the temperature as a curve
 * over the chance of rain as labelled bars, and native hour/icon axis buttons.
 *
 * Choosing an hour is a button press — the keyboard reaches every hour and the
 * readout says what it holds; the plot only marks the choice. The curve and
 * the bars share the time axis, never a scale. The plot and its axis scroll
 * together on a phone, with no duplicate details strip below them.
 */

import { Clock, Droplets, Wind } from '@/lib/icons';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useElementWidth } from '@/hooks/useElementWidth';
import { cn } from '@/lib/utils';
import { WeatherConditionIcon } from '../dashboard/cards/WeatherIllustration';
import { degrees, percent, speed } from './weather-page-format';
import type { WeatherPageHour } from '@/types/weather-page';

/** The narrowest the curve is drawn (below, its box scrolls) and its width before it is measured. */
const MIN_WIDTH = 520;
/** The least room a time label needs; the curve labels every hour it has room for. */
const LABEL_ROOM = 44;
const HEIGHT = 164;
const PAD_X = 0;
const TOP = 26;
const CURVE = 70;
const BASE = 158;
const BARS = 34;

interface Plot {
  /** The room between two hours, in pixels. */
  step: number;
  x: (index: number) => number;
  y: (temperature: number) => number;
}

function plot(hours: WeatherPageHour[], width: number): Plot {
  const temps = hours.map(hour => hour.temperature_c);
  const low = Math.min(...temps);
  const span = Math.max(Math.max(...temps) - low, 4);
  const step = (width - 2 * PAD_X) / hours.length;
  return {
    step,
    x: index => PAD_X + (index + 0.5) * step,
    y: temperature => TOP + (1 - (temperature - (low - 1)) / (span + 2)) * CURVE,
  };
}

function Readout({ hour, first }: { hour: WeatherPageHour; first: boolean }) {
  const { t } = useTranslation();
  return (
    <div
      className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3"
      aria-live="polite"
    >
      <p className="flex min-w-0 items-center gap-2.5 text-sm">
        <WeatherConditionIcon
          conditionCode={hour.condition_code}
          fallbackEmoji="🌤️"
          night={!hour.is_day}
        />
        <span className="font-semibold tabular-nums text-foreground">
          {first ? t('weather_page.now') : hour.time_local}
        </span>
        <span aria-hidden="true" className="text-muted-foreground">
          ·
        </span>
        <span className="min-w-0 break-words text-muted-foreground first-letter:uppercase">
          {hour.description || hour.condition_code}
        </span>
      </p>
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs tabular-nums text-muted-foreground">
        <span>
          {t('weather_page.temperature')}{' '}
          <strong className="font-semibold text-foreground">{degrees(hour.temperature_c)}</strong>
        </span>
        {hour.feels_like_c !== null && (
          <span>
            {t('weather_page.feels_like_short')}{' '}
            <strong className="font-semibold text-foreground">{degrees(hour.feels_like_c)}</strong>
          </span>
        )}
        <span className="inline-flex items-center gap-1">
          <Droplets className="size-3.5 text-sky-600 dark:text-sky-400" aria-hidden="true" />
          <span className="sr-only">{t('weather_page.rain_chance')}</span>
          {percent(hour.precipitation_percent)}
        </span>
        <span className="inline-flex items-center gap-1">
          <Wind className="size-3.5 text-primary" aria-hidden="true" />
          <span className="sr-only">{t('weather_page.wind')}</span>
          {speed(hour.wind_kmh)}
        </span>
      </p>
    </div>
  );
}

/**
 * The 24 hours' temperatures and chances of rain, drawn at the width it is given:
 * one unit is one pixel, so the labels keep their reading size on a wide screen
 * and the hours spread out instead of growing.
 */
function Curve({
  hours,
  chosen,
  width,
}: {
  hours: WeatherPageHour[];
  chosen: number;
  width: number;
}) {
  const { t } = useTranslation();
  const p = plot(hours, width);
  const labelEvery = Math.max(1, Math.ceil(LABEL_ROOM / p.step));
  const line = hours
    .map(
      (hour, index) =>
        `${index === 0 ? 'M' : 'L'}${p.x(index).toFixed(1)} ${p.y(hour.temperature_c).toFixed(1)}`
    )
    .join(' ');
  const area = `${line} L${p.x(hours.length - 1).toFixed(1)} ${BASE} L${p.x(0).toFixed(1)} ${BASE} Z`;
  return (
    <svg
      viewBox={`0 0 ${width} ${HEIGHT}`}
      className="block h-auto w-full"
      role="img"
      aria-label={t('weather_page.hourly_chart_label')}
    >
      <path d={area} className="fill-sky-500/10 dark:fill-sky-400/10" />
      <line
        x1={PAD_X}
        x2={width - PAD_X}
        y1={BASE}
        y2={BASE}
        className="stroke-border"
        strokeWidth="1"
        vectorEffect="non-scaling-stroke"
      />
      {hours.map((hour, index) => {
        const height = ((hour.precipitation_percent ?? 0) / 100) * BARS;
        return (
          <g key={`rain-${hour.starts_at}`}>
            {height > 0 && (
              <rect
                x={p.x(index) - 6}
                y={BASE - height}
                width={12}
                height={height}
                rx={2}
                className="fill-sky-500/40 dark:fill-sky-400/40"
              />
            )}
            {hour.precipitation_percent !== null && (
              <text
                x={p.x(index)}
                y={BASE - height - 5}
                textAnchor="middle"
                className="fill-sky-700 text-[10px] tabular-nums dark:fill-sky-300"
              >
                {percent(hour.precipitation_percent)}
              </text>
            )}
          </g>
        );
      })}
      <path
        d={line}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
        className="text-sky-600 dark:text-sky-400"
      />
      <line
        x1={p.x(chosen)}
        x2={p.x(chosen)}
        y1={TOP - 8}
        y2={BASE}
        className="stroke-primary/50"
        strokeWidth="1"
        strokeDasharray="3 3"
        vectorEffect="non-scaling-stroke"
      />
      <circle
        cx={p.x(chosen)}
        cy={p.y(hours[chosen].temperature_c)}
        r="4.5"
        className="fill-primary stroke-card"
        strokeWidth="2"
      />
      {hours.map((hour, index) =>
        index % labelEvery === 0 ? (
          <g key={`label-${hour.starts_at}`}>
            <text
              x={p.x(index)}
              y={p.y(hour.temperature_c) - 9}
              textAnchor="middle"
              className="fill-foreground text-[11px] tabular-nums"
            >
              {`${Math.round(hour.temperature_c)}°`}
            </text>
          </g>
        ) : null
      )}
    </svg>
  );
}

function HourButton({
  hour,
  first,
  pressed,
  onChoose,
}: {
  hour: WeatherPageHour;
  first: boolean;
  pressed: boolean;
  onChoose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      aria-pressed={pressed}
      aria-label={`${first ? t('weather_page.now_short') : hour.time_local}, ${hour.description}, ${degrees(hour.temperature_c)}, ${t('weather_page.rain_chance')} ${percent(hour.precipitation_percent)}`}
      onClick={onChoose}
      className={cn(
        'flex min-h-11 min-w-0 flex-col items-center gap-1 rounded-lg px-0.5 py-2 text-xs tabular-nums transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        pressed ? 'bg-primary/10 text-foreground' : 'text-muted-foreground hover:bg-muted'
      )}
    >
      <span className="font-medium">{first ? t('weather_page.now_short') : hour.time_local}</span>
      <WeatherConditionIcon
        conditionCode={hour.condition_code}
        fallbackEmoji="🌤️"
        night={!hour.is_day}
        className="size-4"
      />
    </button>
  );
}

export function WeatherPageHourly({ hours }: { hours: WeatherPageHour[] }) {
  const { t } = useTranslation();
  const [chosen, setChosen] = useState(0);
  const [measure, measured] = useElementWidth<HTMLDivElement>();
  const index = Math.min(chosen, Math.max(hours.length - 1, 0));
  return (
    <section
      aria-labelledby="weather-hourly"
      className="min-w-0 space-y-4 rounded-surface border border-border bg-card p-4 sm:p-5"
    >
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="weather-hourly" className="flex items-center gap-2 text-base font-semibold">
            <Clock className="size-5 shrink-0 text-primary" aria-hidden="true" />
            {t('weather_page.hourly_title')}
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t('weather_page.hourly_subtitle')}
          </p>
        </div>
        <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
          {t('weather_page.hours_count', { count: hours.length })}
        </span>
      </header>
      {hours.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted-foreground">
          {t('weather_page.hourly_unavailable')}
        </p>
      ) : (
        <>
          <Readout hour={hours[index]} first={index === 0} />
          <div
            role="region"
            tabIndex={0}
            aria-label={t('weather_page.hourly_chart_label')}
            className="chat-scrollbar overflow-x-auto rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <div ref={measure} style={{ minWidth: Math.max(MIN_WIDTH, hours.length * LABEL_ROOM) }}>
              <Curve
                hours={hours}
                chosen={index}
                width={Math.max(measured ?? MIN_WIDTH, MIN_WIDTH, hours.length * LABEL_ROOM)}
              />
              <div
                role="group"
                aria-label={t('weather_page.hour_choice')}
                className="grid pb-1"
                style={{ gridTemplateColumns: `repeat(${hours.length}, minmax(0, 1fr))` }}
              >
                {hours.map((hour, position) => (
                  <HourButton
                    key={hour.starts_at}
                    hour={hour}
                    first={position === 0}
                    pressed={position === index}
                    onChoose={() => setChosen(position)}
                  />
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
