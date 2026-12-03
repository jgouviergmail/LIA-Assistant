'use client';

/** One typed writer: last intent wins, removals settle before additions spend their places. */
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import { useDropWork, useKeepWork } from '@/hooks/useMediaWorklist';
import { ApiError } from '@/lib/api-client';
import { workKey, type WatchlistScope, type WorkRef, type WorklistIds } from '@/types/media-stream';

/** A confirmed mutation updates one typed identity and the chosen list's exact count. */
export function withSaved(ids: WorklistIds, ref: WorkRef, kept: boolean): WorklistIds {
  const others = ids.refs.filter(item => workKey(item) !== workKey(ref));
  const refs = kept ? [ref, ...others] : others;
  return { ...ids, refs, total: refs.length };
}

/** Apply last intents to server-confirmed membership, without counting one item twice. */
export function keptCount<K>(saved: ReadonlySet<K>, words: ReadonlyMap<K, boolean>): number {
  let count = saved.size;
  for (const [key, kept] of words) {
    if (kept && !saved.has(key)) count += 1;
    if (!kept && saved.has(key)) count -= 1;
  }
  return count;
}

export function useWatchlistWriter(
  ids: UseApiQueryResult<WorklistIds>,
  scope: WatchlistScope = 'stream'
) {
  const { t } = useTranslation();
  const { mutate: keep } = useKeepWork();
  const { mutate: drop } = useDropWork();
  const [shownWords, setShownWords] = useState<ReadonlyMap<string, boolean>>(() => new Map());
  const words = useRef(new Map<string, boolean>());
  const queued = useRef(new Map<string, boolean>());
  const sending = useRef(new Set<string>());
  const dropping = useRef(new Map<string, Promise<unknown>>());
  const confirmed = useRef(new Set<string>());
  const reconcile = useRef(false);
  const lifetime = useRef<AbortController | null>(null);
  const [version, setVersion] = useState(0);
  const saved = ids.data;
  const max = saved?.maximum;
  const savedSet = new Set(saved?.refs.map(workKey) ?? []);

  useEffect(() => {
    confirmed.current = new Set(saved?.refs.map(workKey) ?? []);
  }, [saved]);
  useEffect(() => {
    const owner = new AbortController();
    lifetime.current = owner;
    return () => {
      owner.abort();
      lifetime.current = null;
    };
  }, []);

  const takeQueued = (key: string): boolean | undefined => {
    const word = queued.current.get(key);
    queued.current.delete(key);
    return word;
  };

  const send = async (ref: WorkRef, kept: boolean, owner: AbortController) => {
    const key = workKey(ref);
    const endpoint =
      scope === 'cinema'
        ? `/media/watchlist/${ref.tmdb_id}`
        : `/media/watchlist/works/${ref.kind}/${ref.tmdb_id}`;
    if (kept) {
      await keep(endpoint, undefined, { signal: owner.signal });
      return;
    }
    const leaving = drop(endpoint, undefined, { signal: owner.signal });
    dropping.current.set(key, leaving);
    try {
      await leaving;
    } finally {
      dropping.current.delete(key);
    }
  };

  const settle = (key: string, failure: unknown) => {
    sending.current.delete(key);
    words.current.delete(key);
    setShownWords(current => {
      const next = new Map(current);
      next.delete(key);
      return next;
    });
    setVersion(current => current + 1);
    if (failure !== null) {
      reconcile.current = true;
      const full = failure instanceof ApiError && failure.status === 409 && max !== undefined;
      toast.error(full ? t('media.watchlist.full', { max }) : t('media.watchlist.failed'));
    }
    // Wait for other writes too: their acceptUpdate would otherwise cancel this read.
    if (reconcile.current && sending.current.size === 0) {
      reconcile.current = false;
      void ids.refetch();
    }
  };

  const flush = async (ref: WorkRef, held: boolean, owner: AbortController) => {
    const key = workKey(ref);
    sending.current.add(key);
    let holds = held;
    let failure: unknown = null;
    for (
      let word = takeQueued(key);
      word !== undefined && !owner.signal.aborted;
      word = takeQueued(key)
    ) {
      if (word) {
        await Promise.allSettled([...dropping.current.values()]);
        word = takeQueued(key) ?? word;
      }
      if (owner.signal.aborted) return;
      if (word === holds && failure === null) continue;
      const kept = word;
      try {
        await send(ref, kept, owner);
        if (owner.signal.aborted) return;
        if (kept) confirmed.current.add(key);
        else confirmed.current.delete(key);
        ids.acceptUpdate(current => (current ? withSaved(current, ref, kept) : current));
        holds = kept;
        failure = null;
      } catch (error) {
        failure = error;
      }
    }
    if (owner.signal.aborted) return;
    settle(key, failure);
  };

  const set = (ref: WorkRef, kept: boolean) => {
    const owner = lifetime.current;
    if (!saved || !owner || owner.signal.aborted) return;
    if (scope === 'cinema' && ref.kind !== 'movie') return;
    const key = workKey(ref);
    const held = words.current.get(key) ?? confirmed.current.has(key);
    if (kept === held) return;
    if (kept && max !== undefined && keptCount(confirmed.current, words.current) >= max) {
      toast.error(t('media.watchlist.full', { max }));
      return;
    }
    words.current.set(key, kept);
    queued.current.set(key, kept);
    setShownWords(current => new Map(current).set(key, kept));
    if (!sending.current.has(key)) void flush(ref, confirmed.current.has(key), owner);
  };

  return {
    ready: saved !== undefined,
    max,
    version,
    has: (ref: WorkRef): boolean => shownWords.get(workKey(ref)) ?? savedSet.has(workKey(ref)),
    set,
    toggle: (ref: WorkRef) =>
      set(ref, !(words.current.get(workKey(ref)) ?? confirmed.current.has(workKey(ref)))),
  };
}

export type WorklistWriter = ReturnType<typeof useWatchlistWriter>;

/** Legacy film components use the same writer through an explicit movie adapter. */
export function movieWriter(writer: WorklistWriter) {
  return {
    ready: writer.ready,
    max: writer.max,
    version: writer.version,
    isKept: (tmdbId: number) => writer.has({ kind: 'movie', tmdb_id: tmdbId }),
    toggle: (tmdbId: number) => writer.toggle({ kind: 'movie', tmdb_id: tmdbId }),
  };
}
export type WatchlistWriter = ReturnType<typeof movieWriter>;
