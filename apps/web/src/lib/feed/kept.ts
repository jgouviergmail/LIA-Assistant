/**
 * The last feed the page read, kept in the browser so the next visit shows it at once (ADR-422
 * amendment 2026-12-19) — a reload, a return from another page, the next morning — while the read
 * the page sends replaces it when it lands (`useFeed`: a re-read, never a first load).
 *
 * One entry per account, named after it (`FEED_KEPT_STORAGE_PREFIX`), living as long as a session
 * that can show it: it leaves at logout, when the server ends the session and when another account
 * signs in on this browser (`client-storage-purge.ts`). What the page did after the read is written
 * into it once the server confirmed it — a card removed or put back, the cards the person saw —, so
 * the next visit neither shows a removed card nor moves the last visit's milestone. It is read
 * through the feed's own schema: an entry an earlier build wrote in another shape is dropped, never
 * shown; past the feed's depth nothing in it would still be in the feed, so it is dropped too. A
 * browser refusing its storage (private mode, a full quota) keeps nothing and says nothing: the
 * page then loads as it always did.
 */
import { FEED_KEPT_STORAGE_PREFIX } from '@/lib/constants';
import { z } from '@/lib/zod';

import { feedResponseSchema, type FeedEntryRef, type FeedResponse } from './schemas';
import { feedCardKey } from './view';

const VERSION = 1;
const DAY_MS = 24 * 60 * 60 * 1000;

const keptEntrySchema = z.object({
  v: z.literal(VERSION),
  /** When the read it holds landed, in epoch milliseconds: its age counts from there. */
  saved_at: z.number(),
  feed: feedResponseSchema,
  /** The cards removed after the read, the server having confirmed it: left out when shown. */
  removed: z.array(z.string()),
});
type KeptEntry = z.infer<typeof keptEntrySchema>;

/** What a newer read keeps of the entry it replaces, read without its cards. */
const keptMarksSchema = z.object({
  v: z.literal(VERSION),
  feed: z.object({ seen_at: z.string().nullable() }),
  removed: z.array(z.string()),
});
type KeptMarks = z.infer<typeof keptMarksSchema>;

function storageKey(owner: string): string {
  return `${FEED_KEPT_STORAGE_PREFIX}${owner}`;
}

/**
 * The account's entry read through `schema`, or null. An entry that no longer reads is removed: a
 * build that wrote another shape, a write torn by a closing tab.
 */
function readStored<T>(owner: string, schema: z.ZodType<T>): T | null {
  if (typeof window === 'undefined') return null;
  let stored: string | null;
  try {
    stored = window.localStorage.getItem(storageKey(owner));
  } catch {
    // The browser refuses its storage: nothing was kept.
    return null;
  }
  if (stored === null) return null;
  let parsed: unknown = null;
  try {
    parsed = JSON.parse(stored);
  } catch {
    // Not JSON: refused by the schema below, then removed.
  }
  const entry = schema.safeParse(parsed);
  if (entry.success) return entry.data;
  forgetKeptFeed(owner);
  return null;
}

function writeEntry(owner: string, entry: KeptEntry): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(storageKey(owner), JSON.stringify(entry));
  } catch {
    // A full quota or a refused storage keeps nothing: an older entry must not outlive this read.
    forgetKeptFeed(owner);
  }
}

/** The later of two instants, never the earlier: what was seen only moves forward. */
function later(current: string | null, candidate: string | null): string | null {
  if (current === null) return candidate;
  if (candidate === null) return current;
  return Date.parse(candidate) > Date.parse(current) ? candidate : current;
}

/**
 * @param owner - The signed-in account.
 * @param nowMs - The present, in epoch milliseconds.
 * @returns The feed kept for the account, the cards removed since left out, or null.
 */
export function readKeptFeed(owner: string, nowMs: number): FeedResponse | null {
  const entry = readStored(owner, keptEntrySchema);
  if (!entry) return null;
  if (nowMs - entry.saved_at > entry.feed.depth_days * DAY_MS) {
    forgetKeptFeed(owner);
    return null;
  }
  if (entry.removed.length === 0) return entry.feed;
  const removed = new Set(entry.removed);
  return { ...entry.feed, cards: entry.feed.cards.filter(card => !removed.has(feedCardKey(card))) };
}

/**
 * Keep a read's answer for the next visit. A removal confirmed after the read left stays while
 * the answer still holds its card; what was seen keeps the later of the two.
 *
 * @param owner - The signed-in account.
 * @param feed - The answer of a read that landed.
 * @param nowMs - The present, in epoch milliseconds.
 */
export function keepFeed(owner: string, feed: FeedResponse, nowMs: number): void {
  const previous: KeptMarks | null = readStored(owner, keptMarksSchema);
  const held = new Set(feed.cards.map(feedCardKey));
  writeEntry(owner, {
    v: VERSION,
    saved_at: nowMs,
    feed: { ...feed, seen_at: later(previous?.feed.seen_at ?? null, feed.seen_at) },
    removed: (previous?.removed ?? []).filter(key => held.has(key)),
  });
}

/**
 * Write a removal the server confirmed — or a card it put back — into the kept feed.
 *
 * @param owner - The signed-in account.
 * @param ref - The card.
 * @param removed - Removed (true) or put back (false).
 */
export function keepCardRemoved(owner: string, ref: FeedEntryRef, removed: boolean): void {
  const entry = readStored(owner, keptEntrySchema);
  if (!entry) return;
  const key = feedCardKey(ref);
  const others = entry.removed.filter(item => item !== key);
  writeEntry(owner, { ...entry, removed: removed ? [...others, key] : others });
}

/**
 * Move the kept feed's last visit forward to what the page told the server it showed.
 *
 * @param owner - The signed-in account.
 * @param upTo - When the newest card shown was added.
 */
export function keepSeen(owner: string, upTo: string): void {
  const entry = readStored(owner, keptEntrySchema);
  if (!entry) return;
  const seen = later(entry.feed.seen_at, upTo);
  if (seen === entry.feed.seen_at) return;
  writeEntry(owner, { ...entry, feed: { ...entry.feed, seen_at: seen } });
}

/**
 * Drop the account's kept feed: what it shows no longer answers (a setting changed).
 *
 * @param owner - The signed-in account.
 */
export function forgetKeptFeed(owner: string): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.removeItem(storageKey(owner));
  } catch {
    // The browser refuses its storage: nothing was kept.
  }
}
