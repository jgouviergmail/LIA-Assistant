/**
 * LiveSessionController — the orchestration, with every I/O faked.
 *
 *  - start: config → mint → transport.connect with the setup verbatim → mic →
 *    status live, push-to-talk starts muted;
 *  - a user transcript then an assistant transcript then turnComplete → POST
 *    turns and two appended messages carrying the server's ids;
 *  - a tool call → bridge → chat sendMessage with the spoken words → toolResponse
 *    sent, the delegated turn archives nothing of its own;
 *  - interrupted → player.flush; audio → player.enqueue;
 *  - goAway → a FRESH credential is asked (measured: a used token cannot
 *    reconnect) and connect rides the last handle; a stale socket's close is
 *    ignored;
 *  - a close without a handle ends as provider_closed; too many attempts end as
 *    resumption_failed;
 *  - idle → standby; hidden past the grace → standby; the cap → expired;
 *  - standby (ADR-329): the wire closed and the turn archived before the API
 *    is told, a wake reopening the microphone and a connection on the kept
 *    handle, the clocks counting time AWAKE only;
 *  - a refused mint names its code; a refused microphone ends as mic_denied;
 *  - end → transport closed, mic stopped, POST end, summary appended, and a
 *    second end is a no-op.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { LIVE_GO_AWAY_MARGIN_MS } from '@/lib/constants';
import { useLiveStore } from '@/stores/liveStore';
import { ApiError } from '@/lib/api-client';
import { TrainingVoiceSession } from '../training-session';

import {
  LiveSessionController,
  type LiveApi,
  type LiveControllerDeps,
} from '../session-controller';
import type { LiveWakeListener, LiveWakeListenerOptions } from '../standby';
import type { CameraCaptureOptions } from '../camera-capture';
import type { LiveTransport } from '../transport';
import type { TrainingLiveDestination } from '../training-destination';
import type {
  LiveConnectOptions,
  LiveSessionStart,
  TrainingLiveStart,
  LiveTransportAudio,
  LiveTransportEvents,
} from '../types';

const SESSION = 'a'.repeat(32);
const START: LiveSessionStart = {
  session_id: SESSION,
  conversation_id: '8151d469-fd4b-4191-bd20-75a6f0d4f25',
  conversation_revision: 2,
  provider: 'gemini',
  model: 'm',
  mode: 'delegated',
  expires_at: new Date(Date.now() + 10 * 60_000).toISOString(),
  capabilities: {
    async_delegation: true,
    delivery_scheduling: true,
    reports_idle: false,
    cancels_on_interruption: true,
    configurable_vad: true,
    resumes: true,
    thinking: false,
    direct_tools: true,
    portal_voice: false,
    vendor_billed: false,
  },
  run_id: `live_session_${SESSION}`,
  credential: 'tok-1',
  credential_expires_at: new Date(Date.now() + 30 * 60_000).toISOString(),
  connect_deadline_at: new Date(Date.now() + 60_000).toISOString(),
  connection: 'token',
  session_max_minutes: 10,
  idle_timeout_seconds: 10,
  standby_max_seconds: 8 * 3600,
  setup: { model: 'models/m' },
  preferences: {
    interruptions: true,
    end_of_speech: 'normal',
    result_delivery: 'interrupt',
  },
  delegation_tool_name: 'send_to_lia',
  delegation_timeout_seconds: 90,
  delegation_result_max_tokens: 600,
  turn_text_max_chars: 4000,
  expression: 'prose',
  rates: {
    pricing_unit: 'per_1m_tokens',
    input_unit_price: 0.75,
    output_unit_price: 4.5,
    audio_input_unit_price: 3,
    audio_output_unit_price: 12,
    usd_eur_rate: 0.9,
  },
  session_budget_eur: null,
};
const CONFIG = {
  session_max_minutes: 10,
  extension_minutes: 10,
  extension_prompt_seconds: 60,
  connect_window_seconds: 60,
  idle_timeout_seconds: 10,
  hidden_grace_seconds: 20,
  standby_max_seconds: 8 * 3600,
  delegation_timeout_seconds: 90,
  delegation_result_max_tokens: 600,
  delegation_tool_name: 'send_to_lia',
  turn_text_max_chars: 4000,
  delegation_lines: { timed_out: 'T', result_cut: 'C', superseded: 'X', empty_request: 'E' },
  direct_lines: { lookup_failed: 'F' },
  tone_lines: { warm: 'W' },
  camera_lines: { camera_shared: 'S', camera_stopped: 'P' },
};

const PCM_AUDIO: LiveTransportAudio = {
  ownership: 'pcm',
  inputRate: 16000,
  outputRate: 24000,
  chunkMs: 40,
};

class FakeTransport implements LiveTransport {
  isOpen = false;
  audio: LiveTransportAudio = PCM_AUDIO;
  events: LiveTransportEvents = {};
  connects: Array<{
    credential: string;
    setup: Record<string, unknown>;
    handle?: string | null;
    microphone?: MediaStream | null;
  }> = [];
  /** The exchange door of the last connect (an offer connection), if any. */
  exchange: LiveConnectOptions['exchangeOffer'];
  sent: Array<{ kind: string; args: unknown[] }> = [];
  closes = 0;
  ack = true;
  async connect(options: LiveConnectOptions, events: LiveTransportEvents): Promise<void> {
    this.connects.push({
      credential: options.credential,
      setup: options.setup,
      handle: options.resumptionHandle,
      microphone: options.microphone,
    });
    this.exchange = options.exchangeOffer;
    this.events = events;
    if (!this.ack) throw new Error('live_socket_closed_1006');
    this.isOpen = true;
    events.onReady?.();
  }
  sendAudio(pcm16: ArrayBuffer) {
    this.sent.push({ kind: 'audio', args: [pcm16] });
  }
  sendText(text: string) {
    this.sent.push({ kind: 'text', args: [text] });
  }
  sendVideoFrame(jpeg: ArrayBuffer, resolution: string) {
    this.sent.push({ kind: 'video', args: [jpeg, resolution] });
  }
  answerDelegation(id: string, result: string, delivery: string, note?: string | null) {
    this.sent.push({ kind: 'answer', args: [id, result, delivery, note ?? null] });
  }
  setInputActive(on: boolean) {
    this.sent.push({ kind: 'input', args: [on] });
  }
  async close() {
    this.closes += 1;
    this.isOpen = false;
  }
}

/**
 * A typed API client over two plain fakes: the generic signature of `LiveApi`
 * is honoured by a passthrough, so the test asserts on `post`'s calls and
 * decides its answers per URL.
 */
function fakeApi(
  post: (url: string, body?: unknown, options?: { keepalive?: boolean }) => Promise<unknown>,
  get: (url: string) => Promise<unknown> = async () => CONFIG
): LiveApi {
  return {
    async get<T>(url: string): Promise<T> {
      return (await get(url)) as T;
    },
    async post<T>(url: string, body?: unknown, options?: { keepalive?: boolean }): Promise<T> {
      return (await (options ? post(url, body, options) : post(url, body))) as T;
    },
  };
}

function build(overrides: Partial<LiveControllerDeps> = {}) {
  const transport = new FakeTransport();
  const player = {
    warmup: vi.fn(async () => {}),
    enqueue: vi.fn(),
    flush: vi.fn(),
    dispose: vi.fn(),
    onSpeakingChange: vi.fn(),
    diagnostics: vi.fn(() => ({
      chunks: 3,
      drains: 2,
      audio_ms: 120,
      source_rate: 16000,
      context_rate: 48000,
      short_gap_count: 0,
      short_gap_ms: 0,
      short_gap_bins: new Array<number>(12).fill(0),
      long_gap_count: 0,
      max_gap_ms: 0,
    })),
    isSpeaking: false,
  };
  const stream = { id: 'mic-stream' } as unknown as MediaStream;
  const mic = {
    stream,
    mute: vi.fn(),
    stop: vi.fn(async () => {}),
    detach: vi.fn(async () => null),
  };
  let micChunk: ((pcm: ArrayBuffer) => void) | null = null;
  const post = vi.fn(
    async (url: string, _body?: unknown, _options?: { keepalive?: boolean }): Promise<unknown> => {
      if (url === '/live/sessions') return START;
      if (url.endsWith('/credential')) return { ...START, credential: 'tok-2', setup: START.setup };
      if (url.endsWith('/turns')) return { user_message_id: 'u1', assistant_message_id: 'a1' };
      if (url.endsWith('/standby')) return asleepAnswer();
      if (url.endsWith('/wake')) return wokenAnswer();
      if (url.endsWith('/end'))
        return {
          summary_message_id: 's1',
          duration_seconds: 10,
          delegations: 1,
          voice_turns: 1,
          extensions: 2,
          usage: {
            tokens_in: 1,
            tokens_out: 2,
            tokens_cache: 0,
            cost_eur: 0.01,
            google_api_requests: 0,
          },
        };
      return {};
    }
  );
  const chat = {
    sendMessage: vi.fn(async () => {}),
    stop: vi.fn(async () => {}),
    detach: vi.fn(async () => null),
    appendMessage: vi.fn(),
    readAnswer: async () => ({ text: 'answer', pendingQuestion: null }),
  };
  const wakeWord: { listener: FakeWakeListener | null } = { listener: null };
  const get = vi.fn(async (_url: string): Promise<unknown> => CONFIG);
  const deps: LiveControllerDeps = {
    api: fakeApi(post, get),
    createTransport: () => transport,
    createPlayer: () => player,
    startMic: vi.fn(async options => {
      micChunk = options.onChunk;
      return mic;
    }),
    isSupported: () => true,
    chat,
    createWakeListener: options => {
      wakeWord.listener = new FakeWakeListener(options);
      return wakeWord.listener;
    },
    wakeLanguage: () => 'fr',
    chime: vi.fn(),
    ...overrides,
  };
  const controller = new LiveSessionController(deps);
  return {
    controller,
    transport,
    player,
    mic,
    post,
    get,
    chat,
    deps,
    stream,
    chunk: () => micChunk,
    wakeWord: () => wakeWord.listener,
  };
}

/** What `POST …/standby` answers: asleep now, its bound eight hours away. */
const STANDBY_BOUND_MS = 8 * 3600 * 1000;
function asleepAnswer() {
  return {
    standby_since: new Date().toISOString(),
    awake_seconds: 30,
    standby_deadline_at: new Date(Date.now() + STANDBY_BOUND_MS).toISOString(),
    relay: null,
  };
}

/** What `POST …/wake` answers: a credential on a setup rendered at the wake, the cap shifted. */
function wokenAnswer() {
  return {
    credential: { ...START, credential: 'tok-wake', setup: { model: 'models/m', woken: true } },
    expires_at: new Date(Date.now() + 9 * 60_000).toISOString(),
    extensions: 0,
  };
}

class FakeWakeListener implements LiveWakeListener {
  phrase: string | null = null;
  listens = 0;
  pauses = 0;
  disposed = false;
  constructor(readonly options: LiveWakeListenerOptions) {}
  async listen() {
    this.listens += 1;
    this.phrase = 'Dis LIA';
    this.options.onStateChange('listening');
    return 'listening' as const;
  }
  async pause() {
    this.pauses += 1;
  }
  async dispose() {
    this.disposed = true;
  }
}

describe('LiveSessionController', () => {
  function trainingDestination() {
    const { conversation_id, conversation_revision, ...ordinary } = START;
    expect(conversation_id).toBeDefined();
    expect(conversation_revision).toBeDefined();
    const session: TrainingLiveStart = {
      ...ordinary,
      usd_eur_rate: 0.9,
      purpose: 'training',
      mode: 'direct',
      attempt_id: 'private-attempt',
      revision: 3,
      generation: 1,
      tool_names: [],
    };
    const destination = {
      purpose: 'training' as const,
      open: vi.fn(async () => session),
      ready: vi.fn(),
      transcript: vi.fn(),
      audio: vi.fn(),
      played: vi.fn(),
      playbackDrained: vi.fn(),
      turn: vi.fn(),
      interrupt: vi.fn(),
      close: vi.fn(async () => {}),
      recover: vi.fn(async () => {}),
      closeUnconfirmed: vi.fn(),
    } satisfies TrainingLiveDestination;
    return { destination, session };
  }

  it('the private HTTP destination acknowledges in order and cannot bypass an unjoined transport', async () => {
    const h = build();
    const { session } = trainingDestination();
    const state = vi.fn();
    const acknowledged = vi.fn();
    const destination = new TrainingVoiceSession({
      attemptId: session.attempt_id,
      revision: 2,
      isCurrent: () => true,
      onState: state,
      onAcknowledged: acknowledged,
      onEvidenceFailure: vi.fn(),
    });
    h.post.mockImplementation(async (url, body): Promise<unknown> => {
      if (url.endsWith('/live')) {
        if (
          !body ||
          typeof body !== 'object' ||
          !('command_id' in body) ||
          typeof body.command_id !== 'string'
        )
          throw new Error('Missing command');
        return { ...session, session_id: body.command_id };
      }
      if (url.endsWith('/evidence')) return { revision: 4 };
      if (url.endsWith('/close')) return { phase: 'closed' };
      throw new Error('Unexpected route');
    });
    await h.controller.startTraining(destination);
    h.transport.events.onTranscript?.('user', 'I need more time.');
    h.transport.events.onTurnComplete?.('provider_turn_complete');
    vi.spyOn(h.transport, 'close').mockRejectedValueOnce(new Error('Still open'));
    await h.controller.end();
    expect(acknowledged).toHaveBeenCalledWith(4);
    await destination.recover();
    expect(h.post.mock.calls.filter(([url]) => url.endsWith('/close'))).toHaveLength(0);
    expect(state).toHaveBeenLastCalledWith('uncertain', expect.any(Error));
    await h.controller.end();
    expect(h.post.mock.calls.filter(([url]) => url.endsWith('/live'))).toHaveLength(1);
    expect(h.post.mock.calls.filter(([url]) => url.endsWith('/close'))).toHaveLength(1);
    expect(state).toHaveBeenLastCalledWith('closed', null);
    expect(h.post.mock.calls.find(([url]) => url.endsWith('/evidence'))?.[1]).toMatchObject({
      revision: 3,
      generation: 1,
      segments: [{ speaker: 'person', text: 'I need more time.', status: 'complete' }],
    });
  });

  it('opens an actor-first private rehearsal once without inventing personal evidence', async () => {
    const h = build();
    const { destination, session } = trainingDestination();
    session.opening_text = 'Inert interface start signal';
    const send = vi.spyOn(h.transport, 'sendText');
    await h.controller.startTraining(destination);
    h.transport.events.onReady?.();
    expect(send).toHaveBeenCalledExactlyOnceWith(session.opening_text);
    expect(destination.transcript).not.toHaveBeenCalled();
    expect(h.chat.appendMessage).not.toHaveBeenCalled();
    expect(h.chat.sendMessage).not.toHaveBeenCalled();
    await h.controller.end();
  });

  it('a failed personal readout does not interrupt voice and the close saves cumulative usage', async () => {
    const h = build();
    const { session } = trainingDestination();
    const onUsage = vi.fn();
    const destination = new TrainingVoiceSession({
      attemptId: session.attempt_id,
      revision: 2,
      isCurrent: () => true,
      onState: vi.fn(),
      onAcknowledged: vi.fn(),
      onEvidenceFailure: vi.fn(),
      onUsage,
    });
    h.post.mockImplementation(async (url, body): Promise<unknown> => {
      if (url.endsWith('/live')) {
        if (!body || typeof body !== 'object' || !('command_id' in body))
          throw new Error('Missing command');
        return { ...session, session_id: body.command_id };
      }
      if (url.endsWith('/usage')) throw new Error('Temporary readout failure');
      if (url.endsWith('/close'))
        return {
          phase: 'closed',
          personal_usage: {
            session_id: 'saved-connection',
            provider: 'gemini',
            tokens: 140,
            cost_eur: '0.0003',
            seconds: 45,
            finalized: true,
          },
        };
      throw new Error('Unexpected route');
    });
    await h.controller.startTraining(destination);
    const observation = {
      meter: { ...useLiveStore.getState().meter, reports: 1, textIn: 100, textOut: 40 },
      rates: session.rates,
      seconds: 45,
      conversationId: null,
    };
    await destination.reportUsage(observation);
    expect(h.transport.isOpen).toBe(true);
    useLiveStore.setState({ meter: observation.meter, awakeMs: 45_000, liveSince: null });
    await h.controller.end();
    expect(h.post.mock.calls.find(([url]) => url.endsWith('/close'))?.[1]).toMatchObject({
      usage: { reports: 1, text_in: 100, text_out: 40, seconds: 45 },
    });
    expect(onUsage).toHaveBeenCalledExactlyOnceWith({
      sessionId: 'saved-connection',
      provider: 'gemini',
      tokens: 140,
      euros: 0.0003,
      partial: false,
      seconds: 45,
      finalized: true,
    });
    await destination.reportUsage(observation);
    expect(h.post.mock.calls.filter(([url]) => url.endsWith('/usage'))).toHaveLength(1);
    await h.controller.end();
  });

  it('exchanges a private WebRTC offer only through the private nonce door', async () => {
    const h = build();
    const { destination, session } = trainingDestination();
    session.provider = 'openai';
    session.connection = 'offer';
    h.post.mockResolvedValue({ sdp: 'private-answer' });
    await h.controller.startTraining(destination);
    expect(await h.transport.exchange?.('private-nonce', 'private-offer')).toBe('private-answer');
    expect(h.post).toHaveBeenCalledExactlyOnceWith(`/training/live/${session.session_id}/offer`, {
      credential: 'private-nonce',
      sdp: 'private-offer',
    });
    await h.controller.end();
  });

  it.each([true, false])(
    'a lost private opening is read once, never minted again (known refusal: %s)',
    async known => {
      const post = vi.fn(async (): Promise<unknown> => {
        throw known ? new ApiError('Refused', 409) : new Error('Lost response');
      });
      const get = vi.fn(async (): Promise<unknown> => {
        throw new ApiError('Absent', 404);
      });
      const state = vi.fn();
      const destination = new TrainingVoiceSession({
        attemptId: 'private',
        revision: 2,
        isCurrent: () => true,
        onState: state,
        onAcknowledged: vi.fn(),
        onEvidenceFailure: vi.fn(),
      });
      const api = fakeApi(post, get);
      await expect(destination.open(api)).rejects.toThrow();
      await destination.recover();
      expect(state).toHaveBeenLastCalledWith(known ? 'refused' : 'uncertain', expect.any(ApiError));
      await expect(destination.open(api)).rejects.toThrow('training_live_connection_spent');
      expect(post).toHaveBeenCalledTimes(1);
      expect(get).toHaveBeenCalledTimes(1);
    }
  );

  it('private native Live offers no chat, tool, archive, standby, renewal or reconnect door', async () => {
    const h = build();
    const { destination, session } = trainingDestination();
    await h.controller.startTraining(destination);
    expect(useLiveStore.getState().purpose).toBe('training');
    h.transport.events.onTranscript?.('user', 'Private words');
    expect(useLiveStore.getState().captions).toEqual([]);
    expect(useLiveStore.getState().discussion).toBeNull();
    h.transport.events.onTranscript?.('user', 'Private rehearsal');
    h.transport.events.onAudio?.(new ArrayBuffer(8));
    h.transport.events.onTurnComplete?.('client_quiet');
    expect(destination.transcript).toHaveBeenCalledWith('user', 'Private rehearsal');
    expect(destination.turn).toHaveBeenCalledWith('client_quiet');
    expect(await h.controller.extend()).toBe(false);
    h.transport.events.onResumption?.('not-for-reuse', true);
    await h.controller.standby();
    await h.controller.wake();
    expect(destination.close).toHaveBeenCalledWith(
      'pause',
      expect.objectContaining({ conversationId: null, rates: session.rates })
    );
    expect(h.post).not.toHaveBeenCalled();
    expect(h.chat.sendMessage).not.toHaveBeenCalled();
    expect(h.chat.appendMessage).not.toHaveBeenCalled();
    expect(h.wakeWord()).toBeNull();
    expect(h.transport.connects).toHaveLength(1);
  });

  it.each([
    // Production 2026-11-20: every refused language start read « could not start ».
    [{ error_code: 'language_live_agent_language' }, 'language_live_agent_language'],
    [{ error_code: 'training_live_unavailable' }, 'training_live_unavailable'],
    // A Live refusal raised inside the training door keeps its own envelope.
    [{ code: 'provider_refused', message: 'Refused' }, 'provider_refused'],
  ])('a refused private start keeps the code its door names (%o)', async (detail, code) => {
    const h = build();
    const { destination } = trainingDestination();
    destination.open.mockRejectedValueOnce(new ApiError('Refused', 409, { detail }));
    await h.controller.startTraining(destination);
    expect(useLiveStore.getState().error).toBe(code);
    expect(useLiveStore.getState().status).toBe('ended');
    expect(h.transport.connects).toHaveLength(0);
  });

  it('an ordinary start reads the Live envelope alone', async () => {
    const h = build();
    h.post.mockRejectedValueOnce(
      new ApiError('Refused', 409, { detail: { error_code: 'instance_budget_exhausted' } })
    );
    await h.controller.start();
    expect(useLiveStore.getState().error).toBe('Refused');
  });

  it('a forged private tool call closes without a lookup or delegation', async () => {
    const h = build();
    const { destination } = trainingDestination();
    await h.controller.startTraining(destination);
    h.transport.events.onDelegation?.([
      { id: 'forged', request: 'Send', call: { name: 'send_email_tool', args: {} } },
    ]);
    await h.controller.end();
    expect(h.post).not.toHaveBeenCalled();
    expect(h.chat.sendMessage).not.toHaveBeenCalled();
    expect(destination.close).toHaveBeenCalledOnce();
    expect(useLiveStore.getState().error).toBe('training_live_tool_refused');
  });

  it('private Stop joins pending microphone approval before reporting transport closure', async () => {
    const h = build();
    const { destination } = trainingDestination();
    let approve: (capture: typeof h.mic) => void = () => {};
    h.deps.startMic = vi.fn(
      () =>
        new Promise<typeof h.mic>(resolve => {
          approve = resolve;
        })
    );
    const starting = h.controller.startTraining(destination);
    await vi.waitFor(() => expect(h.deps.startMic).toHaveBeenCalledOnce());
    let joined = false;
    const stopping = h.controller.end().then(() => {
      joined = true;
    });
    await Promise.resolve();
    expect(joined).toBe(false);
    expect(destination.close).not.toHaveBeenCalled();
    approve(h.mic);
    await Promise.all([starting, stopping]);
    expect(h.mic.stop).toHaveBeenCalled();
    expect(h.transport.connects).toHaveLength(0);
    expect(destination.close).toHaveBeenCalledOnce();
  });

  it('private Stop cannot acknowledge an unjoined transport and can retry the local close', async () => {
    const h = build();
    const { destination } = trainingDestination();
    await h.controller.startTraining(destination);
    const close = vi.spyOn(h.transport, 'close').mockRejectedValueOnce(new Error('still open'));
    await h.controller.end();
    expect(destination.close).not.toHaveBeenCalled();
    expect(destination.closeUnconfirmed).toHaveBeenCalledOnce();
    close.mockRestore();
    await h.controller.end();
    expect(destination.close).toHaveBeenCalledOnce();
  });

  it('private provider disconnect never obtains a replacement credential', async () => {
    const h = build();
    const { destination } = trainingDestination();
    await h.controller.startTraining(destination);
    h.transport.events.onResumption?.('handle', true);
    h.transport.events.onClosed?.(1006, 'interrupted');
    await h.controller.end();
    expect(h.transport.connects).toHaveLength(1);
    expect(h.post).not.toHaveBeenCalled();
    expect(destination.close).toHaveBeenCalledOnce();
  });

  it('a connection the provider closed pauses the rehearsal, where only the person Stop finishes it', async () => {
    // Measured in production 2026-11-18: an agent that never joined its room
    // closed three connections, and each one FINISHED its exercise before a word.
    const lost = build();
    const first = trainingDestination();
    await lost.controller.startTraining(first.destination);
    lost.transport.events.onClosed?.(1006, 'connection_lost');
    await lost.controller.end();
    expect(first.destination.close).toHaveBeenCalledExactlyOnceWith('pause', expect.anything());
    expect(useLiveStore.getState().outcome).toBe('provider_closed');

    const stopped = build();
    const second = trainingDestination();
    await stopped.controller.startTraining(second.destination);
    await stopped.controller.end('ended');
    expect(second.destination.close).toHaveBeenCalledExactlyOnceWith('stop', expect.anything());
  });

  it('declares activation before audio warmup and prevents another start during the pending mint', async () => {
    const h = build();
    let complete = () => {};
    h.player.warmup.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          complete = resolve;
        })
    );
    const starting = h.controller.start('direct');
    expect(useLiveStore.getState()).toMatchObject({
      status: 'minting',
      sessionId: null,
      mode: 'direct',
    });
    await h.controller.start();
    expect(h.player.warmup).toHaveBeenCalledOnce();
    complete();
    await starting;
    await h.controller.end();
  });

  it('asks for the configuration while the player warms up', async () => {
    const h = build();
    let warmed = () => {};
    h.player.warmup.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          warmed = resolve;
        })
    );
    const starting = h.controller.start();
    await vi.advanceTimersByTimeAsync(0);
    // Latency lot (2026-12-17): the read does not wait for the warmup...
    expect(h.get).toHaveBeenCalledWith('/live/config');
    // ...and the start still waits for both.
    expect(h.post).not.toHaveBeenCalled();
    warmed();
    await starting;
    expect(h.post).toHaveBeenCalledWith('/live/sessions', expect.anything());
    await h.controller.end();
  });

  it('ends the session on a request that outlives a closed page, once', async () => {
    const h = build();
    await h.controller.start();
    h.post.mockClear();

    h.controller.leavePage();
    h.controller.leavePage();
    await vi.advanceTimersByTimeAsync(0);

    expect(h.post.mock.calls).toEqual([
      [
        `/live/sessions/${SESSION}/end`,
        expect.objectContaining({ outcome: 'ended', detail: 'page_closed' }),
        { keepalive: true },
      ],
    ]);
  });

  it('sends nothing when a page closes with no session open', async () => {
    const h = build();
    h.controller.leavePage();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.post).not.toHaveBeenCalled();
  });

  it('releases an opening player when its chat closes before sending the mint', async () => {
    const h = build();
    let warmed = () => {};
    h.player.warmup.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          warmed = resolve;
        })
    );

    const starting = h.controller.start();
    await h.controller.end();
    warmed();
    await starting;

    expect(h.post).not.toHaveBeenCalled();
    expect(h.player.dispose).toHaveBeenCalledOnce();
    expect(useLiveStore.getState().status).toBe('ended');
  });

  it('closes a mint acknowledged after its chat closes without opening the provider', async () => {
    const h = build();
    let accept: (session: typeof START) => void = () => {};
    h.post.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          accept = resolve;
        })
    );
    const starting = h.controller.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.post).toHaveBeenCalledWith('/live/sessions', expect.anything());
    await h.controller.end();
    accept(START);
    await starting;

    expect(h.post.mock.calls.map(([url]) => url)).toEqual([
      '/live/sessions',
      `/live/sessions/${SESSION}/end`,
    ]);
    expect(h.deps.startMic).not.toHaveBeenCalled();
    expect(h.transport.connects).toHaveLength(0);
    expect(h.player.dispose).toHaveBeenCalledOnce();
    expect(useLiveStore.getState().status).toBe('ended');
  });

  beforeEach(() => {
    vi.useFakeTimers();
    useLiveStore.getState().reset();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('pins the discussion before mint, through view changes, standby, wake and closing', async () => {
    const h = build();
    const origin = {
      ...h.chat,
      target: { conversation_id: START.conversation_id, conversation_revision: 2 },
    };
    const other = {
      ...h.chat,
      target: { conversation_id: 'd218f594-201f-48b3-a2c8-82fe85b3e5b3', conversation_revision: 0 },
      sendMessage: vi.fn(async () => {}),
      appendMessage: vi.fn(),
      readAnswer: vi.fn(async () => ({ text: 'wrong discussion', pendingQuestion: null })),
    };
    h.controller.setChat(origin);
    let warmed = () => {};
    h.player.warmup.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          warmed = resolve;
        })
    );
    const starting = h.controller.start();
    h.controller.setChat(other);
    warmed();
    await starting;
    expect(h.post).toHaveBeenCalledWith('/live/sessions', expect.objectContaining(origin.target));
    await h.controller.standby();
    await h.controller.wake();
    await h.transport.events.onDelegation?.([{ id: 'pinned', request: 'synthetic request' }]);
    expect(origin.sendMessage).toHaveBeenCalledOnce();
    expect(other.sendMessage).not.toHaveBeenCalled();
    expect(other.readAnswer).not.toHaveBeenCalled();
    h.transport.events.onTurnComplete?.();
    h.transport.events.onTranscript?.('user', 'synthetic voice turn');
    h.transport.events.onTranscript?.('assistant', 'synthetic answer');
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    await h.controller.end();
    expect(origin.appendMessage).toHaveBeenCalled();
    expect(other.appendMessage).not.toHaveBeenCalled();
  });

  it('hands an offer connection the exchange door and the microphone stream, a token one neither', async () => {
    // GPT-Live (wave 2 A9): the transport carries the audio itself and the
    // API exchanges its SDP on the person's key, once per credential.
    const offered = { ...START, provider: 'openai', connection: 'offer' as const, setup: {} };
    const h = build({
      api: fakeApi(async (url: string, body?: unknown) => {
        if (url === '/live/sessions') return offered;
        if (url.endsWith('/offer')) {
          expect(body).toEqual({ credential: 'tok-1', sdp: 'v=0 offer' });
          return { sdp: 'v=0 answer' };
        }
        return {};
      }),
    });
    h.transport.audio = { ownership: 'native', inputRate: 48000, outputRate: 48000, chunkMs: 20 };
    await h.controller.start();
    expect(h.transport.connects[0].microphone).toBe(h.stream);
    expect(h.deps.startMic).toHaveBeenCalledWith(expect.objectContaining({ pcm: false }));
    expect(h.transport.exchange).toBeDefined();
    await expect(h.transport.exchange?.('tok-1', 'v=0 offer')).resolves.toBe('v=0 answer');
    await h.controller.end();

    const token = build();
    await token.controller.start();
    expect(token.transport.exchange).toBeUndefined();
    await token.controller.end();
  });

  it('renews an unused token after a slow iOS microphone permission prompt', async () => {
    const minted = {
      ...START,
      connect_deadline_at: new Date(Date.now() + 60_000).toISOString(),
    };
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions') return minted;
      if (url.endsWith('/credential')) return { ...minted, credential: 'tok-fresh' };
      return {};
    });
    const h = build({ api: fakeApi(post) });
    h.deps.startMic = vi.fn(async () => {
      vi.setSystemTime(Date.now() + 55_000);
      return h.mic;
    });
    await h.controller.start();
    expect(post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/credential`, {});
    expect(h.transport.connects[0].credential).toBe('tok-fresh');
    expect(useLiveStore.getState().status).toBe('live');
  });

  it('does not count a system microphone permission prompt as a hidden session', async () => {
    const h = build();
    let approve: (mic: typeof h.mic) => void = () => {};
    h.deps.startMic = vi.fn(
      () =>
        new Promise<typeof h.mic>(resolve => {
          approve = resolve;
        })
    );
    const starting = h.controller.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.deps.startMic).toHaveBeenCalledTimes(1);
    h.controller.pageHidden(true);
    await vi.advanceTimersByTimeAsync(CONFIG.hidden_grace_seconds * 1000 + 1);
    expect(useLiveStore.getState().status).toBe('connecting');
    h.controller.pageHidden(false);
    approve(h.mic);
    await starting;
    expect(useLiveStore.getState().status).toBe('live');
  });

  it('releases a microphone approved after the session was already closed', async () => {
    const h = build();
    let approve: (mic: typeof h.mic) => void = () => {};
    h.deps.startMic = vi.fn(
      () =>
        new Promise<typeof h.mic>(resolve => {
          approve = resolve;
        })
    );
    const starting = h.controller.start();
    await vi.advanceTimersByTimeAsync(0);
    await h.controller.end('ended');
    approve(h.mic);
    await starting;
    expect(h.mic.stop).toHaveBeenCalledTimes(1);
    expect(h.transport.connects).toHaveLength(0);
  });

  it('keeps a late microphone approval out of a newer session', async () => {
    const h = build();
    const lateMic = { ...h.mic, stop: vi.fn(async () => {}) };
    const permission = Promise.withResolvers<typeof lateMic>();
    let lateAudio: (pcm: ArrayBuffer) => void = () => {};
    vi.mocked(h.deps.startMic).mockImplementationOnce(options => {
      lateAudio = options.onChunk;
      return permission.promise;
    });
    const opening = h.controller.start();
    await vi.advanceTimersByTimeAsync(0);
    await h.controller.end();

    h.post.mockResolvedValueOnce({ ...START, session_id: 'b'.repeat(32) });
    await h.controller.start();
    permission.resolve(lateMic);
    await opening;
    lateAudio(new ArrayBuffer(4));

    expect(lateMic.stop).toHaveBeenCalledOnce();
    expect(h.mic.stop).not.toHaveBeenCalled();
    expect(h.transport.sent.filter(entry => entry.kind === 'audio')).toEqual([]);
    await h.controller.end();
    expect(h.mic.stop).toHaveBeenCalledOnce();
  });

  it('cuts its provider connection at once when its session was ended elsewhere', async () => {
    const h = build();
    await h.controller.start();
    expect(useLiveStore.getState().status).toBe('live');

    h.controller.endedElsewhere('another-session');
    expect(useLiveStore.getState().status).toBe('live');
    expect(h.transport.closes).toBe(0);

    h.controller.endedElsewhere(SESSION);
    await vi.waitFor(() => expect(useLiveStore.getState().status).toBe('ended'));
    expect(h.transport.closes).toBeGreaterThanOrEqual(1);
    expect(h.mic.stop).toHaveBeenCalled();
    expect(useLiveStore.getState().outcome).toBe('superseded');
  });

  it('reports how long each stage of the opening took, once, with the end', async () => {
    let at = 50_000;
    const h = build({ now: () => at });
    const startMic = h.deps.startMic;
    h.deps.startMic = async options => {
      at += 200; // the microphone
      return startMic(options);
    };
    const original = h.post.getMockImplementation();
    h.post.mockImplementation(async (url: string, body?: unknown) => {
      if (url === '/live/sessions') at += 2_400; // the API prepares the session
      return original?.(url, body);
    });
    const connect = h.transport.connect.bind(h.transport);
    h.transport.connect = async (options, events) => {
      at += 2_500; // the provider's connection
      return connect(options, events);
    };

    await h.controller.start();
    // A later reconnection is not the opening: its stages keep their first figures.
    at += 60_000;
    await h.controller.end('ended');

    expect(h.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/end`,
      expect.objectContaining({
        opening: { minted_ms: 2_400, media_ms: 2_600, connected_ms: 5_100 },
      })
    );
  });

  it('starts, archives a voice turn, delegates, reconnects on goAway and ends', async () => {
    const h = build();
    await h.controller.start();
    expect(h.transport.connects[0]).toEqual({
      credential: 'tok-1',
      setup: { model: 'models/m' },
      handle: null,
      microphone: null,
    });
    expect(useLiveStore.getState().status).toBe('live');
    expect(useLiveStore.getState().sessionId).toBe(SESSION);
    // The microphone is sized from the transport's declared audio: 40 ms at 16 kHz.
    expect(h.deps.startMic).toHaveBeenCalledWith(
      expect.objectContaining({ sampleRate: 16000, chunkSamples: 640, pcm: true })
    );
    h.chunk()?.(new Int16Array(4).buffer);
    expect(h.transport.sent[0].kind).toBe('audio');

    // A voice-only exchange.
    h.transport.events.onTranscript?.('user', 'hello');
    expect(useLiveStore.getState().voiceState).toBe('recording');
    h.transport.events.onAudio?.(new Int16Array(2).buffer);
    expect(h.player.enqueue).toHaveBeenCalledWith(expect.any(ArrayBuffer), 24000);
    h.transport.events.onTranscript?.('assistant', 'hi ');
    h.transport.events.onTranscript?.('assistant', 'there');
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    expect(h.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/turns`,
      expect.objectContaining({ user_text: 'hello', assistant_text: 'hi there' })
    );
    expect(h.chat.appendMessage).toHaveBeenCalledTimes(2);
    expect(h.chat.appendMessage.mock.calls[0][0]).toMatchObject({
      id: 'u1',
      role: 'user',
      content: 'hello',
      metadata: { type: 'live_turn', live_session_id: SESSION },
    });
    expect(useLiveStore.getState().captions.map(c => c.text)).toEqual(['hello', 'hi there']);

    // A delegated turn.
    h.transport.events.onTranscript?.('user', 'what is on my agenda');
    await h.transport.events.onDelegation?.([{ id: 'c1', request: 'agenda?' }]);
    expect(h.chat.sendMessage).toHaveBeenCalledWith('agenda?', {
      live_session_id: SESSION,
      spoken_text: 'what is on my agenda',
    });
    expect(h.transport.sent.at(-1)).toEqual({
      kind: 'answer',
      args: ['c1', 'answer', 'now', null],
    });
    expect(useLiveStore.getState().delegating).toBe(false);
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    expect(h.post.mock.calls.filter(([url]) => String(url).endsWith('/turns'))).toHaveLength(1);

    h.transport.events.onInterrupted?.();
    expect(h.player.flush).toHaveBeenCalledTimes(1);

    // goAway: a fresh credential, the last handle, the old socket's close ignored.
    h.transport.events.onResumption?.('h1', true);
    const staleEvents = h.transport.events;
    h.transport.events.onGoAway?.(LIVE_GO_AWAY_MARGIN_MS + 500);
    expect(useLiveStore.getState().timeLeftMs).toBe(LIVE_GO_AWAY_MARGIN_MS + 500);
    await vi.advanceTimersByTimeAsync(600);
    expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/credential`, {});
    expect(h.transport.connects[1]).toEqual({
      credential: 'tok-2',
      setup: { model: 'models/m' },
      handle: 'h1',
      microphone: null,
    });
    expect(useLiveStore.getState().status).toBe('live');
    staleEvents.onClosed?.(1000, '');
    expect(useLiveStore.getState().status).toBe('live');

    await h.controller.end('ended');
    expect(h.transport.closes).toBeGreaterThanOrEqual(2);
    expect(h.mic.stop).toHaveBeenCalledTimes(1);
    expect(h.player.dispose).toHaveBeenCalledTimes(1);
    expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/end`, {
      outcome: 'ended',
      detail: null,
      audio_diagnostics: h.player.diagnostics(),
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    const summary = h.chat.appendMessage.mock.calls.at(-1)?.[0];
    // The row drawn at once carries what the archived one does — the mode
    // and the extensions included — so the card reads the same before a reload.
    expect(summary).toMatchObject({
      id: 's1',
      role: 'assistant',
      metadata: {
        type: 'live_session_summary',
        live_session_id: SESSION,
        live_summary: {
          outcome: 'ended',
          delegations: 1,
          voice_turns: 1,
          extensions: 2,
          mode: 'delegated',
        },
      },
      costEur: 0.01,
    });
    expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'ended' });
    await h.controller.end('ended');
    expect(h.post.mock.calls.filter(([url]) => String(url).endsWith('/end'))).toHaveLength(1);
  });

  it('starts with the microphone open and toggleMute tells the transport', async () => {
    const h = build();
    await h.controller.start();
    expect(h.mic.mute).not.toHaveBeenCalled();
    expect(useLiveStore.getState().muted).toBe(false);
    h.controller.toggleMute();
    expect(h.mic.mute).toHaveBeenLastCalledWith(true);
    expect(useLiveStore.getState().muted).toBe(true);
    h.controller.toggleMute();
    expect(h.mic.mute).toHaveBeenLastCalledWith(false);
    // The transport is told, so a paused microphone flushes the provider's cache.
    const inputs = h.transport.sent.filter(s => s.kind === 'input').map(s => s.args[0]);
    expect(inputs).toEqual([false, true]);
  });

  it('archives on the provider idle signal, not per utterance, when the model reports it', async () => {
    // Extended Thinking: turnComplete comes once per spoken utterance while
    // the task goes on; only interactionStatus IDLE ends the exchange.
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions') {
        return { ...START, capabilities: { ...START.capabilities, reports_idle: true } };
      }
      if (url.endsWith('/turns')) return { user_message_id: 'u1', assistant_message_id: 'a1' };
      return {};
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    h.transport.events.onTranscript?.('user', 'hello');
    h.transport.events.onInteractionStatus?.('in_progress');
    expect(useLiveStore.getState().voiceState).toBe('processing');
    h.transport.events.onTranscript?.('assistant', 'one moment ');
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    expect(post.mock.calls.filter(([url]) => String(url).endsWith('/turns'))).toHaveLength(0);
    h.transport.events.onTranscript?.('assistant', 'done');
    h.transport.events.onInteractionStatus?.('idle');
    await vi.advanceTimersByTimeAsync(10);
    expect(post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/turns`,
      expect.objectContaining({ user_text: 'hello', assistant_text: 'one moment done' })
    );
    expect(useLiveStore.getState().voiceState).toBe('idle');
  });

  it('shows a cues session without its tags and lets the server count them (ADR-373)', async () => {
    const post = vi.fn(async (url: string, _body?: unknown): Promise<unknown> => {
      if (url === '/live/sessions') return { ...START, expression: 'cues' };
      if (url.endsWith('/turns')) return { user_message_id: 'u1', assistant_message_id: 'a1' };
      return {};
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    h.transport.events.onTranscript?.('user', 'any plans [for] me?');
    // A tag split across two fragments never shows, even half-way.
    h.transport.events.onTranscript?.('assistant', '[sarcas');
    expect(useLiveStore.getState().captions.map(c => c.text)).toEqual(['any plans [for] me?', '']);
    h.transport.events.onTranscript?.('assistant', 'tically] Oh, a meeting [sighs].');
    expect(useLiveStore.getState().captions.map(c => c.text)).toEqual([
      'any plans [for] me?',
      'Oh, a meeting.',
    ]);
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    // The server hears what was transcribed — it removes and counts the tags —
    // and the person's own words are never touched.
    expect(post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/turns`,
      expect.objectContaining({
        user_text: 'any plans [for] me?',
        assistant_text: '[sarcastically] Oh, a meeting [sighs].',
      })
    );
    // The row the chat shows at once is the one the archive holds.
    expect(h.chat.appendMessage.mock.calls[1][0]).toMatchObject({
      id: 'a1',
      role: 'assistant',
      content: 'Oh, a meeting.',
    });
  });

  it('shows a prose session as transcribed: a bracket there is words', async () => {
    const h = build();
    await h.controller.start();
    h.transport.events.onTranscript?.('assistant', 'Press [Enter] to go on.');
    expect(useLiveStore.getState().captions.map(c => c.text)).toEqual(['Press [Enter] to go on.']);
  });

  it('hands the microphone stream to a transport that owns the audio natively', async () => {
    // GPT-Live over WebRTC: the transport carries the tracks; the controller
    // still opens the microphone ONCE (ADR-258) and plays nothing itself.
    const h = build();
    h.transport.audio = { ownership: 'native', inputRate: 24000, outputRate: 24000, chunkMs: 20 };
    await h.controller.start();
    expect(h.deps.startMic).toHaveBeenCalledWith(
      expect.objectContaining({ sampleRate: 24000, pcm: false })
    );
    expect(h.transport.connects[0].microphone).toBe(h.stream);
    h.transport.events.onSpeakingChange?.(true);
    expect(useLiveStore.getState().voiceState).toBe('speaking');
    h.transport.events.onSpeakingChange?.(false);
    expect(useLiveStore.getState().voiceState).toBe('idle');
    expect(h.player.enqueue).not.toHaveBeenCalled();
  });

  it('lets the ElevenLabs SDK own iOS audio and sends its transport choice to the API', async () => {
    const userAgent = vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue('Chrome iPhone');
    try {
      const h = build();
      h.transport.audio = {
        ownership: 'managed',
        inputRate: 48000,
        outputRate: 48000,
        chunkMs: 20,
      };
      h.deps.api = fakeApi(async (url: string, body?: unknown) => {
        if (url === '/live/sessions') {
          expect(body).toEqual({ mode: 'direct', audio_transport: 'webrtc' });
          return {
            ...START,
            provider: 'elevenlabs',
            mode: 'direct',
            audio_transport: 'webrtc',
            tool_names: ['get_events_tool'],
          };
        }
        if (url.endsWith('/end')) return { summary_message_id: null, duration_seconds: 1 };
        return {};
      });
      const createTransport = vi.fn(() => h.transport);
      h.deps.createTransport = createTransport;
      const connect = vi.spyOn(h.transport, 'connect');
      await h.controller.start('direct');
      expect(createTransport).toHaveBeenCalledWith('elevenlabs', 'webrtc');
      expect(h.deps.startMic).not.toHaveBeenCalled();
      expect(h.player.dispose).toHaveBeenCalledOnce();
      expect(connect.mock.calls[0][0].toolNames).toEqual(['get_events_tool']);
      expect(useLiveStore.getState().status).toBe('live');
      await h.controller.end();
    } finally {
      userAgent.mockRestore();
    }
  });

  it('clears SDK-only speaking on reconnect after stale close callbacks and accepts the new voice', async () => {
    const h = build();
    h.transport.audio = { ownership: 'managed', inputRate: 48000, outputRate: 48000, chunkMs: 20 };
    let completeCredential: (value: typeof START) => void = () => {};
    const credential = new Promise<typeof START>(resolve => {
      completeCredential = resolve;
    });
    const answer = h.post.getMockImplementation();
    h.post.mockImplementation(async (url, body) =>
      url.endsWith('/credential') ? credential : answer?.(url, body)
    );
    await h.controller.start();
    expect(h.player.dispose).toHaveBeenCalledOnce();
    expect(h.deps.startMic).not.toHaveBeenCalled();
    const oldWire = h.transport.events;
    oldWire.onResumption?.('resume-sdk', true);
    oldWire.onSpeakingChange?.(true);
    expect(useLiveStore.getState().voiceState).toBe('speaking');
    const closeTransport = h.transport.close.bind(h.transport);
    vi.spyOn(h.transport, 'close').mockImplementation(async () => {
      // The SDK ends its audio as it closes, after this wire became stale.
      oldWire.onSpeakingChange?.(false);
      expect(useLiveStore.getState().voiceState).toBe('speaking');
      await closeTransport();
    });
    oldWire.onClosed?.(1006, 'reconnect');
    await vi.advanceTimersByTimeAsync(0);
    expect(useLiveStore.getState()).toMatchObject({ status: 'reconnecting', voiceState: 'idle' });
    expect(h.transport.connects).toHaveLength(1);
    oldWire.onSpeakingChange?.(true);
    expect(useLiveStore.getState().voiceState).toBe('idle');
    completeCredential({ ...START, credential: 'sdk-fresh' });
    await vi.advanceTimersByTimeAsync(0);
    expect(h.transport.connects).toHaveLength(2);
    expect(useLiveStore.getState().status).toBe('live');
    h.transport.events.onSpeakingChange?.(true);
    expect(useLiveStore.getState().voiceState).toBe('speaking');
    h.transport.events.onSpeakingChange?.(false);
    expect(useLiveStore.getState().voiceState).toBe('idle');
    await h.controller.end();
  });

  it('ends as provider_closed without a handle and as resumption_failed after the attempts', async () => {
    const h = build();
    await h.controller.start();
    h.transport.events.onClosed?.(1006, 'gone');
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState().outcome).toBe('provider_closed');
    // The provider's own word travels to the API's log with the outcome: an
    // outcome alone left a session that died in five seconds unexplained.
    expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/end`, {
      outcome: 'provider_closed',
      detail: 'close 1006: gone',
      audio_diagnostics: h.player.diagnostics(),
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });

    useLiveStore.getState().reset();
    const g = build();
    await g.controller.start();
    g.transport.events.onResumption?.('h1', true);
    g.transport.ack = false;
    g.transport.events.onClosed?.(1006, 'gone');
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState().outcome).toBe('resumption_failed');
    expect(g.transport.connects.length).toBeGreaterThan(1);
    // The close that started the reconnection reaches the API's log: « reconnect failed »
    // alone hid why the provider kept closing (production 2026-12-04).
    expect(g.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/end`,
      expect.objectContaining({
        outcome: 'resumption_failed',
        detail: 'reconnect failed after close 1006: gone',
      })
    );
  });

  it('tells the API the provider’s last close when a session that resumed ends normally', async () => {
    const h = build();
    await h.controller.start();
    h.transport.events.onResumption?.('h1', true);

    h.transport.events.onClosed?.(1011, 'internal');
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState().status).toBe('live');
    await h.controller.end('ended');

    expect(h.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/end`,
      expect.objectContaining({ outcome: 'ended', detail: 'close 1011: internal' })
    );
  });

  it('sleeps on idle and on a hidden page past the grace, and ends at the cap', async () => {
    const h = build();
    await h.controller.start();
    await vi.advanceTimersByTimeAsync(CONFIG.idle_timeout_seconds * 1000 + 1);
    expect(useLiveStore.getState().status).toBe('standby');
    expect(h.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/standby`,
      expect.objectContaining({ reason: 'idle' })
    );
    expect(h.post).not.toHaveBeenCalledWith(`/live/sessions/${SESSION}/end`, expect.anything());

    useLiveStore.getState().reset();
    // A long idle bound here: the hidden grace, not the silence, is under test.
    const g = build();
    const answer = g.post.getMockImplementation();
    g.post.mockImplementation(async (url: string, body?: unknown) =>
      url === '/live/sessions' ? { ...START, idle_timeout_seconds: 300 } : answer?.(url, body)
    );
    await g.controller.start();
    g.controller.pageHidden(true);
    await vi.advanceTimersByTimeAsync(CONFIG.hidden_grace_seconds * 1000 - 1);
    g.controller.pageHidden(false);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(useLiveStore.getState().status).toBe('live');
    g.controller.pageHidden(true);
    await vi.advanceTimersByTimeAsync(CONFIG.hidden_grace_seconds * 1000 + 1);
    expect(useLiveStore.getState().status).toBe('standby');
    expect(g.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/standby`,
      expect.objectContaining({ reason: 'hidden' })
    );
    // Asleep on a hidden page, the wake word does not listen.
    expect(g.wakeWord()).toBeNull();

    useLiveStore.getState().reset();
    const soon = new Date(Date.now() + 2_000).toISOString();
    const k = build({
      api: fakeApi(async url => (url === '/live/sessions' ? { ...START, expires_at: soon } : {})),
    });
    await k.controller.start();
    await vi.advanceTimersByTimeAsync(2_100);
    expect(useLiveStore.getState().outcome).toBe('expired');
  });

  it("the silence clock is the MODEL's, not the instance's, and 0 never sleeps a session on silence", async () => {
    // Owner decision 2026-09-19: each model of a connector keeps its own
    // silence timeout; the start hands it over and the config's is not read.
    const h = build({
      api: fakeApi(async url =>
        url === '/live/sessions' ? { ...START, idle_timeout_seconds: 30 } : {}
      ),
    });
    await h.controller.start();
    await vi.advanceTimersByTimeAsync(CONFIG.idle_timeout_seconds * 1000 + 1);
    expect(useLiveStore.getState().status).toBe('live');
    await vi.advanceTimersByTimeAsync(20_000);
    expect(useLiveStore.getState().status).toBe('standby');

    useLiveStore.getState().reset();
    const g = build({
      api: fakeApi(async url =>
        url === '/live/sessions' ? { ...START, idle_timeout_seconds: 0 } : {}
      ),
    });
    await g.controller.start();
    // Well past any silence bound, short of the cap: nothing ends it.
    await vi.advanceTimersByTimeAsync(8 * 60_000);
    expect(useLiveStore.getState().status).toBe('live');
    expect(useLiveStore.getState().idleCountdownSeconds).toBeNull();
  });

  it('counts silence only while nobody speaks, works or processes', async () => {
    const h = build();
    await h.controller.start();
    const idleMs = CONFIG.idle_timeout_seconds * 1000;
    // LIA speaking holds the clock.
    h.player.isSpeaking = true;
    h.player.onSpeakingChange.mock.calls[0][0](true);
    await vi.advanceTimersByTimeAsync(idleMs * 3);
    expect(useLiveStore.getState().status).toBe('live');
    h.player.isSpeaking = false;
    h.player.onSpeakingChange.mock.calls[0][0](false);
    // A delegation holds it.
    let finish: () => void = () => {};
    h.chat.sendMessage.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          finish = resolve;
        })
    );
    const pending = h.transport.events.onDelegation?.([{ id: 'c1', request: 'x' }]);
    await vi.advanceTimersByTimeAsync(idleMs * 3);
    expect(useLiveStore.getState().status).toBe('live');
    finish();
    await pending;
    // The provider processing holds it.
    h.transport.events.onInteractionStatus?.('in_progress');
    await vi.advanceTimersByTimeAsync(idleMs * 3);
    expect(useLiveStore.getState().status).toBe('live');
    h.transport.events.onInteractionStatus?.('idle');
    // Nobody: the last stretch is announced, then the session sleeps.
    await vi.advanceTimersByTimeAsync(idleMs - 3_000);
    expect(useLiveStore.getState().idleCountdownSeconds).toBe(3);
    h.transport.events.onTranscript?.('user', 'still here');
    expect(useLiveStore.getState().idleCountdownSeconds).toBeNull();
    await vi.advanceTimersByTimeAsync(idleMs + 10);
    expect(useLiveStore.getState().status).toBe('standby');
    expect(useLiveStore.getState().idleCountdownSeconds).toBeNull();
  });

  it('offers the extension before the cap, extends on the word and reconnects on the new credential', async () => {
    const expiresAt = Date.now() + 90_000;
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions')
        return { ...START, expires_at: new Date(expiresAt).toISOString() };
      if (url.endsWith('/extend')) {
        return {
          expires_at: new Date(expiresAt + 10 * 60_000).toISOString(),
          extensions: 1,
          credential: { ...START, credential: 'tok-3' },
        };
      }
      if (url.endsWith('/end'))
        return {
          summary_message_id: 's1',
          duration_seconds: 1,
          delegations: 0,
          voice_turns: 0,
          extensions: 1,
          usage: null,
        };
      return {};
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    h.transport.events.onResumption?.('h1', true);
    // Keep the silence clock quiet: the person is talking now and then.
    const talk = setInterval(() => h.transport.events.onTranscript?.('user', 'hm'), 4_000);
    await vi.advanceTimersByTimeAsync(30_000 - 10);
    expect(useLiveStore.getState().extensionOffered).toBe(false);
    await vi.advanceTimersByTimeAsync(20);
    expect(useLiveStore.getState().extensionOffered).toBe(true);
    expect(await h.controller.extend()).toBe(true);
    expect(post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/extend`, {});
    expect(useLiveStore.getState().extensionOffered).toBe(false);
    expect(useLiveStore.getState().extensions).toBe(1);
    expect(useLiveStore.getState().expiresAt).toBe(expiresAt + 10 * 60_000);
    // The fresh credential was ridden at once, on the handle.
    expect(h.transport.connects.at(-1)).toMatchObject({ credential: 'tok-3', handle: 'h1' });
    expect(useLiveStore.getState().status).toBe('live');
    // The session runs past the old cap.
    await vi.advanceTimersByTimeAsync(120_000);
    expect(useLiveStore.getState().status).toBe('live');
    clearInterval(talk);
  });

  it('an unlimited cap rolls on by extension slices in silence, no dialog ever offered', async () => {
    // 0 = no limit (owner decision 2026-09-19): the credential still carries a
    // cap (a provider token cannot outlive its expiry), so the client renews it
    // at the prompt instant without asking anybody.
    const expiresAt = Date.now() + 90_000;
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions')
        return {
          ...START,
          session_max_minutes: 0,
          expires_at: new Date(expiresAt).toISOString(),
        };
      if (url.endsWith('/extend')) {
        return {
          expires_at: new Date(expiresAt + 10 * 60_000).toISOString(),
          extensions: 1,
          credential: { ...START, credential: 'tok-3' },
        };
      }
      return {};
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    h.transport.events.onResumption?.('h1', true);
    const talk = setInterval(() => h.transport.events.onTranscript?.('user', 'hm'), 4_000);
    await vi.advanceTimersByTimeAsync(30_000 + 10);
    expect(useLiveStore.getState().extensionOffered).toBe(false);
    expect(post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/extend`, {});
    expect(useLiveStore.getState().extensions).toBe(1);
    expect(useLiveStore.getState().expiresAt).toBe(expiresAt + 10 * 60_000);
    expect(h.transport.connects.at(-1)).toMatchObject({ credential: 'tok-3', handle: 'h1' });
    await vi.advanceTimersByTimeAsync(120_000);
    expect(useLiveStore.getState().status).toBe('live');
    clearInterval(talk);
  });

  it('ends at the cap when the offer is declined, and a refused extension returns false', async () => {
    const expiresAt = Date.now() + 70_000;
    const refused = Object.assign(new Error('expired'), {
      status: 409,
      data: { detail: { code: 'session_expired', message: 'expired' } },
    });
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions')
        return { ...START, expires_at: new Date(expiresAt).toISOString() };
      if (url.endsWith('/extend')) throw refused;
      return {};
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    const talk = setInterval(() => h.transport.events.onTranscript?.('user', 'hm'), 4_000);
    await vi.advanceTimersByTimeAsync(10_050);
    expect(useLiveStore.getState().extensionOffered).toBe(true);
    h.controller.declineExtension();
    expect(useLiveStore.getState().extensionOffered).toBe(false);
    expect(await h.controller.extend()).toBe(false);
    expect(useLiveStore.getState().status).toBe('live');
    await vi.advanceTimersByTimeAsync(60_000);
    expect(useLiveStore.getState().outcome).toBe('expired');
    clearInterval(talk);
  });

  it('names a refused mint by its code and a refused microphone as mic_denied', async () => {
    const refused = Object.assign(new Error('Activate a Live connector first.'), {
      status: 409,
      data: { detail: { code: 'connector_missing', message: 'Activate a Live connector first.' } },
    });
    const h = build({ api: fakeApi(async () => Promise.reject(refused)) });
    await h.controller.start();
    expect(useLiveStore.getState()).toMatchObject({
      status: 'ended',
      outcome: 'error',
      error: 'connector_missing',
    });
    expect(h.transport.connects).toHaveLength(0);
    expect(h.player.dispose).toHaveBeenCalledTimes(1);

    useLiveStore.getState().reset();
    const denied = Object.assign(new Error('denied'), { name: 'NotAllowedError' });
    const g = build({ startMic: vi.fn(async () => Promise.reject(denied)) });
    await g.controller.start();
    expect(useLiveStore.getState().outcome).toBe('mic_denied');
    expect(g.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/end`,
      expect.objectContaining({ outcome: 'mic_denied' })
    );
    // The microphone is opened BEFORE the connection (a native transport
    // needs the track in its offer): a refusal never opens a socket.
    expect(g.transport.connects).toHaveLength(0);
  });

  it('records an AudioContext startup failure as an error, not a microphone refusal', async () => {
    const unsupported = new DOMException('sample rate unsupported', 'NotSupportedError');
    const h = build({ startMic: vi.fn(async () => Promise.reject(unsupported)) });
    await h.controller.start();
    expect(useLiveStore.getState()).toMatchObject({ outcome: 'error' });
    expect(h.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/end`,
      expect.objectContaining({
        outcome: 'error',
        detail: expect.stringContaining('NotSupportedError'),
      })
    );
    expect(h.transport.connects).toHaveLength(0);
  });

  it('a delegation arriving while one runs replaces it: the chat is stopped, the old call closed silently', async () => {
    let finishFirst: () => void = () => {};
    const sendMessage = vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise<void>(resolve => {
            finishFirst = resolve;
          })
      )
      .mockImplementation(async () => {});
    const stop = vi.fn(async () => finishFirst());
    const h = build({
      chat: {
        sendMessage,
        stop,
        appendMessage: vi.fn(),
        readAnswer: async () => ({
          text: 'tuesday: sunny',
          pendingQuestion: null,
          register: 'warm',
        }),
      },
    });
    await h.controller.start();
    const first = h.transport.events.onDelegation?.([{ id: 'c1', request: 'weather monday' }]);
    const second = h.transport.events.onDelegation?.([{ id: 'c2', request: 'weather tuesday' }]);
    await first;
    await second;
    expect(stop).toHaveBeenCalledTimes(1);
    const answers = h.transport.sent.filter(s => s.kind === 'answer').map(s => s.args);
    // The answer travels with the note of the register it wore (ADR-253),
    // mapped through the config's own lines; a silent close carries none.
    expect(answers).toEqual([
      ['c1', 'X', 'silent', null],
      ['c2', 'tuesday: sunny', 'now', 'W'],
    ]);
    expect(useLiveStore.getState().delegating).toBe(false);
  });

  it('speaks a late answer as text and keeps the tool cancellation', async () => {
    const h = build({
      chat: {
        sendMessage: vi.fn(() => new Promise<void>(() => {})),
        stop: vi.fn(async () => {}),
        appendMessage: vi.fn(),
        readAnswer: async () => ({ text: 'late', pendingQuestion: null }),
      },
    });
    await h.controller.start();
    const pending = h.transport.events.onDelegation?.([{ id: 'c1', request: 'x' }]);
    expect(useLiveStore.getState().delegating).toBe(true);
    expect(useLiveStore.getState().voiceState).toBe('processing');
    h.transport.events.onDelegationCancelled?.(['c1']);
    await vi.advanceTimersByTimeAsync(START.delegation_timeout_seconds * 1000 + 1);
    await pending;
    expect(h.transport.sent.some(s => s.kind === 'answer')).toBe(false);
  });

  it('stops saying LIA is working once a turn that outlived its wait ends', async () => {
    let finish: () => void = () => {};
    const h = build({
      chat: {
        sendMessage: vi.fn(
          () =>
            new Promise<void>(resolve => {
              finish = resolve;
            })
        ),
        stop: vi.fn(async () => {}),
        appendMessage: vi.fn(),
        readAnswer: async () => ({ text: 'late answer', pendingQuestion: null }),
      },
    });
    await h.controller.start();
    const pending = h.transport.events.onDelegation?.([{ id: 'c1', request: 'x' }]);
    await vi.advanceTimersByTimeAsync(START.delegation_timeout_seconds * 1000 + 1);
    await pending;
    // The voice was told to wait; the banner still says LIA is working.
    expect(h.transport.sent.at(-1)?.args[1]).toBe('T');
    expect(useLiveStore.getState().delegating).toBe(true);
    finish();
    await vi.advanceTimersByTimeAsync(10);
    // The turn ended: the late answer is spoken and the banner is idle again.
    expect(h.transport.sent.at(-1)).toEqual({ kind: 'text', args: ['late answer'] });
    expect(useLiveStore.getState().delegating).toBe(false);
    expect(useLiveStore.getState().voiceState).toBe('idle');
  });

  it('ignores a stale socket resumption handle and cancellation', async () => {
    const h = build();
    await h.controller.start();
    h.transport.events.onResumption?.('h1', true);
    const stale = h.transport.events;
    h.transport.events.onGoAway?.(0);
    await vi.advanceTimersByTimeAsync(10);
    expect(h.transport.connects[1].handle).toBe('h1');
    stale.onResumption?.('h-old', true);
    h.transport.events.onGoAway?.(0);
    await vi.advanceTimersByTimeAsync(10);
    // The reconnection rides the FRESH socket's last handle, never the stale one.
    expect(h.transport.connects[2].handle).toBe('h1');
  });

  it('publishes the rates at the start and folds the provider usage into the meter (ADR-300 wave 3)', async () => {
    const h = build();
    await h.controller.start();
    const state = useLiveStore.getState();
    expect(state.rates).toEqual(START.rates);
    expect(state.liveSince).not.toBeNull();
    const liveSince = state.liveSince;
    h.transport.events.onUsage?.({
      tokens: {
        textIn: 100,
        audioIn: 20,
        videoIn: 0,
        cachedTextIn: 0,
        cachedAudioIn: 0,
        cachedVideoIn: 0,
        textOut: 10,
        audioOut: 5,
        thoughts: 3,
        context: 138,
      },
    });
    h.transport.events.onUsage?.({
      tokens: {
        textIn: 120,
        audioIn: 25,
        videoIn: 0,
        cachedTextIn: 0,
        cachedAudioIn: 0,
        cachedVideoIn: 0,
        textOut: 12,
        audioOut: 8,
        thoughts: 0,
        context: 165,
      },
    });
    expect(useLiveStore.getState().meter).toMatchObject({
      textIn: 220,
      audioIn: 45,
      videoIn: 0,
      cachedTextIn: 0,
      cachedAudioIn: 0,
      cachedVideoIn: 0,
      textOut: 22,
      audioOut: 13,
      thoughts: 3,
      context: 165,
      reports: 2,
    });
    // A reconnection keeps the clock: the meter's origin is the FIRST live instant.
    const stale = h.transport.events;
    h.transport.events.onGoAway?.(0);
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState().liveSince).toBe(liveSince);
    // A stale socket's late report is ignored.
    stale.onUsage?.({
      tokens: {
        textIn: 999,
        audioIn: 0,
        videoIn: 0,
        cachedTextIn: 0,
        cachedAudioIn: 0,
        cachedVideoIn: 0,
        textOut: 0,
        audioOut: 0,
        thoughts: 0,
        context: 999,
      },
    });
    expect(useLiveStore.getState().meter.textIn).toBe(220);
  });

  /** A start answering with THIS session (the ceiling, the rates), the rest as usual. */
  function startingWith(start: LiveSessionStart) {
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions') return start;
      if (url.endsWith('/standby')) return asleepAnswer();
      if (url.endsWith('/wake')) return wokenAnswer();
      if (url.endsWith('/end'))
        return {
          summary_message_id: 's1',
          duration_seconds: 10,
          delegations: 0,
          voice_turns: 0,
          usage: null,
        };
      return {};
    });
    return { h: build({ api: fakeApi(post) }), post };
  }

  it('ends the session at the spend ceiling the connector set, on a usage report (ADR-300 wave 3)', async () => {
    const { h, post } = startingWith({ ...START, session_budget_eur: 0.001 });
    await h.controller.start();
    // (500 000 × 0.75 + 20 000 × 12) / 1e6 × 0.9 ≈ 0,55 € ≥ 0,001 €
    h.transport.events.onUsage?.({
      tokens: {
        textIn: 500_000,
        audioIn: 0,
        videoIn: 0,
        cachedTextIn: 0,
        cachedAudioIn: 0,
        cachedVideoIn: 0,
        textOut: 0,
        audioOut: 20_000,
        thoughts: 0,
        context: 1,
      },
    });
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'budget_reached' });
    expect(post).toHaveBeenCalledWith(
      `/live/sessions/${START.session_id}/end`,
      expect.objectContaining({ outcome: 'budget_reached' })
    );
  });

  it('ends a minute-billed session at its ceiling by the clock, without any provider report', async () => {
    const rates = {
      pricing_unit: 'per_audio_minute' as const,
      input_unit_price: 0.6,
      output_unit_price: 0,
      audio_input_unit_price: null,
      audio_output_unit_price: null,
      usd_eur_rate: 1,
    };
    // 0.6 $/min = 0.01 €/s at parity: a 0.05 € ceiling is reached after 5 s.
    const { h } = startingWith({ ...START, rates, session_budget_eur: 0.05 });
    await h.controller.start();
    await vi.advanceTimersByTimeAsync(4_000);
    expect(useLiveStore.getState().status).toBe('live');
    await vi.advanceTimersByTimeAsync(1_500);
    expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'budget_reached' });
  });

  it('closes the books when the provider the API named has no transport here', async () => {
    // Minted and claimed server-side: the record must not wait for its TTL.
    const h = build({
      createTransport: () => {
        throw new Error('live_provider_unsupported:nope');
      },
    });
    await h.controller.start();
    expect(h.post).toHaveBeenCalledWith(
      `/live/sessions/${SESSION}/end`,
      expect.objectContaining({ outcome: 'error' })
    );
    expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'error' });
    expect(useLiveStore.getState().error).toContain('live_provider_unsupported');
  });

  it('refuses an unsupported browser before any request leaves', async () => {
    const h = build({ isSupported: () => false });
    await h.controller.start();
    expect(h.post).not.toHaveBeenCalled();
    expect(h.transport.connects).toEqual([]);
    expect(useLiveStore.getState().status).toBe('ended');
    expect(useLiveStore.getState().outcome).toBe('error');
    expect(useLiveStore.getState().error).toBe('unsupported_browser');
  });

  it('closes the books even when the microphone refuses to stop', async () => {
    const h = build();
    h.mic.stop.mockRejectedValueOnce(new Error('device gone'));
    await h.controller.start();
    await h.controller.end('ended');
    expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/end`, {
      outcome: 'ended',
      detail: null,
      audio_diagnostics: h.player.diagnostics(),
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    expect(useLiveStore.getState().status).toBe('ended');
  });

  it('closes itself as superseded when the API no longer holds the session', async () => {
    // A newer tab took the account's slot: this one must not keep talking as
    // if it were the session. The first refused archive names it.
    const gone = Object.assign(new Error('not found'), { status: 404 });
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions') return START;
      throw gone;
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    h.transport.events.onTranscript?.('user', 'hello');
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'superseded' });
    expect(h.transport.closes).toBeGreaterThan(0);
    expect(h.mic.stop).toHaveBeenCalledTimes(1);
  });

  it('a DIRECT session posts its mode, never builds the bridge, and answers every tool call through the API (ADR-300 wave 4)', async () => {
    const tools: unknown[] = [];
    const turns: unknown[] = [];
    const h = build({
      api: fakeApi(async (url: string, body?: unknown) => {
        if (url === '/live/sessions') {
          expect(body).toEqual({ mode: 'direct', audio_transport: 'websocket' });
          return { ...START, mode: 'direct' };
        }
        if (url.endsWith('/tools')) {
          tools.push(body);
          const name = (body as { name: string }).name;
          if (name === 'send_email_tool') return { text: 'refused', ok: false };
          return {
            text: 'Two events tomorrow.',
            ok: true,
            activity: {
              version: 1,
              run_id: 'live',
              invocation_id: 'lookup',
              family: 'reading',
              intent: 'read',
              phase: 'finished',
              outcome: 'succeeded',
            },
          };
        }
        if (url.endsWith('/turns')) {
          turns.push(body);
          // A DIRECT session's door keeps the turn and answers no row id.
          return { user_message_id: null, assistant_message_id: null };
        }
        if (url.endsWith('/end'))
          return {
            summary_message_id: 's-direct',
            duration_seconds: 1,
            delegations: 0,
            voice_turns: 0,
            extensions: 0,
            usage: null,
          };
        return {};
      }),
    });
    await h.controller.start('direct');
    expect(useLiveStore.getState().status).toBe('live');
    expect(useLiveStore.getState().mode).toBe('direct');

    // A lookup: the banner says LIA is working while it runs, the result goes
    // back on the same call id, spoken at once; nothing reaches the chat.
    h.transport.events.onTranscript?.('user', 'what is on my agenda tomorrow');
    const lookup = h.transport.events.onDelegation?.([
      {
        id: 'c1',
        request: null,
        call: { name: 'get_events_tool', args: { query: 'tomorrow' } },
      },
    ]);
    expect(useLiveStore.getState().delegating).toBe(true);
    expect(useLiveStore.getState().voiceState).toBe('processing');
    await lookup;
    expect(tools).toEqual([{ name: 'get_events_tool', arguments: { query: 'tomorrow' } }]);
    expect(h.transport.sent.at(-1)).toEqual({
      kind: 'answer',
      args: ['c1', 'Two events tomorrow.', 'now', null],
    });
    expect(useLiveStore.getState().delegating).toBe(false);
    expect(h.chat.sendMessage).not.toHaveBeenCalled();
    expect(useLiveStore.getState().lastActivity?.event).toMatchObject({
      family: 'reading',
      intent: 'read',
      outcome: 'succeeded',
    });

    // A refusal is a sentence the voice says, handed back the same way.
    await h.transport.events.onDelegation?.([
      { id: 'c2', request: null, call: { name: 'send_email_tool', args: {} } },
    ]);
    expect(h.transport.sent.at(-1)).toEqual({
      kind: 'answer',
      args: ['c2', 'refused', 'now', null],
    });

    // A direct session archives NO row of the exchange: its turns are handed
    // to the record through the same door (ADR-301), which answers no id —
    // nothing reaches the thread, the captions live in the banner alone
    // until the end, when the words become the person's own turn.
    h.transport.events.onTranscript?.('assistant', 'You have two events.');
    h.transport.events.onTurnComplete?.();
    await vi.advanceTimersByTimeAsync(10);
    expect(turns).toHaveLength(1);
    expect(turns[0]).toMatchObject({
      user_text: 'what is on my agenda tomorrow',
      assistant_text: 'You have two events.',
    });
    expect(h.chat.appendMessage).not.toHaveBeenCalled();
    expect(h.chat.appendMessage).not.toHaveBeenCalled();
    expect(useLiveStore.getState().captions.map(c => c.text)).toEqual([
      'what is on my agenda tomorrow',
      'You have two events.',
    ]);
    await h.controller.end();
    // The closing card names its mode: the card draws no exchange count for it.
    expect(h.chat.appendMessage.mock.calls.at(-1)?.[0]).toMatchObject({
      metadata: { type: 'live_session_summary', live_summary: { mode: 'direct' } },
    });
  });

  it('a DIRECT session answers the browser-held line when the tool door cannot be reached, and closes when the session is gone', async () => {
    let fail: 'network' | 'gone' = 'network';
    const h = build({
      api: fakeApi(async (url: string) => {
        if (url === '/live/sessions') return { ...START, mode: 'direct' };
        if (url.endsWith('/tools')) {
          if (fail === 'gone') throw Object.assign(new Error('gone'), { status: 404 });
          throw new Error('network');
        }
        if (url.endsWith('/end')) return { summary_message_id: null, duration_seconds: 1 };
        return {};
      }),
    });
    await h.controller.start('direct');
    await h.transport.events.onDelegation?.([
      { id: 'c1', request: null, call: { name: 'get_events_tool', args: {} } },
    ]);
    expect(h.transport.sent.at(-1)).toEqual({ kind: 'answer', args: ['c1', 'F', 'now', null] });
    expect(useLiveStore.getState().delegating).toBe(false);
    expect(useLiveStore.getState().status).toBe('live');
    fail = 'gone';
    await h.transport.events.onDelegation?.([
      { id: 'c2', request: null, call: { name: 'get_events_tool', args: {} } },
    ]);
    await vi.advanceTimersByTimeAsync(10);
    expect(useLiveStore.getState().status).toBe('ended');
    expect(useLiveStore.getState().outcome).toBe('superseded');
  });

  it('a delegated session posts its mode too', async () => {
    const h = build();
    await h.controller.start();
    expect(h.post).toHaveBeenCalledWith('/live/sessions', {
      mode: 'delegated',
      audio_transport: 'websocket',
    });
    expect(useLiveStore.getState().mode).toBe('delegated');
    await h.controller.end();
  });

  it('refuses to start twice and ignores a second start while live', async () => {
    const h = build();
    await h.controller.start();
    await h.controller.start();
    expect(h.post.mock.calls.filter(([url]) => url === '/live/sessions')).toHaveLength(1);
  });

  it("hands the provider's conversation id to the end and publishes the vendor's bill (owner request 2026-09-20)", async () => {
    const bill = {
      provider: 'elevenlabs',
      cost_usd: 0.1234,
      credits: 12,
      llm_credits: 4,
      llm_tokens: null,
      llm_cost_usd: null,
      call_credits: 8,
      platform_credits: 0,
      llm_model: 'gemini-3.6-flash',
      tts_model: 'eleven_v3_conversational',
      duration_seconds: 95,
    };
    const h = build();
    const plain = h.post.getMockImplementation()!;
    h.post.mockImplementation(async (url: string, body?: unknown) => {
      const answer = (await plain(url, body)) as Record<string, unknown>;
      return url.endsWith('/end') ? { ...answer, vendor_bill: bill } : answer;
    });
    await h.controller.start();
    h.transport.events.onProviderConversation?.('conv_42');
    await h.controller.end('ended');
    expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/end`, {
      outcome: 'ended',
      detail: null,
      audio_diagnostics: h.player.diagnostics(),
      provider_conversation_id: 'conv_42',
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    // Shown to the person (the banner tells it once), never on the card.
    expect(useLiveStore.getState().vendorBill).toEqual(bill);
    const summary = h.chat.appendMessage.mock.calls.at(-1)?.[0];
    expect(JSON.stringify(summary)).not.toContain('0.1234');
  });

  it('sends aggregate playback diagnostics for a PCM session', async () => {
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions') return { ...START, provider: 'elevenlabs' };
      if (url.endsWith('/end')) return { summary_message_id: null };
      return {};
    });
    const h = build({ api: fakeApi(post) });
    await h.controller.start();
    await h.controller.end();
    expect(post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/end`, {
      outcome: 'ended',
      detail: null,
      audio_diagnostics: {
        chunks: 3,
        drains: 2,
        audio_ms: 120,
        source_rate: 16000,
        context_rate: 48000,
        short_gap_count: 0,
        short_gap_ms: 0,
        short_gap_bins: new Array<number>(12).fill(0),
        long_gap_count: 0,
        max_gap_ms: 0,
      },
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    expect(h.player.diagnostics).toHaveBeenCalledBefore(h.player.dispose);
  });

  describe('standby (ADR-329)', () => {
    it('sleeps on the button: the wire closed and the turn archived before the API is told', async () => {
      const h = build();
      await h.controller.start();
      h.transport.events.onProviderConversation?.('conv_1');
      h.transport.events.onTranscript?.('user', 'hello');
      h.transport.events.onTranscript?.('assistant', 'hi');
      useLiveStore.getState().offerExtension(true);
      await h.controller.standby();
      await vi.advanceTimersByTimeAsync(0);
      expect(h.transport.closes).toBe(1);
      expect(h.mic.stop).toHaveBeenCalledTimes(1);
      expect(h.player.flush).toHaveBeenCalledTimes(1);
      // The player is kept: the wake speaks through it again.
      expect(h.player.dispose).not.toHaveBeenCalled();
      const urls = h.post.mock.calls.map(([url]) => String(url));
      expect(urls.indexOf(`/live/sessions/${SESSION}/turns`)).toBeLessThan(
        urls.indexOf(`/live/sessions/${SESSION}/standby`)
      );
      expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/standby`, {
        reason: 'manual',
        provider_conversation_id: 'conv_1',
      });
      expect(useLiveStore.getState()).toMatchObject({
        status: 'standby',
        standbys: 1,
        extensionOffered: false,
        wakeWordState: 'listening',
        wakePhrase: 'Dis LIA',
      });
      // A late event of the closed socket reaches nothing.
      h.transport.events.onTranscript?.('user', 'late');
      expect(useLiveStore.getState().captions.map(c => c.text)).toEqual(['hello', 'hi']);
      // Asleep, neither the silence nor the cap ends it: only its bound.
      await vi.advanceTimersByTimeAsync(11 * 60_000);
      expect(useLiveStore.getState().status).toBe('standby');
      await vi.advanceTimersByTimeAsync(STANDBY_BOUND_MS);
      expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'expired' });
    });

    it('wakes on the button into a new connection on the kept handle, and sleeps again on silence', async () => {
      const h = build();
      await h.controller.start();
      h.transport.events.onResumption?.('h1', true);
      await h.controller.standby();
      await h.controller.wake();
      const wakePost = h.post.mock.calls.findIndex(([url]) => url.endsWith('/wake'));
      expect(h.player.warmup.mock.invocationCallOrder[1]).toBeLessThan(
        h.post.mock.invocationCallOrder[wakePost]
      );
      expect(h.wakeWord()?.pauses).toBe(1);
      expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/wake`, { reason: 'manual' });
      expect(h.deps.startMic).toHaveBeenCalledTimes(2);
      expect(h.transport.connects[1]).toEqual({
        credential: 'tok-wake',
        setup: { model: 'models/m', woken: true },
        handle: 'h1',
        microphone: null,
      });
      expect(useLiveStore.getState().status).toBe('live');
      expect(h.deps.chime).not.toHaveBeenCalled();
      // The microphone feeds the new connection.
      h.chunk()?.(new Int16Array(4).buffer);
      expect(h.transport.sent.at(-1)?.kind).toBe('audio');
      // The silence clock runs again, and sleeps the session a second time.
      await vi.advanceTimersByTimeAsync(CONFIG.idle_timeout_seconds * 1000 + 1);
      expect(useLiveStore.getState()).toMatchObject({ status: 'standby', standbys: 2 });
    });

    it('wakes on the phrase and chimes once the provider is ready', async () => {
      const h = build();
      await h.controller.start();
      await h.controller.standby();
      h.wakeWord()?.options.onDetected();
      await vi.advanceTimersByTimeAsync(0);
      expect(h.post).toHaveBeenCalledWith(`/live/sessions/${SESSION}/wake`, {
        reason: 'wake_word',
      });
      expect(h.transport.connects).toHaveLength(2);
      expect(h.deps.chime).toHaveBeenCalledTimes(1);
    });

    it('ends from standby: the books closed, the wake word released, the conversation id sent once', async () => {
      const h = build();
      await h.controller.start();
      h.transport.events.onProviderConversation?.('conv_1');
      await h.controller.standby();
      await h.controller.end('ended');
      expect(h.post).toHaveBeenCalledWith(
        `/live/sessions/${SESSION}/end`,
        expect.objectContaining({ outcome: 'ended', provider_conversation_id: null })
      );
      expect(h.wakeWord()?.disposed).toBe(true);
      expect(useLiveStore.getState()).toMatchObject({ status: 'ended', wakeWordState: 'idle' });
    });

    it('mutes nothing while asleep', async () => {
      const h = build();
      await h.controller.start();
      await h.controller.standby();
      const sent = h.transport.sent.length;
      h.controller.toggleMute();
      expect(useLiveStore.getState().muted).toBe(false);
      expect(h.transport.sent).toHaveLength(sent);
    });

    it('a page change while asleep moves the wake word, never the session', async () => {
      const h = build();
      await h.controller.start();
      await h.controller.standby();
      h.controller.pageHidden(true);
      await vi.advanceTimersByTimeAsync(CONFIG.hidden_grace_seconds * 1000 + 1);
      expect(useLiveStore.getState().status).toBe('standby');
      expect(h.wakeWord()?.pauses).toBe(1);
      h.controller.pageHidden(false);
      await vi.advanceTimersByTimeAsync(0);
      expect(h.wakeWord()?.listens).toBe(2);
    });

    it('an extension granted while asleep moves the cap without a connection', async () => {
      const later = new Date(Date.now() + 30 * 60_000).toISOString();
      const h = build();
      h.post.mockImplementation(async (url: string): Promise<unknown> => {
        if (url === '/live/sessions') return START;
        if (url.endsWith('/standby')) return asleepAnswer();
        if (url.endsWith('/extend')) return { expires_at: later, extensions: 1, credential: null };
        return {};
      });
      await h.controller.start();
      await h.controller.standby();
      await expect(h.controller.extend()).resolves.toBe(true);
      expect(h.transport.connects).toHaveLength(1);
      expect(useLiveStore.getState()).toMatchObject({
        status: 'standby',
        extensions: 1,
        expiresAt: Date.parse(later),
      });
      // No cap timer armed while asleep.
      await vi.advanceTimersByTimeAsync(31 * 60_000);
      expect(useLiveStore.getState().status).toBe('standby');
    });

    it('a minute-billed ceiling counts the time awake only, across a sleep', async () => {
      const rates = {
        pricing_unit: 'per_audio_minute' as const,
        input_unit_price: 0.6,
        output_unit_price: 0,
        audio_input_unit_price: null,
        audio_output_unit_price: null,
        usd_eur_rate: 1,
      };
      // 0.01 EUR a second: a 0.05 EUR ceiling is five seconds AWAKE.
      const { h } = startingWith({
        ...START,
        idle_timeout_seconds: 0,
        rates,
        session_budget_eur: 0.05,
      });
      await h.controller.start();
      await vi.advanceTimersByTimeAsync(3_000);
      await h.controller.standby();
      await vi.advanceTimersByTimeAsync(60_000);
      expect(useLiveStore.getState().status).toBe('standby');
      await h.controller.wake();
      await vi.advanceTimersByTimeAsync(1_500);
      expect(useLiveStore.getState().status).toBe('live');
      await vi.advanceTimersByTimeAsync(1_000);
      expect(useLiveStore.getState()).toMatchObject({ status: 'ended', outcome: 'budget_reached' });
    });
  });
});

describe('the speaking avatar precedes the voice', () => {
  const flush = async () => {
    for (let n = 0; n < 40; n++) await Promise.resolve();
  };
  it('connects the provider only once the avatar wait settles, and not at all for an ended session', async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>(resolve => {
      release = resolve;
    });
    const h = build({ awaitAvatar: () => gate });
    const starting = h.controller.start();
    await flush();
    expect(h.player.warmup).toHaveBeenCalledOnce();
    expect(h.transport.connects).toHaveLength(0);
    release();
    await starting;
    expect(h.transport.connects).toHaveLength(1);
    expect(useLiveStore.getState().status).toBe('live');
    await h.controller.end('ended');

    let releaseEnded: () => void = () => {};
    const ended = new Promise<void>(resolve => {
      releaseEnded = resolve;
    });
    const g = build({ awaitAvatar: () => ended });
    const startingEnded = g.controller.start();
    await flush();
    await g.controller.end('ended');
    releaseEnded();
    await startingEnded;
    expect(g.transport.connects).toHaveLength(0);
  });
});

describe('the camera of a live session (ADR-299 amendment 2026-12-04)', () => {
  const VIDEO = {
    frame_interval_ms: 1000,
    max_edge_px: 768,
    jpeg_quality: 0.7,
    resolution: 'medium' as const,
  };
  /** The camera's video track, as a track wire carries it. */
  const CAMERA_TRACK = { kind: 'video', id: 'camera' } as MediaStreamTrack;

  /** A wire that carries the camera as a track of its connection (GPT-Live over WebRTC). */
  class FakeTrackTransport extends FakeTransport {
    videoTrackReady = true;
    /** What each connect was asked to negotiate. */
    videoAsked: Array<LiveConnectOptions['video']> = [];
    /** Each change the wire carried: the track (or null) and the notice the model was told. */
    videoTracks: Array<[MediaStreamTrack | null, string | null]> = [];
    async connect(options: LiveConnectOptions, events: LiveTransportEvents): Promise<void> {
      this.videoAsked.push(options.video);
      await super.connect(options, events);
    }
    async setVideoTrack(track: MediaStreamTrack | null, notice: string | null): Promise<void> {
      if (track !== null && !this.videoTrackReady) throw new Error('live_video_unavailable');
      this.videoTracks.push([track, notice]);
    }
  }

  beforeEach(() => {
    vi.useFakeTimers();
    useLiveStore.getState().reset();
    // jsdom has no MediaStream: one holding the camera's track stands in, all a preview
    // and a track wire read.
    vi.stubGlobal(
      'MediaStream',
      class {
        getVideoTracks(): MediaStreamTrack[] {
          return [CAMERA_TRACK];
        }
      }
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  /**
   * A session whose start answered `start`, and the cameras the controller opened —
   * each opening once `permission` is granted, when one is given.
   */
  function seeing(
    start: LiveSessionStart = { ...START, video: VIDEO },
    permission?: Promise<void>,
    transport?: FakeTransport
  ) {
    const opened: CameraCaptureOptions[] = [];
    const captures: Array<{ stopped: boolean }> = [];
    const post = vi.fn(async (url: string): Promise<unknown> => {
      if (url === '/live/sessions') return start;
      if (url.endsWith('/standby')) return asleepAnswer();
      if (url.endsWith('/end'))
        return {
          summary_message_id: 's1',
          duration_seconds: 10,
          delegations: 0,
          voice_turns: 0,
          usage: null,
        };
      return {};
    });
    const h = build({
      api: fakeApi(post),
      startCamera: vi.fn(async (options: CameraCaptureOptions) => {
        await permission;
        opened.push(options);
        const capture = {
          stream: new MediaStream(),
          facing: options.facing,
          facingReported: true,
          stopped: false,
          stop() {
            capture.stopped = true;
          },
        };
        captures.push(capture);
        return capture;
      }),
      countCameras: async () => 2,
      ...(transport ? { createTransport: () => transport } : {}),
    });
    return { h, opened, captures };
  }

  it('opens the camera only where the start published its policy, under that policy', async () => {
    const blind = seeing(START);
    await blind.h.controller.start();
    await blind.h.controller.toggleCamera();
    expect(blind.h.deps.startCamera).not.toHaveBeenCalled();
    await blind.h.controller.end('ended');

    useLiveStore.getState().reset();
    const { h, opened } = seeing();
    await h.controller.start();
    await h.controller.toggleCamera();

    expect(opened).toHaveLength(1);
    expect(opened[0].policy).toEqual(VIDEO);
    expect(useLiveStore.getState().camera).toMatchObject({ status: 'on', canSwitch: true });
  });

  it('sends an image at the published detail, and none once the session sleeps', async () => {
    const { h, opened, captures } = seeing();
    await h.controller.start();
    await h.controller.toggleCamera();
    const frame = new ArrayBuffer(4);

    opened[0].onFrame?.(frame);
    expect(h.transport.sent.filter(sent => sent.kind === 'video')).toEqual([
      { kind: 'video', args: [frame, 'medium'] },
    ]);

    await h.controller.standby('manual');
    // Asleep, nothing is sent and nothing billed: the camera went with the socket.
    expect(captures[0].stopped).toBe(true);
    expect(useLiveStore.getState().camera.status).toBe('off');
    opened[0].onFrame?.(new ArrayBuffer(4));
    expect(h.transport.sent.filter(sent => sent.kind === 'video')).toHaveLength(1);
  });

  it('releases the camera when the page is hidden, and at the end', async () => {
    const { h, captures } = seeing();
    await h.controller.start();
    await h.controller.toggleCamera();

    h.controller.pageHidden(true);
    expect(captures[0].stopped).toBe(true);
    expect(useLiveStore.getState().camera.status).toBe('off');

    h.controller.pageHidden(false);
    await h.controller.toggleCamera();
    expect(captures[1].stopped).toBe(false);
    await h.controller.end('ended');
    expect(captures[1].stopped).toBe(true);
    expect(useLiveStore.getState().camera.status).toBe('off');
  });

  it('lets a camera land that was still opening when the page was hidden', async () => {
    let approve: () => void = () => {};
    const permission = new Promise<void>(resolve => {
      approve = resolve;
    });
    const { h, captures } = seeing({ ...START, video: VIDEO }, permission);
    await h.controller.start();

    // The system's permission sheet hides the page while the camera opens.
    const turning = h.controller.toggleCamera();
    h.controller.pageHidden(true);
    h.controller.pageHidden(false);
    approve();
    await turning;
    expect(useLiveStore.getState().camera.status).toBe('on');
    expect(captures[0].stopped).toBe(false);

    // Hidden for good, it goes at once: nobody looks at it.
    h.controller.pageHidden(true);
    expect(captures[0].stopped).toBe(true);
  });

  it('turns the camera off, and says so, when the provider closes a connection it resumes', async () => {
    const { h, captures } = seeing();
    await h.controller.start();
    h.transport.events.onResumption?.('h1', true);
    await h.controller.toggleCamera();
    expect(useLiveStore.getState().camera.status).toBe('on');

    // Production 2026-12-04: the provider refused an image and closed the socket; the
    // camera stayed on, every resumed connection got an image and closed again.
    h.transport.events.onClosed?.(1007, 'Invalid value');
    await vi.advanceTimersByTimeAsync(10);

    expect(captures[0].stopped).toBe(true);
    expect(useLiveStore.getState().camera).toMatchObject({ status: 'off', refusal: 'interrupted' });
    // The session resumes without it: the person turns it on again.
    expect(useLiveStore.getState().status).toBe('live');
    expect(h.transport.connects).toHaveLength(2);
    await h.controller.end('ended');
  });

  it('switches to the other camera, the first released', async () => {
    const { h, opened, captures } = seeing();
    await h.controller.start();
    await h.controller.toggleCamera();

    await h.controller.switchCamera();

    expect(captures[0].stopped).toBe(true);
    expect(opened.map(options => options.facing)).toEqual(['user', 'environment']);
  });

  describe('on a wire that carries it as a track (amendment 2026-12-18)', () => {
    it('negotiates the camera only where the start published its policy', async () => {
      const blind = new FakeTrackTransport();
      const first = seeing(START, undefined, blind);
      await first.h.controller.start();
      expect(blind.videoAsked).toEqual([null]);
      await first.h.controller.end('ended');

      useLiveStore.getState().reset();
      const wire = new FakeTrackTransport();
      const { h } = seeing({ ...START, video: VIDEO }, undefined, wire);
      await h.controller.start();
      // The published policy itself: the wire holds the track to its pace and edge.
      expect(wire.videoAsked).toEqual([VIDEO]);
      await h.controller.end('ended');
    });

    it('hands the track to the wire, the model told, and counts the minutes it was shared', async () => {
      const wire = new FakeTrackTransport();
      // No silence clock: the session stays awake while the camera is shared.
      const awake = { ...START, video: VIDEO, idle_timeout_seconds: 0 };
      const { h, opened, captures } = seeing(awake, undefined, wire);
      await h.controller.start();

      await h.controller.toggleCamera();
      // No image is encoded: the connection carries the camera itself.
      expect(opened[0].onFrame).toBeUndefined();
      expect(wire.videoTracks).toEqual([[CAMERA_TRACK, 'S']]);
      expect(useLiveStore.getState().videoSharedSince).not.toBeNull();

      await vi.advanceTimersByTimeAsync(30_000);
      await h.controller.toggleCamera();
      await vi.advanceTimersByTimeAsync(0);

      expect(wire.videoTracks).toEqual([
        [CAMERA_TRACK, 'S'],
        [null, 'P'],
      ]);
      expect(captures[0].stopped).toBe(true);
      const { videoSharedMs, videoSharedSince } = useLiveStore.getState();
      expect(videoSharedSince).toBeNull();
      expect(videoSharedMs).toBe(30_000);
      expect(wire.sent.filter(sent => sent.kind === 'video')).toEqual([]);
      await h.controller.end('ended');
    });

    it('offers no camera on a connection whose provider took none', async () => {
      const wire = new FakeTrackTransport();
      wire.videoTrackReady = false;
      const { h } = seeing({ ...START, video: VIDEO }, undefined, wire);
      await h.controller.start();

      expect(useLiveStore.getState().video).toBeNull();
      await h.controller.toggleCamera();
      expect(h.deps.startCamera).not.toHaveBeenCalled();
      await h.controller.end('ended');
    });

    it('takes the camera off the wire and stops its minutes at a standby', async () => {
      const wire = new FakeTrackTransport();
      const { h, captures } = seeing({ ...START, video: VIDEO }, undefined, wire);
      await h.controller.start();
      await h.controller.toggleCamera();
      await vi.advanceTimersByTimeAsync(10_000);

      await h.controller.standby('manual');
      await vi.advanceTimersByTimeAsync(0);

      expect(captures[0].stopped).toBe(true);
      expect(wire.videoTracks.at(-1)).toEqual([null, 'P']);
      expect(useLiveStore.getState()).toMatchObject({
        videoSharedSince: null,
        videoSharedMs: 10_000,
      });
    });

    it('ends the session at its ceiling once the shared minutes reach it', async () => {
      // GPT-Live-1.2's shape at parity: 0.05 $ an active minute, 0.02 more while shared.
      const rates = {
        pricing_unit: 'per_audio_minute' as const,
        input_unit_price: 0.05,
        output_unit_price: 0,
        audio_input_unit_price: null,
        audio_output_unit_price: null,
        video_input_unit_price: 0.02,
        usd_eur_rate: 1,
      };
      // No silence clock: only the ceiling may end the session.
      const start = {
        ...START,
        video: VIDEO,
        rates,
        session_budget_eur: 0.06,
        idle_timeout_seconds: 0,
      };
      // The voice alone reaches 0.06 € at 72 s; with the camera shared, at 52 s.
      const blind = seeing(start, undefined, new FakeTrackTransport());
      await blind.h.controller.start();
      await vi.advanceTimersByTimeAsync(60_000);
      expect(useLiveStore.getState().status).toBe('live');
      await blind.h.controller.end('ended');

      useLiveStore.getState().reset();
      const { h } = seeing(start, undefined, new FakeTrackTransport());
      await h.controller.start();
      await h.controller.toggleCamera();
      await vi.advanceTimersByTimeAsync(60_000);
      expect(useLiveStore.getState()).toMatchObject({
        status: 'ended',
        outcome: 'budget_reached',
      });
    });
  });
});
