/**
 * The feed's instants and days on the person's wall (ADR-422): « today », « tomorrow », a date, an
 * hour — written in the application's language, read in the person's zone.
 *
 * A zone the browser does not know reads as the browser's own (as `dayIn` does): a heading or a
 * fact never takes the page down.
 */
import type { TFunction } from 'i18next';

import { formatDate } from '@/lib/format';
import { dayIn } from '@/lib/workbench/tasks';
import type { Language } from '@/i18n/settings';

/** What every wording of the feed reads: the language, the zone, the present. */
export interface WhenContext {
  t: TFunction;
  language: Language;
  zone: string | undefined;
  now: Date;
}

/**
 * @param value - An instant, or a `YYYY-MM-DD` day (formatted as noon UTC: no zone moves it).
 * @param ctx - The wording context.
 * @param options - The parts to write.
 * @returns The value written in the application's language.
 */
export function formatIn(
  value: string,
  ctx: Pick<WhenContext, 'language' | 'zone'>,
  options: Intl.DateTimeFormatOptions
): string {
  const day = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const instant = day ? `${value}T12:00:00Z` : value;
  const zone = day ? 'UTC' : ctx.zone;
  try {
    return formatDate(instant, ctx.language, { ...options, timeZone: zone });
  } catch {
    // An unknown zone (RangeError): the browser's own wall.
    return formatDate(instant, ctx.language, options);
  }
}

/** The calendar day `offset` days from a `YYYY-MM-DD` day. */
export function shiftDay(day: string, offset: number): string {
  const [year, month, date] = day.split('-').map(Number);
  return new Date(Date.UTC(year, month - 1, date + offset)).toISOString().slice(0, 10);
}

/**
 * @param value - An instant, or a `YYYY-MM-DD` day.
 * @param ctx - The wording context.
 * @returns « yesterday », « today », « tomorrow », else the date (`lun. 15 déc.`).
 */
export function dayWord(value: string, ctx: WhenContext): string {
  const day = /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : dayIn(ctx.zone, new Date(value));
  const today = dayIn(ctx.zone, ctx.now);
  if (day === today) return ctx.t('feed.when.today');
  if (day === shiftDay(today, 1)) return ctx.t('feed.when.tomorrow');
  if (day === shiftDay(today, -1)) return ctx.t('feed.when.yesterday');
  return formatIn(day, ctx, { weekday: 'short', day: 'numeric', month: 'short' });
}

/** @returns The instant's hour on the person's wall (`14:30`). */
export function hourOf(iso: string, ctx: Pick<WhenContext, 'language' | 'zone'>): string {
  return formatIn(iso, ctx, { hour: '2-digit', minute: '2-digit' });
}

/** @returns « today at 14:30 », « tomorrow at 9:00 », « Mon 15 Dec at 9:00 ». */
export function dayAndHour(iso: string, ctx: WhenContext): string {
  return ctx.t('feed.when.day_at', { day: dayWord(iso, ctx), hour: hourOf(iso, ctx) });
}
