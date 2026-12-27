/**
 * SSE (Server-Sent Events) Chat API Client
 * Handles streaming responses from the agents endpoint
 */

import { ChatStreamChunk, ChatRequest } from '@/types/chat';
import apiClient, { redirectToLogin } from '@/lib/api-client';
import { logger } from '@/lib/logger';
import { CHAT_SSE_STALL_TIMEOUT_MS } from '@/lib/constants';
import { applicationDeviceHeaders } from '@/lib/application-device-identity';
import { recordingDeviceSnapshot } from '@/lib/application-recording-device';
import type { ConversationSelection } from '@/types/conversation';
import { conversationParams, conversationQuery } from '@/lib/conversation-selection';
import {
  CEILING_MESSAGE_KEYS,
  INSTANCE_BUDGET_EXHAUSTED,
  USAGE_LIMIT_EXCEEDED,
} from '@/lib/spend-ceiling';

// `??`, not `||`: empty string = same-origin relative URLs (see api-config.ts).
const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';
const SSE_ENDPOINT = `${API_BASE_URL}/api/v1/agents/chat/stream`;

/**
 * Custom error class for chat stream errors with i18n support.
 * Consumer components should use the i18nKey to translate the message.
 */
export class ChatStreamError extends Error {
  /** i18n key for translation (e.g., 'errors.chat.session_expired') */
  readonly i18nKey: string;
  /** Optional interpolation params for i18n (e.g., { status: 500 }) */
  readonly i18nParams?: Record<string, string | number>;
  /**
   * Present on RunInProgressError (HTTP 409, ADR-117 Lot 2): the transport
   * id of the in-flight run — the caller reattaches to it instead of
   * surfacing an error.
   */
  readonly activeStreamId?: string;
  readonly activeRun?: ActiveRunStatus;

  constructor(
    name: string,
    i18nKey: string,
    fallbackMessage: string,
    i18nParams?: Record<string, string | number>,
    activeStreamId?: string,
    activeRun?: ActiveRunStatus
  ) {
    super(fallbackMessage);
    this.name = name;
    this.i18nKey = i18nKey;
    this.i18nParams = i18nParams;
    this.activeStreamId = activeStreamId;
    this.activeRun = activeRun;
  }
}

/**
 * Turn a 429 into the right error: a personal quota, or an instance pause.
 *
 * Two different refusals share this status. A personal quota keeps the
 * historical plain-string detail; an instance-wide pause ships a structured
 * one (same shape as the 409 active-run contract), because "contact your
 * administrator" is wrong when the whole deployment is paused until the next
 * UTC day and nothing anyone does today changes it.
 *
 * An unreadable body (proxy page, empty response) falls back to the personal
 * mapping rather than losing the 429.
 */
async function usageLimitError(response: Response): Promise<ChatStreamError> {
  let isInstancePause = false;
  try {
    const body = (await response.json()) as { detail?: { error_code?: string } | string };
    isInstancePause =
      typeof body?.detail === 'object' && body.detail?.error_code === INSTANCE_BUDGET_EXHAUSTED;
  } catch {
    isInstancePause = false;
  }
  // The sentences are the ones an error event of the stream reads (one door).
  return isInstancePause
    ? new ChatStreamError(
        'InstanceBudgetExhaustedError',
        CEILING_MESSAGE_KEYS[INSTANCE_BUDGET_EXHAUSTED],
        'The demo reached its daily budget. Please come back tomorrow.'
      )
    : new ChatStreamError(
        'UsageLimitExceededError',
        CEILING_MESSAGE_KEYS[USAGE_LIMIT_EXCEEDED],
        'You have reached your usage limit. Contact your administrator.'
      );
}

/**
 * Active background run of the user's conversation (ADR-117 Lot 2).
 * `stream_id` is null when the run relays no chunk (a ticket, a voice relay):
 * LIA is busy, and there is no stream to reattach to.
 */
export interface ActiveRunStatus {
  active: boolean;
  stream_id?: string | null;
  run_id?: string;
  conversation_id?: string | null;
  conversation_revision?: number | null;
  conversation_kind?: 'main' | 'secondary' | null;
  title?: string | null;
  phase?: string | null;
  can_resume?: boolean;
  can_cancel?: boolean;
  selected?: boolean;
}

/** HTTP refusals are transport policy, independent of owning/reading a stream. */
async function chatResponseError(response: Response): Promise<ChatStreamError> {
  if (response.status === 429) return usageLimitError(response);
  if (response.status === 409) return occupiedRunError(response);
  const known: Partial<Record<number, readonly [string, string, string]>> = {
    401: [
      'AuthenticationError',
      'errors.chat.session_expired',
      'Your session has expired. Please log in again.',
    ],
    403: [
      'AccountInactiveError',
      'errors.chat.account_inactive',
      'Your account is disabled. Check your emails for more information or contact an administrator.',
    ],
    503: [
      'ServiceUnavailableError',
      'errors.chat.service_unavailable',
      'The service is temporarily unavailable. Please try again in a moment.',
    ],
  };
  const refusal = known[response.status];
  if (refusal) return new ChatStreamError(...refusal);
  if (response.status >= 500)
    return new ChatStreamError(
      'ServerError',
      'errors.chat.server_error',
      `Server error (${response.status}). Please try again.`,
      { status: response.status }
    );
  return new ChatStreamError(
    'HttpError',
    'errors.chat.http_error',
    `HTTP Error ${response.status}: ${response.statusText}`,
    { status: response.status, statusText: response.statusText }
  );
}

/** A conflict keeps the admitted coordinate; a caller decides whether it may rejoin. */
async function occupiedRunError(response: Response): Promise<ChatStreamError> {
  let activeRun: ActiveRunStatus | undefined;
  try {
    const body = (await response.json()) as { detail?: { active_run?: ActiveRunStatus } };
    activeRun = body?.detail?.active_run;
  } catch {
    // A proxy's unreadable refusal must not grant permission to attach.
  }
  return new ChatStreamError(
    'RunInProgressError',
    'errors.chat.run_in_progress',
    'LIA is already working. Your message was not sent — try again in a moment.',
    undefined,
    activeRun?.stream_id ?? undefined,
    activeRun
  );
}

/** Diagnostic facts only: no received body, query, error wording or token text. */
function logStreamChunk(chunk: ChatStreamChunk): void {
  if (chunk.type === 'error') {
    // The code travels in the metadata (a spend ceiling, a stale decision, a
    // stop); an error that names none is a sentence the server localized.
    const metadata = chunk.metadata as Record<string, unknown> | null | undefined;
    logger.error('chat_sse_error_chunk', undefined, {
      component: 'ChatSSEClient',
      code: metadata?.error_code,
    });
  } else if (chunk.type === 'done') {
    logger.debug('chat_sse_stream_complete', { component: 'ChatSSEClient' });
  } else if (chunk.type === 'execution_step') {
    // The wire's metadata variants are objects; this view permits optional
    // diagnostic keys without claiming a type for any received value.
    const metadata = chunk.metadata as Record<string, unknown> | undefined;
    logger.debug('chat_sse_execution_step', {
      component: 'ChatSSEClient',
      step_type: metadata?.step_type,
      step_name: metadata?.step_name,
      i18n_key: metadata?.i18n_key,
      category: metadata?.category,
    });
  } else if (!['token', 'hitl_question_token', 'content_replacement'].includes(chunk.type)) {
    logger.debug('chat_sse_unknown_chunk_type', {
      component: 'ChatSSEClient',
      chunk_type: chunk.type,
    });
  }
}

/**
 * Request cancellation of the caller's in-flight background run (stop
 * button, ADR-117 Lot 3). The server resolves the active run itself.
 * Fail-closed: any error reads as "nothing was cancelled" — the caller
 * then falls back to the legacy local abort.
 */
export async function cancelActiveRun(
  selection?: ConversationSelection
): Promise<{ cancelled: boolean }> {
  try {
    const response = await fetch(
      `${API_BASE_URL}/api/v1/agents/runs/active/cancel${conversationQuery(selection)}`,
      {
        method: 'POST',
        credentials: 'include',
      }
    );
    if (!response.ok) {
      return { cancelled: false };
    }
    const body = (await response.json()) as { cancelled?: boolean };
    return { cancelled: body?.cancelled === true };
  } catch (error) {
    logger.warn('cancel_active_run_failed', {
      component: 'ChatSSEClient',
      error: String(error),
    });
    return { cancelled: false };
  }
}

/**
 * Fetch the pending HITL interrupt for approval-card rehydration (Lot 1
 * P1-V1). The `hitl_interrupt_metadata` SSE chunk is not part of archived
 * history — after a reload only this endpoint can rebuild the card. Returns
 * the raw wire payload (normalized by lib/hitl-payload), null when nothing
 * is pending, and rejects on failure so a failed read cannot erase a card.
 */
export async function fetchPendingHitl(
  signal?: AbortSignal,
  selection?: ConversationSelection
): Promise<unknown | null> {
  return apiClient.get<unknown>('/agents/hitl/pending', {
    signal,
    ...(selection ? { params: conversationParams(selection) } : {}),
  });
}

/**
 * Check whether a background run is in flight for the user's conversation.
 * Called at chat-page mount (and on visibility change) to trigger reattach,
 * and polled by the companion to show that LIA is working. A run without a
 * stream stays active — the reattach itself requires a stream id.
 * Fail-closed: any error reads as "no active run" (the page then behaves
 * exactly as before ADR-117 Lot 2).
 */
export async function fetchActiveRun(selection?: ConversationSelection): Promise<ActiveRunStatus> {
  try {
    const response = await fetch(
      `${API_BASE_URL}/api/v1/agents/runs/active${conversationQuery(selection)}`,
      {
        method: 'GET',
        credentials: 'include',
      }
    );
    if (!response.ok) {
      return { active: false };
    }
    const body = (await response.json()) as ActiveRunStatus;
    return body?.active ? body : { active: false };
  } catch (error) {
    logger.warn('active_run_check_failed', {
      component: 'ChatSSEClient',
      error: String(error),
    });
    return { active: false };
  }
}

export class ChatSSEClient {
  private abortController: AbortController | null = null;
  private isConnected = false;
  private owns(controller: AbortController): boolean {
    return this.abortController === controller && !controller.signal.aborted;
  }

  /**
   * Stream chat response via SSE
   * @param request Chat request with message and session info
   * @param onChunk Callback for each SSE chunk received
   * @param onError Callback for errors
   * @param onDone Callback when stream completes
   */
  async streamChat(
    request: ChatRequest,
    onChunk: (chunk: ChatStreamChunk) => void,
    onError: (error: Error) => void,
    onDone: () => void
  ): Promise<void> {
    try {
      // Build SSE URL with GET parameters (EventSource doesn't support POST)
      // Alternative: use fetch with ReadableStream
      await this.streamChatWithFetch(request, onChunk, onError, onDone);
    } catch (error) {
      logger.error('chat_sse_stream_error', error instanceof Error ? error : undefined, {
        component: 'ChatSSEClient',
      });
      onError(error instanceof Error ? error : new Error('Unknown error'));
    }
  }

  /**
   * Stream chat using Fetch API with ReadableStream
   * More flexible than EventSource (supports POST, headers, etc.)
   */
  private async streamChatWithFetch(
    request: ChatRequest,
    onChunk: (chunk: ChatStreamChunk) => void,
    onError: (error: Error) => void,
    onDone: () => void
  ): Promise<void> {
    this.cancel();
    const controller = new AbortController();
    this.abortController = controller;
    try {
      const response = await fetch(SSE_ENDPOINT, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...applicationDeviceHeaders('/agents/chat/stream'),
        },
        credentials: 'include', // Important: send session cookie
        body: JSON.stringify({
          ...request,
          recording_device: recordingDeviceSnapshot(request.user_id),
        }),
        signal: controller.signal,
      });

      if (!this.owns(controller)) {
        await response.body?.cancel();
        return;
      }

      if (!response.ok) throw await chatResponseError(response);

      if (!response.body) {
        throw new Error('Response body is null');
      }

      this.isConnected = true;
      await this.readSseStream(response, controller, onChunk, onDone);
    } catch (error) {
      if (this.owns(controller)) this.handleStreamError(error, onError);
    } finally {
      if (this.abortController === controller) this.abortController = null;
    }
  }

  /**
   * Reattach to an in-flight background run (ADR-117 Lot 2).
   *
   * GET variant of the chat stream: full replay of the run's backlog, then
   * the live tail. The server marks the replay→live boundary with the
   * `: replay-end` transport comment (surfaced via onReplayEnd so the
   * caller lifts its replay-mode side-effect suppression).
   *
   * @param streamId Transport id from GET /agents/runs/active (or a 409)
   * @param onChunk Callback for each SSE chunk received
   * @param onError Callback for errors
   * @param onDone Callback when stream completes
   * @param onReplayEnd Callback fired once at the replay→live boundary
   */
  async reattachStream(
    streamId: string,
    onChunk: (chunk: ChatStreamChunk) => void,
    onError: (error: Error) => void,
    onDone: () => void,
    onReplayEnd?: () => void,
    selection?: ConversationSelection
  ): Promise<void> {
    this.cancel();
    const controller = new AbortController();
    this.abortController = controller;
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/agents/runs/${encodeURIComponent(streamId)}/stream${conversationQuery(selection)}`,
        {
          method: 'GET',
          credentials: 'include',
          signal: controller.signal,
        }
      );

      if (!this.owns(controller)) {
        await response.body?.cancel();
        return;
      }

      if (!response.ok) {
        if (response.status === 401) {
          throw new ChatStreamError(
            'AuthenticationError',
            'errors.chat.session_expired',
            'Your session has expired. Please log in again.'
          );
        }
        // 404 = the run finished (or never existed) between the active-run
        // check and this call — the history reload owns that content now.
        throw new ChatStreamError(
          'RunGoneError',
          'errors.chat.run_gone',
          'This response finished in the background. Reloading the history.',
          { status: response.status }
        );
      }

      if (!response.body) {
        throw new Error('Response body is null');
      }

      this.isConnected = true;
      await this.readSseStream(response, controller, onChunk, onDone, onReplayEnd);
    } catch (error) {
      if (this.owns(controller)) this.handleStreamError(error, onError);
    } finally {
      if (this.abortController === controller) this.abortController = null;
    }
  }

  /**
   * Shared SSE reader loop (POST send + GET reattach).
   * Parses `data:` frames into ChatStreamChunk, ignores heartbeats/retry
   * hints, and surfaces the `: replay-end` transport comment (Lot 2).
   */
  /**
   * One `reader.read()`, bounded by the stall budget.
   *
   * A frozen tab leaves the read promise pending forever — neither resolved
   * nor rejected — so the UI would stay in `streaming` with no way back. On
   * expiry the reader is cancelled (releasing the connection) and a typed
   * error is raised, which `handleStreamError` forwards to the caller.
   *
   * @param reader Active body reader for the SSE response.
   * @returns The read result, when it arrives in time.
   * @throws ChatStreamError `StreamStalledError` once the budget elapses.
   */
  private async readWithStallGuard(
    reader: ReadableStreamDefaultReader<Uint8Array>
  ): Promise<ReadableStreamReadResult<Uint8Array>> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const stalled = new Promise<never>((_, reject) => {
      timer = setTimeout(() => {
        reject(
          new ChatStreamError(
            'StreamStalledError',
            'errors.chat.stream_stalled',
            'The connection went silent. Reload to pick the answer back up.'
          )
        );
      }, CHAT_SSE_STALL_TIMEOUT_MS);
    });

    try {
      return await Promise.race([reader.read(), stalled]);
    } catch (error) {
      // Release the socket: the pending read would otherwise keep it open.
      await reader.cancel().catch(() => undefined);
      throw error;
    } finally {
      clearTimeout(timer);
    }
  }

  private async readSseStream(
    response: Response,
    controller: AbortController,
    onChunk: (chunk: ChatStreamChunk) => void,
    onDone: () => void,
    onReplayEnd?: () => void
  ): Promise<void> {
    // Read stream
    const reader = response.body!.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    try {
      while (true) {
        const { done, value } = await this.readWithStallGuard(reader);

        if (!this.owns(controller)) {
          await reader.cancel();
          return;
        }

        if (done) {
          logger.debug('chat_sse_stream_completed', { component: 'ChatSSEClient' });
          this.isConnected = false;
          onDone();
          break;
        }

        // Decode chunk and add to buffer
        buffer += decoder.decode(value, { stream: true });

        // Process complete SSE messages
        const lines = buffer.split('\n');
        buffer = lines.pop() || ''; // Keep last incomplete line

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.slice(6); // Remove 'data: ' prefix

            try {
              const chunk: ChatStreamChunk = JSON.parse(data);

              logStreamChunk(chunk);

              // CRITICAL: Skip chunk if stream was cancelled
              // This prevents race condition where buffered chunks from previous
              // request are processed after a new request has started
              if (!this.owns(controller)) {
                logger.debug('chat_sse_chunk_skipped_cancelled', {
                  component: 'ChatSSEClient',
                  chunk_type: chunk.type,
                });
                continue;
              }

              onChunk(chunk);
            } catch (parseError) {
              // Log the parse failure without the raw payload (may contain PII)
              logger.warn('chat_sse_chunk_parse_failed', {
                component: 'ChatSSEClient',
                data_length: data.length,
                error_type: parseError instanceof Error ? parseError.name : 'unknown',
              });
            }
          } else if (line.startsWith(': replay-end')) {
            // ADR-117 Lot 2: replay→live boundary on a reattached stream
            onReplayEnd?.();
          } else if (line.startsWith(': heartbeat')) {
            // Heartbeat - keep connection alive, no logging needed
          } else if (line.startsWith('retry:')) {
            // Retry interval sent by server - no logging needed
          }
        }
      }
    } finally {
      // This reader is owned by this subscription, including callback failures.
      await reader.cancel().catch(() => undefined);
      reader.releaseLock();
    }
  }

  /**
   * Shared error funnel (POST send + GET reattach): maps transport errors
   * to i18n-ready ChatStreamError instances; silent on user cancellation.
   */
  private handleStreamError(error: unknown, onError: (error: Error) => void): void {
    this.isConnected = false;

    // Two endings are expected, never failures: the person cancelled, or the run finished in
    // the background (the history reload owns its answer). Neither is logged as an error.
    if (error instanceof DOMException && error.name === 'AbortError') {
      logger.debug('chat_sse_stream_cancelled_by_user', { component: 'ChatSSEClient' });
      return; // Silent cancellation, no error callback
    }
    if (error instanceof ChatStreamError && error.name === 'RunGoneError') {
      logger.info('chat_sse_run_gone', { component: 'ChatSSEClient' });
      onError(error);
      return;
    }
    logger.error('chat_sse_fetch_stream_error', error instanceof Error ? error : undefined, {
      component: 'ChatSSEClient',
    });

    // Handle network errors with i18n-ready error codes
    if (error instanceof TypeError && error.message.includes('fetch')) {
      onError(
        new ChatStreamError(
          'NetworkError',
          'errors.chat.network_error',
          'Network connection error. Check your internet connection.'
        )
      );
    } else if (error instanceof ChatStreamError) {
      // ChatStreamError already has i18n info - pass through
      onError(error);
      // An expired session follows the API client's rule, after a pause long
      // enough to read the message.
      if (error.name === 'AuthenticationError') {
        setTimeout(redirectToLogin, 2000);
      }
    } else {
      onError(
        error instanceof Error
          ? error
          : new ChatStreamError(
              'UnknownError',
              'errors.chat.unknown_error',
              'Unknown error during streaming'
            )
      );
    }
  }

  /**
   * Cancel current stream
   * Aborts the fetch request and stops streaming
   * Sets isCancelled flag to ignore any buffered chunks still being processed
   */
  cancel(): void {
    if (this.abortController) {
      logger.debug('chat_sse_cancelling_stream', { component: 'ChatSSEClient' });
      this.abortController.abort();
      this.abortController = null;
    }
    this.isConnected = false;
  }

  /**
   * Check if currently connected and streaming
   */
  getIsConnected(): boolean {
    return this.isConnected;
  }
}

// ============================================================================
// HITL (Human-in-the-Loop) API Functions
