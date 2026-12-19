/**
 * Unit tests for the i18n number / currency / date / phone formatters.
 *
 * These wrap Intl and libphonenumber-js. Assertions normalize on the French
 * default locale (the project's primary audience) and pin the space-normalized
 * output (U+202F / U+00A0 → regular space) the module guarantees. Dates are
 * built with local-time component constructors so the assertions are timezone
 * independent.
 *
 * NOTE: `formatEuro`'s default `decimals` is 2 (its JSDoc still says 4 — a stale
 * doc, tracked separately); these tests assert the ACTUAL runtime behavior.
 */
import { describe, expect, it } from 'vitest';

import { fallbackLng } from '@/i18n/settings';
import {
  formatCompactNumber,
  formatCycleDates,
  formatDate,
  formatEuro,
  formatFileSize,
  formatList,
  formatNumber,
  formatPercent,
  formatPhone,
  formatPhonesInText,
  getCycleDates,
} from '../format';

describe('formatNumber', () => {
  it('groups thousands with the locale separator (spaces normalized for fr)', () => {
    expect(formatNumber(1234567)).toBe('1 234 567');
    expect(formatNumber(1234567, 'en')).toBe('1,234,567');
    expect(formatNumber(150)).toBe('150');
  });

  it('writes the decimals it is asked for, always, with the language separator', () => {
    expect(formatNumber(41.9, 'fr', 1)).toBe('41,9');
    expect(formatNumber(41.9, 'en', 1)).toBe('41.9');
    expect(formatNumber(41.94, 'de', 1)).toBe('41,9');
    expect(formatNumber(6, 'fr', 1)).toBe('6,0');
    expect(formatNumber(1234.56, 'fr', 1)).toBe('1 234,6');
  });
});

describe('formatPercent', () => {
  it('writes a share as a whole percent in the app language', () => {
    expect(formatPercent(0.856, 'en')).toBe('86%');
    expect(formatPercent(0.856, 'fr')).toBe('86 %');
    expect(formatPercent(1, 'de')).toBe('100 %');
  });

  it('shows the decimals it is asked for, in the app language', () => {
    expect(formatPercent(0.013, 'fr', 1)).toBe('1,3 %');
    expect(formatPercent(0.013, 'en', 1)).toBe('1.3%');
    expect(formatPercent(0.4, 'fr', 1)).toBe('40 %');
  });
});

describe('formatEuro', () => {
  it('defaults to 2 decimals (fr: symbol after)', () => {
    expect(formatEuro(0.0042)).toBe('0,00 €');
    expect(formatEuro(2.45, 2)).toBe('2,45 €');
  });

  it('honors an explicit decimals count', () => {
    expect(formatEuro(0.0042, 4)).toBe('0,0042 €');
  });

  it('places the symbol before the amount for en', () => {
    expect(formatEuro(2.45, 2, 'en')).toBe('€2.45');
  });
});

describe('formatCompactNumber — a large count, short, in the reader’s language', () => {
  const plain = (text: string) => text.replace(/[  ]/g, ' ');

  it('writes a count below a hundred thousand whole, grouped as the language groups', () => {
    expect(formatCompactNumber(1234, 'fr')).toBe('1 234');
    expect(formatCompactNumber(99_999, 'en')).toBe('99,999');
  });

  it('shortens a larger one with the language’s own words', () => {
    expect(formatCompactNumber(120_000, 'en')).toBe('120K');
    expect(formatCompactNumber(1_234_567, 'en')).toBe('1.2M');
    expect(plain(formatCompactNumber(1_234_567, 'fr'))).toBe('1,2 M');
    expect(plain(formatCompactNumber(1_234_567, 'de'))).toBe('1,2 Mio.');
    expect(formatCompactNumber(1_500_000_000, 'zh')).toBe('15亿');
  });
});

describe('formatFileSize — the one size door, in the reader’s language', () => {
  /** The value as read, the no-break spaces seen as spaces. */
  const plain = (text: string) => text.replace(/[  ]/g, ' ');

  it('speaks the reader’s language and units', () => {
    expect(plain(formatFileSize(412_000, 'fr'))).toBe('402 ko');
    expect(plain(formatFileSize(412_000, 'en'))).toBe('402 kB');
    expect(plain(formatFileSize(2_411_725, 'fr'))).toBe('2,3 Mo');
    expect(plain(formatFileSize(2_411_725, 'de'))).toBe('2,3 MB');
    expect(plain(formatFileSize(2_411_725, 'es'))).toBe('2,3 MB');
    expect(plain(formatFileSize(2_411_725, 'it'))).toBe('2,3 MB');
    expect(plain(formatFileSize(2_411_725, 'zh'))).toBe('2.3 MB');
  });

  it('keeps one decimal under ten units, whole numbers above, never a trailing zero', () => {
    expect(plain(formatFileSize(1536, 'en'))).toBe('1.5 kB');
    expect(plain(formatFileSize(10 * 1024, 'en'))).toBe('10 kB');
    expect(plain(formatFileSize(2_621_440, 'en'))).toBe('2.5 MB');
    expect(plain(formatFileSize(3 * 1024 ** 2, 'en'))).toBe('3 MB');
    expect(plain(formatFileSize(1.5 * 1024 ** 3, 'en'))).toBe('1.5 GB');
  });

  it('writes bytes out, singular and plural as each language says', () => {
    expect(plain(formatFileSize(512, 'en'))).toBe('512 bytes');
    expect(plain(formatFileSize(1, 'en'))).toBe('1 byte');
    expect(plain(formatFileSize(0, 'fr'))).toBe('0 octet');
    expect(plain(formatFileSize(1023, 'fr'))).toBe('1 023 octets');
  });

  it('never lets a line part a number from its unit, in any language', () => {
    for (const lng of ['en', 'fr', 'de', 'es', 'it', 'zh']) {
      for (const bytes of [512, 1_436_000, 2_411_725]) {
        expect(formatFileSize(bytes, lng)).not.toContain(' ');
      }
    }
  });

  it('reads a regional tag as its language, anything else as the default one', () => {
    expect(formatFileSize(1536, 'fr-FR')).toBe(formatFileSize(1536, 'fr'));
    expect(formatFileSize(1536, 'cimode')).toBe(formatFileSize(1536, fallbackLng));
  });
});

describe('formatDate', () => {
  it('formats with the locale short date by default', () => {
    expect(formatDate(new Date(2025, 9, 24))).toBe('24/10/2025');
    expect(formatDate(new Date(2025, 9, 24), 'en')).toBe('10/24/2025');
  });

  it('honors explicit Intl options', () => {
    expect(formatDate(new Date(2025, 9, 24), 'fr', { dateStyle: 'long' })).toContain('octobre');
  });

  it('accepts an ISO string', () => {
    expect(formatDate('2025-10-24T10:00:00.000Z', 'fr', { year: 'numeric' })).toBe('2025');
  });
});

describe('getCycleDates / formatCycleDates', () => {
  it('returns start and one-month-later end (day/month, 2-digit)', () => {
    expect(getCycleDates(new Date(2025, 9, 15))).toEqual({ start: '15/10', end: '15/11' });
    expect(getCycleDates(new Date(2025, 9, 15), 'en')).toEqual({ start: '10/15', end: '11/15' });
  });

  it('returns null for no date', () => {
    expect(getCycleDates(null)).toBeNull();
    expect(getCycleDates(undefined)).toBeNull();
  });

  it('formatCycleDates joins with a dash or returns "-"', () => {
    expect(formatCycleDates(new Date(2025, 9, 15))).toBe('15/10 - 15/11');
    expect(formatCycleDates(null)).toBe('-');
  });
});

describe('formatPhone', () => {
  it('formats a French number with dot separators', () => {
    expect(formatPhone('+33612345678')).toBe('06.12.34.56.78');
    expect(formatPhone('0612345678')).toBe('06.12.34.56.78');
  });

  it('uses the national format for other countries', () => {
    expect(formatPhone('+14155551234')).toContain('(415)');
  });

  it('returns the original input when not a valid number', () => {
    expect(formatPhone('notaphone')).toBe('notaphone');
    expect(formatPhone('')).toBe('');
    expect(formatPhone('   ')).toBe('   ');
    expect(formatPhone(null as unknown as string)).toBeNull();
  });
});

describe('formatPhonesInText', () => {
  it('rewrites phone numbers embedded in free text', () => {
    expect(formatPhonesInText('Call 0612345678 please')).toContain('06.12.34.56.78');
  });

  it('returns non-string / empty input unchanged', () => {
    expect(formatPhonesInText('')).toBe('');
    expect(formatPhonesInText(null as unknown as string)).toBeNull();
  });
});

describe('formatList — words joined as the app’s language joins them', () => {
  it('joins with the language’s own words and signs, never a bare comma', () => {
    expect(formatList(['E-mails', 'Météo', 'Télé'], 'fr')).toBe('E-mails, Météo et Télé');
    expect(formatList(['Emails', 'Weather', 'TV'], 'en')).toBe('Emails, Weather, and TV');
    expect(formatList(['邮件', '天气', '电视'], 'zh')).toBe('邮件、天气和电视');
    expect(formatList(['TV', 'Cinema'], 'en', 'disjunction')).toBe('TV or Cinema');
  });
});
