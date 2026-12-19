/**
 * Utilities for internationalized number, date, and phone formatting.
 * Uses Intl.NumberFormat, Intl.DateTimeFormat, and libphonenumber-js.
 */

import { type Language, fallbackLng, getIntlLocale, languageOf } from '@/i18n/settings';
import { parsePhoneNumber, isValidPhoneNumber, CountryCode } from 'libphonenumber-js';

/**
 * Format a number with locale-appropriate separators.
 *
 * @param value Number to format
 * @param locale Language code for formatting (default: 'fr')
 * @param fractionDigits Decimals always written (`41,9`, `6,0`); omitted, the
 *   number's own, up to three
 * @returns Formatted string (e.g., "1 234 567" for fr, "1,234,567" for en)
 *
 * @example
 * formatNumber(1234567) // "1 234 567" (French)
 * formatNumber(1234567, 'en') // "1,234,567" (English)
 * formatNumber(150) // "150"
 * formatNumber(41.9, 'fr', 1) // "41,9"
 */
export function formatNumber(
  value: number,
  locale: Language = fallbackLng,
  fractionDigits?: number
): string {
  const formatted = new Intl.NumberFormat(getIntlLocale(locale), {
    useGrouping: true,
    ...(fractionDigits === undefined
      ? {}
      : { minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits }),
  }).format(value);
  // Replace narrow no-break space (U+202F) and no-break space (U+00A0) with regular space
  // for consistent display across all environments
  return formatted.replace(/[\u202F\u00A0]/g, ' ');
}

/**
 * Join words as the app's language joins a list: « E-mails, Météo et Télé », « 邮件、天气和电视 ».
 *
 * @param items Words already in the app's language
 * @param locale Language of the app
 * @param type `conjunction` (« and », default) or `disjunction` (« or »)
 * @returns The list, or the words joined by commas where the engine has no list format
 */
export function formatList(
  items: readonly string[],
  locale: Language,
  type: 'conjunction' | 'disjunction' = 'conjunction'
): string {
  try {
    return new Intl.ListFormat(getIntlLocale(locale), { style: 'long', type }).format(items);
  } catch {
    return items.join(', ');
  }
}

/**
 * Format a share (0 to 1) as a percent in the app's language, whole by default.
 *
 * @param share Share to format, 0.856 for 86 %
 * @param locale Language of the app
 * @param fractionDigits The most decimals shown (0: a whole percent)
 * @returns Formatted string (e.g., "86 %" for fr, "86%" for en)
 */
export function formatPercent(
  share: number,
  locale: Language = fallbackLng,
  fractionDigits = 0
): string {
  const formatted = new Intl.NumberFormat(getIntlLocale(locale), {
    style: 'percent',
    maximumFractionDigits: fractionDigits,
  }).format(share);
  return formatted.replace(/[\u202F\u00A0]/g, ' ');
}

/**
 * Format an amount in euros with locale-appropriate formatting.
 *
 * @param value Amount in euros
 * @param decimals Number of decimal places (default: 2)
 * @param locale Language code for formatting (default: 'fr')
 * @returns Formatted string (e.g., "2,45 €" for fr, "€2.45" for en)
 *
 * @example
 * formatEuro(2.45) // "2,45 €" (French, default 2 decimals)
 * formatEuro(0.0042, 4) // "0,0042 €" (French)
 * formatEuro(2.45, 2, 'en') // "€2.45" (English)
 */
export function formatEuro(
  value: number,
  decimals: number = 2,
  locale: Language = fallbackLng
): string {
  const formatted = new Intl.NumberFormat(getIntlLocale(locale), {
    style: 'currency',
    currency: 'EUR',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
  // Replace narrow no-break space (U+202F) and no-break space (U+00A0) with regular space
  // for consistent display across all environments
  return formatted.replace(/[\u202F\u00A0]/g, ' ');
}

/** Below this a count is written whole; from it on, compactly. */
const COMPACT_FROM = 100_000;

/**
 * A count in the reader's language, short once it is large.
 *
 * Below a hundred thousand the count is written whole (`formatNumber`); from
 * there on in the language's own compact words (« 120K », « 1,2 M »,
 * « 1,2 Mio. », « 15亿 »), one decimal at most. It replaces the hand-written
 * « 1.2M » that spoke English to every reader.
 *
 * @param value The count.
 * @param lng The reader's language (an app code or a regional tag).
 * @returns The count as the reader reads it.
 */
export function formatCompactNumber(value: number, lng: string): string {
  const language = languageOf(lng);
  if (Math.abs(value) < COMPACT_FROM) return formatNumber(value, language);
  return new Intl.NumberFormat(getIntlLocale(language), {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value);
}

const KIBIBYTE = 1024;

/** The units a size climbs through, in the binary steps every stored size was read in. */
const SIZE_UNITS = [
  { unit: 'gigabyte', bytes: KIBIBYTE ** 3 },
  { unit: 'megabyte', bytes: KIBIBYTE ** 2 },
  { unit: 'kilobyte', bytes: KIBIBYTE },
] as const;

/**
 * A size in the reader's language and units — the web app's ONE size door.
 *
 * Three formatters used to disagree (« 350 KB », « 350.0 KB », « 350 kB ») and two
 * of them spoke English to every reader. Units are the language's own (« ko » and
 * « Mo » in French), one decimal under ten units and whole numbers above (about
 * three significant digits, never a trailing « ,0 »), bytes written out with the
 * language's plural (« 1 byte », « 512 octets »). Unlike the module's number and
 * euro formatters, the spaces stay NO-BREAK: a size is never split across two lines
 * between its number and its unit.
 *
 * @param bytes Size in bytes.
 * @param lng The reader's language (an app code or a regional tag; anything else
 *   reads as the default language).
 * @returns The size as the reader reads it.
 *
 * @example
 * formatFileSize(412_000, 'fr') // "402 ko"
 * formatFileSize(1536, 'en') // "1.5 kB"
 * formatFileSize(512, 'en') // "512 bytes"
 */
export function formatFileSize(bytes: number, lng: string): string {
  const locale = getIntlLocale(languageOf(lng));
  const step = SIZE_UNITS.find(candidate => bytes >= candidate.bytes);
  const formatted = step
    ? new Intl.NumberFormat(locale, {
        style: 'unit',
        unit: step.unit,
        unitDisplay: 'short',
        maximumFractionDigits: bytes / step.bytes < 10 ? 1 : 0,
      }).format(bytes / step.bytes)
    : new Intl.NumberFormat(locale, { style: 'unit', unit: 'byte', unitDisplay: 'long' }).format(
        bytes
      );
  return formatted.replace(/ /g, ' ');
}

/**
 * Format a date with locale-appropriate formatting.
 *
 * @param date Date to format (Date object, ISO string, or timestamp)
 * @param locale Language code for formatting (default: 'fr')
 * @param options Intl.DateTimeFormat options (optional)
 * @returns Formatted date string
 *
 * @example
 * formatDate(new Date()) // "24/10/2025" (French)
 * formatDate(new Date(), 'en') // "10/24/2025" (English)
 * formatDate(new Date(), 'fr', { dateStyle: 'long' }) // "24 octobre 2025"
 */
export function formatDate(
  date: Date | string,
  locale: Language = fallbackLng,
  options?: Intl.DateTimeFormatOptions
): string {
  return new Intl.DateTimeFormat(getIntlLocale(locale), options).format(new Date(date));
}

/**
 * Get billing cycle start and end dates formatted for display.
 *
 * @param cycleStartDate Start date of the billing cycle
 * @param locale Language code for formatting (default: 'fr')
 * @returns Object with formatted start and end dates, or null if no date
 *
 * @example
 * getCycleDates(new Date('2025-10-15')) // { start: "15/10", end: "15/11" }
 * getCycleDates(new Date('2025-10-15'), 'en') // { start: "10/15", end: "11/15" }
 */
export function getCycleDates(
  cycleStartDate: Date | string | null | undefined,
  locale: Language = fallbackLng
): { start: string; end: string } | null {
  if (!cycleStartDate) return null;

  const start = new Date(cycleStartDate);
  const end = new Date(start);
  end.setMonth(end.getMonth() + 1);

  const options: Intl.DateTimeFormatOptions = {
    day: '2-digit',
    month: '2-digit',
  };

  return {
    start: formatDate(start, locale, options),
    end: formatDate(end, locale, options),
  };
}

/**
 * Format a billing cycle period with locale-appropriate formatting.
 * @deprecated Use getCycleDates with i18n translation instead
 */
export function formatCycleDates(
  cycleStartDate: Date | string | null | undefined,
  locale: Language = fallbackLng
): string {
  const dates = getCycleDates(cycleStartDate, locale);
  if (!dates) return '-';
  return `${dates.start} - ${dates.end}`;
}

/**
 * Format a phone number according to its country conventions.
 *
 * @param phone Phone number string (can include country code or not)
 * @param defaultCountry Default country if not detectable (default: 'FR')
 * @returns Formatted phone number or original string if not valid
 *
 * @example
 * formatPhone("+33612345678") // "06.12.34.56.78"
 * formatPhone("0612345678") // "06.12.34.56.78" (assumes FR)
 * formatPhone("+14155551234") // "(415) 555-1234"
 * formatPhone("+447911123456") // "07911 123456"
 */
export function formatPhone(phone: string, defaultCountry: CountryCode = 'FR'): string {
  if (!phone || typeof phone !== 'string') return phone;

  // Clean the input
  const cleaned = phone.trim();
  if (!cleaned) return phone;

  try {
    // Try to parse with default country
    if (!isValidPhoneNumber(cleaned, defaultCountry)) {
      // Try without default country (for numbers with +)
      if (!cleaned.startsWith('+') || !isValidPhoneNumber(cleaned)) {
        return phone; // Return original if not valid
      }
    }

    const parsed = parsePhoneNumber(cleaned, defaultCountry);
    if (!parsed) return phone;

    const country = parsed.country;

    // French format: 06.12.34.56.78
    if (country === 'FR') {
      const national = parsed.formatNational(); // "06 12 34 56 78"
      return national.replace(/\s/g, '.');
    }

    // For other countries, use their national format
    return parsed.formatNational();
  } catch {
    return phone; // Return original on error
  }
}

/**
 * Process a text string and format all phone numbers found.
 * Detects patterns like +33..., 06..., +1..., etc.
 *
 * @param text Text containing phone numbers
 * @param defaultCountry Default country for numbers without country code
 * @returns Text with formatted phone numbers
 */
export function formatPhonesInText(text: string, defaultCountry: CountryCode = 'FR'): string {
  if (!text || typeof text !== 'string') return text;

  // Regex to match phone number patterns:
  // - International: +XX followed by digits/spaces/dashes
  // - French mobile: 06/07 followed by 8 digits
  // - French landline: 01-05/09 followed by 8 digits
  const phoneRegex =
    /(\+\d{1,3}[\s.-]?\d{1,4}[\s.-]?\d{1,4}[\s.-]?\d{1,4}[\s.-]?\d{0,4})|(\b0[1-9][\s.-]?\d{2}[\s.-]?\d{2}[\s.-]?\d{2}[\s.-]?\d{2}\b)/g;

  return text.replace(phoneRegex, match => {
    const formatted = formatPhone(match, defaultCountry);
    return formatted;
  });
}
