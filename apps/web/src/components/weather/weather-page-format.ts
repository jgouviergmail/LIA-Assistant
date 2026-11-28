/**
 * How the weather page states its values: rounded, with their unit, and an
 * em dash for a value the provider did not give (never a guessed zero).
 */
import { formatDate, formatNumber } from '@/lib/format';
import type { Language } from '@/i18n/settings';

/** The dash a missing measure reads as. */
export const MISSING = '—';

export function degrees(value: number | null | undefined): string {
  return value === null || value === undefined ? MISSING : `${Math.round(value)}°`;
}

export function signedDegrees(value: number | null | undefined, locale: Language): string {
  if (value === null || value === undefined) return MISSING;
  const rounded = Math.round(value * 10) / 10;
  return `${rounded > 0 ? '+' : ''}${formatNumber(rounded, locale)}°`;
}

export function speed(value: number | null | undefined): string {
  return value === null || value === undefined ? MISSING : `${Math.round(value)} km/h`;
}

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? MISSING : `${Math.round(value)}%`;
}

export function millimetres(value: number | null | undefined, locale: Language): string {
  return value === null || value === undefined ? MISSING : `${formatNumber(value, locale)} mm`;
}

/** The WHO UV scale, as a code the locale names (`weather_page.uv.<level>`). */
export type UvLevel = 'low' | 'moderate' | 'high' | 'very_high' | 'extreme';

export function uvLevel(value: number | null | undefined): UvLevel | null {
  if (value === null || value === undefined) return null;
  if (value < 3) return 'low';
  if (value < 6) return 'moderate';
  if (value < 8) return 'high';
  if (value < 11) return 'very_high';
  return 'extreme';
}

/** The day after an ISO local date, as an ISO local date. */
function nextIsoDay(dateIso: string): string {
  const date = new Date(`${dateIso}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}

/** « today », « tomorrow », or the weekday and date — the key, or a formatted date. */
export function dayLabel(
  dateIso: string,
  todayIso: string,
  locale: Language
): { key: 'today' | 'tomorrow' } | { text: string } {
  if (dateIso === todayIso) return { key: 'today' };
  if (dateIso === nextIsoDay(todayIso)) return { key: 'tomorrow' };
  return {
    text: formatDate(`${dateIso}T00:00`, locale, {
      weekday: 'long',
      day: 'numeric',
      month: 'short',
    }),
  };
}
