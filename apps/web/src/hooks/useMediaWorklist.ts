'use client';

import { useEffect, useRef } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { WATCHLIST_PAGE_SIZE } from '@/hooks/useMedia';
import type {
  WatchlistScope,
  WorkKind,
  Worklist,
  WorklistIds,
  WorklistItem,
  WorklistOffers,
} from '@/types/media-stream';

export function useWorklistIds(scope: WatchlistScope, enabled = true) {
  return useApiQuery<WorklistIds>('/media/watchlist/works/ids', {
    componentName: 'MediaWorklistIds',
    enabled,
    params: { scope },
  });
}

export function useWorklist(
  offset: number,
  version: number,
  kind: WorkKind | null,
  enabled = true,
  scope: WatchlistScope = 'stream'
) {
  return useApiQuery<Worklist>('/media/watchlist/works', {
    componentName: 'MediaWorklist',
    enabled,
    params: { offset, limit: WATCHLIST_PAGE_SIZE, kind: kind ?? undefined, scope },
    refreshOn: [version],
  });
}

/** A list read whole, a page at the server's own bound: what a grouping needs. */
const WORKLIST_WHOLE_PAGE = 100;

/** One slice of the whole list, at the server's own bound. */
function useWorklistSlice(
  offset: number,
  version: number,
  kind: WorkKind | null,
  enabled: boolean
) {
  return useApiQuery<Worklist>('/media/watchlist/works', {
    componentName: 'MediaWorklistWhole',
    enabled,
    params: { offset, limit: WORKLIST_WHOLE_PAGE, kind: kind ?? undefined, scope: 'stream' },
    refreshOn: [version],
  });
}

/** Both slices as one list: nothing until every slice the list needs has answered. */
export function joinSlices(
  first: Worklist | null | undefined,
  second: Worklist | null | undefined,
  more: boolean
): WorklistItem[] | undefined {
  if (!first) return undefined;
  if (!more) return first.items;
  return second ? [...first.items, ...second.items] : undefined;
}

/**
 * The person's whole list, for a layout that sorts it (by platform). The list holds at most
 * two such pages (its ceiling is published by `/ids`); the second is read only when the
 * first says there is more.
 */
export function useWholeWorklist(version: number, kind: WorkKind | null, enabled = true) {
  const first = useWorklistSlice(0, version, kind, enabled);
  const more = (first.data?.total ?? 0) > WORKLIST_WHOLE_PAGE;
  const second = useWorklistSlice(WORKLIST_WHOLE_PAGE, version, kind, enabled && more);
  return {
    items: joinSlices(first.data, second.data, more),
    total: first.data?.total,
    loading: first.loading || (more && second.loading),
    refreshing: first.refreshing || second.refreshing,
    error: first.error ?? (more ? second.error : null),
    refetch: async () => {
      await first.refetch();
      if (more) await second.refetch();
    },
  };
}

/** How long a list waits before asking for the offers its last request left pending. */
const WORKLIST_OFFER_ROUND_MS = 1200;
/** How many times it asks again: enough for the list's ceiling at the server's bound. */
const WORKLIST_OFFER_ROUNDS_MAX = 8;

/**
 * Where the kept works can be watched. One request reads a bounded share at the source and
 * says how many are `pending`: the list asks again, a few times, and stops; what stays
 * unread is shown as not verified, never as « on no platform ».
 */
export function useWorklistOffers(country: string, version: number, enabled = true) {
  const query = useApiQuery<WorklistOffers>('/media/watchlist/works/offers', {
    componentName: 'MediaWorklistOffers',
    enabled: enabled && Boolean(country),
    params: { country, scope: 'stream' },
    refreshOn: [version],
  });
  const { data, error, refetch } = query;
  const rounds = useRef({ key: '', count: 0 });
  useEffect(() => {
    if (!enabled || !data || data.pending === 0 || error) return;
    const key = `${country}:${version}`;
    if (rounds.current.key !== key) rounds.current = { key, count: 0 };
    if (rounds.current.count >= WORKLIST_OFFER_ROUNDS_MAX) return;
    const timer = setTimeout(() => {
      rounds.current.count += 1;
      void refetch().catch(() => {
        /* The read keeps its typed failure; the list shows what it holds. */
      });
    }, WORKLIST_OFFER_ROUND_MS);
    return () => clearTimeout(timer);
  }, [enabled, data, error, country, version, refetch]);
  return query;
}

export function useKeepWork() {
  return useApiMutation<undefined, WorklistItem>({ method: 'PUT', componentName: 'MediaWorklist' });
}

export function useDropWork() {
  return useApiMutation<undefined, void>({ method: 'DELETE', componentName: 'MediaWorklist' });
}
