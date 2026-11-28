/**
 * How the Media section writes its times, durations and figures.
 *
 * Pure functions over the API's values. A broadcast's times are read on the
 * GUIDE's clock (its IANA zone), never the browser's: a French guide watched
 * from Montréal still says 21:10 for the film of the evening. Every figure is
 * written in the app's language (`lib/format`, `getIntlLocale`).
 */
import { formatDate, formatNumber } from '@/lib/format';
import { getIntlLocale, type Language } from '@/i18n/settings';

const MINUTE_MS = 60_000;

/** Whole minutes between two instants, on absolute time (a clock change counts true). */
export function minutesBetween(startIso: string, stopIso: string): number {
  return Math.max(0, Math.round((Date.parse(stopIso) - Date.parse(startIso)) / MINUTE_MS));
}

/** A duration split into hours and minutes, the minutes written on two digits. */
export function durationParts(totalMinutes: number): { hours: number; minutes: string } {
  const whole = Math.max(0, Math.round(totalMinutes));
  return { hours: Math.floor(whole / 60), minutes: String(whole % 60).padStart(2, '0') };
}

/** Whether a broadcast is on air at `nowMs` (its start included, its end excluded). */
export function isOnAir(startIso: string, stopIso: string, nowMs: number): boolean {
  return Date.parse(startIso) <= nowMs && nowMs < Date.parse(stopIso);
}

/**
 * How much of a broadcast has aired, as a whole percent; `null` when it is not on air.
 */
export function airedPercent(startIso: string, stopIso: string, nowMs: number): number | null {
  if (!isOnAir(startIso, stopIso, nowMs)) return null;
  const start = Date.parse(startIso);
  const length = Date.parse(stopIso) - start;
  return length > 0 ? Math.min(100, Math.floor(((nowMs - start) / length) * 100)) : null;
}

/** Whole minutes left before a broadcast ends (never below zero). */
export function minutesLeft(stopIso: string, nowMs: number): number {
  return Math.max(0, Math.ceil((Date.parse(stopIso) - nowMs) / MINUTE_MS));
}

/** A wall time on the guide's clock ("21:10", "9:10 PM"), in the app's language. */
export function guideTime(iso: string, lang: Language, zone: string | null): string {
  return formatDate(iso, lang, {
    hour: 'numeric',
    minute: '2-digit',
    ...(zone ? { timeZone: zone } : {}),
  });
}

/** Whether an instant is midnight on a clock (read in parts, never shown). */
function atMidnight(iso: string, zone: string | null): boolean {
  const parts = new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
    ...(zone ? { timeZone: zone } : {}),
  }).formatToParts(new Date(iso));
  const read = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find(part => part.type === type)?.value;
  return read('hour') === '00' && read('minute') === '00';
}

/**
 * Where a guide's days end, on its clock — « none before » reads it: the day alone when they end
 * at midnight (« ven. 4 déc. », never « ven. 4 déc. 00:00 »), else with its hour
 * (« sam. 6 déc. 05:00 »).
 */
export function guideUntil(iso: string, lang: Language, zone: string | null): string {
  const day: Intl.DateTimeFormatOptions = {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    ...(zone ? { timeZone: zone } : {}),
  };
  const hour: Intl.DateTimeFormatOptions = { hour: 'numeric', minute: '2-digit' };
  return formatDate(iso, lang, atMidnight(iso, zone) ? day : { ...day, ...hour });
}

function zoneOffset(zone: string, at: Date): string | null {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: zone,
      timeZoneName: 'longOffset',
    }).formatToParts(at);
    return parts.find(part => part.type === 'timeZoneName')?.value ?? null;
  } catch {
    // An unknown zone name: no comparison is possible, so the guide's zone is stated.
    return null;
  }
}

/**
 * Whether two zones read the same wall clock at an instant: the guide's zone then
 * needs no note (a reader in Brussels and a French guide share their hours).
 */
export function sameWallClock(guideZone: string, readerZone: string | null, at: Date): boolean {
  if (!readerZone) return false;
  const guide = zoneOffset(guideZone, at);
  return guide !== null && guide === zoneOffset(readerZone, at);
}

/** A zone's generic name in the app's language ("heure d’Europe centrale"). */
export function zoneName(zone: string, lang: Language, at: Date): string {
  try {
    const parts = new Intl.DateTimeFormat(getIntlLocale(lang), {
      timeZone: zone,
      timeZoneName: 'longGeneric',
    }).formatToParts(at);
    return parts.find(part => part.type === 'timeZoneName')?.value ?? zone;
  } catch {
    return zone;
  }
}

/** Noon UTC of an ISO date: the same calendar day in every zone a reader can be in. */
function calendarNoon(isoDate: string): string {
  return `${isoDate}T12:00:00Z`;
}

/** A day picker's label: the weekday, the day and the month ("ven. 27 nov."). */
export function dayLabel(isoDate: string, lang: Language): string {
  return formatDate(calendarNoon(isoDate), lang, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
}

/** A calendar date written in full ("27 novembre 2026"). */
export function longDate(isoDate: string, lang: Language): string {
  return formatDate(calendarNoon(isoDate), lang, { dateStyle: 'long', timeZone: 'UTC' });
}

/** A calendar date on a card, on one line ("27 nov. 2026", "Nov 27, 2026"). */
export function mediumDate(isoDate: string, lang: Language): string {
  return formatDate(calendarNoon(isoDate), lang, { dateStyle: 'medium', timeZone: 'UTC' });
}

/** A calendar date written short, for a week's bounds ("27 nov."). */
export function shortDate(isoDate: string, lang: Language): string {
  return formatDate(calendarNoon(isoDate), lang, {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
}

/** A rating out of ten with one decimal at most ("7,4"). */
export function ratingLabel(value: number, lang: Language): string {
  return formatNumber(Math.round(value * 10) / 10, lang);
}

/** A country's name in the app's language ("France"), its code when Intl has none. */
export function countryName(code: string, lang: Language): string {
  try {
    return new Intl.DisplayNames([getIntlLocale(lang)], { type: 'region' }).of(code) ?? code;
  } catch {
    return code;
  }
}

/**
 * A language's name in the app's language (« anglais »), or `null` when Intl knows none: a code
 * is never shown as if it were a name.
 */
export function namedLanguage(code: string, lang: Language): string | null {
  try {
    const names = new Intl.DisplayNames([getIntlLocale(lang)], {
      type: 'language',
      fallback: 'none',
    });
    return names.of(code) ?? null;
  } catch {
    return null;
  }
}

/** A language's name in the app's language ("anglais"), its code when Intl has none. */
export function languageName(code: string, lang: Language): string {
  return namedLanguage(code, lang) ?? code;
}
