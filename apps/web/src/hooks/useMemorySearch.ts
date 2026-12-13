'use client';

/**
 * The search over every memory on the memory screen (owner request 2026-12-12).
 *
 * The words are asked ONCE for every part — the rules and directives, the facts that last,
 * the facts that pass, what was said, LIA's journal — each answering a page of its matches
 * beside their exact count. A part is then paged further on its own route, by the offset of
 * what it already shows and never past its total. What `revision` names changing (a memory
 * acted on) reads the same words again in place; new words never show the parts of the
 * words before.
 */
import { useCallback, useMemo, useState } from 'react';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import apiClient from '@/lib/api-client';
import {
  foundExchangesSchema,
  foundJournalSchema,
  foundMemoriesSchema,
  memorySearchSchema,
  type MemorySearch,
  type SearchPart,
} from '@/lib/memories/memory-search';
import { readAnswer } from '@/lib/server-answer';
import type { z } from '@/lib/zod';

const SEARCH = '/memories/search';
const NAME = 'useMemorySearch';
/** The route a part is paged further by: named by its shape, never by a part. */
const FURTHER = `${SEARCH}/{part}`;

/** A page of one part and the exact count of its matches. */
interface Page<Item> {
  items: Item[];
  total: number;
}

/** What one part shows beyond its first page, and how its next read stands. */
interface Further<Item> extends Page<Item> {
  /** The first page these continue, and no other. */
  after: Page<Item>;
  loading: boolean;
  failed: boolean;
}

/** One part, as the screen draws it and pages it. */
interface PartState<Item> {
  found: Page<Item> | undefined;
  hasMore: boolean;
  loading: boolean;
  failed: boolean;
  load: () => Promise<void>;
}

/** Where one part stands: its first page continued, what it shows, what it holds in all. */
interface PartPage<Item> {
  found: Page<Item> | undefined;
  /** What was read after the first page, when it continues THAT page. */
  continued: Further<Item> | null;
  shown: number;
  total: number;
}

/**
 * One part's page: its first page, continued only by what was read after that very page (a
 * new answer starts the part again).
 *
 * @param first - The part's first page; undefined while none landed.
 * @param more - What was read after a first page.
 */
function partPage<Item>(
  first: Page<Item> | undefined,
  more: Further<Item> | null
): PartPage<Item> {
  if (!first) return { found: undefined, continued: null, shown: 0, total: 0 };
  const continued = more?.after === first ? more : null;
  if (!continued)
    return { found: first, continued: null, shown: first.items.length, total: first.total };
  return {
    found: { items: [...first.items, ...continued.items], total: continued.total },
    continued,
    shown: first.items.length + continued.items.length,
    total: continued.total,
  };
}

/** Every part joined into one search, or nothing until each has its first page. */
function joinedSearch(
  page: MemorySearch | undefined,
  parts: { [Part in SearchPart]: MemorySearch[Part] | undefined }
): MemorySearch | undefined {
  const { directives, lasting, passing, exchanges, journal } = parts;
  if (!page || !directives || !lasting || !passing || !exchanges || !journal) return undefined;
  return { query: page.query, directives, lasting, passing, exchanges, journal };
}

/** A further page of one part, read and refused at the door. */
async function readFurther<Item>(
  part: SearchPart,
  schema: z.ZodType<Page<Item>>,
  words: string,
  offset: number
): Promise<Page<Item>> {
  return readAnswer(
    schema,
    await apiClient.get<unknown>(`${SEARCH}/${part}`, { params: { q: words, offset } }),
    { method: 'GET', endpoint: FURTHER }
  );
}

/**
 * One part paged further: its first page continued by what was read after it.
 *
 * @param part - The part, which names its route.
 * @param schema - What a further page of it is read with.
 * @param first - Its first page, from the search's one answer; undefined while none landed.
 * @param words - The words of that answer.
 * @param isCurrent - Whether the account that asked is still the one on screen.
 */
function useFurtherPart<Item>(
  part: SearchPart,
  schema: z.ZodType<Page<Item>>,
  first: Page<Item> | undefined,
  words: string,
  isCurrent: () => boolean
): PartState<Item> {
  const [more, setMore] = useState<Further<Item> | null>(null);
  const page = useMemo(() => partPage(first, more), [first, more]);
  const busy = page.continued?.loading ?? false;

  const load = useCallback(async () => {
    if (!first || busy || page.shown >= page.total) return;
    const base = page.continued ?? {
      after: first,
      items: [],
      total: page.total,
      loading: false,
      failed: false,
    };
    setMore({ ...base, loading: true, failed: false });
    try {
      const answer = await readFurther(part, schema, words, page.shown);
      if (!isCurrent()) return;
      setMore({
        ...base,
        items: [...base.items, ...answer.items],
        total: answer.total,
        loading: false,
        failed: false,
      });
    } catch {
      if (!isCurrent()) return;
      setMore({ ...base, loading: false, failed: true });
    }
  }, [first, busy, page, part, schema, words, isCurrent]);

  return {
    found: page.found,
    hasMore: page.shown < page.total,
    loading: busy,
    failed: page.continued?.failed ?? false,
    load,
  };
}

/**
 * The search over every memory.
 *
 * @param words - The words searched; empty, nothing is asked.
 * @param revision - What changes when what the search reads did: it is then read again.
 */
export function useMemorySearch(words: string, revision: string | number) {
  const searching = words !== '';
  const params = useMemo(() => (searching ? { q: words } : undefined), [searching, words]);
  // The words the answer on hand was asked for, written as its read lands.
  const [answered, setAnswered] = useState<string | null>(null);
  const landed = useCallback(() => setAnswered(words), [words]);
  const first = useApplicationAccountQuery<MemorySearch>(SEARCH, NAME, searching, landed, {
    decode: memorySearchSchema,
    params,
    refreshOn: [revision],
  });
  const { isCurrent, refetch } = first;
  // Nothing searched says nothing: no failure, no wait, no page.
  const failed = searching && first.error !== null;
  const page = searching && !failed && answered === words ? first.data : undefined;

  const directives = useFurtherPart(
    'directives',
    foundMemoriesSchema,
    page?.directives,
    words,
    isCurrent
  );
  const lasting = useFurtherPart('lasting', foundMemoriesSchema, page?.lasting, words, isCurrent);
  const passing = useFurtherPart('passing', foundMemoriesSchema, page?.passing, words, isCurrent);
  const exchanges = useFurtherPart(
    'exchanges',
    foundExchangesSchema,
    page?.exchanges,
    words,
    isCurrent
  );
  const journal = useFurtherPart('journal', foundJournalSchema, page?.journal, words, isCurrent);

  const parts: Record<SearchPart, PartState<unknown>> = {
    directives,
    lasting,
    passing,
    exchanges,
    journal,
  };
  const found = joinedSearch(page, {
    directives: directives.found,
    lasting: lasting.found,
    passing: passing.found,
    exchanges: exchanges.found,
    journal: journal.found,
  });

  /** Read the first page again after a read that failed; the failure stays said meanwhile. */
  const retry = useCallback(() => {
    void refetch().catch(() => undefined);
  }, [refetch]);

  return {
    /** Every part, its pages joined; undefined while the words have no answer on hand. */
    found,
    /** The answer to these words is on its way and nothing of it is on screen. */
    loading: searching && first.loading,
    /** The parts on screen are being read again in place. */
    refreshing: searching && first.refreshing,
    /** The search could not be read: nothing is shown until a read lands. */
    failed,
    retry,
    hasMore: (part: SearchPart) => parts[part].hasMore,
    loadingMore: (part: SearchPart) => parts[part].loading,
    moreFailed: (part: SearchPart) => parts[part].failed,
    loadMore: (part: SearchPart) => parts[part].load(),
  };
}
