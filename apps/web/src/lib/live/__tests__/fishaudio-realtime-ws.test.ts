/**
 * FishAudioRealtimeTransport — the vendor's Realtime API (`realtime-1-mini`), the
 * frames measured on 2026-12-17 in a real Chromium at LIA's dev origin:
 *
 *  - the single-use token travels as the socket's `bearer` subprotocol, the model
 *    in its query; the session the API rendered is the first `session.update`,
 *    sent once `session.created` arrived, and the connect resolves on
 *    `session.updated`;
 *  - audio deltas are decoded to PCM, both transcriptions reported whole;
 *  - a function call is a delegation carrying its request and its call; its
 *    answer is ONE `function_call_output` (the model goes on by itself);
 *  - the person's voice interrupts a reply in progress, and only one;
 *  - a refused setup and a close before the session reject the connect once.
 */
import { describe, it, expect, vi, beforeEach, afterEach, type Mock } from 'vitest';

import { arrayBufferToBase64 } from '../base64';
import { createLiveTransport } from '../transports';
import {
  FishAudioRealtimeTransport,
  FISHAUDIO_REALTIME_AUDIO,
  FISHAUDIO_REALTIME_WS_URL,
} from '../transports/fishaudio-realtime-ws';
import { FishAudioWebRtcTransport } from '../transports/fishaudio-webrtc';
import type { LiveConnectOptions, LiveModelCapabilities, LiveTransportEvents } from '../types';

const CAPABILITIES: LiveModelCapabilities = {
  async_delegation: false,
  delivery_scheduling: false,
  reports_idle: false,
  cancels_on_interruption: false,
  configurable_vad: false,
  resumes: false,
  thinking: false,
  direct_tools: true,
  portal_voice: false,
  vendor_billed: false,
};
const SESSION = { type: 'realtime', instructions: 'You are LIA.' };

function options(overrides: Partial<LiveConnectOptions> = {}): LiveConnectOptions {
  return {
    credential: 'ek-fish-abc',
    setup: { model: 'realtime-1-mini', session: SESSION },
    capabilities: CAPABILITIES,
    ...overrides,
  };
}

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string | ArrayBuffer }) => void) | null = null;
  binaryType: 'blob' | 'arraybuffer' = 'blob';
  onclose: ((event: { code: number; reason: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  readyState = 0;
  sent: string[] = [];
  constructor(
    readonly url: string,
    readonly protocols?: string[]
  ) {
    FakeWebSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close(code?: number, reason?: string) {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code: code ?? 1000, reason: reason ?? '' });
  }
  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.();
  }
  emit(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
  frames(): Record<string, unknown>[] {
    return this.sent.map(raw => JSON.parse(raw) as Record<string, unknown>);
  }
}

type Handler<K extends keyof LiveTransportEvents> = NonNullable<LiveTransportEvents[K]>;
type EventMocks = { [K in keyof LiveTransportEvents]-?: Mock<Handler<K>> };

function events(): EventMocks {
  return {
    onReady: vi.fn<Handler<'onReady'>>(),
    onRemoteStream: vi.fn<Handler<'onRemoteStream'>>(),
    onUsage: vi.fn<Handler<'onUsage'>>(),
    onAudio: vi.fn<Handler<'onAudio'>>(),
    onSpeakingChange: vi.fn<Handler<'onSpeakingChange'>>(),
    onTranscript: vi.fn<Handler<'onTranscript'>>(),
    onTurnComplete: vi.fn<Handler<'onTurnComplete'>>(),
    onGenerationComplete: vi.fn<Handler<'onGenerationComplete'>>(),
    onInteractionStatus: vi.fn<Handler<'onInteractionStatus'>>(),
    onInterrupted: vi.fn<Handler<'onInterrupted'>>(),
    onDelegation: vi.fn<Handler<'onDelegation'>>(),
    onDelegationCancelled: vi.fn<Handler<'onDelegationCancelled'>>(),
    onGoAway: vi.fn<Handler<'onGoAway'>>(),
    onResumption: vi.fn<Handler<'onResumption'>>(),
    onProviderConversation: vi.fn<Handler<'onProviderConversation'>>(),
    onClosed: vi.fn<Handler<'onClosed'>>(),
    onError: vi.fn<Handler<'onError'>>(),
  };
}

describe('FishAudioRealtimeTransport', () => {
  const realWebSocket = globalThis.WebSocket;
  beforeEach(() => {
    FakeWebSocket.instances = [];
    (globalThis as { WebSocket: unknown }).WebSocket = FakeWebSocket;
  });
  afterEach(() => {
    (globalThis as { WebSocket: unknown }).WebSocket = realWebSocket;
  });

  async function connected() {
    const transport = new FishAudioRealtimeTransport();
    const ev = events();
    const pending = transport.connect(options(), ev);
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.emit({ type: 'session.created', session: {} });
    socket.emit({ type: 'session.updated', session: {} });
    await pending;
    socket.sent = [];
    return { transport, ev, socket };
  }

  it('opens the model with the token as its bearer subprotocol, then sends the session', async () => {
    const transport = new FishAudioRealtimeTransport();
    const ev = events();
    const pending = transport.connect(options(), ev);
    const socket = FakeWebSocket.instances[0];
    expect(socket.url).toBe(`${FISHAUDIO_REALTIME_WS_URL}?model=realtime-1-mini`);
    expect(socket.protocols).toEqual(['bearer', 'ek-fish-abc']);
    socket.open();
    // Nothing is sent before the vendor created the session.
    expect(socket.sent).toEqual([]);
    socket.emit({ type: 'session.created', session: {} });
    expect(socket.frames()).toEqual([{ type: 'session.update', session: SESSION }]);
    expect(ev.onReady).not.toHaveBeenCalled();
    socket.emit({ type: 'session.updated', session: {} });
    await pending;
    expect(ev.onReady).toHaveBeenCalledTimes(1);
    expect(transport.isOpen).toBe(true);
    expect(transport.audio).toEqual(FISHAUDIO_REALTIME_AUDIO);
  });

  it('refuses a setup it cannot read, before any socket', async () => {
    await expect(
      new FishAudioRealtimeTransport().connect(options({ setup: { session: SESSION } }), events())
    ).rejects.toThrow('live_setup_invalid');
    expect(FakeWebSocket.instances).toEqual([]);
  });

  it('rejects once on a setup the vendor refused, and on a close before the session', async () => {
    const refused = new FishAudioRealtimeTransport().connect(options(), events());
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.emit({ type: 'session.created', session: {} });
    socket.emit({ type: 'error', error: { code: 'invalid_session' } });
    await expect(refused).rejects.toThrow('live_setup_refused:invalid_session');

    const ev = events();
    const closed = new FishAudioRealtimeTransport().connect(options(), ev);
    FakeWebSocket.instances[1].close(4001, 'token expired');
    await expect(closed).rejects.toThrow();
    expect(ev.onClosed).not.toHaveBeenCalled();
  });

  it('streams the microphone and hands the voice and both transcripts on', async () => {
    const { transport, ev, socket } = await connected();
    const pcm = new Uint8Array([1, 2, 3, 4]).buffer;
    transport.sendAudio(pcm);
    expect(socket.frames()).toEqual([
      { type: 'input_audio_buffer.append', audio: arrayBufferToBase64(pcm) },
    ]);
    socket.emit({ type: 'response.output_audio.delta', delta: arrayBufferToBase64(pcm) });
    expect(new Uint8Array(ev.onAudio.mock.calls[0][0])).toEqual(new Uint8Array(pcm));
    socket.emit({
      type: 'conversation.item.input_audio_transcription.completed',
      transcript: 'Quel temps fait-il à Lyon ?',
    });
    // The fragments are not joined: the whole line once.
    socket.emit({ type: 'response.output_audio_transcript.delta', delta: 'Laissez-moi' });
    socket.emit({
      type: 'response.output_audio_transcript.done',
      transcript: 'Laissez-moi vérifier cela.',
    });
    expect(ev.onTranscript.mock.calls).toEqual([
      ['user', 'Quel temps fait-il à Lyon ?'],
      ['assistant', 'Laissez-moi vérifier cela.'],
    ]);
  });

  it('turns a function call into a delegation and answers it with one output', async () => {
    const { transport, ev, socket } = await connected();
    socket.emit({
      type: 'response.function_call_arguments.done',
      call_id: 'call_1',
      name: 'send_to_lia',
      arguments: '{"request": "La météo à Lyon"}',
    });
    expect(ev.onDelegation).toHaveBeenCalledWith([
      {
        id: 'call_1',
        request: 'La météo à Lyon',
        call: { name: 'send_to_lia', args: { request: 'La météo à Lyon' } },
      },
    ]);
    transport.answerDelegation('call_1', 'Il fait 11 degrés.', 'now', 'warm');
    expect(socket.frames()).toEqual([
      {
        type: 'conversation.item.create',
        item: {
          type: 'function_call_output',
          call_id: 'call_1',
          output: JSON.stringify({ result: 'Il fait 11 degrés.', tone: 'warm' }),
        },
      },
    ]);
    // Arguments that are not JSON still reach the door, empty.
    socket.emit({
      type: 'response.function_call_arguments.done',
      call_id: 'call_2',
      name: 'get_events_tool',
      arguments: 'not json',
    });
    expect(ev.onDelegation).toHaveBeenLastCalledWith([
      { id: 'call_2', request: null, call: { name: 'get_events_tool', args: {} } },
    ]);
  });

  it('is interrupted by the person only while a reply is in progress', async () => {
    const { ev, socket } = await connected();
    socket.emit({ type: 'input_audio_buffer.speech_started' });
    expect(ev.onInterrupted).not.toHaveBeenCalled();
    socket.emit({ type: 'response.created', response: {} });
    socket.emit({ type: 'input_audio_buffer.speech_started' });
    expect(ev.onInterrupted).toHaveBeenCalledTimes(1);
    socket.emit({ type: 'response.done', response: { status: 'cancelled' } });
    expect(ev.onGenerationComplete).toHaveBeenCalledTimes(1);
    expect(ev.onTurnComplete).toHaveBeenCalledWith('provider_turn_complete');
    socket.emit({ type: 'input_audio_buffer.speech_started' });
    expect(ev.onInterrupted).toHaveBeenCalledTimes(1);
  });

  it('reads a late answer as the person said it, then asks for the reply', async () => {
    const { transport, socket } = await connected();
    transport.sendText('Il fait 11 degrés à Lyon.');
    expect(socket.frames()).toEqual([
      {
        type: 'conversation.item.create',
        item: {
          type: 'message',
          role: 'user',
          content: [{ type: 'input_text', text: 'Il fait 11 degrés à Lyon.' }],
        },
      },
      { type: 'response.create' },
    ]);
  });

  it('reports a vendor error after the session opened, and its close', async () => {
    const { transport, ev, socket } = await connected();
    socket.emit({ type: 'error', error: { code: 'item_too_large' } });
    expect(ev.onError).toHaveBeenCalledWith(new Error('live_provider_error:item_too_large'));
    socket.emit('not an object');
    await transport.close();
    expect(ev.onClosed).toHaveBeenCalledWith(1000, '');
    expect(transport.isOpen).toBe(false);
  });
});

describe('createLiveTransport for Fish Audio', () => {
  it('serves the connector by the wire the API named: an agent, or the Realtime model', () => {
    expect(createLiveTransport('fishaudio', 'webrtc')).toBeInstanceOf(FishAudioWebRtcTransport);
    expect(createLiveTransport('fishaudio', 'websocket')).toBeInstanceOf(
      FishAudioRealtimeTransport
    );
    // A start that names no wire keeps the agent's.
    expect(createLiveTransport('fishaudio')).toBeInstanceOf(FishAudioWebRtcTransport);
  });
});
