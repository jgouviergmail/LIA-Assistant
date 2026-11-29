/**
 * The person's own weather alerts (2026-11-20) in the public campaign: five rules on Alex's
 * places, the authorities' level they want to hear from, their quiet hours, and what was
 * notified — today's official thunderstorm warning (the one the Weather page shows in force)
 * and the two rules it set off for the afternoon. Fictional, typed by the API's contract.
 */
import type {
  AlertMetric,
  WeatherAlertFiring,
  WeatherAlertFiringPage,
  WeatherAlertRule,
  WeatherAlertsOverview,
} from '../../src/types/weather-alerts';
import type { LandingProofRoute } from './landing-proof-data';

export const WEATHER_ALERTS_NAMES = ['weather-alerts'] as const;

const CREATED = '2026-09-28T18:00:00Z';
const rule = (
  index: number,
  name: string,
  fields: Omit<WeatherAlertRule, 'id' | 'name' | 'enabled' | 'created_at' | 'updated_at'>,
  enabled = true
): WeatherAlertRule => ({
  id: `00000000-0000-4000-8000-0000000007a${index}`,
  name,
  ...fields,
  enabled,
  created_at: CREATED,
  updated_at: CREATED,
});

const RULES: WeatherAlertRule[] = [
  rule(1, 'Frost on the windscreen', {
    metric: 'temperature',
    operator: 'lte',
    threshold: 0,
    window: 'next_24h',
    place: 'home',
    severity: 'warning',
  }),
  rule(2, 'Umbrella for the ride home', {
    metric: 'precipitation_probability',
    operator: 'gte',
    threshold: 70,
    window: 'next_24h',
    place: 'position',
    severity: 'info',
  }),
  rule(3, 'Thunder before the bike ride', {
    metric: 'thunderstorm_probability',
    operator: 'gte',
    threshold: 60,
    window: 'next_24h',
    place: 'position',
    severity: 'warning',
  }),
  rule(4, 'Storm gusts', {
    metric: 'wind_gust',
    operator: 'gte',
    threshold: 70,
    window: 'next_24h',
    place: 'all',
    severity: 'critical',
  }),
  rule(
    5,
    'Strong sun at lunchtime',
    {
      metric: 'uv_index',
      operator: 'gte',
      threshold: 7,
      window: 'next_24h',
      place: 'all',
      severity: 'info',
    },
    // Paused for the autumn: a rule kept, not deleted.
    false
  ),
];

const SPECS: Record<AlertMetric, [string, number, number, number]> = {
  temperature: ['°C', -50, 60, 0.5],
  precipitation_probability: ['%', 0, 100, 5],
  wind_speed: ['km/h', 0, 250, 5],
  wind_gust: ['km/h', 0, 250, 5],
  uv_index: ['', 0, 15, 1],
  humidity: ['%', 0, 100, 5],
  thunderstorm_probability: ['%', 0, 100, 5],
  cloud_cover: ['%', 0, 100, 5],
};

export const WEATHER_ALERTS: WeatherAlertsOverview = {
  preferences: {
    enabled: true,
    official_level: 'moderate',
    notify_start_hour: 7,
    notify_end_hour: 22,
  },
  rules: RULES,
  max_rules: 20,
  name_max_length: 80,
  metrics: (Object.keys(SPECS) as AlertMetric[]).map(metric => {
    const [unit, minimum, maximum, step] = SPECS[metric];
    return { metric, unit, minimum, maximum, step };
  }),
  presets: [
    {
      key: 'frost',
      metric: 'temperature',
      operator: 'lte',
      threshold: 0,
      window: 'next_24h',
      severity: 'warning',
    },
    {
      key: 'rain',
      metric: 'precipitation_probability',
      operator: 'gte',
      threshold: 70,
      window: 'next_24h',
      severity: 'info',
    },
  ],
  position: 'known',
  home: 'known',
};

const firing = (
  index: number,
  fields: Omit<WeatherAlertFiring, 'id' | 'status'>
): WeatherAlertFiring => ({
  id: `00000000-0000-4000-8000-0000000007f${index}`,
  status: 'delivered',
  ...fields,
});

/** Newest first: what was notified, and when it was for. */
const HISTORY: WeatherAlertFiringPage = {
  items: [
    firing(1, {
      kind: 'official',
      rule_id: null,
      title: 'Thunderstorm warning: hail and strong gusts possible this afternoon',
      severity: 'moderate',
      place: 'position',
      metric: null,
      operator: null,
      threshold: null,
      observed: null,
      event_at: '2026-10-12T12:00:00Z',
      claimed_at: '2026-10-12T05:30:20Z',
    }),
    firing(2, {
      kind: 'rule',
      rule_id: RULES[2].id,
      title: RULES[2].name,
      severity: 'warning',
      place: 'position',
      metric: 'thunderstorm_probability',
      operator: 'gte',
      threshold: 60,
      observed: 70,
      unit: '%',
      event_at: '2026-10-12T13:00:00Z',
      claimed_at: '2026-10-12T05:30:00Z',
    }),
    firing(3, {
      kind: 'rule',
      rule_id: RULES[1].id,
      title: RULES[1].name,
      severity: 'info',
      place: 'position',
      metric: 'precipitation_probability',
      operator: 'gte',
      threshold: 70,
      observed: 80,
      unit: '%',
      event_at: '2026-10-12T15:00:00Z',
      claimed_at: '2026-10-12T05:30:00Z',
    }),
    firing(4, {
      kind: 'rule',
      rule_id: RULES[0].id,
      title: RULES[0].name,
      severity: 'warning',
      place: 'home',
      metric: 'temperature',
      operator: 'lte',
      threshold: 0,
      observed: -1.5,
      unit: '°C',
      event_at: '2026-10-08T04:00:00Z',
      claimed_at: '2026-10-07T18:00:00Z',
    }),
  ],
  total: 4,
};

export function weatherAlertsScreenshotRoutes(): LandingProofRoute[] {
  return [
    { url: '**/api/v1/weather-alerts', json: WEATHER_ALERTS },
    { url: '**/api/v1/weather-alerts/history**', json: HISTORY },
  ];
}
