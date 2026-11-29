/**
 * The Health page in the public campaign: thirty days of steps and heart rate ending on the
 * campaign's Monday, as an iPhone shortcut would have sent them. Fictional and deterministic: a
 * working week of commutes, weekend walks along the river, one quiet sick day.
 */
import type { HealthMetricsAggregateResponse } from '../../src/types/health-metrics';
import type { LandingProofRoute } from './landing-proof-data';

export const HEALTH_NAMES = ['health'] as const;

/** Steps per day, from 13 September to 12 October 2026. */
const STEPS = [
  6820, 11950, 13240, 7410, 8120, 7980, 8460, 9010, 12680, 14120, 7650, 8240, 3120, 6980, 8730,
  12210, 15320, 8110, 7860, 8390, 9120, 8840, 11870, 13560, 7920, 8510, 8070, 9460, 10230, 4380,
];
/** Resting-to-active heart rate per day: the average, then the day's range. */
const HEART = STEPS.map((steps, index) => {
  const average = 61 + Math.round((steps / 15320) * 9) + (index === 12 ? 6 : 0);
  return {
    average,
    low: average - 13 - (index % 3),
    high: average + 52 + (steps > 12000 ? 24 : 6),
  };
});

export const HEALTH_AGGREGATE: HealthMetricsAggregateResponse = {
  period: 'day',
  from_ts: '2026-09-12T22:00:00Z',
  to_ts: '2026-10-12T07:30:00Z',
  points: STEPS.map((steps, index) => ({
    bucket: new Date(Date.UTC(2026, 8, 13 + index)).toISOString().slice(0, 10),
    heart_rate_avg: HEART[index].average,
    heart_rate_min: HEART[index].low,
    heart_rate_max: HEART[index].high,
    steps_total: steps,
    has_data: true,
  })),
  averages: {
    heart_rate_avg: Math.round(HEART.reduce((sum, day) => sum + day.average, 0) / HEART.length),
    steps_per_day_avg: Math.round(STEPS.reduce((sum, steps) => sum + steps, 0) / STEPS.length),
  },
};

export function healthScreenshotRoutes(): LandingProofRoute[] {
  return [
    {
      url: { regex: '\\/api\\/v1\\/health-metrics\\/aggregate(?:\\?.*)?$' },
      json: HEALTH_AGGREGATE,
    },
  ];
}
