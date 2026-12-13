/**
 * The lifetimes' pure readers (ADR-415): an instant written without ever throwing,
 * and the answers the screen reads through their schemas.
 */

import { describe, expect, it } from 'vitest';

import { forgottenMemoriesSchema, memoryLifetimesSchema, writtenInstant } from '../lifetimes';

describe('writtenInstant', () => {
  const DAY: Intl.DateTimeFormatOptions = { dateStyle: 'medium', timeZone: 'UTC' };

  it('writes an instant in the language of the app', () => {
    expect(writtenInstant('2027-04-07T15:00:00Z', 'en', DAY)).toBe('Apr 7, 2027');
    expect(writtenInstant('2027-04-07T15:00:00Z', 'fr', DAY)).toBe('7 avr. 2027');
  });

  it('shows a value that is no date as it came, and never throws', () => {
    expect(writtenInstant('soon', 'en', DAY)).toBe('soon');
    expect(writtenInstant('', 'en', DAY)).toBe('');
  });
});

describe('the answers the screen reads', () => {
  /** As `GET /memories/settings` sends it (`MemorySettingsResponse`). */
  const settings = {
    passing_retention_days: 180,
    passing_retention_days_min: 1,
    passing_retention_days_max: 36500,
    forgotten_retention_days: 90,
    directives: { count: 0, total_chars: 0, max_chars: 12000, read_whole: true },
  };

  it('reads the settings the API sends, and a field added later is no refusal', () => {
    expect(memoryLifetimesSchema.safeParse(settings).success).toBe(true);
    expect(memoryLifetimesSchema.safeParse({ ...settings, added_later: 1 }).success).toBe(true);
  });

  it('refuses settings whose count is not a whole number', () => {
    expect(
      memoryLifetimesSchema.safeParse({ ...settings, passing_retention_days: 12.5 }).success
    ).toBe(false);
    expect(
      memoryLifetimesSchema.safeParse({ ...settings, passing_retention_days: '180' }).success
    ).toBe(false);
  });

  it('reads a trail whose category this bundle does not know', () => {
    const page = {
      items: [
        {
          id: 'f1',
          content: 'A fact',
          category: 'a-category-added-later',
          forgotten_at: '2026-12-08T03:00:00Z',
          restorable_until: '2027-03-08T03:00:00Z',
        },
      ],
      total: 1,
    };
    expect(forgottenMemoriesSchema.safeParse(page).success).toBe(true);
  });
});
