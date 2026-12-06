/**
 * How the News feed is drawn, and how an article's moment is written.
 *
 * The layout is the DEVICE's choice (`useDeviceChoice`): rows on a phone, a magazine on a
 * desk, for the same account. The magazine is offered on a wide screen only (owner,
 * 2026-12-03): a front page is composed across a sheet, never squeezed into a phone's column.
 * An article's moment is its hour first, then its date (owner, 2026-12-01), in the account's
 * time zone; a publisher that dated an article without an hour (a bare day reads as midnight
 * UTC) is given none.
 */

import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';

export const NEWS_LAYOUTS = ['list', 'cards', 'magazine'] as const;
export type NewsLayout = (typeof NEWS_LAYOUTS)[number];
export const NEWS_LAYOUT_KEY = 'lia_news_layout';
export const NEWS_LAYOUT_DEFAULT: NewsLayout = 'cards';

/**
 * From this width the device may choose the magazine. Below it, a device that chose it draws
 * the default layout, and its choice is kept: a wider window draws the magazine again.
 */
export const NEWS_MAGAZINE_QUERY = '(min-width: 64rem)';
/**
 * From this width the magazine's sheet holds four columns instead of three: a wider sheet
 * gains a column rather than enlarging pictures the proxy serves at 960 px at most. Measured
 * 2026-12-03 without a scrollbar: on three columns the lead is 945 px wide at 1 567 px, and
 * would pass 960 px from about 1 590 px.
 */
export const NEWS_MAGAZINE_WIDE_QUERY = '(min-width: 98rem)';

/**
 * Below Tailwind's `sm` (40rem): a phone, where a list's row is its words alone — no picture, its
 * acts in the article's page (owner, 2026-12-05). Asked as a maximum, so that a screen nobody
 * measured (the server's first render, a test) draws the full row.
 */
export const NEWS_PHONE_QUERY = '(max-width: 39.99rem)';

/** The layouts a screen offers: the magazine on a wide one only. */
export function newsLayoutsOffered(wide: boolean): readonly NewsLayout[] {
  return wide ? NEWS_LAYOUTS : NEWS_LAYOUTS.filter(layout => layout !== 'magazine');
}

/** The layout drawn: the device's choice, or the default where the screen does not offer it. */
export function newsLayoutDrawn(chosen: NewsLayout, wide: boolean): NewsLayout {
  return newsLayoutsOffered(wide).includes(chosen) ? chosen : NEWS_LAYOUT_DEFAULT;
}

/**
 * How many articles a page holds: the device's choice too, made on the page itself (owner,
 * 2026-12-02). A device choice is kept as text; the server publishes the longest page it
 * serves (`NewsLimits.page_size`) and no size beyond it is offered or asked.
 */
export const NEWS_PAGE_SIZES = ['10', '20', '30', '50', '100'] as const;
export type NewsPageSizeChoice = (typeof NEWS_PAGE_SIZES)[number];
export const NEWS_PAGE_SIZE_KEY = 'lia_news_page_size';
export const NEWS_PAGE_SIZE_DEFAULT: NewsPageSizeChoice = '30';

/** The sizes a page may take here: the declared ones the server serves, smallest first. */
export function newsPageSizes(longest: number): number[] {
  const offered = NEWS_PAGE_SIZES.map(Number).filter(size => size <= longest);
  // A server serving less than the smallest declared size still serves its own longest page.
  return offered.length > 0 ? offered : [longest];
}

/** The size a page takes: the device's choice, or the longest one offered under it. */
export function newsPageSize(choice: NewsPageSizeChoice, longest: number): number {
  const offered = newsPageSizes(longest);
  return offered.filter(size => size <= Number(choice)).at(-1) ?? offered[0];
}

export interface NewsMoment {
  /** The hour and minute of publication; `null` when the publisher gave a day only. */
  time: string | null;
  date: string;
}

/** Whether an instant carries an hour, or only names a day (exactly midnight UTC). */
function hasHour(instant: Date): boolean {
  return (
    instant.getUTCHours() !== 0 ||
    instant.getUTCMinutes() !== 0 ||
    instant.getUTCSeconds() !== 0 ||
    instant.getUTCMilliseconds() !== 0
  );
}

export interface NewsEdition {
  /** The weekday and the date, in words. */
  date: string;
  time: string;
}

/**
 * The magazine's edition: the day, in words, and the hour a selection was taken
 * (`snapshot_at`: later arrivals await a new selection), in the account's time zone.
 */
export function newsEdition(at: string, lng: Language, timeZone: string): NewsEdition {
  const instant = new Date(at);
  return {
    date: formatDate(instant, lng, {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      timeZone,
    }),
    time: formatDate(instant, lng, { hour: '2-digit', minute: '2-digit', timeZone }),
  };
}

export function newsMoment(published: string, lng: Language, timeZone: string): NewsMoment {
  const instant = new Date(published);
  if (!hasHour(instant)) {
    // A bare day is the publisher's own calendar day: it is never moved by a time zone.
    return { time: null, date: formatDate(instant, lng, { dateStyle: 'medium', timeZone: 'UTC' }) };
  }
  return {
    time: formatDate(instant, lng, { hour: '2-digit', minute: '2-digit', timeZone }),
    date: formatDate(instant, lng, { dateStyle: 'medium', timeZone }),
  };
}
