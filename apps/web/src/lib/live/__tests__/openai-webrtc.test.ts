/**
 * OpenAiLiveTransport — GPT-Live over WebRTC, with the peer connection faked.
 *
 *  - the `oai-events` channel is created BEFORE the offer; the microphone
 *    tracks are added; the offer's SDP goes through `exchangeOffer` with the
 *    credential and the answer is set as the remote description; connect
 *    resolves once the channel is open and reports ready;
 *  - a missing exchange door or a browser without WebRTC refuses before any
 *    peer connection exists;
 *  - `session.delegation.created` carries no text: the request is composed
 *    from the input transcript after the grace; an empty transcript is a
 *    null request;
 *  - a result becomes `commentary.append` (spoken) or `thinking.append`
 *    (silent) on the delegation's id, split under the append bound;
 *  - the assistant's transcript IS its speech: the first delta reports
 *    speaking, its quiet reports the end and one turn complete; the person's
 *    words meanwhile are an interruption;
 *  - mute/unmute are told the provider's way; `close()` asks `session.close`
 *    and waits for `session.closed`, bounded; a `session.closed` or a failed
 *    connection reports closed; an `error` event is reported, never thrown;
 *  - the camera (ADR-299 amendment 2026-12-18): a send-only video transceiver
 *    is negotiated before the channel and the offer where the session may show
 *    one, none otherwise; the camera goes on and off its sender with no new
 *    offer, each change told silently; a camera the answer did not take is
 *    refused, and nothing is asked of a connection that is gone.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  OPENAI_COMPOSE_GRACE_MS,
  OPENAI_EVENTS_CHANNEL,
  OPENAI_LIVE_APPEND_MAX_TOKENS,
  OPENAI_SPEAKING_QUIET_MS,
  OPENAI_STARTED_TIMEOUT_MS,
  OpenAiLiveTransport,
  splitForAppend,
} from '../transports/openai-webrtc';
import { logger } from '@/lib/logger';

import type { LiveConnectOptions, LiveModelCapabilities, LiveTransportEvents } from '../types';

const CAPABILITIES: LiveModelCapabilities = {
  async_delegation: true,
  delivery_scheduling: false,
  reports_idle: false,
  cancels_on_interruption: false,
  configurable_vad: false,
  resumes: false,
  thinking: false,
  direct_tools: false,
  portal_voice: false,
  vendor_billed: false,
};

class FakeChannel {
  readyState: 'connecting' | 'open' | 'closing' | 'closed' = 'connecting';
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  sent: Array<Record<string, unknown>> = [];
  constructor(readonly label: string) {}
  send(data: string) {
    this.sent.push(JSON.parse(data) as Record<string, unknown>);
  }
  close() {
    this.readyState = 'closed';
    this.onclose?.();
  }
  open() {
    this.readyState = 'open';
    this.onopen?.();
  }
  emit(event: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify(event) });
  }
}

class FakeSender {
  replaced: Array<MediaStreamTrack | null> = [];
  /** Each bound set on the sender: its first encoding, as set. */
  bounded: RTCRtpEncodingParameters[] = [];
  /** The sender's calls in order: a bound before the track it bounds. */
  steps: string[] = [];
  /** A browser that refuses a bound (`setParameters` rejects). */
  refusesBounds = false;
  private encodings: RTCRtpEncodingParameters[] = [{ active: true }];
  getParameters(): { encodings: RTCRtpEncodingParameters[] } {
    return { encodings: this.encodings.map(encoding => ({ ...encoding })) };
  }
  async setParameters(parameters: { encodings: RTCRtpEncodingParameters[] }) {
    if (this.refusesBounds) throw new DOMException('refused', 'InvalidModificationError');
    this.encodings = parameters.encodings;
    this.bounded.push({ ...parameters.encodings[0] });
    this.steps.push('setParameters');
  }
  async replaceTrack(track: MediaStreamTrack | null) {
    this.replaced.push(track);
    this.steps.push(track ? 'replaceTrack' : 'replaceTrack:null');
  }
}

class FakeTransceiver {
  readonly sender = new FakeSender();
  currentDirection: string | null = null;
  constructor(
    readonly kind: string,
    readonly init: { direction?: string }
  ) {}
}

class FakePeer {
  static instances: FakePeer[] = [];
  /** Whether the provider's answer takes the camera (`sendonly` kept) or not (`inactive`). */
  static acceptsVideo = true;
  /** The page's calls, in order: what was negotiated before the offer. */
  calls: string[] = [];
  transceivers: FakeTransceiver[] = [];
  channels: FakeChannel[] = [];
  tracks: Array<{ track: MediaStreamTrack; stream: MediaStream }> = [];
  localDescription: { type: string; sdp: string } | null = null;
  remoteDescription: { type: string; sdp: string } | null = null;
  iceGatheringState: 'new' | 'gathering' | 'complete' = 'complete';
  connectionState: string = 'new';
  ontrack: ((event: { streams: MediaStream[] }) => void) | null = null;
  onconnectionstatechange: (() => void) | null = null;
  closed = false;
  constructor() {
    FakePeer.instances.push(this);
  }
  createDataChannel(label: string) {
    this.calls.push('createDataChannel');
    const channel = new FakeChannel(label);
    this.channels.push(channel);
    return channel;
  }
  addTrack(track: MediaStreamTrack, stream: MediaStream) {
    this.calls.push('addTrack');
    this.tracks.push({ track, stream });
  }
  addTransceiver(kind: string, init: { direction?: string }) {
    this.calls.push(`addTransceiver:${kind}`);
    const transceiver = new FakeTransceiver(kind, init);
    this.transceivers.push(transceiver);
    return transceiver;
  }
  async createOffer() {
    this.calls.push('createOffer');
    return { type: 'offer', sdp: 'v=0 offer' };
  }
  async setLocalDescription(description: { type: string; sdp: string }) {
    this.localDescription = description;
  }
  async setRemoteDescription(description: { type: string; sdp: string }) {
    this.remoteDescription = description;
    for (const transceiver of this.transceivers) {
      transceiver.currentDirection = FakePeer.acceptsVideo ? 'sendonly' : 'inactive';
    }
    // The answer set, the channel opens as it would once the peers connect,
    // and the provider says the session started (measured 2026-09-19).
    this.channels[0]?.open();
    this.channels[0]?.emit({ type: 'session.started', session: { id: 'live_1' } });
  }
  addEventListener(_name: string, _listener: () => void) {}
  removeEventListener(_name: string, _listener: () => void) {}
  close() {
    this.closed = true;
  }
}

function microphone(): MediaStream {
  const track = { kind: 'audio', enabled: true } as unknown as MediaStreamTrack;
  return { getAudioTracks: () => [track] } as unknown as MediaStream;
}

function options(overrides: Partial<LiveConnectOptions> = {}): LiveConnectOptions {
  return {
    credential: 'nonce-1',
    setup: {},
    resumptionHandle: null,
    capabilities: CAPABILITIES,
    microphone: microphone(),
    exchangeOffer: vi.fn(async () => 'v=0 answer'),
    ...overrides,
  };
}

async function connected(
  events: LiveTransportEvents = {},
  overrides: Partial<LiveConnectOptions> = {}
) {
  const transport = new OpenAiLiveTransport();
  const opts = options(overrides);
  await transport.connect(opts, events);
  const peer = FakePeer.instances.at(-1) as FakePeer;
  return { transport, peer, channel: peer.channels[0], opts };
}

describe('OpenAiLiveTransport', () => {
  it('hands remote audio to an owned output without creating a second player or stopping borrowed tracks', async () => {
    const release = vi.fn();
    const stop = vi.fn();
    const stream = { getTracks: () => [{ stop }] } as unknown as MediaStream;
    const onRemoteStream = vi.fn(() => release);
    const audio = vi.fn(function () {
      return { play: vi.fn(async () => {}), pause: vi.fn(), srcObject: null, autoplay: false };
    });
    vi.stubGlobal('Audio', audio);
    const { peer, channel } = await connected({ onReady: vi.fn(), ...{ onRemoteStream } });
    peer.ontrack?.({ streams: [stream] });
    expect(onRemoteStream).toHaveBeenCalledWith(stream);
    expect(audio).not.toHaveBeenCalled();
    channel.emit({ type: 'session.closed', reason: 'ended' });
    expect(release).toHaveBeenCalledOnce();
    expect(stop).not.toHaveBeenCalled();
  });

  it('releases replaced outputs and ignores remote callbacks after closure', async () => {
    const release = vi.fn();
    const onRemoteStream = vi.fn(() => release);
    const { peer, channel } = await connected({ onReady: vi.fn(), onRemoteStream });
    const lateTrack = peer.ontrack;
    const stream = microphone();
    lateTrack?.({ streams: [stream] });
    lateTrack?.({ streams: [stream] });
    expect(release).toHaveBeenCalledTimes(1);
    channel.emit({ type: 'session.closed', reason: 'ended' });
    lateTrack?.({ streams: [stream] });
    expect(onRemoteStream).toHaveBeenCalledTimes(2);
    expect(release).toHaveBeenCalledTimes(2);
  });

  beforeEach(() => {
    FakePeer.instances = [];
    FakePeer.acceptsVideo = true;
    vi.stubGlobal('RTCPeerConnection', FakePeer);
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('creates the events channel before the offer, exchanges the SDP through the API and reports ready', async () => {
    const onReady = vi.fn();
    const { transport, peer, channel, opts } = await connected({ onReady });
    expect(channel.label).toBe(OPENAI_EVENTS_CHANNEL);
    expect(peer.tracks).toHaveLength(1);
    expect(peer.localDescription?.sdp).toBe('v=0 offer');
    expect(opts.exchangeOffer).toHaveBeenCalledWith('nonce-1', 'v=0 offer');
    expect(peer.remoteDescription).toEqual({ type: 'answer', sdp: 'v=0 answer' });
    expect(onReady).toHaveBeenCalledTimes(1);
    expect(transport.isOpen).toBe(true);
  });

  it('sends its offer with the first candidate, not at the end of the gathering', async () => {
    // Measured 2026-12-17: the first candidate in 1-5 ms, the gathering over at ~150 ms.
    class GatheringPeer extends FakePeer {
      iceGatheringState: 'new' | 'gathering' | 'complete' = 'gathering';
      static last: GatheringPeer | null = null;
      private listeners = new Map<string, Set<() => void>>();
      constructor() {
        super();
        GatheringPeer.last = this;
      }
      addEventListener(name: string, listener: () => void) {
        if (!this.listeners.has(name)) this.listeners.set(name, new Set());
        this.listeners.get(name)?.add(listener);
      }
      removeEventListener(name: string, listener: () => void) {
        this.listeners.get(name)?.delete(listener);
      }
      gather() {
        if (this.localDescription)
          this.localDescription.sdp += '\r\na=candidate:1 1 udp 1 x.local 9 typ host';
        for (const listener of this.listeners.get('icecandidate') ?? []) listener();
      }
    }
    vi.stubGlobal('RTCPeerConnection', GatheringPeer);
    const opts = options();
    const connecting = new OpenAiLiveTransport().connect(opts, {});
    await vi.advanceTimersByTimeAsync(0);
    expect(opts.exchangeOffer).not.toHaveBeenCalled();

    const peer = GatheringPeer.last;
    if (!peer) throw new Error('no peer was built');
    peer.gather();
    await connecting;

    expect(peer.iceGatheringState).toBe('gathering');
    expect(opts.exchangeOffer).toHaveBeenCalledWith(
      'nonce-1',
      expect.stringContaining('a=candidate')
    );
  });

  it('is not ready on an open channel alone: the provider must say the session started', async () => {
    class SilentPeer extends FakePeer {
      async setRemoteDescription(description: { type: string; sdp: string }) {
        this.remoteDescription = description;
        this.channels[0]?.open();
      }
    }
    vi.stubGlobal('RTCPeerConnection', SilentPeer);
    const onReady = vi.fn();
    const transport = new OpenAiLiveTransport();
    // The expectation is attached BEFORE the clock moves: a rejection nobody
    // awaits yet would be reported as unhandled.
    const refused = expect(transport.connect(options(), { onReady })).rejects.toThrow(
      'live_session_not_started'
    );
    await vi.advanceTimersByTimeAsync(OPENAI_STARTED_TIMEOUT_MS + 1);
    await refused;
    expect(onReady).not.toHaveBeenCalled();
  });

  it('tears the peer connection down when the exchange is refused', async () => {
    const transport = new OpenAiLiveTransport();
    const refused = vi.fn(async () => {
      throw new Error('credential_invalid');
    });
    await expect(transport.connect(options({ exchangeOffer: refused }), {})).rejects.toThrow(
      'credential_invalid'
    );
    expect(FakePeer.instances).toHaveLength(1);
    expect(FakePeer.instances[0].closed).toBe(true);
    expect(transport.isOpen).toBe(false);
  });

  it('refuses without the exchange door, and without WebRTC, before any peer connection exists', async () => {
    const transport = new OpenAiLiveTransport();
    await expect(transport.connect(options({ exchangeOffer: undefined }), {})).rejects.toThrow(
      'live_offer_exchange_missing'
    );
    vi.stubGlobal('RTCPeerConnection', undefined);
    await expect(transport.connect(options(), {})).rejects.toThrow('unsupported_browser');
    expect(FakePeer.instances).toHaveLength(0);
  });

  it('composes the request from the input transcript after the grace, and null when nothing was said', async () => {
    const onDelegation = vi.fn();
    const onTranscript = vi.fn();
    const { channel } = await connected({ onDelegation, onTranscript });
    channel.emit({
      type: 'session.input_transcript.delta',
      delta: 'what is on ',
      start_ms: 100,
      end_ms: 600,
    });
    channel.emit({
      type: 'session.delegation.created',
      offset_ms: 1500,
      delegation: { id: 'd1', type: 'delegation', target: 'client' },
    });
    // The last fragment lands AFTER the delegation event: the grace catches it.
    channel.emit({
      type: 'session.input_transcript.delta',
      delta: 'my agenda?',
      start_ms: 600,
      end_ms: 1400,
    });
    expect(onDelegation).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(OPENAI_COMPOSE_GRACE_MS);
    expect(onDelegation).toHaveBeenCalledWith([{ id: 'd1', request: 'what is on my agenda?' }]);
    expect(onTranscript).toHaveBeenCalledWith('user', 'what is on ');
    channel.emit({ type: 'session.delegation.created', offset_ms: 3000, delegation: { id: 'd2' } });
    await vi.advanceTimersByTimeAsync(OPENAI_COMPOSE_GRACE_MS);
    expect(onDelegation).toHaveBeenLastCalledWith([{ id: 'd2', request: null }]);
  });

  it('answers a delegation as spoken commentary or silent thinking on its id, split under the bound', async () => {
    const { transport, channel } = await connected();
    transport.answerDelegation('d1', 'Two meetings tomorrow.', 'now');
    // A silent close never carries a note, whatever the bridge hands.
    transport.answerDelegation('d1', 'Nothing to say.', 'silent', 'LIA said this warmly.');
    const long = Array.from({ length: 400 }, (_, i) => `word${i}`).join(' ');
    transport.answerDelegation('d2', long, 'when_idle');
    const sent = channel.sent.map(e => ({ type: e.type, id: e.delegation_id, content: e.content }));
    expect(sent[0]).toEqual({
      type: 'session.commentary.append',
      id: 'd1',
      content: 'Two meetings tomorrow.',
    });
    expect(sent[1]).toEqual({
      type: 'session.thinking.append',
      id: 'd1',
      content: 'Nothing to say.',
    });
    const parts = sent.slice(2);
    expect(parts.length).toBeGreaterThan(1);
    expect(parts.every(p => p.type === 'session.commentary.append' && p.id === 'd2')).toBe(true);
    // This wire has no field for a delivery note: it is a SILENT append
    // before the spoken one, on the same delegation (the mandate says what it is).
    channel.sent.length = 0;
    transport.answerDelegation('d3', 'Done.', 'now', 'LIA said this warmly.');
    expect(
      channel.sent.map(e => ({ type: e.type, id: e.delegation_id, content: e.content }))
    ).toEqual([
      { type: 'session.thinking.append', id: 'd3', content: 'LIA said this warmly.' },
      { type: 'session.commentary.append', id: 'd3', content: 'Done.' },
    ]);
    expect(parts.map(p => p.content).join(' ')).toBe(long);
    expect(channel.sent.every(e => typeof e.event_id === 'string')).toBe(true);
  });

  it('speaks a late answer as commentary on the last delegation', async () => {
    const { transport, channel } = await connected();
    channel.emit({ type: 'session.delegation.created', offset_ms: 10, delegation: { id: 'd9' } });
    transport.sendText('Late answer.');
    expect(channel.sent.at(-1)).toMatchObject({
      type: 'session.commentary.append',
      delegation_id: 'd9',
      content: 'Late answer.',
    });
  });

  it("reads the assistant's speech from its transcript, and the person's words meanwhile as an interruption", async () => {
    const onSpeakingChange = vi.fn();
    const onTurnComplete = vi.fn();
    const onInterrupted = vi.fn();
    const onTranscript = vi.fn();
    const { channel } = await connected({
      onSpeakingChange,
      onTurnComplete,
      onInterrupted,
      onTranscript,
    });
    channel.emit({
      type: 'session.output_transcript.delta',
      delta: 'Two ',
      start_ms: 0,
      end_ms: 200,
    });
    expect(onSpeakingChange).toHaveBeenCalledWith(true);
    expect(onTranscript).toHaveBeenCalledWith('assistant', 'Two ');
    await vi.advanceTimersByTimeAsync(OPENAI_SPEAKING_QUIET_MS / 2);
    channel.emit({
      type: 'session.output_transcript.delta',
      delta: 'meetings.',
      start_ms: 200,
      end_ms: 500,
    });
    channel.emit({
      type: 'session.input_transcript.delta',
      delta: 'wait',
      start_ms: 300,
      end_ms: 400,
    });
    expect(onInterrupted).toHaveBeenCalledTimes(1);
    expect(onTurnComplete).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(OPENAI_SPEAKING_QUIET_MS / 2);
    channel.emit({
      type: 'session.input_transcript.delta',
      delta: ' please',
      start_ms: 400,
      end_ms: 900,
    });
    expect(onInterrupted).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(OPENAI_SPEAKING_QUIET_MS / 2);
    expect(onTurnComplete).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(OPENAI_SPEAKING_QUIET_MS);
    expect(onSpeakingChange).toHaveBeenLastCalledWith(false);
    expect(onTurnComplete).toHaveBeenCalledTimes(1);
  });

  it('tells the provider about the microphone and ignores PCM (native ownership)', async () => {
    const { transport, channel } = await connected();
    transport.sendAudio(new ArrayBuffer(8));
    transport.setInputActive(false);
    transport.setInputActive(true);
    expect(channel.sent.map(e => e.type)).toEqual([
      'session.input_audio.mute',
      'session.input_audio.unmute',
    ]);
  });

  it('reports session.usage.updated as a duration report (ADR-300 wave 3)', async () => {
    const onUsage = vi.fn();
    const { channel } = await connected({ onUsage });
    channel.emit({
      type: 'session.usage.updated',
      usage: { seconds: 8 },
      context_window: { usage_ratio: 0.12 },
    });
    expect(onUsage).toHaveBeenCalledWith({ duration: { seconds: 8, contextRatio: 0.12 } });
  });

  it('closes gracefully: session.close, then session.closed reports closed and tears down', async () => {
    const onClosed = vi.fn();
    const { transport, channel, peer } = await connected({ onClosed });
    const closing = transport.close();
    expect(channel.sent.at(-1)).toMatchObject({ type: 'session.close' });
    channel.emit({ type: 'session.closed', reason: 'close_requested', usage: { seconds: 12 } });
    await closing;
    expect(onClosed).toHaveBeenCalledWith(1000, 'close_requested');
    expect(peer.closed).toBe(true);
    expect(transport.isOpen).toBe(false);
  });

  it('closes anyway once the bounded wait passes, and a dropped connection reports 1006', async () => {
    const onClosed = vi.fn();
    const { transport, peer } = await connected({ onClosed });
    const closing = transport.close();
    await vi.advanceTimersByTimeAsync(3000);
    await closing;
    expect(peer.closed).toBe(true);
    const dropped = await connected({ onClosed });
    dropped.peer.connectionState = 'failed';
    dropped.peer.onconnectionstatechange?.();
    expect(onClosed).toHaveBeenLastCalledWith(1006, 'failed');
    expect(dropped.transport.isOpen).toBe(false);
  });

  it('reports a provider error and a bad frame without throwing', async () => {
    const onError = vi.fn();
    const { channel } = await connected({ onError });
    channel.emit({ type: 'error', error: { code: 'invalid_request_error', message: 'nope' } });
    channel.onmessage?.({ data: '{not json' });
    expect(onError).toHaveBeenCalledTimes(2);
    expect(String(onError.mock.calls[0][0])).toContain('invalid_request_error: nope');
  });
});

describe('OpenAiLiveTransport — the camera as a track (ADR-299 amendment 2026-12-18)', () => {
  /** The published policy's pace and edge, as the API sends them. */
  const POLICY = { frame_interval_ms: 1000, max_edge_px: 768 };
  /** A camera opened at 1280×720, as a desktop webcam may be. */
  const CAMERA = {
    kind: 'video',
    id: 'camera',
    getSettings: () => ({ width: 1280, height: 720 }),
  } as MediaStreamTrack;

  beforeEach(() => {
    FakePeer.instances = [];
    FakePeer.acceptsVideo = true;
    vi.stubGlobal('RTCPeerConnection', FakePeer);
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  function thinking(channel: FakeChannel): unknown[] {
    return channel.sent
      .filter(event => event.type === 'session.thinking.append')
      .map(event => [event.delegation_id, event.content]);
  }

  it('negotiates no video where the session may show no camera', async () => {
    const { transport, peer } = await connected();
    expect(peer.transceivers).toHaveLength(0);
    expect(transport.videoTrackReady).toBe(false);
    await expect(transport.setVideoTrack(CAMERA, 'shared')).rejects.toThrow(
      'live_video_unavailable'
    );
  });

  it('negotiates a send-only video transceiver before the events channel and the offer', async () => {
    const { transport, peer } = await connected({}, { video: POLICY });
    expect(peer.calls).toEqual([
      'addTrack',
      'addTransceiver:video',
      'createDataChannel',
      'createOffer',
    ]);
    expect(peer.transceivers[0].init).toEqual({ direction: 'sendonly' });
    // The camera is not opened by the negotiation: nothing is on the sender yet.
    expect(peer.transceivers[0].sender.replaced).toEqual([]);
    expect(transport.videoTrackReady).toBe(true);
  });

  it('puts the camera on and off its sender with no new offer, the model told silently', async () => {
    const { transport, peer, channel } = await connected({}, { video: POLICY });
    const sender = peer.transceivers[0].sender;

    await transport.setVideoTrack(CAMERA, 'shared');
    await transport.setVideoTrack(CAMERA, 'shared');
    await transport.setVideoTrack(null, 'stopped');

    expect(sender.replaced).toEqual([CAMERA, CAMERA, null]);
    // One word per change of state, never repeated, on no delegation.
    expect(thinking(channel)).toEqual([
      [null, 'shared'],
      [null, 'stopped'],
    ]);
    expect(peer.calls.filter(call => call === 'createOffer')).toHaveLength(1);
  });

  it('holds the track to the published pace and edge before it travels', async () => {
    const { transport, peer } = await connected({}, { video: POLICY });
    const sender = peer.transceivers[0].sender;

    await transport.setVideoTrack(CAMERA, 'shared');

    // 1280×720 brought to a 768-pixel edge, one image a second, set before the track goes out.
    expect(sender.bounded).toEqual([
      { active: true, maxFramerate: 1, scaleResolutionDownBy: 1280 / 768 },
    ]);
    expect(sender.steps).toEqual(['setParameters', 'replaceTrack']);
    // Taking the camera back bounds nothing.
    await transport.setVideoTrack(null, 'stopped');
    expect(sender.bounded).toHaveLength(1);
  });

  it('still carries the camera where the browser refuses a bound, and says so', async () => {
    const warn = vi.spyOn(logger, 'warn').mockImplementation(() => undefined);
    const { transport, peer } = await connected({}, { video: POLICY });
    const sender = peer.transceivers[0].sender;
    sender.refusesBounds = true;

    await transport.setVideoTrack(CAMERA, 'shared');

    expect(sender.replaced).toEqual([CAMERA]);
    expect(warn).toHaveBeenCalledWith('live_video_track_bounds_refused', {
      component: 'openai-webrtc',
      reason: 'InvalidModificationError',
    });
    warn.mockRestore();
  });

  it('says nothing to the model where no notice was published', async () => {
    const { transport, channel } = await connected({}, { video: POLICY });
    await transport.setVideoTrack(CAMERA, null);
    expect(thinking(channel)).toEqual([]);
  });

  it('refuses a camera the provider answer did not take', async () => {
    FakePeer.acceptsVideo = false;
    const { transport, peer } = await connected({}, { video: POLICY });
    expect(transport.videoTrackReady).toBe(false);
    await expect(transport.setVideoTrack(CAMERA, 'shared')).rejects.toThrow(
      'live_video_unavailable'
    );
    // Taking back a camera that never travelled asks nothing of the sender.
    await transport.setVideoTrack(null, 'stopped');
    expect(peer.transceivers[0].sender.replaced).toEqual([]);
  });

  it('asks nothing of a connection that is gone', async () => {
    const { transport, peer, channel } = await connected({}, { video: POLICY });
    await transport.setVideoTrack(CAMERA, 'shared');
    channel.emit({ type: 'session.closed', reason: 'ended' });

    await transport.setVideoTrack(null, 'stopped');

    expect(peer.transceivers[0].sender.replaced).toEqual([CAMERA]);
    expect(transport.videoTrackReady).toBe(false);
  });
});

describe('splitForAppend', () => {
  it('keeps a short text whole and cuts a long one at word boundaries under the margin', () => {
    expect(splitForAppend('Two meetings.')).toEqual(['Two meetings.']);
    // ~3 400 characters, ~850 tokens by the estimate: above one append's bound.
    const words = Array.from({ length: 600 }, (_, i) => `w${i}`).join(' ');
    const parts = splitForAppend(words, OPENAI_LIVE_APPEND_MAX_TOKENS);
    expect(parts.length).toBeGreaterThan(1);
    expect(parts.join(' ')).toBe(words);
    // Roughly four characters a token: no part exceeds the bound.
    expect(parts.every(p => p.length / 4 <= OPENAI_LIVE_APPEND_MAX_TOKENS)).toBe(true);
  });

  it('cuts an unbreakable run by characters', () => {
    const run = 'x'.repeat(3000);
    const parts = splitForAppend(run, 100);
    expect(parts.join('')).toBe(run);
    expect(parts.every(p => p.length <= 320)).toBe(true);
  });
});
