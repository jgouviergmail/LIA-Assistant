/**
 * useChatHistorySearch — state machine of the chat history search (QW-2).
 *
 * Owns everything the feature needs so the chat page only wires props:
 * - instant client-side filter over the LOADED messages (every word of the
 *   search, in any order, accent/case-insensitive via `normalizeSearchText`,
 *   matching the server semantics);
 * - a debounced term driving the in-bubble highlight and the server-search
 *   availability (min 2 chars, mirrors the backend constraint);
 * - the server search panel (keyset-paginated dated results) across EVERY
 *   discussion of the account (lot 12): a result found in another discussion
 *   opens it, leaving the jump (`lib/discussion-jump.ts`) that the arriving
 *   discussion takes once its history is loaded. The same search reads what
 *   the exchange history kept of a discussion since reset or deleted
 *   (ADR-417): such a result is read in the panel, it opens nothing;
 * - the "history view": jumping to a result replaces the message list with
 *   the page ENDING at that message (keyset `before = created_at + 1ms`),
 *   clears the filter so the surrounding context shows, retains the term as
 *   highlight, and offers "back to present". Sending a message while viewing
 *   history must call `returnToPresent` first (arbitration #1) — the page
 *   wraps its send handler with `ensurePresent`.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { useDebounce } from '@/hooks/useDebounce';
import type {
  ConversationPage,
  DiscussionSearchPage,
  DiscussionSearchResult,
} from '@/hooks/useConversation';
import { CHAT_SEARCH_MIN_CHARS, SEARCH_DEBOUNCE_MS } from '@/lib/constants';
import {
  requestDiscussionJump,
  subscribeDiscussionJumps,
  takeDiscussionJump,
} from '@/lib/discussion-jump';
import { logger } from '@/lib/logger';
import { foldedSearchWords, normalizeSearchText } from '@/lib/utils';
import type { Message } from '@/types/chat';

export interface UseChatHistorySearchParams {
  messages: Message[];
  /** Blocks jumps while a stream is active (a jump would tear the live turn). */
  isTyping: boolean;
  /** The discussion on screen: a result in it jumps here, any other opens its own. */
  currentDiscussionId: string | null;
  /** Opens another discussion; absent while leaving this one would cancel its turn. */
  openDiscussion?: (row: DiscussionSearchResult) => void;
  /** True once this discussion's history is loaded: a jump left for it then runs. */
  historyReady: boolean;
  searchDiscussions: (query: string, cursor?: string) => Promise<DiscussionSearchPage>;
  loadOlderMessages: (beforeCursor: string) => Promise<ConversationPage>;
  loadConversationPage: () => Promise<ConversationPage>;
  setMessages: (messages: Message[]) => void;
  setHasMoreOlder: (hasMore: boolean) => void;
  setOldestCursor: (cursor: string | null) => void;
}

export interface UseChatHistorySearchReturn {
  searchQuery: string;
  setSearchQuery: (value: string) => void;
  /** Term to highlight inside bubbles ('' when nothing should be marked). */
  highlightTerm: string;
  /** Loaded messages filtered by the instant client-side search. */
  displayedMessages: Message[];
  /** Number of loaded messages matching the query (0 when not searching). */
  loadedMatchCount: number;
  /** True when the "search entire history" affordance should be offered. */
  serverSearchAvailable: boolean;
  panelOpen: boolean;
  serverResults: DiscussionSearchResult[];
  serverHasMore: boolean;
  serverLoading: boolean;
  serverError: boolean;
  runServerSearch: () => Promise<void>;
  loadMoreServerResults: () => Promise<void>;
  closePanel: () => void;
  /** True while the list shows a jumped-to point of history. */
  historyView: boolean;
  jumpToResult: (row: DiscussionSearchResult) => Promise<void>;
  returnToPresent: () => Promise<void>;
  /** Awaited by the page's send wrapper: restores the present before a send
   *  while in history view (no-op otherwise). */
  ensurePresent: () => Promise<void>;
}

export function useChatHistorySearch(
  params: UseChatHistorySearchParams
): UseChatHistorySearchReturn {
  const {
    messages,
    isTyping,
    currentDiscussionId,
    openDiscussion,
    historyReady,
    searchDiscussions,
    loadOlderMessages,
    loadConversationPage,
    setMessages,
    setHasMoreOlder,
    setOldestCursor,
  } = params;

  const [searchQuery, setSearchQuery] = useState('');
  const debouncedQuery = useDebounce(searchQuery, SEARCH_DEBOUNCE_MS);

  const [panelOpen, setPanelOpen] = useState(false);
  const [serverResults, setServerResults] = useState<DiscussionSearchResult[]>([]);
  const [serverHasMore, setServerHasMore] = useState(false);
  const [serverCursor, setServerCursor] = useState<string | null>(null);
  const [serverLoading, setServerLoading] = useState(false);
  const [serverError, setServerError] = useState(false);

  const [historyView, setHistoryView] = useState(false);
  const [retainedTerm, setRetainedTerm] = useState('');
  // Prevents overlapping jump/return page swaps (double-click, slow network).
  const navInFlightRef = useRef(false);

  // Instant filter over the loaded window — the server's own reading: every word of
  // the search, in any order (ADR-417), folded as the server folds it.
  const soughtWords = useMemo(() => foldedSearchWords(searchQuery), [searchQuery]);
  const displayedMessages = useMemo(() => {
    if (soughtWords.length === 0) return messages;
    return messages.filter(msg => {
      const folded = normalizeSearchText(msg.content);
      return soughtWords.every(word => folded.includes(word));
    });
  }, [messages, soughtWords]);

  const loadedMatchCount = soughtWords.length > 0 ? displayedMessages.length : 0;

  // The server may always hold more than the loaded window: older messages, other
  // discussions, and what a reset or a deleted discussion said (ADR-417).
  const serverSearchAvailable = debouncedQuery.trim().length >= CHAT_SEARCH_MIN_CHARS;

  // A new (debounced) term invalidates any open results — the panel reruns on
  // demand rather than firing a request per keystroke.
  const [resultsTerm, setResultsTerm] = useState(debouncedQuery);
  if (resultsTerm !== debouncedQuery) {
    setResultsTerm(debouncedQuery);
    setPanelOpen(false);
    setServerResults([]);
    setServerHasMore(false);
    setServerCursor(null);
    setServerError(false);
  }

  const fetchServerPage = useCallback(
    async (before?: string) => {
      setServerLoading(true);
      setServerError(false);
      try {
        const page = await searchDiscussions(debouncedQuery.trim(), before);
        setServerResults(prev => (before ? [...prev, ...page.rows] : page.rows));
        setServerHasMore(page.hasMore);
        setServerCursor(page.nextCursor);
      } catch {
        // Transport error already logged by searchDiscussions — surface a state.
        setServerError(true);
      } finally {
        setServerLoading(false);
      }
    },
    [debouncedQuery, searchDiscussions]
  );

  const runServerSearch = useCallback(async () => {
    setPanelOpen(true);
    await fetchServerPage();
  }, [fetchServerPage]);

  const loadMoreServerResults = useCallback(async () => {
    if (!serverCursor || serverLoading) return;
    await fetchServerPage(serverCursor);
  }, [serverCursor, serverLoading, fetchServerPage]);

  const closePanel = useCallback(() => setPanelOpen(false), []);

  const applyPage = useCallback(
    (page: ConversationPage) => {
      setMessages(page.messages);
      setHasMoreOlder(page.hasMore);
      setOldestCursor(page.nextCursor);
    },
    [setMessages, setHasMoreOlder, setOldestCursor]
  );

  /** Show the page ENDING at a message of this discussion, its words marked. */
  const jumpHere = useCallback(
    async (createdAt: string, term: string) => {
      if (isTyping || navInFlightRef.current) return;
      navInFlightRef.current = true;
      try {
        // Keyset `before` is strictly `<`: +1ms makes the clicked message the
        // newest (bottom) row of the fetched page.
        const cursor = new Date(new Date(createdAt).getTime() + 1).toISOString();
        const page = await loadOlderMessages(cursor);
        if (page.messages.length === 0) {
          logger.warn('history_jump_empty_page', { cursor });
          return;
        }
        applyPage(page);
        setRetainedTerm(term);
        setHistoryView(true);
        setSearchQuery('');
        setPanelOpen(false);
      } finally {
        navInFlightRef.current = false;
      }
    },
    [isTyping, loadOlderMessages, applyPage]
  );

  const jumpToResult = useCallback(
    async (row: DiscussionSearchResult) => {
      // What the exchange history kept is in no thread any more: nothing to open.
      if (!row.in_discussion) return;
      const term = debouncedQuery.trim();
      if (row.conversation_id === currentDiscussionId) {
        await jumpHere(row.created_at, term);
        return;
      }
      // Leaving is the caller's to allow: it passes `openDiscussion` only when
      // leaving cancels nothing (`leavingCancelsTurn`).
      if (!openDiscussion) return;
      requestDiscussionJump({
        conversationId: row.conversation_id,
        createdAt: row.created_at,
        term,
      });
      setPanelOpen(false);
      openDiscussion(row);
    },
    [debouncedQuery, currentDiscussionId, jumpHere, openDiscussion]
  );

  // The arriving end of a jump made from another discussion's search: once this
  // discussion's history is on screen, its own jump (and no other) runs, once. A jump
  // left later while it is on screen (the notice banner's « open ») is heard and taken.
  useEffect(() => {
    if (!historyReady || currentDiscussionId === null) return;
    const take = () => {
      const jump = takeDiscussionJump(currentDiscussionId);
      if (jump) void jumpHere(jump.createdAt, jump.term);
    };
    take();
    return subscribeDiscussionJumps(take);
  }, [historyReady, currentDiscussionId, jumpHere]);

  const returnToPresent = useCallback(async () => {
    if (navInFlightRef.current) return;
    navInFlightRef.current = true;
    try {
      const page = await loadConversationPage();
      applyPage(page);
      setHistoryView(false);
      setRetainedTerm('');
    } finally {
      navInFlightRef.current = false;
    }
  }, [loadConversationPage, applyPage]);

  const ensurePresent = useCallback(async () => {
    if (historyView) {
      await returnToPresent();
    }
  }, [historyView, returnToPresent]);

  // An emptied field clears the highlight IMMEDIATELY — the debounced value
  // must never resurrect a query the user just erased (or the one a jump
  // consumed). While typing, the debounced term drives the (expensive)
  // re-render of the bubbles.
  const highlightTerm = historyView
    ? retainedTerm
    : searchQuery.trim()
      ? debouncedQuery.trim()
      : '';

  return {
    searchQuery,
    setSearchQuery,
    highlightTerm,
    displayedMessages,
    loadedMatchCount,
    serverSearchAvailable,
    panelOpen,
    serverResults,
    serverHasMore,
    serverLoading,
    serverError,
    runServerSearch,
    loadMoreServerResults,
    closePanel,
    historyView,
    jumpToResult,
    returnToPresent,
    ensurePresent,
  };
}
