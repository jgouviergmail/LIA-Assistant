'use client';

/**
 * One cursor-paged listing of the « Tools » section (ADR-369).
 *
 * Shaped after `useNeedlePage`: loading is DERIVED from the key (the account,
 * the path, the params), so no frame shows the previous listing as the answer
 * to new params, a late answer to old params is dropped, and a change of
 * account clears the list at once. Every workbench listing answers one page
 * and the token of the next (`{ items, next_page_token }`; a mail listing adds
 * the hits it could not read, `skipped`, summed over the pages); `loadMore`
 * appends it until the token is null.
 *
 * A refresh re-reads page one IN PLACE (`refreshing`): what is on screen stays until its
 * answer lands, and a failed refresh withdraws it (owner rule 2026-10-21). A
 * page asked for during a refresh is not appended to the listing that is about
 * to replace it. A re-read nobody asked for (`unasked`) takes nothing away: it
 * leaves alone a listing of several pages, a page still on its way and a failed
 * listing, and it keeps what is on screen when it fails. A refresh kept from an
 * earlier key — an act still on its way when the screen moved on — reads what is
 * on screen now: read for a key nobody shows, it would take the screen's own
 * read's place and leave it loading. `replaceItem` applies an optimistic or
 * confirmed change to one row — `null` removes it — without a read.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { useAuth } from '@/hooks/useAuth';
import apiClient, { type QueryParamValue } from '@/lib/api-client';
import { paramsOf, serialiseParams } from '@/lib/workbench/params';
import type { RereadOptions } from '@/lib/workbench/types';
import { useWorkbenchSourceKey } from './useWorkbenchSourceKey';

/** What a workbench listing answers. */
export interface WorkbenchPage<T> {
  items: T[];
  next_page_token: string | null;
  /** Hits the provider listed but could not read (a mail listing): the page is partial. */
  skipped?: number;
  /** A page answered in one go (a search, a group) that may hold more. */
  truncated?: boolean;
}

export interface WorkbenchPageState<T> {
  items: T[];
  /** The next page's token; null on the last page. */
  nextToken: string | null;
  /** The first page of the current key is not read yet. */
  loading: boolean;
  /** Page one is read again while what is shown, the failure included, stays. */
  refreshing: boolean;
  /** A next page is being read. */
  loadingMore: boolean;
  /** What the pages read could not show, summed (ADR-185: a cut is stated). */
  skipped: number;
  /** A page read says it may hold more than it showed (a search, a group). */
  truncated: boolean;
  /** Why the last read failed (`workbenchRefusal` tells it), else null. */
  error: unknown;
  /**
   * Which read of page one the listing shows: it moves when page one is read, first or
   * again, never on a next page nor on a change made on screen; zero while nothing is
   * shown. What is read apart for the rows shown follows it.
   */
  read: number;
  loadMore: () => Promise<void>;
  refresh: (options?: RereadOptions) => Promise<void>;
  replaceItem: (id: string, next: T | null) => void;
  /**
   * Keeps an item a link named that the pages read do not hold, at the head of the list, so every
   * act reaches it as any other; its own page, once read, puts it back in its place.
   */
  keepItem: (item: T) => void;
}

interface Listing<T> {
  key: string;
  /** The read of page one it came from; zero for a failed first read. */
  read: number;
  items: T[];
  /** The pages read, a failed first read none. */
  pages: number;
  nextToken: string | null;
  skipped: number;
  truncated: boolean;
  error: unknown;
}

/** A listing whose first page just landed. */
function firstPage<T>(key: string, read: number, answer: WorkbenchPage<T>): Listing<T> {
  return {
    key,
    read,
    items: answer.items,
    pages: 1,
    nextToken: answer.next_page_token,
    skipped: answer.skipped ?? 0,
    truncated: answer.truncated ?? false,
    error: null,
  };
}

/** A listing whose first read failed: nothing shown, the reason kept. */
function failed<T>(key: string, error: unknown): Listing<T> {
  return {
    key,
    read: 0,
    items: [],
    pages: 0,
    nextToken: null,
    skipped: 0,
    truncated: false,
    error,
  };
}

/** What a listing shows of the current key. */
interface Shown<T> {
  /** The listing is the current key's: another key's pages are never shown. */
  current: boolean;
  items: T[];
  nextToken: string | null;
  skipped: number;
  truncated: boolean;
  error: unknown;
  read: number;
  /** One page shown, with no failure: a re-read nobody asked for may replace it. */
  onePage: boolean;
}

/** The key committed on screen, and the refresh made for it. */
interface OnScreen {
  key: string | null;
  refresh: ((options?: RereadOptions) => Promise<void>) | null;
}

/** @returns What `listing` shows of `key`: nothing at all while it holds another key's. */
function shownOf<T>(listing: Listing<T> | null, key: string | null): Shown<T> {
  if (listing === null || listing.key !== key) {
    return {
      current: false,
      items: [],
      nextToken: null,
      skipped: 0,
      truncated: false,
      error: null,
      read: 0,
      onePage: false,
    };
  }
  const { items, nextToken, skipped, truncated, error, read } = listing;
  const onePage = listing.pages === 1 && error === null;
  return { current: true, items, nextToken, skipped, truncated, error, read, onePage };
}

/**
 * @param path - The listing's endpoint; null reads nothing.
 * @param params - Its params (a folder, a filter); part of the key.
 * @returns The listing's state and its three gestures.
 */
/** The items a page does not hold again: an item kept from a link is read in its own place. */
function withoutAny<T extends { id: string }>(items: readonly T[], page: readonly T[]): T[] {
  const read = new Set(page.map(item => item.id));
  return items.filter(item => !read.has(item.id));
}

export function useWorkbenchPage<T extends { id: string }>(
  path: string | null,
  params: Readonly<Record<string, QueryParamValue>>
): WorkbenchPageState<T> {
  const { user } = useAuth();
  const owner = user?.id;
  const queryKey = serialiseParams(params);
  const sourceKey = useWorkbenchSourceKey(path);
  const key = owner && path ? JSON.stringify([owner, path, queryKey, sourceKey]) : null;
  const [listing, setListing] = useState<Listing<T> | null>(null);
  const [moreFor, setMoreFor] = useState<string | null>(null);
  // The latest refresh while it is on its way, by its key and listing; its own end clears it.
  const [rereading, setRereading] = useState<{ key: string; listing: number } | null>(null);
  // Every first read and refresh starts a new listing; an answer to an older
  // one is dropped. A refresh in flight refuses a next page.
  const generation = useRef(0);
  const refreshing = useRef(false);
  // The key whose next page is being read, set synchronously: two « more »
  // asked before a render must not both read (and append) the same page.
  const moreInFlight = useRef<string | null>(null);
  const onScreen = useRef<OnScreen>({ key, refresh: null });

  useEffect(() => {
    if (key === null || path === null) return;
    const listingId = ++generation.current;
    refreshing.current = false;
    const transport = new AbortController();
    apiClient
      .get<WorkbenchPage<T>>(path, { params: paramsOf(queryKey), signal: transport.signal })
      .then(answer => {
        if (listingId !== generation.current) return;
        setListing(firstPage(key, listingId, answer));
      })
      .catch((error: unknown) => {
        if (listingId !== generation.current || transport.signal.aborted) return;
        setListing(failed(key, error));
      });
    return () => transport.abort();
  }, [key, path, queryKey]);

  const shown = shownOf(listing, key);
  const { current, nextToken, onePage: onePageShown } = shown;

  const refresh = useCallback(
    async (options: RereadOptions = {}): Promise<void> => {
      if (key !== onScreen.current.key) return onScreen.current.refresh?.(options);
      const { unasked = false } = options;
      if (key === null || path === null) return;
      if (unasked && (!onePageShown || moreInFlight.current === key)) return;
      const listingId = ++generation.current;
      refreshing.current = true;
      setRereading({ key, listing: listingId });
      try {
        const answer = await apiClient.get<WorkbenchPage<T>>(path, { params: paramsOf(queryKey) });
        if (listingId === generation.current) setListing(firstPage(key, listingId, answer));
      } catch (error: unknown) {
        if (listingId === generation.current && !unasked) setListing(failed(key, error));
      } finally {
        if (listingId === generation.current) refreshing.current = false;
        setRereading(latest => (latest?.listing === listingId ? null : latest));
      }
    },
    [key, path, queryKey, onePageShown]
  );

  // Committed with the screen: a refresh kept from an earlier render finds the key it shows.
  useLayoutEffect(() => {
    onScreen.current = { key, refresh };
  }, [key, refresh]);

  const loadMore = useCallback(async () => {
    if (key === null || path === null || !nextToken || refreshing.current) return;
    if (moreInFlight.current === key) return;
    moreInFlight.current = key;
    const listingId = generation.current;
    setMoreFor(key);
    try {
      const answer = await apiClient.get<WorkbenchPage<T>>(path, {
        params: { ...paramsOf(queryKey), page_token: nextToken },
      });
      if (listingId !== generation.current) return;
      setListing(previous =>
        previous && previous.key === key
          ? {
              key,
              read: previous.read,
              items: [...withoutAny(previous.items, answer.items), ...answer.items],
              pages: previous.pages + 1,
              nextToken: answer.next_page_token,
              skipped: previous.skipped + (answer.skipped ?? 0),
              truncated: previous.truncated || (answer.truncated ?? false),
              error: null,
            }
          : previous
      );
    } catch (error: unknown) {
      if (listingId !== generation.current) return;
      // The page on screen stays; the token stays too, so « more » can be asked again.
      setListing(previous =>
        previous && previous.key === key ? { ...previous, error } : previous
      );
    } finally {
      if (moreInFlight.current === key) moreInFlight.current = null;
      setMoreFor(asked => (asked === key ? null : asked));
    }
  }, [key, path, queryKey, nextToken]);

  const replaceItem = useCallback(
    (id: string, next: T | null) => {
      setListing(previous => {
        if (!previous || previous.key !== key) return previous;
        const items =
          next === null
            ? previous.items.filter(item => item.id !== id)
            : previous.items.map(item => (item.id === id ? next : item));
        return { ...previous, items };
      });
    },
    [key]
  );

  const keepItem = useCallback(
    (item: T) => {
      setListing(previous => {
        if (!previous || previous.key !== key) return previous;
        if (previous.items.some(held => held.id === item.id)) return previous;
        return { ...previous, items: [item, ...previous.items] };
      });
    },
    [key]
  );

  return {
    items: shown.items,
    nextToken,
    loading: key !== null && !current,
    refreshing: rereading !== null && rereading.key === key,
    loadingMore: moreFor !== null && moreFor === key,
    skipped: shown.skipped,
    truncated: shown.truncated,
    error: shown.error,
    read: shown.read,
    loadMore,
    refresh,
    replaceItem,
    keepItem,
  };
}
