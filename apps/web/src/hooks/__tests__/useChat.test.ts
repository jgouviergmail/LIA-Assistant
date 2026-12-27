/**
 * useChat — end-to-end hook tests over a scripted SSE chunk driver.
 *
 * The per-discussion ChatSSEClient is mocked at module level: each test scripts the exact
 * chunk sequence the backend would stream and drives it through the REAL
 * processSSEChunk / chat-reducer pipeline, asserting the resulting hook
 * state. requestAnimationFrame is stubbed so token batching only flushes
 * through the synchronous paths (non-token chunk, onError flush), keeping
 * every test deterministic.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { toast } from 'sonner';

import type { ChatStreamChunk } from '@/types/chat';
import type { ConversationSelection } from '@/types/conversation';
import type { ActiveRunStatus } from '@/lib/api/chat';

// ---------------------------------------------------------------------------
// Hoisted mutable state consumed by the module mocks below
// ---------------------------------------------------------------------------

const h = vi.hoisted(() => {
  const streamChat = vi.fn();
  const cancel = vi.fn();
  const reattachStream = vi.fn();
  const fetchActiveRun = vi.fn(
    async (_selection?: ConversationSelection): Promise<ActiveRunStatus> => ({ active: false })
  );
  const cancelActiveRun = vi.fn(async (_selection?: ConversationSelection) => ({
    cancelled: false,
  }));
  const fetchPendingHitl = vi.fn(
    async (_signal?: AbortSignal, _selection?: ConversationSelection) => null as unknown
  );
  return {
    streamChat,
    cancel,
    reattachStream,
    fetchActiveRun,
    cancelActiveRun,
    fetchPendingHitl,
    refreshUser: vi.fn(async () => true),
    user: {
      id: 'user-1',
      email: 'u@test.local',
      picture_url: null,
    } as { id: string; email: string; picture_url: string | null } | null,
    geolocation: {
      coordinates: null as { lat: number; lon: number; accuracy: number; timestamp: number } | null,
      isEnabled: false,
      permission: 'prompt' as string,
      enable: vi.fn(async () => true),
    },
    onStatusChange: null as ((available: boolean) => void) | null,
    requiresGeolocation: vi.fn((_content: string, _language: string) => false),
    voice: {
      handleVoiceChunk: vi.fn(),
      stopPlayback: vi.fn(),
      warmupAudio: vi.fn(async () => {}),
      recordUserInteraction: vi.fn(),
    },
  };
});

vi.mock('@/lib/api/chat', async importOriginal => {
  // Keep the real ChatStreamError class: useChat narrows errors with
  // `instanceof ChatStreamError` to resolve their i18n key.
  const actual = await importOriginal<typeof import('@/lib/api/chat')>();
  return {
    ...actual,
    fetchActiveRun: (selection?: ConversationSelection) => h.fetchActiveRun(selection),
    cancelActiveRun: (selection?: ConversationSelection) => h.cancelActiveRun(selection),
    fetchPendingHitl: (signal?: AbortSignal, selection?: ConversationSelection) =>
      h.fetchPendingHitl(signal, selection),
    ChatSSEClient: class {
      streamChat = (...args: unknown[]) => h.streamChat(...args);
      cancel = (...args: unknown[]) => h.cancel(...args);
      reattachStream = (...args: unknown[]) => h.reattachStream(...args);
    },
  };
});

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: h.user, refreshUser: h.refreshUser }),
}));

vi.mock('@/hooks/useGeolocation', () => ({
  useGeolocation: () => h.geolocation,
}));

vi.mock('@/hooks/useLiaGender', () => ({
  useLiaGender: () => ({ isMale: false }),
}));

vi.mock('@/hooks/useVoicePlayback', () => ({
  useVoicePlayback: () => h.voice,
}));

vi.mock('@/hooks/useAPIHealth', () => ({
  useAPIHealth: (opts: { onStatusChange: (available: boolean) => void }) => {
    h.onStatusChange = opts.onStatusChange;
    return { apiAvailable: true, checkHealth: vi.fn(), isChecking: false };
  },
}));

vi.mock('@/lib/location-detection', () => ({
  messageRequiresGeolocation: (content: string, language: string) =>
    h.requiresGeolocation(content, language),
}));

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

vi.mock('@/lib/logging-context', () => {
  // Stable identity across renders, like the real useMemo-backed context.
  const withContext = (ctx?: object) => ctx ?? {};
  return { useLoggingContext: () => ({ withContext }) };
});

vi.mock('sonner', () => ({
  toast: Object.assign(vi.fn(), {
    info: vi.fn(),
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    loading: vi.fn(),
    dismiss: vi.fn(),
  }),
}));

import { useChat } from '../useChat';
// Real class preserved by the module mock's `...actual` spread — useChat
// narrows with `instanceof ChatStreamError`, so tests must throw the real one.
import { ChatStreamError } from '@/lib/api/chat';

// ---------------------------------------------------------------------------
// Scripted stream driver
// ---------------------------------------------------------------------------

type OnChunk = (chunk: ChatStreamChunk) => void;
type OnError = (error: Error) => void;
type OnDone = () => void;

/** Configure the mocked streamChat to replay `chunks` then complete. */
function scriptStream(chunks: ChatStreamChunk[]): void {
  h.streamChat.mockImplementation(
    async (_req: unknown, onChunk: OnChunk, _onError: OnError, onDone: OnDone) => {
      for (const chunk of chunks) onChunk(chunk);
      onDone();
    }
  );
}

function token(content: string): ChatStreamChunk {
  return { type: 'token', content } as ChatStreamChunk;
}

function done(metadata: Record<string, unknown> = {}): ChatStreamChunk {
  return { type: 'done', content: '', metadata } as ChatStreamChunk;
}

const ROUTER_CHUNK = {
  type: 'router_decision',
  content: '',
  metadata: {
    intention: 'conversation',
    confidence: 0.9,
    context_label: 'x',
    next_node: 'response',
  },
} as ChatStreamChunk;

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  h.user = { id: 'user-1', email: 'u@test.local', picture_url: null };
  h.geolocation.coordinates = null;
  h.geolocation.isEnabled = false;
  h.geolocation.permission = 'prompt';
  h.requiresGeolocation.mockReturnValue(false);
  h.onStatusChange = null;
  // Token batching must never rely on a real animation frame in these tests:
  // ordering is guaranteed by the synchronous flushes (non-token chunk, error).
  vi.stubGlobal(
    'requestAnimationFrame',
    vi.fn(() => 1)
  );
  vi.stubGlobal('cancelAnimationFrame', vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('useChat — nominal send/stream/done cycle', () => {
  it('does not subscribe after a slow occupancy check outlives its view', async () => {
    const status = Promise.withResolvers<ActiveRunStatus>();
    h.fetchActiveRun.mockReturnValueOnce(status.promise);
    const hook = renderHook(() => useChat());
    const checking = hook.result.current.checkAndResumeActiveRun();
    hook.unmount();
    status.resolve({ active: true, stream_id: 'late' });
    expect(await checking).toBe(false);
    expect(h.reattachStream).not.toHaveBeenCalled();
  });
  it('carries the mounted discussion and revision through send, HITL and cancellation', async () => {
    const selection = { conversation_id: 'annex', conversation_revision: 7 };
    scriptStream([token('answer'), done()]);
    const { result } = renderHook(() => useChat({ selection }));
    await act(async () => {
      await result.current.sendMessage('hello');
    });
    expect(h.streamChat.mock.calls[0][0]).toMatchObject(selection);
    await act(async () => {
      await result.current.hydratePendingHitl();
      await result.current.stopGeneration();
    });
    expect(h.fetchPendingHitl).toHaveBeenCalledWith(expect.any(AbortSignal), selection);
    expect(h.cancelActiveRun).toHaveBeenCalledWith(selection);
  });

  it.each([
    { conversation_id: 'another', conversation_revision: 7 },
    { conversation_id: 'annex', conversation_revision: 6 },
  ])('cannot resume occupancy from another target: %j', async occupied => {
    const selection = { conversation_id: 'annex', conversation_revision: 7 };
    h.fetchActiveRun.mockResolvedValueOnce({
      active: true,
      stream_id: 'foreign',
      can_resume: true,
      ...occupied,
    });
    const { result } = renderHook(() => useChat({ selection }));
    await act(async () => {
      expect(await result.current.checkAndResumeActiveRun()).toBe(false);
    });
    expect(h.fetchActiveRun).toHaveBeenCalledWith(selection);
    expect(h.reattachStream).not.toHaveBeenCalled();
  });

  it('does not attach a 409 response belonging to a different discussion', async () => {
    const { ChatStreamError } =
      await vi.importActual<typeof import('@/lib/api/chat')>('@/lib/api/chat');
    h.streamChat.mockImplementation(async (_request: unknown, _chunk: OnChunk, error: OnError) => {
      error(
        new ChatStreamError(
          'RunInProgressError',
          'errors.chat.run_in_progress',
          'busy',
          undefined,
          'other-stream',
          {
            active: true,
            conversation_id: 'other',
            conversation_revision: 0,
            can_resume: true,
          }
        )
      );
    });
    const { result } = renderHook(() =>
      useChat({ selection: { conversation_id: 'annex', conversation_revision: 7 } })
    );
    await act(async () => {
      await result.current.sendMessage('hello');
    });
    expect(h.reattachStream).not.toHaveBeenCalled();
    expect(result.current.chatStatus).toBe('error');
  });
  it('routes an addressed saved-setting event through the real SSE driver without restarting the turn', async () => {
    const actorId = '00000000-0000-4000-8000-000000000001';
    h.user = { id: actorId, email: 'u@test.local', picture_url: null };
    scriptStream([
      ROUTER_CHUNK,
      {
        type: 'application_state_changed',
        content: '',
        metadata: {
          change: {
            schema_version: 1,
            command_id: '00000000-0000-4000-8000-000000000002',
            actor_id: actorId,
            resources: ['profile'],
            changed_fields: ['font_size'],
            observed_at: '2026-10-06T17:00:00Z',
          },
        },
      },
      token('Enregistré'),
      done(),
    ]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Agrandis la police');
    });
    expect(h.refreshUser).toHaveBeenCalledTimes(1);
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[1].content).toBe('Enregistré');
    expect(result.current.isTyping).toBe(false);
  });
  it('streams a full turn: user message, aggregated answer, idle at the end', async () => {
    scriptStream([
      ROUTER_CHUNK,
      token('Bonjour'),
      token(' Julien'),
      done({ tokens_in: 12, tokens_out: 34, cost_eur: 0.01, message_count: 2 }),
    ]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('Salut LIA');
    });

    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[0]).toMatchObject({ role: 'user', content: 'Salut LIA' });
    expect(result.current.messages[1]).toMatchObject({
      role: 'assistant',
      content: 'Bonjour Julien',
      tokensIn: 12,
      tokensOut: 34,
    });
    expect(result.current.isTyping).toBe(false);
    expect(result.current.conversationTotals).toMatchObject({
      totalTokensIn: 12,
      totalTokensOut: 34,
      totalCostEur: 0.01,
      totalMessages: 2,
    });
  });

  it('replaces the progress feedback with the real answer (no residual progress bubble)', async () => {
    scriptStream([
      ROUTER_CHUNK,
      {
        type: 'execution_step',
        content: '',
        metadata: { emoji: '🧠', i18n_key: 'analyzing' },
      } as ChatStreamChunk,
      token('Réponse finale'),
      done(),
    ]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('Question');
    });

    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[1].content).toBe('Réponse finale');
    expect(result.current.messages[1].content).not.toContain('execution.steps');
  });

  it('accumulates totals across two consecutive turns', async () => {
    scriptStream([token('a'), done({ tokens_in: 10, tokens_out: 5, message_count: 2 })]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('un');
    });
    await act(async () => {
      await result.current.sendMessage('deux');
    });

    expect(result.current.conversationTotals.totalTokensIn).toBe(20);
    expect(result.current.conversationTotals.totalMessages).toBe(4);
    expect(result.current.messages).toHaveLength(4);
  });

  it('cancels any pending stream before starting a new one', async () => {
    scriptStream([token('x'), done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('hello');
    });

    expect(h.cancel).toHaveBeenCalledTimes(1);
    expect(h.cancel.mock.invocationCallOrder[0]).toBeLessThan(
      h.streamChat.mock.invocationCallOrder[0]
    );
    expect(h.voice.stopPlayback).toHaveBeenCalled();
    expect(h.voice.recordUserInteraction).toHaveBeenCalled();
  });

  it('cancels the SSE stream on unmount', () => {
    const { unmount } = renderHook(() => useChat());
    h.cancel.mockClear();

    unmount();

    expect(h.cancel).toHaveBeenCalledTimes(1);
  });

  it('refuses to send without an authenticated user', async () => {
    h.user = null;
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('anonyme');
    });

    expect(h.streamChat).not.toHaveBeenCalled();
    expect(result.current.messages).toHaveLength(0);
  });

  it('forwards attachments and STT cost metadata in the request and the optimistic bubble', async () => {
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('vocal', {
        attachmentIds: ['att-1'],
        attachmentsMeta: [
          {
            id: 'att-1',
            filename: 'photo.jpg',
            mime_type: 'image/jpeg',
            size: 10,
            content_type: 'image',
          },
        ],
        sttMeta: {
          stt_provider: 'elevenlabs',
          stt_cost_usd: 0.002,
          stt_cost_eur: 0.0018,
          stt_audio_duration_seconds: 3.2,
        },
      });
    });

    const request = h.streamChat.mock.calls[0][0] as Record<string, unknown>;
    expect(request).toMatchObject({
      message: 'vocal',
      user_id: 'user-1',
      attachment_ids: ['att-1'],
      stt_provider: 'elevenlabs',
      stt_cost_eur: 0.0018,
    });
    expect(result.current.messages[0]).toMatchObject({
      source: 'voice',
      sttProvider: 'elevenlabs',
      sttCostEur: 0.0018,
    });
  });

  it('stamps a delegated live request with its session and the spoken words (ADR-299)', async () => {
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('What is on my agenda tomorrow?', {
        liveMeta: { live_session_id: 'a'.repeat(32), spoken_text: 'what do I have tomorrow' },
      });
    });

    const request = h.streamChat.mock.calls[0][0] as Record<string, unknown>;
    expect(request).toMatchObject({
      message: 'What is on my agenda tomorrow?',
      live_session_id: 'a'.repeat(32),
      spoken_text: 'what do I have tomorrow',
    });
    // A typed message carries neither key: the API's stamp is opt-in.
    await act(async () => {
      await result.current.sendMessage('typed');
    });
    const typed = h.streamChat.mock.calls[1][0] as Record<string, unknown>;
    expect(typed).not.toHaveProperty('live_session_id');
    expect(typed).not.toHaveProperty('spoken_text');
  });

  it('sends even when the audio warmup fails (silent catch)', async () => {
    h.voice.warmupAudio.mockRejectedValueOnce(new Error('iOS locked'));
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('hello');
    });

    expect(h.streamChat).toHaveBeenCalledTimes(1);
  });

  it('nullifies missing STT duration fields instead of dropping them', async () => {
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('vocal', {
        sttMeta: { stt_provider: 'elevenlabs', stt_cost_usd: null, stt_cost_eur: null },
      });
    });

    const request = h.streamChat.mock.calls[0][0] as Record<string, unknown>;
    expect(request.stt_audio_duration_seconds).toBeNull();
    expect(request.stt_cost_eur).toBeNull();
    expect(result.current.messages[0].sttAudioDurationSeconds).toBeNull();
  });

  it('shrinks the reported viewport when the debug panel is visible', async () => {
    scriptStream([done()]);
    const { result } = renderHook(() => useChat({ debugPanelVisible: true }));
    // Geolocation enabled but coordinates not yet acquired → context stays null.
    h.geolocation.isEnabled = true;

    await act(async () => {
      await result.current.sendMessage('test');
    });

    const request = h.streamChat.mock.calls[0][0] as {
      context: { viewport_width: number; geolocation: null };
    };
    expect(request.context.viewport_width).toBeLessThan(window.innerWidth);
    expect(request.context.geolocation).toBeNull();
  });

  it('exposes API availability through the health callback', () => {
    const { result } = renderHook(() => useChat());
    expect(result.current.apiAvailable).toBe(false);

    act(() => {
      h.onStatusChange?.(true);
    });

    expect(result.current.apiAvailable).toBe(true);
    expect(result.current.isConnected).toBe(true);
  });
});

describe('useChat — MCP preparation notices end with the stream (fresh review m4)', () => {
  it('closes a slow server notice when the connection is lost before any done or error chunk', async () => {
    const { toast } = await import('sonner');
    const slow = {
      type: 'execution_step',
      content: '',
      metadata: {
        step_type: 'mcp_preparation',
        i18n_key: 'chat.mcp_preparation.slow',
        server_key: 'srv-1',
        server_name: 'Notes',
        phase: 'slow',
        elapsed_ms: 10000,
      },
    } as ChatStreamChunk;
    h.streamChat.mockImplementation(async (_req: unknown, onChunk: OnChunk, onError: OnError) => {
      onChunk(slow);
      onError(new Error('network down'));
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    expect(toast).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({ duration: Infinity })
    );
    expect(toast.dismiss).toHaveBeenCalledWith(expect.stringMatching(/^mcp-prep:.*:srv-1$/));
  });
});

describe('useChat — error paths', () => {
  it('onError: flushes buffered tokens then appends the localized error bubble', async () => {
    h.streamChat.mockImplementation(async (_req: unknown, onChunk: OnChunk, onError: OnError) => {
      onChunk(token('réponse partielle'));
      onError(new Error('network down'));
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    // The partial answer was flushed BEFORE the error transition…
    expect(result.current.messages[1].content).toBe('réponse partielle');
    // …and the error bubble is localized through i18n (the mock t echoes the
    // key) instead of leaking a hardcoded-French prefix + raw English text.
    expect(result.current.messages[2].content).toBe('errors.chat.connection_error');
    expect(result.current.isTyping).toBe(false);
    expect(result.current.isConnected).toBe(false);
  });

  it('onError: resolves the i18n key carried by a ChatStreamError (typed HTTP errors)', async () => {
    const { ChatStreamError } =
      await vi.importActual<typeof import('@/lib/api/chat')>('@/lib/api/chat');
    h.streamChat.mockImplementation(async (_req: unknown, _onChunk: OnChunk, onError: OnError) => {
      onError(
        new ChatStreamError(
          'UsageLimitExceededError',
          'errors.chat.usage_limit_exceeded',
          'You have reached your usage limit.'
        )
      );
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    expect(result.current.messages[1].content).toBe('errors.chat.usage_limit_exceeded');
  });

  it('a ceiling met DURING the turn reads the same sentence in the thread, never its technical text', async () => {
    // The wire's own shape (stream_gates._ceiling_chunk): the code in the metadata, the
    // limit's name in English beside it. The refused POST above and this error event are
    // one refusal: one sentence, after whatever the turn had already written.
    h.streamChat.mockImplementation(async (_req: unknown, onChunk: OnChunk) => {
      onChunk(token('réponse partielle'));
      onChunk({
        type: 'error',
        content: 'Usage limit exceeded: absolute_cost',
        metadata: { error_code: 'usage_limit_exceeded', limit: 'absolute_cost' },
      });
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    const thread = result.current.messages.map(message => message.content);
    expect(thread.at(-1)).toBe('errors.chat.usage_limit_exceeded');
    expect(thread.join('\n')).not.toContain('absolute_cost');
    expect(toast.error).toHaveBeenCalledWith('errors.chat.usage_limit_exceeded');
  });

  it('onError: a stalled stream leaves typing AND tries to reattach to the live run', async () => {
    // A frozen mobile tab kills the socket without ever delivering `done`.
    // The server-side run carries on (production 2026-07-27: four runs logged
    // `sse_stream_completed` while the phone still showed "Génération de la
    // réponse…"), so the answer is still reachable — but only if the client
    // both leaves `streaming` (otherwise `isTyping` blocks the visibility
    // handler that would resume) and asks `/runs/active` who to rejoin.
    const { ChatStreamError } =
      await vi.importActual<typeof import('@/lib/api/chat')>('@/lib/api/chat');
    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: 'stream-stalled' });
    scriptReattach([token('la suite')], [done()]);
    h.streamChat.mockImplementation(async (_req: unknown, _onChunk: OnChunk, onError: OnError) => {
      onError(
        new ChatStreamError(
          'StreamStalledError',
          'errors.chat.stream_stalled',
          'The connection went silent.'
        )
      );
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    expect(result.current.isTyping).toBe(false);
    expect(h.fetchActiveRun).toHaveBeenCalled();
    expect(h.reattachStream).toHaveBeenCalledWith(
      'stream-stalled',
      expect.anything(),
      expect.anything(),
      expect.anything(),
      expect.anything(),
      undefined
    );
  });

  it('onError: a stalled stream with nothing to rejoin still surfaces the message', async () => {
    const { ChatStreamError } =
      await vi.importActual<typeof import('@/lib/api/chat')>('@/lib/api/chat');
    h.fetchActiveRun.mockResolvedValueOnce({ active: false });
    h.streamChat.mockImplementation(async (_req: unknown, _onChunk: OnChunk, onError: OnError) => {
      onError(
        new ChatStreamError(
          'StreamStalledError',
          'errors.chat.stream_stalled',
          'The connection went silent.'
        )
      );
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    expect(result.current.isTyping).toBe(false);
    expect(h.reattachStream).not.toHaveBeenCalled();
    expect(result.current.messages.at(-1)?.content).toBe('errors.chat.stream_stalled');
  });

  it('error chunk: renders the backend-localized error and leaves the error state', async () => {
    scriptStream([
      { type: 'error', content: 'Limite atteinte.', metadata: null } as unknown as ChatStreamChunk,
    ]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    expect(result.current.messages[1]).toMatchObject({
      role: 'assistant',
      content: 'Limite atteinte.',
    });
    expect(result.current.isConnected).toBe(false);
  });

  it('streamChat rejection: transitions to the SSE error state with a localized bubble', async () => {
    h.streamChat.mockRejectedValue(new Error('fetch exploded'));
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('test');
    });

    expect(result.current.messages[1].content).toBe('errors.chat.connection_error');
    expect(result.current.isTyping).toBe(false);
  });
});

describe('useChat — HITL interrupt then resume', () => {
  it('renders the streamed HITL question, then resumes into the final answer on approval', async () => {
    // Turn 1: the plan hits a HITL gate — question streamed progressively.
    scriptStream([
      ROUTER_CHUNK,
      {
        type: 'hitl_interrupt_metadata',
        content: '',
        metadata: {
          message_id: 'hitl_run1',
          action_requests: [{ name: 'send_email_tool', args: {} }],
        },
      } as ChatStreamChunk,
      {
        type: 'hitl_question_token',
        content: 'Confirmez-vous ',
        metadata: { message_id: 'hitl_run1' },
      } as ChatStreamChunk,
      {
        type: 'hitl_question_token',
        content: "l'envoi ?",
        metadata: { message_id: 'hitl_run1' },
      } as ChatStreamChunk,
      {
        type: 'hitl_interrupt_complete',
        content: '',
        metadata: { message_id: 'hitl_run1' },
      } as ChatStreamChunk,
    ]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('Envoie le mail à Alice');
    });

    expect(result.current.messages).toHaveLength(2);
    const hitlBubble = result.current.messages[1];
    // The router created the progress bubble first, so the HITL flow MORPHS
    // that bubble in place: its id stays the frontend assistant UUID, not the
    // backend message_id (that id is only used when no progress bubble exists).
    expect(hitlBubble.id).not.toBe('hitl_run1');
    expect(hitlBubble.role).toBe('assistant');
    expect(hitlBubble.content).toBe("Confirmez-vous l'envoi ?");
    // Input unlocked so the user can answer the approval question.
    expect(result.current.isTyping).toBe(false);
    // No token metadata on the HITL bubble (attached on final done only).
    expect(hitlBubble.tokensIn).toBeUndefined();

    // Turn 2: the user approves — same endpoint, backend resumes the graph.
    scriptStream([
      token('Email envoyé ✅'),
      done({ tokens_in: 50, tokens_out: 20, message_count: 2 }),
    ]);

    await act(async () => {
      await result.current.sendMessage('oui');
    });

    expect(h.streamChat).toHaveBeenCalledTimes(2);
    expect(result.current.messages).toHaveLength(4);
    expect(result.current.messages[2]).toMatchObject({ role: 'user', content: 'oui' });
    expect(result.current.messages[3]).toMatchObject({
      role: 'assistant',
      content: 'Email envoyé ✅',
      tokensIn: 50,
    });
    expect(result.current.conversationTotals.totalTokensIn).toBe(50);
  });
});

describe('useChat — geolocation interception', () => {
  it('prompts for geolocation when the message needs it and permission is undecided', async () => {
    h.requiresGeolocation.mockReturnValue(true);
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('quel temps fait-il dans le coin ?');
    });

    expect(toast.info).toHaveBeenCalledWith('chat.geolocation.prompt_title', expect.any(Object));
    expect(h.geolocation.enable).toHaveBeenCalledTimes(1);
    // The message is NOT blocked on the permission — it goes out immediately.
    expect(h.streamChat).toHaveBeenCalledTimes(1);
  });

  it('confirms with a toast only when the permission is actually granted', async () => {
    h.requiresGeolocation.mockReturnValue(true);
    scriptStream([done()]);

    // Denied by the user → no success toast.
    h.geolocation.enable.mockResolvedValueOnce(false);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('autour de moi');
    });
    expect(toast.success).not.toHaveBeenCalled();

    // Granted → success toast.
    h.geolocation.enable.mockResolvedValueOnce(true);
    await act(async () => {
      await result.current.sendMessage('autour de moi encore');
    });
    expect(toast.success).toHaveBeenCalledWith('chat.geolocation.enabled_success');
  });

  it('does not prompt when permission was already denied', async () => {
    h.requiresGeolocation.mockReturnValue(true);
    h.geolocation.permission = 'denied';
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('autour de moi ?');
    });

    expect(toast.info).not.toHaveBeenCalled();
    expect(h.geolocation.enable).not.toHaveBeenCalled();
  });

  it('sends the coordinates in the browser context once geolocation is active', async () => {
    h.geolocation.coordinates = { lat: 48.85, lon: 2.35, accuracy: 12, timestamp: 1 };
    h.geolocation.isEnabled = true;
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('météo');
    });

    const request = h.streamChat.mock.calls[0][0] as {
      context: { geolocation: { lat: number; lon: number } | null; lia_gender: string };
    };
    expect(request.context.geolocation).toMatchObject({ lat: 48.85, lon: 2.35 });
    expect(request.context.lia_gender).toBe('female');
  });
});

describe('useChat — conversation management API', () => {
  it('setMessages replaces the history and ignores non-array payloads', async () => {
    const { result } = renderHook(() => useChat());
    const history = [
      { id: 'm-1', role: 'user' as const, content: 'q', timestamp: new Date() },
      { id: 'm-2', role: 'assistant' as const, content: 'r', timestamp: new Date() },
    ];

    act(() => {
      result.current.setMessages(history);
    });
    expect(result.current.messages).toEqual(history);

    act(() => {
      result.current.setMessages('corrompu' as unknown as typeof history);
    });
    expect(result.current.messages).toEqual(history); // untouched
  });

  it('appendMessage adds a message and deduplicates by id', () => {
    const { result } = renderHook(() => useChat());
    const notif = {
      id: 'notif-1',
      role: 'assistant' as const,
      content: 'rappel',
      timestamp: new Date(),
    };

    act(() => {
      result.current.appendMessage(notif);
      result.current.appendMessage({ ...notif, content: 'doublon' });
    });

    expect(result.current.messages).toHaveLength(1);
    expect(result.current.messages[0].content).toBe('rappel');
  });

  it('mergeServerPage joins the server page without replacing what is on screen (ADR-320)', () => {
    const { result } = renderHook(() => useChat());
    const shown = {
      id: 'm-1',
      role: 'user' as const,
      content: 'q',
      timestamp: new Date('2026-09-25T10:00:00Z'),
      metadata: { message_db_id: 'm-1' },
    };
    const arrived = {
      id: 'm-2',
      role: 'assistant' as const,
      content: 'from another tab',
      timestamp: new Date('2026-09-25T10:01:00Z'),
      metadata: { message_db_id: 'm-2' },
    };
    act(() => {
      result.current.setMessages([shown]);
    });
    const before = result.current.messages[0];

    act(() => {
      result.current.mergeServerPage([shown, arrived]);
    });

    expect(result.current.messages.map(m => m.id)).toEqual(['m-1', 'm-2']);
    // The bubble already on screen is the SAME object: nothing remounts.
    expect(result.current.messages[0]).toBe(before);
  });

  it('clearMessages wipes the conversation and the totals', async () => {
    scriptStream([token('x'), done({ tokens_in: 9, message_count: 2 })]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('salut');
    });
    expect(result.current.messages.length).toBeGreaterThan(0);

    act(() => {
      result.current.clearMessages();
    });

    expect(result.current.messages).toEqual([]);
    expect(result.current.conversationTotals.totalTokensIn).toBe(0);
  });

  it('exposes registry items received through registry_update side-channel', async () => {
    const item = {
      id: 'contact_1',
      type: 'CONTACT',
      payload: { name: 'Alice' },
      meta: { source: 'google_contacts', timestamp: '2026-07-09T00:00:00Z' },
    };
    scriptStream([
      {
        type: 'registry_update',
        content: '',
        metadata: { items: { contact_1: item }, count: 1 },
      } as ChatStreamChunk,
      token('ok'),
      done(),
    ]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('cherche Alice');
    });

    expect(result.current.registry.contact_1).toEqual(item);
    expect(result.current.getRegistryItem('contact_1')).toEqual(item);
    expect(result.current.getRegistryItem('ghost')).toBeUndefined();
  });

  it('exposes and clears the browser screenshot overlay', async () => {
    const screenshot = { image_base64: 'anBn', url: 'https://x', title: 't' };
    // No `done` in the script: the stream is still browsing — the overlay
    // must be visible (done clears it as part of stream finalization).
    scriptStream([
      { type: 'browser_screenshot', content: screenshot as unknown as string } as ChatStreamChunk,
    ]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('va sur example.com');
    });
    expect(result.current.browserScreenshot).toEqual(screenshot);

    act(() => {
      result.current.clearBrowserScreenshot();
    });
    expect(result.current.browserScreenshot).toBeNull();
  });

  it('stops voice playback on click, double-tap and tab-hide interactions', () => {
    renderHook(() => useChat());
    h.voice.stopPlayback.mockClear();

    // Desktop: single click interrupts playback.
    act(() => {
      document.dispatchEvent(new Event('click'));
    });
    expect(h.voice.stopPlayback).toHaveBeenCalledTimes(1);

    // Mobile: single tap does NOT interrupt; double tap does.
    act(() => {
      document.dispatchEvent(new Event('touchstart'));
    });
    expect(h.voice.stopPlayback).toHaveBeenCalledTimes(1);
    act(() => {
      document.dispatchEvent(new Event('touchstart'));
    });
    expect(h.voice.stopPlayback).toHaveBeenCalledTimes(2);

    // Tab visible again: visibilitychange does NOT stop playback.
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(h.voice.stopPlayback).toHaveBeenCalledTimes(2);

    // Tab hidden: playback stops.
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(h.voice.stopPlayback).toHaveBeenCalledTimes(3);
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
  });

  it('hydrateContextUsage seeds the pill and rejects invalid values', () => {
    const { result } = renderHook(() => useChat());

    act(() => {
      result.current.hydrateContextUsage(4_000, 16_000);
    });
    expect(result.current.contextUsage).toMatchObject({ tokens: 4_000, threshold: 16_000 });
    expect(result.current.contextUsage!.ratio).toBeCloseTo(0.25, 5);

    act(() => {
      result.current.hydrateContextUsage(1_000, 0); // invalid threshold → no-op
    });
    expect(result.current.contextUsage).toMatchObject({ tokens: 4_000 });

    act(() => {
      result.current.hydrateContextUsage(null, 16_000); // missing tokens → no-op
    });
    expect(result.current.contextUsage).toMatchObject({ tokens: 4_000 });
  });
});

// ---------------------------------------------------------------------------
// Background-run reattachment (ADR-117 Lot 2)
// ---------------------------------------------------------------------------

/** Configure the mocked reattachStream: replay chunks, boundary, live chunks. */
function scriptReattach(replayChunks: ChatStreamChunk[], liveChunks: ChatStreamChunk[]): void {
  h.reattachStream.mockImplementation(
    async (
      _streamId: string,
      onChunk: OnChunk,
      _onError: OnError,
      onDone: OnDone,
      onReplayEnd?: () => void
    ) => {
      for (const chunk of replayChunks) onChunk(chunk);
      onReplayEnd?.();
      for (const chunk of liveChunks) onChunk(chunk);
      onDone();
    }
  );
}

describe('useChat — background-run reattachment (ADR-117 Lot 2)', () => {
  it('resumeActiveRun rebuilds the in-progress bubble from the replay then goes idle', async () => {
    scriptReattach([ROUTER_CHUNK, token('Hel'), token('lo')], [token(' world'), done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.resumeActiveRun('stream-1');
    });

    expect(h.reattachStream).toHaveBeenCalledTimes(1);
    expect(h.reattachStream.mock.calls[0][0]).toBe('stream-1');
    const assistant = result.current.messages.find(m => m.role === 'assistant');
    expect(assistant).toMatchObject({ content: 'Hello world' });
    expect(result.current.isTyping).toBe(false);
  });

  it('suppresses stale voice during replay, plays live voice after replay-end', async () => {
    const voiceChunk = (marker: string) =>
      ({
        type: 'voice_audio_chunk',
        content: { audio_base64: marker, phrase_index: 0, is_last: false },
        metadata: null,
      }) as unknown as ChatStreamChunk;
    scriptReattach([voiceChunk('STALE'), token('x')], [voiceChunk('LIVE'), done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.resumeActiveRun('stream-2');
    });

    expect(h.voice.handleVoiceChunk).toHaveBeenCalledTimes(1);
    expect(h.voice.handleVoiceChunk.mock.calls[0][0]).toMatchObject({ audio_base64: 'LIVE' });
  });

  it('checkAndResumeActiveRun is a no-op without an active run', async () => {
    h.fetchActiveRun.mockResolvedValueOnce({ active: false });
    const { result } = renderHook(() => useChat());

    let resumed = true;
    await act(async () => {
      resumed = await result.current.checkAndResumeActiveRun();
    });

    expect(resumed).toBe(false);
    expect(h.reattachStream).not.toHaveBeenCalled();
  });

  it('checkAndResumeActiveRun leaves a run with no stream alone', async () => {
    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: null });
    const { result } = renderHook(() => useChat());

    let resumed = true;
    await act(async () => {
      resumed = await result.current.checkAndResumeActiveRun();
    });

    expect(resumed).toBe(false);
    expect(h.reattachStream).not.toHaveBeenCalled();
  });

  it('checkAndResumeActiveRun reattaches to the reported stream', async () => {
    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: 'stream-3' });
    scriptReattach([token('resumed')], [done()]);
    const { result } = renderHook(() => useChat());

    let resumed = false;
    await act(async () => {
      resumed = await result.current.checkAndResumeActiveRun();
    });
    // The resume itself runs fire-and-forget — flush the microtask chain.
    await act(async () => {});

    expect(resumed).toBe(true);
    expect(h.reattachStream).toHaveBeenCalledTimes(1);
    expect(h.reattachStream.mock.calls[0][0]).toBe('stream-3');
  });

  it('never rejoins a run whose stream this page saw end', async () => {
    // Measured on a real instance: the question of a confirmation was archived,
    // its signal reached the page, and the run — over here, still closing on
    // the server — was reported resumable: the page subscribed and got a 404.
    scriptStream([
      { ...ROUTER_CHUNK, metadata: { ...ROUTER_CHUNK.metadata, stream_id: 'run-1' } },
      token('answer'),
      done(),
    ]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('hello');
    });
    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: 'run-1', can_resume: true });

    let resumed = true;
    await act(async () => {
      resumed = await result.current.checkAndResumeActiveRun();
    });

    expect(resumed).toBe(false);
    expect(h.reattachStream).not.toHaveBeenCalled();
  });

  it('still joins ANOTHER run after one ended here', async () => {
    scriptStream([
      { ...ROUTER_CHUNK, metadata: { ...ROUTER_CHUNK.metadata, stream_id: 'run-1' } },
      done(),
    ]);
    scriptReattach([token('from elsewhere')], [done()]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('hello');
    });
    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: 'run-2', can_resume: true });

    let resumed = false;
    await act(async () => {
      resumed = await result.current.checkAndResumeActiveRun();
    });
    await act(async () => {});

    expect(resumed).toBe(true);
    expect(h.reattachStream.mock.calls[0][0]).toBe('run-2');
  });

  it('a stream that broke before its end stays rejoinable', async () => {
    h.streamChat.mockImplementation(
      async (_req: unknown, onChunk: OnChunk, onError: OnError, _onDone: OnDone) => {
        onChunk({ ...ROUTER_CHUNK, metadata: { ...ROUTER_CHUNK.metadata, stream_id: 'run-1' } });
        onError(new Error('socket closed'));
      }
    );
    scriptReattach([token('rest of the answer')], [done()]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('hello');
    });
    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: 'run-1', can_resume: true });

    let resumed = false;
    await act(async () => {
      resumed = await result.current.checkAndResumeActiveRun();
    });
    await act(async () => {});

    expect(resumed).toBe(true);
    expect(h.reattachStream.mock.calls[0][0]).toBe('run-1');
  });

  it('HTTP 409 on send reattaches to the in-flight run instead of erroring', async () => {
    h.streamChat.mockImplementation(
      async (_req: unknown, _onChunk: OnChunk, onError: OnError, _onDone: OnDone) => {
        onError(
          new ChatStreamError(
            'RunInProgressError',
            'errors.chat.run_in_progress',
            'already running',
            undefined,
            'stream-9'
          )
        );
      }
    );
    scriptReattach([token('ongoing answer')], [done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('double message');
    });
    await act(async () => {});

    expect(toast.info).toHaveBeenCalledWith('chat.resume.in_progress');
    expect(h.reattachStream).toHaveBeenCalledTimes(1);
    expect(h.reattachStream.mock.calls[0][0]).toBe('stream-9');
    // No error bubble was appended for the 409
    expect(result.current.messages.some(m => m.content === 'errors.chat.run_in_progress')).toBe(
      false
    );
  });

  it('RunGoneError on reattach ends quietly (history owns the content)', async () => {
    h.reattachStream.mockImplementation(
      async (
        _streamId: string,
        _onChunk: OnChunk,
        onError: OnError,
        _onDone: OnDone,
        _onReplayEnd?: () => void
      ) => {
        onError(new ChatStreamError('RunGoneError', 'errors.chat.run_gone', 'gone'));
      }
    );
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.resumeActiveRun('stream-4');
    });

    expect(result.current.isTyping).toBe(false);
    // Quiet exit: no assistant error bubble
    expect(result.current.messages).toHaveLength(0);
  });
});

// ---------------------------------------------------------------------------
// Stop button (ADR-117 Lot 3)
// ---------------------------------------------------------------------------

describe('useChat — words a busy account refused wait their turn (ADR-384)', () => {
  const ACTIVE_RUN: ActiveRunStatus = {
    active: true,
    conversation_id: 'c1',
    conversation_revision: 0,
    stream_id: 'run-9',
    can_resume: true,
  };

  function refuseAsBusy(): void {
    h.streamChat.mockImplementation(
      async (_req: unknown, _onChunk: OnChunk, onError: OnError, _onDone: OnDone) => {
        onError(
          new ChatStreamError(
            'RunInProgressError',
            'errors.chat.run_in_progress',
            'already running',
            undefined,
            'run-9',
            ACTIVE_RUN
          )
        );
      }
    );
  }

  it('hands a plain send to the waiting message and takes back the unsent bubble', async () => {
    refuseAsBusy();
    const handler = vi.fn(() => true);
    const { result } = renderHook(() => useChat());
    act(() => result.current.registerBusyRefusal(handler));

    await act(async () => {
      await result.current.sendMessage('and the bakery');
    });

    expect(handler).toHaveBeenCalledWith({ content: 'and the bakery', activeRun: ACTIVE_RUN });
    expect(result.current.messages.some(m => m.content === 'and the bakery')).toBe(false);
    expect(h.reattachStream).not.toHaveBeenCalled();
  });

  it('keeps the 409 path for a send carrying what only the live request holds', async () => {
    refuseAsBusy();
    scriptReattach([token('ongoing answer')], [done()]);
    const handler = vi.fn(() => true);
    const { result } = renderHook(() => useChat());
    act(() => result.current.registerBusyRefusal(handler));

    await act(async () => {
      await result.current.sendMessage('with a photo', { attachmentIds: ['att-1'] });
    });
    await act(async () => {});

    expect(handler).not.toHaveBeenCalled();
    expect(toast.info).toHaveBeenCalledWith('chat.resume.in_progress');
  });

  it('keeps the 409 path once the waiting message is unregistered', async () => {
    refuseAsBusy();
    scriptReattach([token('ongoing answer')], [done()]);
    const handler = vi.fn(() => true);
    const { result } = renderHook(() => useChat());
    act(() => result.current.registerBusyRefusal(handler));
    act(() => result.current.registerBusyRefusal(undefined));

    await act(async () => {
      await result.current.sendMessage('later words');
    });
    await act(async () => {});

    expect(handler).not.toHaveBeenCalled();
    expect(h.reattachStream).toHaveBeenCalledTimes(1);
  });

  it('names the run the page streams, from the chunks that carry it', async () => {
    scriptStream([
      { ...ROUTER_CHUNK, metadata: { ...ROUTER_CHUNK.metadata, stream_id: 'run-1' } },
      token('Hello'),
      done(),
    ]);
    const { result } = renderHook(() => useChat());
    expect(result.current.runStreamId()).toBeNull();

    await act(async () => {
      await result.current.sendMessage('Hi');
    });

    expect(result.current.runStreamId()).toBe('run-1');
  });
});

describe('useChat — stopGeneration (ADR-117 Lot 3)', () => {
  it('server-side cancel: keeps the subscription open for the synthesized done', async () => {
    h.cancelActiveRun.mockResolvedValueOnce({ cancelled: true });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.stopGeneration();
    });

    expect(h.cancelActiveRun).toHaveBeenCalledTimes(1);
    // The local stream must NOT be aborted: the synthesized done (with
    // metadata.cancelled) finalizes the bubble through the open stream.
    expect(h.cancel).not.toHaveBeenCalled();
  });

  it('legacy fallback: no detached run -> local abort restores pre-ADR-117 stop', async () => {
    h.cancelActiveRun.mockResolvedValueOnce({ cancelled: false });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.stopGeneration();
    });

    expect(h.cancel).toHaveBeenCalledTimes(1);
    expect(h.voice.stopPlayback).toHaveBeenCalled();
    expect(result.current.isTyping).toBe(false); // SSE_DISCONNECTED -> idle
  });

  it('cancelled done finalizes the partial bubble with the interrupted badge flag', async () => {
    // Full pipeline: stream two tokens, then the producer's synthesized done
    scriptStream([ROUTER_CHUNK, token('partial '), token('answer'), done({ cancelled: true })]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('longue question');
    });

    const assistant = result.current.messages.find(m => m.role === 'assistant');
    expect(assistant).toMatchObject({ content: 'partial answer' });
    expect(assistant?.metadata).toMatchObject({
      interrupted: true,
      interrupt_reason: 'cancelled',
    });
    expect(result.current.isTyping).toBe(false);
  });
});

describe('useChat — HITL approval card decisions (Lot 1 P1-V1)', () => {
  const CARD_INTERRUPT = {
    type: 'hitl_interrupt_metadata',
    content: '',
    metadata: {
      message_id: 'hitl_card_1',
      action_requests: [
        { type: 'tool_confirmation', tool_name: 'send_email_tool', tool_args: { to: 'a@b.c' } },
      ],
    },
  } as ChatStreamChunk;

  it('puts the capability directive in the request body (ADR-191)', async () => {
    // The last link of the chain: the button's certainty must survive all the
    // way into the HTTP payload. Production, 2026-08-01 — only the sentence
    // travelled, and the planner called the generic mail tool instead of the
    // 0.853-scoring 360° tool.
    scriptStream([token('ok'), done({ message_count: 2 })]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('Fais-moi un point 360° sur Paul Martin', {
        directive: { capability: 'person_overview', subject: 'Paul Martin' },
      });
    });

    const request = h.streamChat.mock.calls[0][0] as { directive?: Record<string, unknown> };
    expect(request.directive).toEqual({
      capability: 'person_overview',
      subject: 'Paul Martin',
    });
  });

  it('omits the directive key entirely for an ordinary message', async () => {
    // Purely additive: an ordinary turn must produce the exact same body as
    // before, not a body carrying `directive: undefined`.
    scriptStream([token('ok'), done({ message_count: 2 })]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.sendMessage('Bonjour');
    });

    expect(h.streamChat.mock.calls[0][0]).not.toHaveProperty('directive');
  });

  it('submitHitlDecision(confirm) locks the card and resumes with a structured decision', async () => {
    scriptStream([ROUTER_CHUNK, CARD_INTERRUPT]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Envoie le mail à Alice');
    });
    expect(result.current.hitl.status).toBe('awaiting');

    scriptStream([token('Email envoyé ✅'), done({ message_count: 2 })]);
    await act(async () => {
      await result.current.submitHitlDecision('confirm', 'Oui, envoie');
    });

    const resumeReq = h.streamChat.mock.calls[1][0] as { hitl_decision?: Record<string, unknown> };
    expect(resumeReq.hitl_decision).toEqual({ message_id: 'hitl_card_1', action: 'confirm' });
    // Card cleared once the resume turn completes (2026-07-19 lifecycle fix).
    expect(result.current.hitl.status).toBe('none');
  });

  it('submitHitlDecision(edit) forwards the modification instructions', async () => {
    scriptStream([ROUTER_CHUNK, CARD_INTERRUPT]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Prépare un brouillon');
    });

    scriptStream([token('Brouillon mis à jour'), done()]);
    await act(async () => {
      await result.current.submitHitlDecision('edit', 'Change le sujet', 'raccourcis le message');
    });

    const resumeReq = h.streamChat.mock.calls[1][0] as { hitl_decision?: Record<string, unknown> };
    expect(resumeReq.hitl_decision).toEqual({
      message_id: 'hitl_card_1',
      action: 'edit',
      modification_instructions: 'raccourcis le message',
    });
  });

  it('submitHitlDecision(select) sends the chosen position (ADR-367)', async () => {
    scriptStream([ROUTER_CHUNK, CARD_INTERRUPT]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Réponds au mail de Marc');
    });

    scriptStream([token('Brouillon prêt'), done()]);
    await act(async () => {
      await result.current.submitHitlDecision('select', 'Le numéro 2', undefined, 2);
    });

    const resumeReq = h.streamChat.mock.calls[1][0] as {
      message?: string;
      hitl_decision?: Record<string, unknown>;
    };
    expect(resumeReq.hitl_decision).toEqual({
      message_id: 'hitl_card_1',
      action: 'select',
      selected_index: 2,
    });
  });

  it('sends one decision when two land before the card re-renders (native semantics lot 7)', async () => {
    // A key held down, a double tap, a voice answer beside a click: two calls in the same
    // task, before the commit that marks the card as submitting.
    scriptStream([ROUTER_CHUNK, CARD_INTERRUPT]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Réponds au mail de Marc');
    });

    scriptStream([token('Brouillon prêt'), done()]);
    await act(async () => {
      await Promise.all([
        result.current.submitHitlDecision('select', 'Le numéro 2', undefined, 2),
        result.current.submitHitlDecision('select', 'Le numéro 1', undefined, 1),
      ]);
    });

    expect(h.streamChat).toHaveBeenCalledTimes(2); // the turn, then ONE decision
    const resumeReq = h.streamChat.mock.calls[1][0] as { hitl_decision?: Record<string, unknown> };
    expect(resumeReq.hitl_decision).toEqual({
      message_id: 'hitl_card_1',
      action: 'select',
      selected_index: 2,
    });
  });

  it('a decision whose send failed can be given again (native semantics lot 7)', async () => {
    scriptStream([ROUTER_CHUNK, CARD_INTERRUPT]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Réponds au mail de Marc');
    });

    h.streamChat.mockImplementationOnce(
      async (_req: unknown, _onChunk: OnChunk, onError: OnError) => {
        onError(new Error('network down'));
      }
    );
    await act(async () => {
      await result.current.submitHitlDecision('select', 'Le numéro 2', undefined, 2);
    });
    expect(result.current.hitl.status).toBe('awaiting');

    scriptStream([token('Brouillon prêt'), done()]);
    await act(async () => {
      await result.current.submitHitlDecision('select', 'Le numéro 2', undefined, 2);
    });

    expect(h.streamChat).toHaveBeenCalledTimes(3); // the turn, the failed send, the retry
    const retry = h.streamChat.mock.calls[2][0] as { hitl_decision?: Record<string, unknown> };
    expect(retry.hitl_decision).toEqual({
      message_id: 'hitl_card_1',
      action: 'select',
      selected_index: 2,
    });
  });

  it('a decision whose socket stalls keeps its card until the rejoined run settles it', async () => {
    // The run carries on server-side (useChat's stall branch rejoins it): re-arming the card
    // would leave it awaiting for a decision already being carried out.
    const { ChatStreamError } =
      await vi.importActual<typeof import('@/lib/api/chat')>('@/lib/api/chat');
    scriptStream([ROUTER_CHUNK, CARD_INTERRUPT]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Réponds au mail de Marc');
    });

    h.fetchActiveRun.mockResolvedValueOnce({ active: true, stream_id: 'stream-stalled' });
    scriptReattach([token('Brouillon prêt')], [done()]);
    h.streamChat.mockImplementationOnce(
      async (_req: unknown, _onChunk: OnChunk, onError: OnError) => {
        onError(
          new ChatStreamError(
            'StreamStalledError',
            'errors.chat.stream_stalled',
            'The connection went silent.'
          )
        );
      }
    );
    await act(async () => {
      await result.current.submitHitlDecision('select', 'Le numéro 2', undefined, 2);
    });

    expect(h.reattachStream).toHaveBeenCalled();
    expect(result.current.hitl.status).toBe('none');
  });

  it('submitHitlDecision is a no-op when no card is awaiting', async () => {
    scriptStream([done()]);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.submitHitlDecision('confirm', 'Oui');
    });

    // No stream started — the defensive guard returned early.
    expect(h.streamChat).not.toHaveBeenCalled();
    expect(result.current.hitl.status).toBe('none');
  });
});

describe('useChat — connector error notices (Lot 3 P3)', () => {
  const TOOL_ERROR = {
    type: 'execution_step',
    content: '',
    metadata: {
      step_type: 'tool_error',
      connector_type: 'google_gmail',
      action: 'reconnect',
      tool_name: 'get_emails_tool',
    },
  } as ChatStreamChunk;

  it('accumulates a notice from a tool_error step, then dismisses it', async () => {
    scriptStream([
      ROUTER_CHUNK,
      TOOL_ERROR,
      token('Je ne peux pas accéder à vos e-mails.'),
      done(),
    ]);
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.sendMessage('Cherche mes emails');
    });

    expect(result.current.connectorNotices).toHaveLength(1);
    expect(result.current.connectorNotices[0]).toEqual({
      connectorType: 'google_gmail',
      action: 'reconnect',
      toolName: 'get_emails_tool',
    });

    act(() => {
      result.current.dismissConnectorNotice('google_gmail', 'reconnect');
    });
    expect(result.current.connectorNotices).toHaveLength(0);
  });
});

describe('useChat — pending HITL rehydration (Lot 1 P1-V1)', () => {
  const pending = (id: string) => ({
    message_id: id,
    action_requests: [{ type: 'tool_confirmation', tool_name: 'send_email_tool', tool_args: {} }],
  });

  it('a superseded read is aborted and cannot replace the latest server answer', async () => {
    let resolve!: (value: unknown) => void;
    h.fetchPendingHitl.mockImplementationOnce(
      () =>
        new Promise<unknown>(r => {
          resolve = r;
        })
    );
    const { result } = renderHook(() => useChat());
    let first!: Promise<void>;
    act(() => {
      first = result.current.hydratePendingHitl();
    });
    const signal = h.fetchPendingHitl.mock.calls[0][0];
    h.fetchPendingHitl.mockResolvedValueOnce(pending('newest-question'));
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    expect(signal?.aborted).toBe(true);
    await act(async () => {
      resolve(pending('old-question'));
      await first;
    });
    expect(result.current.hitl.payload?.messageId).toBe('newest-question');
  });

  it('unmount aborts the pending read and retained hydration cannot restart it', async () => {
    let resolve!: (value: unknown) => void;
    h.fetchPendingHitl.mockImplementationOnce(
      () =>
        new Promise<unknown>(r => {
          resolve = r;
        })
    );
    const { result, unmount } = renderHook(() => useChat());
    const hydrate = result.current.hydratePendingHitl;
    let first!: Promise<void>;
    act(() => {
      first = hydrate();
    });
    const signal = h.fetchPendingHitl.mock.calls[0][0];
    unmount();
    expect(signal?.aborted).toBe(true);
    await act(async () => {
      resolve(pending('late'));
      await first;
      await hydrate();
    });
    expect(h.fetchPendingHitl).toHaveBeenCalledOnce();
  });

  it('clears an awaiting card when the server confirms it was answered elsewhere', async () => {
    h.fetchPendingHitl.mockResolvedValueOnce(pending('remote-question'));
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    expect(result.current.hitl.status).toBe('awaiting');
    h.fetchPendingHitl.mockResolvedValueOnce(null);
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    expect(result.current.hitl.status).toBe('none');
  });

  it('a late pending read cannot replace a newer live interruption', async () => {
    let resolve!: (value: unknown) => void;
    h.fetchPendingHitl.mockImplementationOnce(
      () =>
        new Promise<unknown>(r => {
          resolve = r;
        })
    );
    const { result } = renderHook(() => useChat());
    let hydration!: Promise<void>;
    act(() => {
      hydration = result.current.hydratePendingHitl();
    });
    scriptStream([
      { type: 'hitl_interrupt_metadata', content: '', metadata: pending('live-newer') },
    ]);
    await act(async () => {
      await result.current.sendMessage('Prepare the draft');
    });
    await act(async () => {
      resolve(pending('remote-older'));
      await hydration;
    });
    expect(result.current.hitl.payload?.messageId).toBe('live-newer');
  });

  it('a late pending read cannot re-arm a question after a typed reply completed', async () => {
    h.fetchPendingHitl.mockResolvedValueOnce(pending('old-question'));
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    let resolve!: (value: unknown) => void;
    h.fetchPendingHitl.mockImplementationOnce(
      () =>
        new Promise<unknown>(r => {
          resolve = r;
        })
    );
    let hydration!: Promise<void>;
    act(() => {
      hydration = result.current.hydratePendingHitl();
    });
    scriptStream([token('Cancelled'), done()]);
    await act(async () => {
      await result.current.sendMessage('Cancel');
    });
    await act(async () => {
      resolve(pending('old-question'));
      await hydration;
    });
    expect(result.current.hitl.status).toBe('none');
  });

  it('a transport failure preserves an awaiting card', async () => {
    h.fetchPendingHitl.mockResolvedValueOnce(pending('still-pending'));
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    h.fetchPendingHitl.mockRejectedValueOnce(new TypeError('Network unavailable'));
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    expect(result.current.hitl.status).toBe('awaiting');
    expect(result.current.hitl.payload?.messageId).toBe('still-pending');
  });

  it('an invalid successful response cannot erase an awaiting card', async () => {
    h.fetchPendingHitl.mockResolvedValueOnce(pending('valid-question'));
    const { result } = renderHook(() => useChat());
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    h.fetchPendingHitl.mockResolvedValueOnce({ invalid: true });
    await act(async () => {
      await result.current.hydratePendingHitl();
    });
    expect(result.current.hitl.status).toBe('awaiting');
    expect(result.current.hitl.payload?.messageId).toBe('valid-question');
  });

  it('hydratePendingHitl arms the card from a pending interrupt', async () => {
    h.fetchPendingHitl.mockResolvedValueOnce({
      message_id: 'hitl_pending_1',
      action_requests: [{ type: 'tool_confirmation', tool_name: 'send_email_tool', tool_args: {} }],
    });
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.hydratePendingHitl();
    });

    expect(result.current.hitl.status).toBe('awaiting');
    expect(result.current.hitl.payload?.messageId).toBe('hitl_pending_1');
  });

  it('hydratePendingHitl is a safe no-op when nothing is pending', async () => {
    h.fetchPendingHitl.mockResolvedValueOnce(null);
    const { result } = renderHook(() => useChat());

    await act(async () => {
      await result.current.hydratePendingHitl();
    });

    expect(result.current.hitl.status).toBe('none');
  });
});

describe('useChat — a reply names the message it answers (ADR-381 amendment 2026-12-11)', () => {
  it('sends the reference beside the words and shows the quote at once', async () => {
    scriptStream([token('answer'), done()]);
    const { result } = renderHook(() => useChat());
    const reply = { message_id: '00000000-0000-4000-8000-0000000000a1', excerpt: 'Tu as prévu ?' };
    await act(async () => {
      await result.current.sendMessage('oui, ce soir', { reply });
    });
    const request = h.streamChat.mock.calls[0][0];
    expect(request.message).toBe('oui, ce soir');
    expect(request.context.reply_to).toEqual({ version: 1, message_id: reply.message_id });
    const sent = result.current.messages.find(message => message.role === 'user');
    expect(sent?.content).toBe('oui, ce soir');
    expect(sent?.metadata?.reply_to).toEqual({ version: 1, ...reply });
  });

  it('says once that the send left, before its stream opens', async () => {
    scriptStream([token('answer'), done()]);
    const { result } = renderHook(() => useChat());
    const reply = { message_id: '00000000-0000-4000-8000-0000000000a1', excerpt: 'Tu as prévu ?' };
    const onDeparture = vi.fn(() => {
      // The band goes in the render that draws the bubble: never after the answer.
      expect(h.streamChat).not.toHaveBeenCalled();
    });
    await act(async () => {
      await result.current.sendMessage('oui, ce soir', { reply, onDeparture });
    });
    expect(onDeparture).toHaveBeenCalledTimes(1);
    expect(h.streamChat).toHaveBeenCalledTimes(1);
    expect(result.current.messages.filter(message => message.role === 'user')).toHaveLength(1);
  });

  it('never says a send that could not leave departed', async () => {
    h.user = null;
    const { result } = renderHook(() => useChat());
    const onDeparture = vi.fn();
    await act(async () => {
      await result.current.sendMessage('oui', {
        reply: { message_id: '00000000-0000-4000-8000-0000000000a1', excerpt: 'Tu as prévu ?' },
        onDeparture,
      });
    });
    expect(onDeparture).not.toHaveBeenCalled();
    expect(h.streamChat).not.toHaveBeenCalled();
  });
});
