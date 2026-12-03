'use client';

/**
 * One item of the « Tools » section read by its id (ADR-369): the open
 * message, event, contact or file.
 *
 * Shaped after `useWorkbenchPage`: loading is DERIVED from the key (the
 * account, the path, the params), so opening another item never shows the
 * previous one as its answer, a late answer to the previous id is dropped, and
 * a change of account clears it at once. A refresh re-reads IN PLACE (`refreshing`) — what
 * is on screen stays until its answer lands — and a failed one withdraws it
 * (owner rule 2026-10-21). A re-read nobody asked for (`unasked`) takes nothing
 * away: it waits for a first read, leaves a failed one to its retry, and keeps
 * what is on screen when it fails. A re-read kept from an earlier key — an act
 * still on its way when the screen moved on — reads what is on screen now: read
 * for a key nobody shows, it would take the screen's own read's place and leave
 * it loading. A re-read ends once the screen shows an answer read no earlier than
 * it: one a newer re-read replaced ends with that one, never while the screen
 * still shows what came before both. `setItem` applies an optimistic or confirmed
 * change without a read.
 */
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from 'react';

import { useAuth } from '@/hooks/useAuth';
import apiClient, { type QueryParamValue } from '@/lib/api-client';
import { CARD_SOURCE_HEADER } from '@/lib/workbench/card-source';
import { paramsOf, serialiseParams } from '@/lib/workbench/params';
import type { RereadOptions } from '@/lib/workbench/types';
import { useWorkbenchSourceKey } from './useWorkbenchSourceKey';

export interface WorkbenchItemState<T> {
  /** The item, once read for the current key. */
  item: T | undefined;
  /** The current key's item is not read yet. */
  loading: boolean;
  /** A re-read of the current key is on its way: what is shown, the failure included, stays. */
  refreshing: boolean;
  /** Why the last read failed (`workbenchRefusal` tells it), else null. */
  error: unknown;
  refresh: (options?: RereadOptions) => Promise<void>;
  /** A change to the shown item, from what is shown; nothing when nothing is. */
  setItem: (change: (current: T) => T) => void;
}

interface Read<T> {
  key: string;
  item: T | undefined;
  error: unknown;
}

/** The key committed on screen, and the re-read made for it. */
interface OnScreen {
  key: string | null;
  refresh: ((options?: RereadOptions) => Promise<void>) | null;
}

/** A re-read on its way: its generation, and its end (which never rejects). */
interface Rereading {
  id: number;
  ended: Promise<void>;
}

/** Ends once no re-read newer than `id` is on its way: the screen then shows the newest answer. */
async function caughtUp(newest: RefObject<Rereading | null>, id: number): Promise<void> {
  const next = newest.current;
  if (next === null || next.id <= id) return;
  await next.ended;
  return caughtUp(newest, next.id);
}

/**
 * @param path - The item's endpoint; null reads nothing.
 * @param params - What names it (its id); part of the key.
 * @param cardSource - The signed source of the chat card that asks (owner, 2026-11-14): sent as
 *   the header a Tools page opened from a card sends, so a replacement source is refused; part of
 *   the key. A Tools page leaves it out: its own address carries its source.
 * @returns The item's state and its two gestures.
 */
export function useWorkbenchItem<T>(
  path: string | null,
  params: Readonly<Record<string, QueryParamValue>>,
  cardSource: string | null = null
): WorkbenchItemState<T> {
  const { user } = useAuth();
  const owner = user?.id;
  const queryKey = serialiseParams(params);
  const pageSource = useWorkbenchSourceKey(path);
  const sourceKey = cardSource ?? pageSource;
  const key = owner && path ? JSON.stringify([owner, path, queryKey, sourceKey]) : null;
  const headers = useMemo(
    () => (cardSource ? { [CARD_SOURCE_HEADER]: cardSource } : undefined),
    [cardSource]
  );
  const [read, setRead] = useState<Read<T> | null>(null);
  // The latest re-read while it is on its way, by its key and generation; its own end clears it.
  const [rereading, setRereading] = useState<{ key: string; id: number } | null>(null);
  // Every read starts a new generation; an answer to an older one is dropped.
  const generation = useRef(0);
  const onScreen = useRef<OnScreen>({ key, refresh: null });
  // The newest re-read on its way: one it replaced ends with it.
  const newest = useRef<Rereading | null>(null);

  useEffect(() => {
    if (key === null || path === null) return;
    const readId = ++generation.current;
    const transport = new AbortController();
    apiClient
      .get<T>(path, { params: paramsOf(queryKey), signal: transport.signal, headers })
      .then(item => {
        if (readId === generation.current) setRead({ key, item, error: null });
      })
      .catch((error: unknown) => {
        if (readId !== generation.current || transport.signal.aborted) return;
        setRead({ key, item: undefined, error });
      });
    return () => transport.abort();
  }, [key, path, queryKey, headers]);

  const current = read !== null && read.key === key;
  const itemShown = current && read.item !== undefined;

  const refresh = useCallback(
    async (options: RereadOptions = {}): Promise<void> => {
      if (key !== onScreen.current.key) return onScreen.current.refresh?.(options);
      const { unasked = false } = options;
      if (key === null || path === null || (unasked && !itemShown)) return;
      const readId = ++generation.current;
      setRereading({ key, id: readId });
      const ended = (async () => {
        try {
          const item = await apiClient.get<T>(path, { params: paramsOf(queryKey), headers });
          if (readId === generation.current) setRead({ key, item, error: null });
        } catch (error: unknown) {
          if (readId === generation.current && !unasked) setRead({ key, item: undefined, error });
        } finally {
          setRereading(latest => (latest?.id === readId ? null : latest));
        }
      })();
      newest.current = { id: readId, ended };
      await ended;
      // Replaced by a newer re-read: what it was asked to show is that one's to show.
      await caughtUp(newest, readId);
    },
    [key, path, queryKey, itemShown, headers]
  );

  // Committed with the screen: a re-read kept from an earlier render finds the key it shows.
  useLayoutEffect(() => {
    onScreen.current = { key, refresh };
  }, [key, refresh]);

  const setItem = useCallback(
    (change: (current: T) => T) => {
      setRead(previous =>
        previous && previous.key === key && previous.item !== undefined
          ? { ...previous, item: change(previous.item) }
          : previous
      );
    },
    [key]
  );

  return {
    item: current ? read.item : undefined,
    loading: key !== null && !current,
    refreshing: rereading !== null && rereading.key === key,
    error: current ? read.error : null,
    refresh,
    setItem,
  };
}
