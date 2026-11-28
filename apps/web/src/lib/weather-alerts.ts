/**
 * How an official weather alert's period and source are stated, wherever it is shown
 * (the dashboard card, the weather page).
 *
 * The instants arrive on the person's clock (`HH:MM` + the local date): the time
 * alone today, the weekday before it otherwise. A source becomes a link only
 * when it is a web address: the provider's value is third-party data.
 */
import { formatDate } from '@/lib/format';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import type { OfficialAlertItem, OfficialAlertSeverity } from '@/types/briefing';

/**
 * One ink per level: red, orange, yellow, sky — the authorities' ramp, not a category.
 * The inks are the `--lia-alert-*` tokens the chat cards read too (lia-components.css):
 * moderate is a yellow, never the amber that sat four degrees of hue from severe's orange.
 */
export const ALERT_SEVERITY_TONE: Readonly<Record<OfficialAlertSeverity, string>> = {
  EXTREME: 'border-destructive/50 bg-destructive/10 text-destructive',
  SEVERE: 'border-warning/50 bg-warning/10 text-warning',
  MODERATE:
    'border-[color:var(--lia-alert-moderate)]/50 bg-[color:var(--lia-alert-moderate)]/10 text-[color:var(--lia-alert-moderate)]',
  MINOR:
    'border-[color:var(--lia-alert-minor)]/40 bg-[color:var(--lia-alert-minor)]/10 text-[color:var(--lia-alert-minor)]',
  UNKNOWN: 'border-border bg-muted text-muted-foreground',
};

/** The level's ink alone, for a label beside its words. */
export const ALERT_SEVERITY_INK: Readonly<Record<OfficialAlertSeverity, string>> = {
  EXTREME: 'text-destructive',
  SEVERE: 'text-warning',
  MODERATE: 'text-[color:var(--lia-alert-moderate)]',
  MINOR: 'text-[color:var(--lia-alert-minor)]',
  UNKNOWN: 'text-muted-foreground',
};

/** 'HH:MM' on the day it falls on: the time alone today, the weekday before it otherwise. */
export function alertWhen(
  dateIso: string,
  time: string,
  todayIso: string | null,
  locale: Language
): string {
  if (dateIso === todayIso) return time;
  // 'YYYY-MM-DD' read at local midnight: the weekday of that calendar date.
  return `${formatDate(`${dateIso}T00:00`, locale, { weekday: 'short' })} ${time}`;
}

/** « until … » for an alert in force, « from … » for one announced; null with no end. */
export function alertPeriod(
  alert: OfficialAlertItem,
  todayIso: string | null,
  locale: Language,
  t: TextTranslator
): string | null {
  if (!alert.in_force) {
    const when = alertWhen(alert.starts_date_iso, alert.starts_local, todayIso, locale);
    return t('dashboard.briefing.cards.weather.official_alert_from', { when });
  }
  if (alert.ends_local === null || alert.ends_date_iso === null) return null;
  const when = alertWhen(alert.ends_date_iso, alert.ends_local, todayIso, locale);
  return t('dashboard.briefing.cards.weather.official_alert_until', { when });
}

/** Only a web address becomes a link: a provider value is third-party data. */
export function isWebAddress(value: string): boolean {
  return /^https?:\/\//i.test(value);
}
