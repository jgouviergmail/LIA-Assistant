'use client';

/**
 * The next 24 hours of the weather card: the temperature as a line, the chance
 * of rain as bars — TWO bands on one time axis, never two scales on one plot.
 *
 * A glance, not an instrument: the extremes and the rainiest hour are labelled
 * on the plot, every hour is in the table read by assistive technologies, and
 * nothing hides behind a hover a keyboard could not reach. The hours arrive on
 * the person's clock (`time_local`); nothing here reads a time zone.
 */

import { Clock } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import type { HourlyForecastPoint } from '@/types/briefing';

const WIDTH = 240;
const PAD_X = 10;
const LINE_TOP = 14;
const LINE_HEIGHT = 34;
const BAR_BASE = 80;
const BAR_HEIGHT = 20;
const AXIS_Y = 93;
const LABEL_EVERY = 6;
/** A rain peak under this chance is no news: no label on the plot. */
const RAIN_LABEL_MIN = 10;

interface Geometry {
  x: (index: number) => number;
  y: (temperature: number) => number;
  column: number;
}

function geometry(points: HourlyForecastPoint[]): Geometry {
  const temps = points.map(point => point.temperature_c);
  const low = Math.min(...temps);
  const span = Math.max(Math.max(...temps) - low, 1);
  const column = (WIDTH - 2 * PAD_X) / points.length;
  return {
    column,
    x: index => PAD_X + (index + 0.5) * column,
    y: temperature => LINE_TOP + (1 - (temperature - low) / span) * LINE_HEIGHT,
  };
}

function extremeIndex(points: HourlyForecastPoint[], pick: (a: number, b: number) => boolean) {
  return points.reduce(
    (best, point, index) => (pick(point.temperature_c, points[best].temperature_c) ? index : best),
    0
  );
}

/** The rainiest hour worth a label (the first of equals), or null when none is. */
function rainPeakIndex(points: HourlyForecastPoint[]): number | null {
  let peak: number | null = null;
  let peakChance = RAIN_LABEL_MIN - 1;
  for (const [index, point] of points.entries()) {
    const chance = point.precipitation_percent ?? 0;
    if (chance > peakChance) {
      peak = index;
      peakChance = chance;
    }
  }
  return peak;
}

function TemperatureLabel({
  g,
  points,
  index,
  above,
}: {
  g: Geometry;
  points: HourlyForecastPoint[];
  index: number;
  above: boolean;
}) {
  const anchor =
    index < points.length / 4 ? 'start' : index > (points.length * 3) / 4 ? 'end' : 'middle';
  return (
    <text
      x={g.x(index)}
      y={g.y(points[index].temperature_c) + (above ? -4 : 10)}
      textAnchor={anchor}
      className="fill-foreground text-[8px] tabular-nums"
    >
      {`${Math.round(points[index].temperature_c)}°`}
    </text>
  );
}

export function WeatherHourlyChart({ points }: { points: HourlyForecastPoint[] }) {
  const { t } = useTranslation();
  if (points.length < 2) return null;
  const g = geometry(points);
  const hottest = extremeIndex(points, (a, b) => a > b);
  const coldest = extremeIndex(points, (a, b) => a < b);
  const rainPeak = rainPeakIndex(points);
  const path = points
    .map(
      (point, index) =>
        `${index === 0 ? 'M' : 'L'}${g.x(index).toFixed(1)} ${g.y(point.temperature_c).toFixed(1)}`
    )
    .join(' ');
  const chances = points.map(point => point.precipitation_percent ?? 0);
  const summary = t('dashboard.briefing.cards.weather.hourly_summary', {
    min: Math.round(points[coldest].temperature_c),
    max: Math.round(points[hottest].temperature_c),
    rain: Math.max(...chances),
  });

  return (
    <figure className="w-full space-y-1.5" data-testid="weather-hourly-chart">
      <figcaption className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Clock className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
        {t('dashboard.briefing.cards.weather.hourly_title')}
      </figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} 98`}
        className="block h-auto w-full"
        role="img"
        aria-label={summary}
      >
        <path
          d={path}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          className="text-sky-600 dark:text-sky-400"
        />
        <TemperatureLabel g={g} points={points} index={hottest} above />
        {coldest !== hottest && (
          <TemperatureLabel g={g} points={points} index={coldest} above={false} />
        )}
        <line
          x1={PAD_X}
          x2={WIDTH - PAD_X}
          y1={BAR_BASE}
          y2={BAR_BASE}
          className="stroke-border"
          strokeWidth="1"
          vectorEffect="non-scaling-stroke"
        />
        {points.map((point, index) => {
          const chance = point.precipitation_percent ?? 0;
          const height = (chance / 100) * BAR_HEIGHT;
          return chance > 0 ? (
            <rect
              key={point.starts_at}
              x={g.x(index) - g.column / 2 + 1}
              y={BAR_BASE - height}
              width={Math.max(g.column - 2, 1)}
              height={height}
              rx="1"
              className="fill-sky-500/60 dark:fill-sky-400/60"
            />
          ) : null;
        })}
        {rainPeak !== null && (
          <text
            x={g.x(rainPeak)}
            y={BAR_BASE - ((points[rainPeak].precipitation_percent ?? 0) / 100) * BAR_HEIGHT - 3}
            textAnchor="middle"
            className="fill-muted-foreground text-[8px] tabular-nums"
          >
            {`${points[rainPeak].precipitation_percent}%`}
          </text>
        )}
        {points.map((point, index) =>
          index % LABEL_EVERY === 0 ? (
            <text
              key={`axis-${point.starts_at}`}
              x={g.x(index)}
              y={AXIS_Y}
              textAnchor="middle"
              className="fill-muted-foreground text-[7px] tabular-nums"
            >
              {point.time_local}
            </text>
          ) : null
        )}
      </svg>
      <table className="sr-only">
        <caption>{t('dashboard.briefing.cards.weather.hourly_table_caption')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('dashboard.briefing.cards.weather.hourly_time')}</th>
            <th scope="col">{t('dashboard.briefing.cards.weather.hourly_temperature')}</th>
            <th scope="col">{t('dashboard.briefing.cards.weather.hourly_rain')}</th>
          </tr>
        </thead>
        <tbody>
          {points.map(point => (
            <tr key={`row-${point.starts_at}`}>
              <th scope="row">{point.time_local}</th>
              <td>{`${Math.round(point.temperature_c)}°`}</td>
              <td>
                {point.precipitation_percent === null ? '' : `${point.precipitation_percent}%`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
