'use client';

import { useCallback, useMemo, useState } from 'react';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import apiClient from '@/lib/api-client';
import {
  exchangeListSchema,
  readWholeExchange,
  type ExchangeItem,
  type ExchangeList,
} from '@/lib/memories/exchange-history';
import { readAnswer } from '@/lib/server-answer';

const HISTORY = '/exchange-history';
const NAME = 'useExchangeList';
const NOTHING: ExchangeItem[] = [];

/** The pages read after the first one, which they continue and no other. */
interface Following {
  after: ExchangeList;
  items: ExchangeItem[];
  next: string | null;
  loading: boolean;
  failed: boolean;
}

/** What follows `page`: what was already read after it, or nothing yet. */
function following(previous: Following | null, page: ExchangeList): Following {
  return previous !== null && previous.after === page
    ? previous
    : { after: page, items: NOTHING, next: page.next_cursor, loading: false, failed: false };
}

/**
 * What the person's exchange history holds, the newest first (ADR-416): the list of
 * the memory screen, a page at a time, narrowed by the words searched.
 *
 * The first page is the request's own answer: a new search is a new request, and
 * `revision` reads the same one again in place (the history was emptied, or switched).
 * A page is shown under the search it answers and under no other: the read door keeps
 * an answer on hand until another lands, so after a search that failed it still holds
 * the page of the search before. A read that failed withdraws the list and is said.
 * The pages read after the first continue THAT answer alone — a first page read again,
 * or another search, starts over, and a late page is dropped. Every answer is read
 * through its schema, and nothing is counted here: a page says whether more follow.
 *
 * @param search - The words to find; empty lists everything.
 * @param revision - What changes when the history itself did.
 */
export function useExchangeList(search: string, revision: string | number) {
  const params = useMemo(() => (search ? { q: search } : undefined), [search]);
  // The search the page on hand answers, written as its read lands.
  const [answered, setAnswered] = useState<string | null>(null);
  const landed = useCallback(() => setAnswered(search), [search]);
  const first = useApplicationAccountQuery<ExchangeList>(HISTORY, NAME, true, landed, {
    decode: exchangeListSchema,
    params,
    refreshOn: [revision],
  });
  const { isCurrent, refetch } = first;
  const failed = first.error !== null;
  const page = !failed && answered === search ? first.data : undefined;
  const [more, setMore] = useState<Following | null>(null);
  const continued = page ? following(more, page) : null;
  const cursor = continued?.next ?? null;
  const busy = continued?.loading ?? false;

  /** Read the page after the last one shown; a failure is said and can be tried again. */
  const loadMore = useCallback(async () => {
    if (!page || cursor === null || busy) return;
    setMore(previous => ({ ...following(previous, page), loading: true, failed: false }));
    try {
      const answer = readAnswer(
        exchangeListSchema,
        await apiClient.get<unknown>(HISTORY, {
          params: { ...(search ? { q: search } : {}), cursor },
        }),
        { method: 'GET', endpoint: HISTORY }
      );
      if (!isCurrent()) return;
      setMore(previous => {
        const base = following(previous, page);
        return {
          ...base,
          items: [...base.items, ...answer.items],
          next: answer.next_cursor,
          loading: false,
        };
      });
    } catch {
      if (!isCurrent()) return;
      setMore(previous => ({ ...following(previous, page), loading: false, failed: true }));
    }
  }, [page, cursor, busy, search, isCurrent]);

  /** Read the first page again after a read that failed; the failure stays said meanwhile. */
  const retry = useCallback(() => {
    void refetch().catch(() => undefined);
  }, [refetch]);

  const rest = continued?.items ?? NOTHING;
  const items = useMemo(() => (page ? [...page.items, ...rest] : NOTHING), [page, rest]);

  return {
    items,
    /** The first page of this search is on its way and nothing of it is on screen. */
    loading: first.loading,
    /** The list on screen is being read again in place, or a failed read tried again. */
    refreshing: first.refreshing,
    /** The first page could not be read: the list is withdrawn until a read lands. */
    failed,
    retry,
    hasMore: cursor !== null,
    loadingMore: busy,
    moreFailed: continued?.failed ?? false,
    loadMore,
    /** One exchange with all its words, for a text the list cut. */
    readWhole: readWholeExchange,
  };
}
