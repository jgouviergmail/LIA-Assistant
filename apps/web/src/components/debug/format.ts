/**
 * The panel's figures in the APP's language: one door for durations, euros and counts,
 * so a duration reads « 1,25 s » on every view (card, comparison, event, native call).
 */
import { formatEuro, formatNumber } from '@/lib/format';
import { getIntlLocale, languageOf } from '@/i18n/settings';

const SPACES = /[  ]/g;
/** Below one millionth of a euro, six decimals would print a positive charge as zero. */
const SUB_MICRO_EUR = 0.000001;

function decimal(value: number, lng: string, digits: number): string {
  return new Intl.NumberFormat(getIntlLocale(languageOf(lng)), {
    maximumFractionDigits: digits,
  })
    .format(value)
    .replace(SPACES, ' ');
}

/** A measured duration: « 2,4 ms », « 380 ms », « 1,25 s », « 2 min 05 s ». */
export function formatDuration(milliseconds: number, lng: string): string {
  if (milliseconds < 10) return `${decimal(milliseconds, lng, 1)} ms`;
  // Each unit is chosen on the ROUNDED figure: 999.6 ms is « 1 s », 119.6 s « 2 min 00 s ».
  const whole = Math.round(milliseconds);
  if (whole < 1000) return `${decimal(whole, lng, 0)} ms`;
  const centiseconds = Math.round(milliseconds / 10);
  if (centiseconds < 6000) return `${decimal(centiseconds / 100, lng, 2)} s`;
  const seconds = Math.round(milliseconds / 1000);
  const minutes = Math.floor(seconds / 60);
  return `${decimal(minutes, lng, 0)} min ${String(seconds % 60).padStart(2, '0')} s`;
}

/** A charge in euros, six decimals; a tiny positive one keeps its significant digits. */
export function formatCost(eur: number, lng: string): string {
  if (eur > 0 && eur < SUB_MICRO_EUR)
    return new Intl.NumberFormat(getIntlLocale(languageOf(lng)), {
      style: 'currency',
      currency: 'EUR',
      maximumSignificantDigits: 3,
    })
      .format(eur)
      .replace(SPACES, ' ');
  return formatEuro(eur, 6, languageOf(lng));
}

/** A cost in US dollars (a plan's estimate) as the reader writes that currency. */
export function formatUsd(usd: number, lng: string): string {
  return new Intl.NumberFormat(getIntlLocale(languageOf(lng)), {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 6,
  })
    .format(usd)
    .replace(SPACES, ' ');
}

/** A count or a token figure. */
export function formatCount(value: number, lng: string): string {
  return formatNumber(value, languageOf(lng));
}

/** A plain decimal (a confidence, a score, a temperature) with at most ``digits`` decimals. */
export function formatDecimal(value: number, lng: string, digits = 4): string {
  return decimal(value, lng, digits);
}

/** A share (0 to 1) as a percent with two decimals: « 93,47 % ». */
export function formatShare(value: number, lng: string): string {
  return new Intl.NumberFormat(getIntlLocale(languageOf(lng)), {
    style: 'percent',
    maximumFractionDigits: 2,
  })
    .format(value)
    .replace(SPACES, ' ');
}
