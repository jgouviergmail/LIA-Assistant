import { AgentSession, FishAgentError } from '@fishaudio/agent-client';
import type { AgentSessionOptions } from '@fishaudio/agent-client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  FISHAUDIO_ACTIVITY_INTERVAL_MS,
  FishAudioWebRtcTransport,
  type VoiceRoom,
  type VoiceTrack,
} from '../transports/fishaudio-webrtc';
import { createLiveTransport } from '../transports';
import type { LiveConnectOptions, LiveTransportEvents } from '../types';

vi.mock('@fishaudio/agent-client', () => {
  class FishAgentError extends Error {
    constructor(
      readonly code: string,
      message: string,
      options?: { cause?: unknown }
    ) {
      super(message, options);
    }
  }
  return { AgentSession: { start: vi.fn() }, FishAgentError };
});

const TOKEN = {
  session_id: 'sess_42',
  expires_at: '2099-01-01T00:05:00Z',
  max_duration_seconds: 1800,
  transport: 'livekit',
  livekit_url: 'wss://fish-agent-dn1z7qaf.livekit.cloud',
  token: 'jwt',
};

const options: LiveConnectOptions = {
  credential: JSON.stringify(TOKEN),
  setup: { client_tool_timeout_seconds: 90 },
  toolNames: ['send_to_lia'],
  capabilities: {
    async_delegation: false,
    delivery_scheduling: false,
    reports_idle: false,
    cancels_on_interruption: false,
    configurable_vad: false,
    resumes: false,
    thinking: false,
    direct_tools: true,
    portal_voice: true,
    vendor_billed: true,
  },
};

/** An audio track of the room; jsdom has no MediaStreamTrack to build one from. */
function audioTrack(source: string, id: string): VoiceTrack {
  const media: Pick<MediaStreamTrack, 'kind' | 'id'> = { kind: 'audio', id };
  return { source, mediaStreamTrack: media as MediaStreamTrack };
}

/** A room as the transport reads it: its subscribed tracks, and the ones that come and go. */
function fakeRoom(tracks: VoiceTrack[] = []): VoiceRoom & {
  emit: (event: 'trackSubscribed' | 'trackUnsubscribed', track: VoiceTrack) => void;
} {
  const listeners = new Map<string, Array<(track: VoiceTrack) => void>>();
  return {
    on: (event, listener) => {
      listeners.set(event, [...(listeners.get(event) ?? []), listener]);
    },
    emit: (event, track) => {
      for (const listener of listeners.get(event) ?? []) listener(track);
    },
    remoteParticipants: new Map([
      [
        'agent',
        {
          audioTrackPublications: new Map(tracks.map((track, index) => [`sid${index}`, { track }])),
        },
      ],
    ]),
  };
}

describe('FishAudioWebRtcTransport', () => {
  let sdkOptions: AgentSessionOptions;
  let room: ReturnType<typeof fakeRoom>;
  const end = vi.fn(async () => {});
  const sendUserMessage = vi.fn();
  const sendUserActivity = vi.fn();
  const setMicMuted = vi.fn(async () => {});
  const setOutputVolume = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.stubGlobal(
      'MediaStream',
      class {
        constructor(readonly tracks: unknown[]) {}
      }
    );
    room = fakeRoom();
    vi.mocked(AgentSession.start, { partial: true }).mockImplementation(async incoming => {
      sdkOptions = incoming;
      return {
        sessionId: TOKEN.session_id,
        end,
        sendUserMessage,
        sendUserActivity,
        setMicMuted,
        setOutputVolume,
      };
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('is the transport of an agent: the wire the API serves it on, or none named', () => {
    // The socket is the same connector's Realtime model (fishaudio-realtime-ws.test.ts).
    expect(createLiveTransport('fishaudio')).toBeInstanceOf(FishAudioWebRtcTransport);
    expect(createLiveTransport('fishaudio', 'webrtc')).toBeInstanceOf(FishAudioWebRtcTransport);
    expect(new FishAudioWebRtcTransport().audio.ownership).toBe('managed');
  });

  it('opens the session the API created, with the wait its tools were given', async () => {
    const transport = new FishAudioWebRtcTransport();
    const events: LiveTransportEvents = { onReady: vi.fn(), onProviderConversation: vi.fn() };

    await transport.connect(options, events);

    // The vendor's token whole, never a public agent id: the API created the session.
    expect(sdkOptions.sessionToken).toEqual(TOKEN);
    expect(sdkOptions.agentId).toBeUndefined();
    // The wire's call names no wait and the SDK would give a handler 15 s.
    expect(sdkOptions.clientToolTimeoutMs).toBe(90_000);
    // The page keeps its own screen policy.
    expect(sdkOptions.wakeLock).toBe(false);
    expect(events.onReady).toHaveBeenCalledOnce();
    // The end reads the vendor's record under the session's own id.
    expect(events.onProviderConversation).toHaveBeenCalledWith('sess_42');
    expect(transport.isOpen).toBe(true);
  });

  it('hands the voice to the one audible sink and silences the vendor own', async () => {
    const voice = audioTrack('microphone', 'voice');
    const ambience = audioTrack('unknown', 'ambience');
    room = fakeRoom([ambience, voice]);
    const release = vi.fn();
    const onRemoteStream = vi.fn((_stream: MediaStream) => release);
    const transport = new FishAudioWebRtcTransport(() => room);

    await transport.connect(options, { onRemoteStream });

    // Two sinks would play the voice twice: the vendor's element is muted.
    expect(setOutputVolume).toHaveBeenCalledWith(0);
    expect(onRemoteStream).toHaveBeenCalledOnce();
    expect(onRemoteStream.mock.calls[0][0]).toMatchObject({ tracks: [voice.mediaStreamTrack] });

    // A voice track that arrives later replaces the first; the old tap is released.
    room.emit('trackSubscribed', audioTrack('microphone', 'later'));
    expect(release).toHaveBeenCalledOnce();
    expect(onRemoteStream).toHaveBeenCalledTimes(2);
    // The voice going away releases the tap; an ambience going away touches nothing.
    room.emit('trackUnsubscribed', ambience);
    expect(release).toHaveBeenCalledOnce();
    room.emit('trackUnsubscribed', audioTrack('microphone', 'later'));
    expect(release).toHaveBeenCalledTimes(2);

    await transport.close();
    expect(release).toHaveBeenCalledTimes(2);
  });

  it('leaves the voice to the vendor own element when nothing asks for it', async () => {
    // A session whose player takes no remote stream (a Theatre rehearsal): the
    // room is never touched, and the vendor's element stays the audible sink —
    // muted, it would leave the agent's voice with no sink at all (measured in
    // production 2026-11-18: the agent answered, nobody heard it).
    const roomOf = vi.fn(() => room);
    const transport = new FishAudioWebRtcTransport(roomOf);

    await transport.connect(options, {});

    expect(transport.isOpen).toBe(true);
    expect(roomOf).not.toHaveBeenCalled();
    expect(setOutputVolume).not.toHaveBeenCalled();
    await transport.close();
  });

  it('reads the words as they are spoken and ends a turn with its segment', async () => {
    const transport = new FishAudioWebRtcTransport();
    const events: LiveTransportEvents = {
      onTranscript: vi.fn(),
      onTurnComplete: vi.fn(),
      onSpeakingChange: vi.fn(),
    };
    await transport.connect(options, events);
    const callbacks = sdkOptions.callbacks ?? {};

    // An interim hearing REPLACES the utterance: only its final form is words.
    callbacks.onUserTranscript?.({ segmentId: 'u1', text: 'Quelle', final: false });
    callbacks.onUserTranscript?.({ segmentId: 'u1', text: 'Quelle heure ?', final: true });
    expect(events.onTranscript).toHaveBeenCalledTimes(1);
    expect(events.onTranscript).toHaveBeenCalledWith('user', 'Quelle heure ?');

    callbacks.onAgentResponseDelta?.({ segmentId: 'a1', delta: 'Il est', text: 'Il est' });
    callbacks.onAgentResponseDelta?.({ segmentId: 'a1', delta: ' midi.', text: 'Il est midi.' });
    // A segment the runtime rewrote (cut short by the person) repeats nothing.
    callbacks.onAgentResponseDelta?.({ segmentId: 'a1', delta: 'Il', text: 'Il' });
    callbacks.onAgentResponse?.({ segmentId: 'a1', text: 'Il est midi.' });
    expect(vi.mocked(events.onTranscript!).mock.calls.slice(1)).toEqual([
      ['assistant', 'Il est'],
      ['assistant', ' midi.'],
    ]);
    expect(events.onTurnComplete).toHaveBeenCalledExactlyOnceWith('provider_turn_complete');

    callbacks.onModeChange?.('speaking');
    callbacks.onModeChange?.('thinking');
    expect(vi.mocked(events.onSpeakingChange!).mock.calls).toEqual([[true], [false]]);
  });

  it('never reads a text LIA sent as the person own words', async () => {
    // Measured in production 2026-11-18: the vendor echoes a typed turn back as
    // a FINAL user transcript; a rehearsal's opening signal was recorded as the
    // person's first line.
    const transport = new FishAudioWebRtcTransport();
    const onTranscript = vi.fn();
    await transport.connect(options, { onTranscript });
    const callbacks = sdkOptions.callbacks ?? {};

    transport.sendText('Begin the scene.\n');
    callbacks.onUserTranscript?.({ segmentId: 'u1', text: 'Begin the', final: false });
    callbacks.onUserTranscript?.({ segmentId: 'u1', text: 'begin the scene. ', final: true });
    expect(onTranscript).not.toHaveBeenCalled();

    // Once only: the same words SAID afterwards are the person's.
    callbacks.onUserTranscript?.({ segmentId: 'u2', text: 'Begin the scene.', final: true });
    callbacks.onUserTranscript?.({ segmentId: 'u3', text: 'Hello', final: true });
    expect(onTranscript.mock.calls).toEqual([
      ['user', 'Begin the scene.'],
      ['user', 'Hello'],
    ]);
  });

  it('answers a tool call under the call own id and speaks a late answer aloud', async () => {
    const transport = new FishAudioWebRtcTransport();
    const onDelegation = vi.fn();
    await transport.connect(options, { onDelegation });

    const result = sdkOptions.clientTools?.send_to_lia(
      { request: 'weather' },
      { callId: 'call_7', toolName: 'send_to_lia' }
    );
    expect(onDelegation).toHaveBeenCalledWith([
      {
        id: 'call_7',
        request: 'weather',
        call: { name: 'send_to_lia', args: { request: 'weather' } },
      },
    ]);
    transport.answerDelegation('call_7', 'Sunny', 'now', 'warm');
    await expect(result).resolves.toBe('{"result":"Sunny","tone":"warm"}');

    // A typed turn is answered in TEXT unless asked to speak: a late answer is spoken.
    transport.sendText('Voici la réponse.');
    expect(sendUserMessage).toHaveBeenCalledWith('Voici la réponse.', { audio: true });
    transport.setInputActive(false);
    expect(setMicMuted).toHaveBeenCalledWith(true);
  });

  it('keeps the session attended while it is awake, and stops when it closes', async () => {
    const transport = new FishAudioWebRtcTransport();
    await transport.connect(options, {});

    // The agent's own silence reflex (a re-engagement, then a hang-up) is a
    // phone's: LIA's idle clock alone decides when a live session sleeps.
    vi.advanceTimersByTime(FISHAUDIO_ACTIVITY_INTERVAL_MS * 3);
    expect(sendUserActivity).toHaveBeenCalledTimes(3);

    await transport.close();
    vi.advanceTimersByTime(FISHAUDIO_ACTIVITY_INTERVAL_MS * 3);
    expect(sendUserActivity).toHaveBeenCalledTimes(3);
    expect(end).toHaveBeenCalledOnce();
    expect(transport.isOpen).toBe(false);
  });

  it('says why the provider ended, and nothing of an end it asked for itself', async () => {
    const transport = new FishAudioWebRtcTransport();
    const onClosed = vi.fn();
    await transport.connect(options, { onClosed });
    const pending = sdkOptions.clientTools?.send_to_lia(
      {},
      { callId: 'c', toolName: 'send_to_lia' }
    );

    sdkOptions.callbacks?.onDisconnect?.({ reason: 'agent_hangup' });

    expect(onClosed).toHaveBeenCalledExactlyOnceWith(1000, 'agent_hangup');
    expect(transport.isOpen).toBe(false);
    // A call nobody will answer is released, not left to its timeout.
    await expect(pending).resolves.toBe('');
    vi.advanceTimersByTime(FISHAUDIO_ACTIVITY_INTERVAL_MS * 2);
    expect(sendUserActivity).not.toHaveBeenCalled();

    const second = new FishAudioWebRtcTransport();
    const quiet = vi.fn();
    await second.connect(options, { onClosed: quiet });
    await second.close();
    sdkOptions.callbacks?.onDisconnect?.({ reason: 'user_hangup' });
    expect(quiet).not.toHaveBeenCalled();
  });

  it('reads a lost connection as an abnormal close', async () => {
    const transport = new FishAudioWebRtcTransport();
    const onClosed = vi.fn();
    await transport.connect(options, { onClosed });

    sdkOptions.callbacks?.onDisconnect?.({ reason: 'connection_lost' });

    expect(onClosed).toHaveBeenCalledWith(1006, 'connection_lost');
  });

  it('names a refused microphone the way the session reads it', async () => {
    const denied = new Error('Permission denied');
    denied.name = 'NotAllowedError';
    vi.mocked(AgentSession.start).mockRejectedValueOnce(
      new FishAgentError('mic_permission_denied', 'Microphone permission was denied', {
        cause: denied,
      })
    );

    await expect(new FishAudioWebRtcTransport().connect(options, {})).rejects.toMatchObject({
      name: 'NotAllowedError',
    });
  });

  it('names any other failed start by the vendor own code', async () => {
    vi.mocked(AgentSession.start).mockRejectedValueOnce(
      new FishAgentError('session_expired', 'The join deadline has passed')
    );

    await expect(new FishAudioWebRtcTransport().connect(options, {})).rejects.toThrow(
      'live_fishaudio_session_expired'
    );
  });

  it('refuses a credential that is not a session token before any SDK call', async () => {
    const transport = new FishAudioWebRtcTransport();

    await expect(transport.connect({ ...options, credential: 'not json' }, {})).rejects.toThrow(
      'live_credential_unreadable'
    );
    await expect(
      transport.connect({ ...options, credential: JSON.stringify({ token: 'x' }) }, {})
    ).rejects.toThrow('live_credential_unreadable');
    expect(AgentSession.start).not.toHaveBeenCalled();
  });

  it('ends a session that opened after the transport was closed', async () => {
    const transport = new FishAudioWebRtcTransport();
    const onReady = vi.fn();
    const connecting = transport.connect(options, { onReady });
    await transport.close();
    await connecting;

    expect(onReady).not.toHaveBeenCalled();
    expect(transport.isOpen).toBe(false);
  });

  it('retains a session whose end failed and joins concurrent closes once', async () => {
    const transport = new FishAudioWebRtcTransport();
    await transport.connect(options, {});
    end.mockRejectedValueOnce(new Error('Leave failed'));

    await expect(transport.close()).rejects.toThrow('Leave failed');
    expect(transport.isOpen).toBe(true);

    await Promise.all([transport.close(), transport.close()]);
    expect(end).toHaveBeenCalledTimes(2);
    expect(transport.isOpen).toBe(false);
  });
});
