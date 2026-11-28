import { describe, expect, it } from 'vitest';
import {
  airedPercent,
  countryName,
  dayLabel,
  durationParts,
  guideTime,
  guideUntil,
  isOnAir,
  languageName,
  longDate,
  mediumDate,
  minutesBetween,
  minutesLeft,
  ratingLabel,
  sameWallClock,
  shortDate,
  zoneName,
} from '../format';

const START = '2026-11-26T20:00:00Z';
const STOP = '2026-11-26T22:00:00Z';
const at = (iso: string) => Date.parse(iso);

describe('durations', () => {
  it('count absolute minutes, so the night the clocks go back lasts an hour more', () => {
    // 00:30 summer time to 03:30 winter time in Paris: three hours on the wall, four lived.
    expect(minutesBetween('2026-10-25T00:30:00+02:00', '2026-10-25T03:30:00+01:00')).toBe(240);
    expect(minutesBetween(STOP, START)).toBe(0);
  });

  it('split into hours and two-digit minutes', () => {
    expect(durationParts(65)).toEqual({ hours: 1, minutes: '05' });
    expect(durationParts(45)).toEqual({ hours: 0, minutes: '45' });
    expect(durationParts(-3)).toEqual({ hours: 0, minutes: '00' });
  });
});

describe('what is on air', () => {
  it('includes the start and excludes the end', () => {
    expect(isOnAir(START, STOP, at(START))).toBe(true);
    expect(isOnAir(START, STOP, at(STOP))).toBe(false);
    expect(isOnAir(START, STOP, at('2026-11-26T19:59:59Z'))).toBe(false);
  });

  it('says how much aired only while it airs', () => {
    expect(airedPercent(START, STOP, at('2026-11-26T21:00:00Z'))).toBe(50);
    expect(airedPercent(START, STOP, at('2026-11-26T20:01:00Z'))).toBe(0);
    expect(airedPercent(START, STOP, at(STOP))).toBeNull();
    expect(airedPercent(START, START, at(START))).toBeNull();
  });

  it('rounds the minutes left up, so the last seconds still read one minute', () => {
    expect(minutesLeft(STOP, at('2026-11-26T21:58:30Z'))).toBe(2);
    expect(minutesLeft(STOP, at('2026-11-26T23:00:00Z'))).toBe(0);
  });
});

describe('the guide clock', () => {
  it("reads a broadcast's time on the guide's zone, never the browser's", () => {
    expect(guideTime('2026-11-26T20:10:00Z', 'fr', 'Europe/Paris')).toBe('21:10');
    expect(guideTime('2026-11-26T20:10:00Z', 'fr', 'America/Toronto')).toBe('15:10');
    // English reads its own clock, without a leading zero.
    expect(guideTime('2026-11-26T20:10:00Z', 'en', 'Europe/Paris')).toMatch(/^9:10\sPM$/);
  });

  it('needs no note when the reader shares the guide’s wall clock', () => {
    const now = new Date('2026-11-26T12:00:00Z');
    expect(sameWallClock('Europe/Paris', 'Europe/Brussels', now)).toBe(true);
    expect(sameWallClock('Europe/Paris', 'America/Toronto', now)).toBe(false);
    expect(sameWallClock('Europe/Paris', null, now)).toBe(false);
    expect(sameWallClock('Europe/Paris', 'Not/AZone', now)).toBe(false);
  });

  it("names a zone in the app's language", () => {
    const now = new Date('2026-11-26T12:00:00Z');
    expect(zoneName('Europe/Paris', 'fr', now)).toMatch(/Europe centrale/);
    expect(zoneName('Europe/Paris', 'en', now)).toBe('Central European Time');
    expect(zoneName('Not/AZone', 'en', now)).toBe('Not/AZone');
  });
});

describe('calendar days', () => {
  it('keep their calendar day whatever the reader’s zone', () => {
    expect(dayLabel('2026-11-27', 'fr')).toBe('ven. 27 nov.');
    expect(dayLabel('2026-11-27', 'en')).toMatch(/Fri/);
    expect(dayLabel('2026-11-27', 'en')).toMatch(/Nov/);
    expect(longDate('2026-11-27', 'fr')).toBe('27 novembre 2026');
    expect(shortDate('2026-11-27', 'fr')).toBe('27 nov.');
    expect(mediumDate('2026-11-27', 'fr')).toBe('27 nov. 2026');
  });
});

describe('figures and names', () => {
  it('write a rating with one decimal at most, in the app’s language', () => {
    expect(ratingLabel(7.412, 'fr')).toBe('7,4');
    expect(ratingLabel(7.412, 'en')).toBe('7.4');
    expect(ratingLabel(7, 'en')).toBe('7');
  });

  it("name a country and a language in the app's language", () => {
    expect(countryName('DE', 'fr')).toBe('Allemagne');
    expect(countryName('CN', 'en')).toBe('China');
    expect(languageName('en', 'fr')).toBe('anglais');
  });
});

describe('where a guide s days end', () => {
  it('names the day alone when the coverage ends at midnight on the guide s clock', () => {
    // Midnight in Paris: « none before Friday », never « before Friday, 12:00 AM ».
    expect(guideUntil('2026-12-03T23:00:00Z', 'en', 'Europe/Paris')).toBe('Fri, Dec 4');
    expect(guideUntil('2026-12-03T23:00:00Z', 'fr', 'Europe/Paris')).toBe('ven. 4 déc.');
  });

  it('keeps the hour of a coverage ending at any other time', () => {
    expect(guideUntil('2026-12-04T04:00:00Z', 'en', 'Europe/Paris')).toBe('Fri, Dec 4, 5:00 AM');
  });
});
