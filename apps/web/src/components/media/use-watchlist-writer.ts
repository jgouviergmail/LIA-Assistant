'use client';

/**
 * The ONE writer of the person's watch list, on every surface that keeps a film or takes
 * it out (a poster's bookmark, the film's page, the list itself).
 *
 * A change shows at once: each « To watch » reads the server's films with the person's
 * last word laid over them. One film's saves leave ONE at a time, and only the last word
 * given meanwhile follows the one under way — when the server does not hold it already —
 * so the list ends on what the person last asked whatever the network reorders. A keep past the published ceiling is refused at
 * once, with that ceiling (the API holds it too, and its 409 says the same); a keep
 * the ceiling admits because a film is being taken out follows that drop, so that the
 * server counts the list once the drop is committed. A failed
 * save does not stay on screen: the film shows what the server holds again and the
 * failure is said.
 */

import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import { useDropFilm, useKeepFilm } from '@/hooks/useMedia';
import { ApiError } from '@/lib/api-client';
import type { WatchlistIds } from '@/types/media';

/** The films kept once a save is confirmed: a film kept comes first (newest first). */
export function withSaved(ids: WatchlistIds, tmdbId: number, kept: boolean): WatchlistIds {
  const others = ids.tmdb_ids.filter(id => id !== tmdbId);
  return { ...ids, tmdb_ids: kept ? [tmdbId, ...others] : others };
}

/** How many films the list holds with the person's last words laid over the server's. */
export function keptCount(saved: ReadonlySet<number>, words: ReadonlyMap<number, boolean>): number {
  let count = saved.size;
  for (const [tmdbId, kept] of words) {
    if (kept && !saved.has(tmdbId)) count += 1;
    if (!kept && saved.has(tmdbId)) count -= 1;
  }
  return count;
}

export function useWatchlistWriter(ids: UseApiQueryResult<WatchlistIds>) {
  const { t } = useTranslation();
  const { mutate: keep } = useKeepFilm();
  const { mutate: drop } = useDropFilm();
  // The person's last word on each film, shown until its saves have answered.
  const [shownWords, setShownWords] = useState<ReadonlyMap<number, boolean>>(() => new Map());
  // The same words, read at once: two presses before a render build on each other.
  const words = useRef(new Map<number, boolean>());
  // The word not sent yet, by film, and the films whose save is on its way.
  const queued = useRef(new Map<number, boolean>());
  const sending = useRef(new Set<number>());
  // The drops on their way: a keep waits for them (a drop never waits: no cycle).
  const dropping = useRef(new Map<number, Promise<unknown>>());
  // Each settled change re-reads the list's pages in place (`useWatchlist`'s `version`).
  const [version, setVersion] = useState(0);

  const saved = ids.data;
  const max = saved?.watchlist_max;
  const savedSet = new Set(saved?.tmdb_ids ?? []);

  const takeQueued = (tmdbId: number): boolean | undefined => {
    const word = queued.current.get(tmdbId);
    queued.current.delete(tmdbId);
    return word;
  };

  /** Sends a film's words in turn; `held`: what the server holds before the first. */
  const flush = async (tmdbId: number, held: boolean) => {
    sending.current.add(tmdbId);
    let holds = held;
    let failure: unknown = null;
    for (let word = takeQueued(tmdbId); word !== undefined; word = takeQueued(tmdbId)) {
      if (word === holds) {
        // The server holds the person's last word already: nothing to send, nothing failed.
        failure = null;
        continue;
      }
      const kept = word;
      try {
        if (kept) {
          await Promise.allSettled([...dropping.current.values()]);
          await keep(`/media/watchlist/${tmdbId}`);
        } else {
          const leaving = drop(`/media/watchlist/${tmdbId}`);
          dropping.current.set(tmdbId, leaving);
          try {
            await leaving;
          } finally {
            dropping.current.delete(tmdbId);
          }
        }
        ids.acceptUpdate(current => (current ? withSaved(current, tmdbId, kept) : current));
        holds = kept;
        failure = null;
      } catch (error) {
        // A later word follows: it is sent, and its own answer decides what is said.
        failure = error;
      }
    }
    sending.current.delete(tmdbId);
    words.current.delete(tmdbId);
    setShownWords(current => {
      const next = new Map(current);
      next.delete(tmdbId);
      return next;
    });
    setVersion(current => current + 1);
    if (failure === null) return;
    const full = failure instanceof ApiError && failure.status === 409 && max !== undefined;
    toast.error(full ? t('media.watchlist.full', { max }) : t('media.watchlist.failed'));
  };

  const toggle = (tmdbId: number) => {
    const kept = !(words.current.get(tmdbId) ?? savedSet.has(tmdbId));
    if (kept && max !== undefined && keptCount(savedSet, words.current) >= max) {
      toast.error(t('media.watchlist.full', { max }));
      return;
    }
    words.current.set(tmdbId, kept);
    queued.current.set(tmdbId, kept);
    setShownWords(current => new Map(current).set(tmdbId, kept));
    if (!sending.current.has(tmdbId)) void flush(tmdbId, savedSet.has(tmdbId));
  };

  return {
    /** Whether the films kept were read: until then no « To watch » can be trusted. */
    ready: saved !== undefined,
    /** Whether the person keeps the film, their last word laid over the server's. */
    isKept: (tmdbId: number): boolean => shownWords.get(tmdbId) ?? savedSet.has(tmdbId),
    /** The ceiling a keep is held to (the API's `watchlist_max`), once read. */
    max,
    /** Moves on each settled change: the list's pages re-read on it. */
    version,
    toggle,
  };
}

export type WatchlistWriter = ReturnType<typeof useWatchlistWriter>;
