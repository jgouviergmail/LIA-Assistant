import { useEffectRequest } from '@/hooks/useEffectRequest';
import { useState, useCallback, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError, apiClient } from '@/lib/api-client';
import { Message, type GeneratedDocument, type GeneratedImage } from '@/types/chat';
import type { ConversationMessage } from '@/types/conversation-message';
import type { SkillProposalCard } from '@/lib/skill-proposals/types';
import { useAuth } from '@/hooks/useAuth';
import { CHAT_SEARCH_RESULTS_PAGE_SIZE } from '@/lib/constants';
import { executionTraceFromMetadata } from '@/lib/execution-trace-hydration';
import { performedEffectsFromMetadata } from '@/lib/performed-effects-hydration';
import { logger } from '@/lib/logger';
import { useLoggingContext } from '@/lib/logging-context';
import { conversationParams, conversationScopeKey } from '@/lib/conversation-selection';
import { useScopedRequest } from '@/hooks/useScopedRequest';
import type { ConversationSelection, ConversationSummary } from '@/types/conversation';

/** Page size requested from /conversations/me/messages.
 *
 * Used for both the initial load and each scroll-up fetch. Should stay aligned
 * with the backend default ``CONVERSATION_HISTORY_DEFAULT_LIMIT`` (configured
 * via env, see ``src/core/config/advanced.py`` → ``conversation_history_default_limit``).
 * The backend still enforces ``CONVERSATION_HISTORY_MAX_LIMIT`` as a hard cap,
 * so an over-shoot from the client is harmless but wastes the round-trip.
 */
const CONVERSATION_PAGE_SIZE = 50;

/**
 * A 404 means « no conversation yet » — the one failure that is an answer.
 * Read structurally: the client throws `ApiError` (`status`), and doubles may
 * still throw an axios-like error (`response.status`).
 */
function isNotFound(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const { status, response } = error as { status?: unknown; response?: { status?: unknown } };
  return status === 404 || response?.status === 404;
}

/** Explicit discussions and retired requests never degrade to an empty history. */
function mustSurfaceReadFailure(
  error: unknown,
  strict: boolean,
  selection?: ConversationSelection
): boolean {
  return (
    strict ||
    selection !== undefined ||
    (error instanceof DOMException && error.name === 'AbortError')
  );
}

/**
 * Hook for managing conversation state and persistence
 */

export type Conversation = ConversationSummary;

/**
 * Narrow the untyped JSONB message metadata to the archived card payloads
 * (generated images/documents, browser screenshot). Pure, module-level: keeps
 * the message mapper's cyclomatic complexity bounded, and names the same
 * shapes the live SSE path uses so the two boundaries cannot drift. A proactive
 * message (an image a connection shared, ADR-316) reaches the thread through
 * the sync since ADR-320, as its archived row — through this very helper.
 */
export function archivedCardsFromMetadata(metadata: Record<string, unknown> | null | undefined): {
  generatedImages?: GeneratedImage[];
  generatedDocuments?: GeneratedDocument[];
  skillProposals?: SkillProposalCard[];
  browserScreenshot?: { url: string; alt: string };
} {
  return {
    generatedImages: metadata?.generated_images as GeneratedImage[] | undefined,
    generatedDocuments: metadata?.generated_documents as GeneratedDocument[] | undefined,
    skillProposals: metadata?.skill_proposals as SkillProposalCard[] | undefined,
    browserScreenshot: metadata?.browser_screenshot as { url: string; alt: string } | undefined,
  };
}

// The wire shape lives in an import-free module the E2E project can read.
export type { ConversationMessage };

export interface ConversationTotals {
  conversation_id: string;
  conversation_revision?: number;
  user_message_count?: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_tokens_cache: number;
  total_cost_eur: number;
  total_google_api_requests: number;
  // Context-usage pill (2026-05): current checkpoint token footprint vs
  // dynamic compaction threshold. Null when no checkpoint exists yet.
  context_tokens?: number | null;
  context_threshold?: number | null;
}

/** Result of a single page fetch from /conversations/me/messages.
 *
 * ``hasMore`` and ``nextCursor`` come straight from the backend response and
 * drive scroll-up pagination. ``messages`` are already in display order
 * (oldest → newest, ready to render without further sorting).
 */
export interface ConversationPage {
  messages: Message[];
  hasMore: boolean;
  /** ISO-8601 timestamp of the oldest message in this page. Pass it back as
   *  ``before`` on the next call to retrieve older messages. ``null`` once
   *  the start of the conversation has been reached.
   */
  nextCursor: string | null;
}

/**
 * One message the history search found, with the discussion it was said in (lot 12).
 *
 * Since ADR-417 the search also reads what the exchange history kept of a discussion
 * since reset or deleted: such a result is no longer in a thread (`in_discussion` is
 * false), its `content` is its words, and there is nothing to open.
 */
export interface DiscussionSearchResult {
  message_id: string;
  role: 'user' | 'assistant' | 'system';
  /** The message as the chat shows it; its words once it left its discussion. */
  content: string;
  created_at: string;
  conversation_id: string;
  /** Main or a secondary discussion; null when that discussion was deleted since. */
  conversation_kind: 'main' | 'secondary' | null;
  /** A secondary discussion's title; null for Main, whose label is translated. */
  conversation_title: string | null;
  /** The discussion's current generation; null when it was deleted since. */
  conversation_revision: number | null;
  /** Whether the chat still shows the message in its discussion. */
  in_discussion: boolean;
}

/** One page of the history search across every discussion (lot 12).
 *
 * Rows keep the raw API shape and DESC order (newest first) — the results
 * panel renders them as a dated list, not as chat bubbles.
 */
export interface DiscussionSearchPage {
  rows: DiscussionSearchResult[];
  hasMore: boolean;
  /** Pass back as ``cursor`` to fetch the next (older) results page. */
  nextCursor: string | null;
}

export interface UseConversationReturn {
  conversation: Conversation | null;
  isLoading: boolean;
  /** True while a scroll-up fetch is in flight. Use to disable the loader and
   *  prevent overlapping requests when the user scrolls fast. */
  isLoadingOlder: boolean;
  /** Initial page load with pagination metadata. Use this on first mount so
   *  the caller knows whether more history exists. */
  loadConversationPage: () => Promise<ConversationPage>;
  /** Fetch the next older page using a keyset cursor. ``beforeCursor`` is the
   *  ``nextCursor`` from the previous response. No-op (returns an empty page
   *  with ``hasMore=false``) if a fetch is already in flight. */
  loadOlderMessages: (beforeCursor: string) => Promise<ConversationPage>;
  /** The newest page for a sync of the thread (ADR-320). Unlike
   *  ``loadConversationPage`` a transport failure THROWS: an empty page
   *  would read as « the conversation is empty ». A 404 is an empty page. */
  readNewestPage: () => Promise<ConversationPage>;
  /** History search across EVERY discussion of the account (lot 12):
   *  accent/case-insensitive substring match, newest first, keyset-paginated by
   *  an opaque cursor. Throws on transport errors (the caller owns the error
   *  state). */
  searchDiscussions: (query: string, cursor?: string) => Promise<DiscussionSearchPage>;
  loadConversationTotals: () => Promise<ConversationTotals | null>;
  resetConversation: () => Promise<void>;
}

export const useConversation = (selection?: ConversationSelection): UseConversationReturn => {
  const { user } = useAuth();
  const scopedRequest = useScopedRequest(conversationScopeKey(user?.id, selection));
  const { t } = useTranslation();
  const { withContext } = useLoggingContext();
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  // Mutex ref guarding overlapping scroll-up fetches. ``setIsLoadingOlder``
  // alone races with rapid scroll because React state updates are async —
  // the ref takes effect immediately so two near-simultaneous scroll events
  // produce a single API call.
  const isLoadingOlderRef = useRef(false);

  /**
   * Load current conversation metadata
   */
  const loadConversation = useCallback(
    async (signal?: AbortSignal) => {
      if (!user) {
        return null;
      }

      try {
        const response = await scopedRequest(scopeSignal =>
          apiClient.get<Conversation>(
            selection
              ? `/conversations/${encodeURIComponent(selection.conversation_id)}`
              : '/conversations/me',
            { signal: signal ? AbortSignal.any([signal, scopeSignal]) : scopeSignal }
          )
        );
        if (signal?.aborted) return null;
        setConversation(response || null);
        return response;
      } catch (error) {
        if (signal?.aborted) return null;
        logger.error(
          'conversation_load_failed',
          error as Error,
          withContext({
            component: 'useConversation',
            userId: user.id,
          })
        );
        return null;
      }
    },
    [user, withContext, selection, scopedRequest]
  );

  /**
   * Map an API message row to the UI ``Message`` shape.
   *
   * Shared between the initial page load and scroll-up pagination.
   */
  const toUiMessage = useCallback(
    (msg: ConversationMessage): Message => ({
      id: msg.id,
      content: msg.content,
      role: msg.role,
      timestamp: new Date(msg.created_at),
      // Assistant messages don't have avatar
      // User messages use profile picture if available
      avatar: msg.role === 'user' ? user?.picture_url || undefined : undefined,
      // Token usage and cost from backend (snake_case -> camelCase)
      tokensIn: msg.tokens_in ?? undefined,
      tokensOut: msg.tokens_out ?? undefined,
      tokensCache: msg.tokens_cache ?? undefined,
      costEur: msg.cost_eur ?? undefined,
      googleApiRequests: msg.google_api_requests ?? undefined,
      // Per-message STT cost (remote-STT user messages only). The
      // ``source: 'voice'`` flag is what gates the 🎤 badge in
      // ChatMessage; we set it from `stt_provider` (and mirror the
      // duration into ``audioDurationSeconds`` for back-compat with the
      // pre-existing voice indicator).
      ...(msg.stt_provider ? { source: 'voice' as const } : {}),
      sttProvider: msg.stt_provider ?? null,
      sttAudioDurationSeconds: msg.stt_audio_duration_seconds ?? null,
      sttCostEur: msg.stt_cost_eur ?? null,
      audioDurationSeconds: msg.stt_audio_duration_seconds ?? undefined,
      // Per-message TTS cost (assistant bubble badge — paid providers only).
      ttsProvider: msg.tts_provider ?? null,
      ttsModel: msg.tts_model ?? null,
      ttsCharacters: msg.tts_characters ?? null,
      ttsCostEur: msg.tts_cost_eur ?? null,
      // Message metadata (HITL responses, run_id, etc.) - API uses alias
      // "message_metadata". `message_db_id` mirrors the live-stream done
      // metadata (QW-5): history rows ARE DB rows, so their id is the target
      // of the feedback endpoint.
      metadata: { ...(msg.message_metadata ?? {}), message_db_id: msg.id },
      // Persisted ⚙ execution trace (ADR-133 V2) — labels re-resolved from the
      // stored i18n keys so history rows render the same disclosure as live ones
      executionTrace: executionTraceFromMetadata(msg.message_metadata, t),
      performedEffects: performedEffectsFromMetadata(msg.message_metadata),
      // AI-generated cards persisted in message_metadata for history display
      // (images, documents, browser screenshot) — narrowed in one pure helper
      // so this mapper keeps a bounded complexity.
      ...archivedCardsFromMetadata(msg.message_metadata),
    }),
    [user, t]
  );

  /**
   * Internal: fetch a single page of messages.
   *
   * Calls ``GET /conversations/me/messages`` with optional ``before`` keyset
   * cursor and returns ``{messages, hasMore, nextCursor}``. Messages come
   * back from the API newest-first and are reversed to display order
   * (oldest → newest) before being returned.
   */
  const fetchPage = useCallback(
    async (before?: string, strict = false): Promise<ConversationPage> => {
      if (!user) {
        return { messages: [], hasMore: false, nextCursor: null };
      }

      try {
        const params: { limit: number; before?: string } = { limit: CONVERSATION_PAGE_SIZE };
        if (before) {
          params.before = before;
        }
        const response = await scopedRequest(signal =>
          apiClient.get<{
            messages: ConversationMessage[];
            conversation_id: string;
            total_count: number;
            has_more: boolean;
            next_cursor: string | null;
          }>('/conversations/me/messages', {
            params: { ...params, ...conversationParams(selection) },
            signal,
          })
        );

        // Backend returns DESC (newest first). Reverse to display order.
        const messages: Message[] = response.messages.slice().reverse().map(toUiMessage);

        // First-page load is an operational event of interest (perf, user-issue
        // triage) — surface it at ``info``. Subsequent scroll-up pages are
        // higher-frequency and noisier, so log them at ``debug`` instead.
        const logMethod = before ? logger.debug : logger.info;
        logMethod(
          before ? 'conversation_older_loaded' : 'conversation_history_loaded',
          withContext({
            component: 'useConversation',
            messageCount: messages.length,
            conversationId: response.conversation_id,
            hasMore: response.has_more,
            before: before ?? null,
          })
        );

        return {
          messages,
          hasMore: response.has_more,
          nextCursor: response.next_cursor,
        };
      } catch (error: unknown) {
        // 404 is expected for new users without conversation - not an error
        if (!selection && isNotFound(error)) {
          logger.debug(
            'conversation_not_found',
            withContext({
              component: 'useConversation',
              reason: 'no_conversation_yet',
            })
          );
          return { messages: [], hasMore: false, nextCursor: null };
        }
        if (mustSurfaceReadFailure(error, strict, selection)) throw error;

        logger.error(
          before ? 'conversation_older_load_failed' : 'conversation_history_load_failed',
          error as Error,
          withContext({
            component: 'useConversation',
            userId: user.id,
            before: before ?? null,
          })
        );
        return { messages: [], hasMore: false, nextCursor: null };
      }
    },
    [user, withContext, toUiMessage, selection, scopedRequest]
  );

  /**
   * Load the newest page of conversation history with pagination metadata.
   *
   * Use on first mount or when refreshing the chat from scratch — the caller
   * gets ``hasMore`` and ``nextCursor`` so it can wire up scroll-up.
   */
  const loadConversationPage = useCallback(async (): Promise<ConversationPage> => {
    setIsLoading(true);
    try {
      return await fetchPage();
    } finally {
      setIsLoading(false);
    }
  }, [fetchPage]);

  /**
   * Fetch the next older page using a keyset cursor.
   *
   * ``beforeCursor`` is the ``nextCursor`` from the previous response. The
   * mutex ref guards against overlapping requests when the user scrolls
   * fast — a second concurrent call returns an empty page immediately.
   */
  const loadOlderMessages = useCallback(
    async (beforeCursor: string): Promise<ConversationPage> => {
      if (!user) {
        return { messages: [], hasMore: false, nextCursor: null };
      }
      if (isLoadingOlderRef.current) {
        return { messages: [], hasMore: false, nextCursor: null };
      }
      isLoadingOlderRef.current = true;
      setIsLoadingOlder(true);
      try {
        return await fetchPage(beforeCursor);
      } finally {
        isLoadingOlderRef.current = false;
        setIsLoadingOlder(false);
      }
    },
    [user, fetchPage]
  );

  const readNewestPage = useCallback(() => fetchPage(undefined, true), [fetchPage]);

  /**
   * The history search across EVERY discussion of the account (lot 12).
   *
   * Returns raw DESC rows for the results panel, each naming its discussion; the
   * same matching as the history search (QW-2). Errors are logged and rethrown so
   * the caller can surface its own error state.
   */
  const searchDiscussions = useCallback(
    async (query: string, cursor?: string): Promise<DiscussionSearchPage> => {
      if (!user) {
        return { rows: [], hasMore: false, nextCursor: null };
      }
      try {
        const params: { q: string; limit: number; cursor?: string } = {
          q: query,
          limit: CHAT_SEARCH_RESULTS_PAGE_SIZE,
        };
        if (cursor) {
          params.cursor = cursor;
        }
        const response = await scopedRequest(signal =>
          apiClient.get<{
            results: DiscussionSearchResult[];
            has_more: boolean;
            next_cursor: string | null;
          }>('/conversations/me/search', { params, signal })
        );

        return {
          rows: response.results,
          hasMore: response.has_more,
          nextCursor: response.next_cursor,
        };
      } catch (error: unknown) {
        logger.error(
          'conversation_search_failed',
          error as Error,
          withContext({ component: 'useConversation', queryLength: query.length })
        );
        throw error;
      }
    },
    [user, withContext, scopedRequest]
  );

  /**
   * Load conversation totals (aggregate tokens and cost)
   */
  const loadConversationTotals = useCallback(async (): Promise<ConversationTotals | null> => {
    if (!user) {
      return null;
    }

    try {
      const response = await scopedRequest(signal =>
        apiClient.get<ConversationTotals>('/conversations/me/totals', {
          params: conversationParams(selection),
          signal,
        })
      );
      if (
        selection &&
        (response.conversation_id !== selection.conversation_id ||
          response.conversation_revision !== selection.conversation_revision)
      ) {
        throw new ApiError('Totals do not match the selected discussion generation', 409);
      }

      logger.debug(
        'conversation_totals_loaded',
        withContext({
          component: 'useConversation',
          conversationId: response.conversation_id,
          totalCostEur: response.total_cost_eur,
        })
      );

      return response;
    } catch (error: unknown) {
      if (selection || (error instanceof DOMException && error.name === 'AbortError')) throw error;
      // 404 is expected for new users without conversation
      if (error && typeof error === 'object' && 'response' in error) {
        const axiosError = error as { response?: { status?: number } };
        if (axiosError.response?.status === 404) {
          logger.debug(
            'conversation_totals_not_found',
            withContext({
              component: 'useConversation',
              reason: 'no_conversation_yet',
            })
          );
          return null;
        }
      }

      logger.error(
        'conversation_totals_load_failed',
        error as Error,
        withContext({
          component: 'useConversation',
          userId: user.id,
        })
      );
      return null;
    }
  }, [user, withContext, selection, scopedRequest]);

  /**
   * Reset conversation (soft delete + purge history)
   * Note: Confirmation dialog should be handled by the calling component
   */
  const resetConversation = useCallback(async () => {
    if (!user) {
      throw new Error('User not authenticated');
    }

    try {
      // Always call API - server handles the case where no conversation exists
      if (selection) throw new Error('Explicit discussions use the reviewed lifecycle operation');
      await apiClient.post('/conversations/me/reset');

      logger.info(
        'conversation_reset',
        withContext({
          component: 'useConversation',
          conversationId: conversation?.id ?? 'none',
          previousMessageCount: conversation?.message_count ?? 0,
        })
      );

      // Clear local state
      setConversation(null);
    } catch (error) {
      logger.error(
        'conversation_reset_failed',
        error as Error,
        withContext({
          component: 'useConversation',
          conversationId: conversation?.id ?? 'unknown',
        })
      );
      throw error; // Re-throw for parent component to handle
    }
  }, [user, conversation, withContext, selection]);

  /**
   * Load conversation metadata on mount
   */
  useEffectRequest(loadConversation);

  return {
    conversation,
    isLoading,
    isLoadingOlder,
    loadConversationPage,
    loadOlderMessages,
    readNewestPage,
    searchDiscussions,
    loadConversationTotals,
    resetConversation,
  };
};
