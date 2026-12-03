import { describe, expect, it } from 'vitest';
import {
  NEWS_MAGAZINE_QUERY,
  NEWS_MAGAZINE_WIDE_QUERY,
  newsEdition,
  newsLayoutDrawn,
  newsLayoutsOffered,
  newsMoment,
  newsPageSize,
  newsPageSizes,
} from '@/lib/news/presentation';

describe('the magazine is the desk’s', () => {
  it('is offered from 64rem only', () => {
    expect(NEWS_MAGAZINE_QUERY).toBe('(min-width: 64rem)');
    expect(newsLayoutsOffered(true)).toEqual(['list', 'cards', 'magazine']);
    expect(newsLayoutsOffered(false)).toEqual(['list', 'cards']);
  });

  it('draws the cards where it is not offered, whatever the device chose', () => {
    expect(newsLayoutDrawn('magazine', false)).toBe('cards');
    expect(newsLayoutDrawn('magazine', true)).toBe('magazine');
    expect(newsLayoutDrawn('list', false)).toBe('list');
    expect(newsLayoutDrawn('cards', true)).toBe('cards');
  });

  it('gains its fourth column from 98rem', () => {
    expect(NEWS_MAGAZINE_WIDE_QUERY).toBe('(min-width: 98rem)');
  });

  it('dates its edition in the account’s time zone, the day in words', () => {
    // 23:30 UTC on 1 December is half past midnight on the 2nd in Paris.
    expect(newsEdition('2026-12-01T23:30:00Z', 'fr', 'Europe/Paris')).toEqual({
      date: 'mercredi 2 décembre 2026',
      time: '00:30',
    });
    expect(newsEdition('2026-12-01T23:30:00Z', 'en', 'America/New_York')).toEqual({
      date: 'Tuesday, December 1, 2026',
      time: '06:30 PM',
    });
  });
});

describe('an article’s moment', () => {
  it('writes the hour first, then the date, in the account’s time zone', () => {
    const moment = newsMoment('2026-12-01T13:32:00Z', 'fr', 'Europe/Paris');
    expect(moment.time).toBe('14:32');
    expect(moment.date).toBe('1 déc. 2026');
  });

  it('moves the date with the zone when the hour crosses midnight', () => {
    const moment = newsMoment('2026-12-01T23:45:00Z', 'fr', 'Europe/Paris');
    expect(moment).toEqual({ time: '00:45', date: '2 déc. 2026' });
    expect(newsMoment('2026-12-01T23:45:00Z', 'en', 'America/New_York').date).toBe('Dec 1, 2026');
  });

  it('gives no hour to an article its publisher dated with a day only', () => {
    // A bare day is midnight UTC on the wire; in New York it would read as the day before.
    const moment = newsMoment('2026-12-01T00:00:00Z', 'en', 'America/New_York');
    expect(moment).toEqual({ time: null, date: 'Dec 1, 2026' });
  });
});

describe('a page’s length', () => {
  it('offers the declared sizes the server serves, smallest first', () => {
    expect(newsPageSizes(100)).toEqual([10, 20, 30, 50, 100]);
    expect(newsPageSizes(50)).toEqual([10, 20, 30, 50]);
    // A bound between two declared sizes offers those under it.
    expect(newsPageSizes(40)).toEqual([10, 20, 30]);
  });

  it('still offers the server’s own longest page when it is under every declared size', () => {
    expect(newsPageSizes(5)).toEqual([5]);
    expect(newsPageSize('30', 5)).toBe(5);
  });

  it('takes the device’s choice, or the longest size offered under it', () => {
    expect(newsPageSize('30', 100)).toBe(30);
    expect(newsPageSize('100', 100)).toBe(100);
    expect(newsPageSize('100', 50)).toBe(50);
    expect(newsPageSize('50', 40)).toBe(30);
  });
});
