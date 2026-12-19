'use client';

/**
 * The feed (ADR-422): read at the door, read again when the server says it updates, refreshed on
 * demand — and shown at once from the last visit.
 *
 * The server decides when its next update is due (`next_refresh_at`). The open page reads then
 * while it is visible, reads nothing while hidden, and reads at once when it comes back past
 * that instant. A refresh asked by the person runs the update now; one asked too soon after
 * another is said, never retried, and what is said of it holds only while the feed it was said
 * on is the one on screen. A re-read keeps the cards on screen (`refreshing`), and only the
 * person's own refresh is shown on its control (`forcing`): a read the page makes by itself
 * updates the cards without a sign (owner, 2026-12-19).
 *
 * The page opens on the feed its last read left in the browser (`lib/feed/kept.ts`, ADR-422
 * amendment 2026-12-19): the read it sends is then a re-read, never a first load, and its answer
 * replaces the kept feed and is kept in turn. Only an answer says when to read again: what was
 * kept schedules nothing.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { ApiError } from '@/lib/api-client';
import { keepFeed, readKeptFeed } from '@/lib/feed/kept';
import { feedResponseSchema, type FeedResponse } from '@/lib/feed/schemas';
import { nextReadDelayMs } from '@/lib/feed/schedule';
import { readAnswer } from '@/lib/server-answer';

const FEED = '/feed';
const REFRESH = `${FEED}/refresh`;
const NAME = 'useFeed';

/** Why the last refresh asked by the person did not land. */
export type FeedRefreshFailure = 'too_soon' | 'failed';

/** A refresh that did not land, and the update on screen when it was said. */
interface RefreshFailureSaid {
  reason: FeedRefreshFailure;
  builtAt: string | null;
}

export interface UseFeedResult {
  feed: FeedResponse | undefined;
  /** Nothing to show yet, and the first read is on its way. */
  loading: boolean;
  /** A read is on its way while the feed on screen stays. */
  refreshing: boolean;
  /**
   * The person's own refresh is on its way: the one read its control shows. A read the page
   * makes by itself — at the opening, at the interval — updates the cards without a sign.
   */
  forcing: boolean;
  /** The last read's failure, kept until a read lands. */
  error: Error | null;
  /** Why the person's last refresh did not land, if it did not. */
  refreshFailure: FeedRefreshFailure | null;
  /** Run the update now (the person's button). */
  refresh: () => Promise<void>;
  /** The read as the application says a failure: its error and how to read again (`ReadFailure`). */
  source: { error: Error | null; refetch: () => Promise<void> };
}

/**
 * Reads again at the announced instant while the page is visible; when it comes back past it,
 * at once.
 *
 * @param nextRefreshAt - The server's next update, or null.
 * @param read - Reads the feed again.
 */
function useNextRead(nextRefreshAt: string | null, read: () => void): void {
  useEffect(() => {
    if (!nextRefreshAt) return undefined;
    let timer: number | undefined;
    const arm = () => {
      window.clearTimeout(timer);
      const delay = nextReadDelayMs(nextRefreshAt, Date.now());
      if (delay === null || document.visibilityState !== 'visible') return;
      timer = window.setTimeout(() => {
        // A clamped timer that wakes early waits again; a due one reads.
        if ((nextReadDelayMs(nextRefreshAt, Date.now()) ?? 1) > 0) arm();
        else read();
      }, delay);
    };
    arm();
    document.addEventListener('visibilitychange', arm);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', arm);
    };
  }, [nextRefreshAt, read]);
}

/**
 * The feed the last read left for this account, read once when the page opens, and each answer
 * kept in turn for the next visit.
 *
 * @param owner - The signed-in account.
 * @param answer - This account's latest answer, once one landed.
 * @returns The kept feed, or null.
 */
function useKeptFeed(
  owner: string | undefined,
  answer: FeedResponse | undefined
): FeedResponse | null {
  const [opened] = useState(() => ({
    owner,
    feed: owner ? readKeptFeed(owner, Date.now()) : null,
  }));
  useEffect(() => {
    if (owner && answer) keepFeed(owner, answer, Date.now());
  }, [owner, answer]);
  // Never another account's: the page opened for one account shows its own kept feed alone.
  return opened.owner === owner ? opened.feed : null;
}

/**
 * @param enabled - Whether the instance offers the feed now: nothing is read otherwise.
 * @returns The feed, its reads' state, and the person's refresh.
 */
export function useFeed(enabled = true): UseFeedResult {
  const { ownerId, data, loading, refreshing, error, refetch, acceptData, isCurrent } =
    useApplicationAccountQuery<FeedResponse>(FEED, NAME, enabled, undefined, {
      decode: feedResponseSchema,
    });
  const kept = useKeptFeed(ownerId, data);
  const { mutate: post, loading: forcing } = useApiMutation<undefined, unknown>({
    method: 'POST',
    componentName: NAME,
  });
  const [failure, setFailure] = useState<RefreshFailureSaid | null>(null);
  const inFlight = useRef(false);
  // What is on screen: this account's latest answer, else what its last read left.
  const shown = data ?? kept ?? undefined;
  const builtAt = shown?.built_at ?? null;

  // Reads again; a failure stays said by the read's own error, never thrown at the caller.
  const readAgain = useCallback(() => refetch().catch(() => undefined), [refetch]);
  const read = useCallback(() => {
    void readAgain();
  }, [readAgain]);

  const refresh = useCallback(async (): Promise<void> => {
    if (inFlight.current) return;
    inFlight.current = true;
    setFailure(null);
    try {
      const answer = readAnswer(feedResponseSchema, await post(REFRESH), {
        method: 'POST',
        endpoint: REFRESH,
      });
      if (isCurrent()) acceptData(answer);
    } catch (cause: unknown) {
      if (!isCurrent()) return;
      setFailure({
        reason: cause instanceof ApiError && cause.status === 429 ? 'too_soon' : 'failed',
        builtAt,
      });
    } finally {
      inFlight.current = false;
    }
  }, [post, isCurrent, acceptData, builtAt]);

  useNextRead(data?.next_refresh_at ?? null, read);

  return {
    feed: shown,
    // A first load with a kept feed on screen is a re-read of it.
    loading: loading && !kept,
    refreshing: refreshing || forcing || (loading && !!kept),
    forcing,
    error,
    // A newer update on screen makes what was said of an earlier refresh moot.
    refreshFailure: failure && failure.builtAt === builtAt ? failure.reason : null,
    refresh,
    source: { error, refetch: readAgain },
  };
}
