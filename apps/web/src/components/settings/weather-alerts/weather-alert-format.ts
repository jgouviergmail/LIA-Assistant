/**
 * How the weather alerts settings write a value, a comparison and a rule.
 *
 * Numbers in the APP's language (`formatNumber`); a unit after a space when it is
 * a word (km/h), glued when it is a symbol (°C, %); the UV index has none.
 */
import { formatNumber } from '@/lib/format';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import type {
  AlertMetric,
  AlertOperator,
  MetricSpec,
  WeatherAlertRule,
} from '@/types/weather-alerts';

const COMPARISON: Readonly<Record<AlertOperator, string>> = { gte: '≥', lte: '≤' };

/** The unit a measure is read in, from the server's published bounds. */
export function unitOf(metrics: readonly MetricSpec[], metric: AlertMetric): string {
  return metrics.find(spec => spec.metric === metric)?.unit ?? '';
}

/** A value and its unit (« 2°C », « 45 km/h », « 6 » for the UV index). */
export function formatMeasure(value: number, unit: string, locale: Language): string {
  const number = formatNumber(value, locale);
  if (!unit) return number;
  return unit === 'km/h' ? `${number} ${unit}` : `${number}${unit}`;
}

/** « ≥ » or « ≤ ». */
export function comparisonOf(operator: AlertOperator): string {
  return COMPARISON[operator];
}

/** A rule as one line: « Température ≤ 2°C · dans les 24 h · partout ». */
export function ruleSummary(
  rule: Pick<WeatherAlertRule, 'metric' | 'operator' | 'threshold' | 'window' | 'place'>,
  metrics: readonly MetricSpec[],
  locale: Language,
  t: TextTranslator
): string {
  return t('settings.weather_alerts.rule_summary', {
    metric: t(`settings.weather_alerts.metric.${rule.metric}`),
    comparison: comparisonOf(rule.operator),
    threshold: formatMeasure(rule.threshold, unitOf(metrics, rule.metric), locale),
    window: t(`settings.weather_alerts.window.${rule.window}`),
    place: t(`settings.weather_alerts.place.${rule.place}`),
  });
}
