/**
 * The weather alerts API (`/weather-alerts`, 2026-11-20): a person's thresholds on
 * their places' weather, the authorities' level they want to hear from, their
 * quiet hours, and what was notified.
 */

export type AlertMetric =
  | 'temperature'
  | 'precipitation_probability'
  | 'wind_speed'
  | 'wind_gust'
  | 'uv_index'
  | 'humidity'
  | 'thunderstorm_probability'
  | 'cloud_cover';

export type AlertOperator = 'gte' | 'lte';
export type AlertWindow = 'now' | 'next_24h';
export type AlertPlace = 'all' | 'position' | 'home';
export type AlertSeverity = 'info' | 'warning' | 'critical';
export type OfficialLevel = 'off' | 'minor' | 'moderate' | 'severe' | 'extreme';
export type PlaceAvailability = 'known' | 'unknown';

export interface WeatherAlertRule {
  id: string;
  name: string;
  metric: AlertMetric;
  operator: AlertOperator;
  threshold: number;
  window: AlertWindow;
  place: AlertPlace;
  severity: AlertSeverity;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

/** What a new rule carries (the server checks the threshold against its measure's bounds). */
export type WeatherAlertRuleInput = Pick<
  WeatherAlertRule,
  'name' | 'metric' | 'operator' | 'threshold' | 'window' | 'place' | 'severity' | 'enabled'
>;

export interface WeatherAlertPreferences {
  enabled: boolean;
  official_level: OfficialLevel;
  notify_start_hour: number;
  notify_end_hour: number;
}

export interface MetricSpec {
  metric: AlertMetric;
  /** The unit read (°C, %, km/h; empty for the UV index). */
  unit: string;
  minimum: number;
  maximum: number;
  step: number;
}

export interface AlertPreset {
  key: string;
  metric: AlertMetric;
  operator: AlertOperator;
  threshold: number;
  window: AlertWindow;
  severity: AlertSeverity;
}

export interface WeatherAlertsOverview {
  preferences: WeatherAlertPreferences;
  rules: WeatherAlertRule[];
  max_rules: number;
  /** How long a rule's name may be (the server's own bound). */
  name_max_length: number;
  metrics: MetricSpec[];
  presets: AlertPreset[];
  position: PlaceAvailability;
  home: PlaceAvailability;
}

export type FiringKind = 'rule' | 'official';
export type FiringStatus = 'claimed' | 'delivered' | 'failed';

export interface WeatherAlertFiring {
  id: string;
  kind: FiringKind;
  rule_id: string | null;
  title: string;
  /** A rule's severity, or the authority's level (`extreme`…`minor`, `unknown`). */
  severity: string;
  place: AlertPlace;
  metric: AlertMetric | null;
  operator: AlertOperator | null;
  threshold: number | null;
  observed: number | null;
  /** Unit published with the firing, when the API supports it. */
  unit?: string | null;
  event_at: string;
  status: FiringStatus;
  claimed_at: string;
}

export interface WeatherAlertFiringPage {
  items: WeatherAlertFiring[];
  total: number;
  as_of?: string;
}

export type PreviewPlaceState =
  | 'read'
  | 'not_requested'
  | 'not_covered'
  | 'incomplete'
  | 'no_place'
  | 'unavailable';

export interface PreviewTrigger {
  kind: FiringKind;
  rule_id: string | null;
  title: string;
  severity: string;
  place: AlertPlace;
  metric: AlertMetric | null;
  operator: AlertOperator | null;
  threshold: number | null;
  observed: number | null;
  event_at: string;
  quiet_hours_pass: boolean;
}

export interface WeatherAlertPreview {
  triggers: PreviewTrigger[];
  position: PreviewPlaceState;
  home: PreviewPlaceState;
}
