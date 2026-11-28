/**
 * Fish Audio Agents over the vendor's SDK and its LiveKit tracks (ADR-393).
 *
 * The API created the session on the person's key (the prompt override
 * included) and hands this transport the vendor's session token whole: nothing
 * is replayed here, the SDK joins the room the token names. Measured on the
 * real wire (2026-11-18, a throwaway agent):
 *
 * - a client tool call names NO wait, and the SDK then gives its handler 15
 *   seconds: the wait the workspace tool was created with comes in the setup
 *   (`client_tool_timeout_seconds`) and is handed to the SDK;
 * - a typed turn is answered in TEXT unless asked to speak: a late answer is
 *   sent to be spoken (`audio: true`);
 * - the agent's own silence reflex — a re-engagement, then a hang-up some
 *   seconds later — keeps counting through a live session, and stops for a
 *   `user.activity` signal. A live session's silence is LIA's own clock's to
 *   judge (ADR-329: it sleeps, nothing connected, nothing billed), so the
 *   transport signals activity while the session is awake;
 * - there is no interruption event: an interrupted segment closes with the
 *   words spoken, and the person's words arrive as their own transcript.
 *
 * LIA's player owns the ONE audible sink when it takes the voice (the face
 * hears what it plays, an avatar may take it over): the vendor's own element is
 * then muted and the agent's voice track is handed over. A player that takes no
 * stream (a Theatre rehearsal's) leaves the vendor's element audible, like the
 * other managed transports. A background ambience the portal may add travels
 * on another track and is not played by LIA's player.
 */
import type {
  AgentSession,
  AgentSessionOptions,
  ClientToolHandler,
  SessionToken,
} from '@fishaudio/agent-client';

import type { LiveTransport } from '../transport';
import type {
  LiveConnectOptions,
  LiveDelivery,
  LiveTransportAudio,
  LiveTransportEvents,
} from '../types';

export const FISHAUDIO_WEBRTC_AUDIO: LiveTransportAudio = {
  ownership: 'managed',
  inputRate: 48000,
  outputRate: 48000,
  chunkMs: 20,
};

/**
 * How often the session is signalled as attended. Measured 2026-11-18 on the
 * owner's agent (re-engagement after 3 s then 5 s, hang-up 5 s later): a signal
 * every 2 s kept a silent session open past every one of those bounds.
 */
export const FISHAUDIO_ACTIVITY_INTERVAL_MS = 2000;

/**
 * How many texts LIA sent may still come back as their echo: a bound, never a
 * growing list. Measured in production 2026-11-18: the vendor echoes a typed
 * turn as a FINAL user transcript, and a rehearsal's opening signal was
 * recorded as the person's first line.
 */
const SENT_ECHO_LIMIT = 4;

/** A text as its echo is compared: spacing and case aside. */
function echoKey(text: string): string {
  return text.replace(/\s+/g, ' ').trim().toLowerCase();
}

/** The setup field naming how long the agent waits for a tool (the API's `SETUP_TOOL_TIMEOUT_KEY`). */
const TOOL_TIMEOUT_FIELD = 'client_tool_timeout_seconds';
/** The ends the provider decided: a normal close. Any other is a connection that failed. */
const PROVIDER_ENDS: ReadonlySet<string> = new Set([
  'agent_hangup',
  'conversation_timeout',
  'escalated',
  'user_hangup',
]);

/** A remote audio track, as the vendor's room hands it over. */
export interface VoiceTrack {
  /** Where the track comes from: `microphone` is the agent's voice. */
  source: string;
  mediaStreamTrack?: MediaStreamTrack;
}

/**
 * What the transport reads of the vendor's LiveKit room: who published which
 * audio track, and the tracks that come and go. Structural on purpose — the
 * SDK's own `Room` satisfies it (the compiler checks it where `getRoom()` is
 * read), and nothing here names a LiveKit type.
 */
export interface VoiceRoom {
  on(
    event: 'trackSubscribed' | 'trackUnsubscribed',
    listener: (track: VoiceTrack) => void
  ): unknown;
  remoteParticipants: ReadonlyMap<
    string,
    { audioTrackPublications: ReadonlyMap<string, { track?: VoiceTrack }> }
  >;
}

/** The agent's speech: its microphone-sourced audio track, once the media is there. */
function voiceOf(track: VoiceTrack): MediaStreamTrack | null {
  const media = track.mediaStreamTrack;
  return track.source === 'microphone' && media?.kind === 'audio' ? media : null;
}

function recordOf(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

/** The vendor's session token, from the credential the API serialised. */
function sessionTokenOf(credential: string): SessionToken {
  let parsed: unknown;
  try {
    parsed = JSON.parse(credential);
  } catch {
    throw new Error('live_credential_unreadable');
  }
  const token = recordOf(parsed);
  const complete = ['session_id', 'transport', 'livekit_url', 'token'].every(
    field => typeof token[field] === 'string' && token[field]
  );
  if (!complete) throw new Error('live_credential_unreadable');
  return parsed as SessionToken;
}

/** The wait the SDK gives a tool handler, from the setup; undefined keeps the SDK's own. */
function toolTimeoutMs(setup: Record<string, unknown>): number | undefined {
  const seconds = setup[TOOL_TIMEOUT_FIELD];
  return typeof seconds === 'number' && Number.isFinite(seconds) && seconds > 0
    ? seconds * 1000
    : undefined;
}

/** A failed start, named the way the session reads it. */
function startFailure(error: unknown): Error {
  const failure = recordOf(error);
  if (failure.code === 'mic_permission_denied') {
    // The controller tells a refused microphone by the browser's own name.
    const denied = new Error('Microphone permission was denied');
    denied.name = 'NotAllowedError';
    return denied;
  }
  return typeof failure.code === 'string'
    ? new Error(`live_fishaudio_${failure.code}`)
    : error instanceof Error
      ? error
      : new Error(String(error));
}

export class FishAudioWebRtcTransport implements LiveTransport {
  readonly audio = FISHAUDIO_WEBRTC_AUDIO;
  private session: AgentSession | null = null;
  private closing: Promise<void> | null = null;
  private events: LiveTransportEvents = {};
  private pending = new Map<string, (result: string) => void>();
  /** What each agent segment already showed: an update is the WHOLE segment so far. */
  private shown = new Map<string, string>();
  /** The texts LIA sent whose echo has not come back yet (`echoKey` form). */
  private sent: string[] = [];
  private activity: ReturnType<typeof setInterval> | null = null;
  private releaseVoice: (() => void) | null = null;
  private generation = 0;

  /**
   * @param roomOf - The room a session joined (the SDK's escape hatch); a seam
   *   so a test hands a room over without building the vendor's whole class.
   */
  constructor(
    private readonly roomOf: (session: AgentSession) => VoiceRoom | undefined = session =>
      session.getRoom()
  ) {}

  get isOpen(): boolean {
    return this.session !== null;
  }

  async connect(options: LiveConnectOptions, events: LiveTransportEvents): Promise<void> {
    this.events = events;
    const generation = ++this.generation;
    const current = () => generation === this.generation;
    const sessionToken = sessionTokenOf(options.credential);
    const { AgentSession: Session } = await import('@fishaudio/agent-client');
    if (!current()) return;
    const clientTools: Record<string, ClientToolHandler> = {};
    for (const name of options.toolNames ?? []) {
      clientTools[name] = (params, { callId }) => this.delegate(name, callId, params);
    }
    let session: AgentSession;
    try {
      session = await Session.start({
        sessionToken,
        clientTools,
        clientToolTimeoutMs: toolTimeoutMs(options.setup),
        // The page keeps its own screen policy.
        wakeLock: false,
        callbacks: this.callbacks(current),
      });
    } catch (error) {
      throw startFailure(error);
    }
    if (!current()) {
      await session.end();
      return;
    }
    // LIA's player, when it takes the voice, is the one audible sink: two would
    // play it twice. A player that takes no stream (a rehearsal's) leaves the
    // vendor's own element audible, as every other managed transport does;
    // muted, the agent's voice would have no sink at all.
    if (events.onRemoteStream) session.setOutputVolume(0);
    this.session = session;
    this.shown.clear();
    this.sent = [];
    // The room is read only when someone takes the voice.
    const room = events.onRemoteStream ? this.roomOf(session) : undefined;
    if (room) {
      const hand = (track: VoiceTrack) => {
        const voice = voiceOf(track);
        if (!current() || !voice) return;
        this.dropVoice();
        this.releaseVoice = events.onRemoteStream?.(new MediaStream([voice])) ?? null;
      };
      room.on('trackSubscribed', hand);
      room.on('trackUnsubscribed', track => {
        if (current() && voiceOf(track)) this.dropVoice();
      });
      // The agent may have published before the SDK handed the session back.
      for (const participant of room.remoteParticipants.values()) {
        for (const publication of participant.audioTrackPublications.values()) {
          if (publication.track) hand(publication.track);
        }
      }
    }
    events.onProviderConversation?.(session.sessionId);
    this.activity = setInterval(() => session.sendUserActivity(), FISHAUDIO_ACTIVITY_INTERVAL_MS);
    events.onReady?.();
  }

  /** The SDK's callbacks, each one silent once this connection is no longer the current one. */
  private callbacks(current: () => boolean): AgentSessionOptions['callbacks'] {
    return {
      onUserTranscript: ({ text, final }) => {
        // An interim hearing replaces the whole utterance: only its final form is words.
        if (!current() || !final || !text) return;
        // A text LIA sent comes back as a user transcript: it is not the person's.
        if (this.takeEcho(text)) return;
        this.events.onTranscript?.('user', text);
      },
      onAgentResponseDelta: ({ segmentId, text }) => {
        if (!current()) return;
        const shown = this.shown.get(segmentId) ?? '';
        // A segment the runtime rewrote (cut short by the person) repeats nothing.
        if (!text.startsWith(shown) || text.length === shown.length) return;
        this.shown.set(segmentId, text);
        this.events.onTranscript?.('assistant', text.slice(shown.length));
      },
      onAgentResponse: ({ segmentId }) => {
        if (!current()) return;
        this.shown.delete(segmentId);
        this.events.onTurnComplete?.('provider_turn_complete');
      },
      onModeChange: mode => {
        if (current()) this.events.onSpeakingChange?.(mode === 'speaking');
      },
      onError: error => {
        if (current()) this.events.onError?.(new Error(`live_fishaudio_${error.code}`));
      },
      onDisconnect: ({ reason }) => {
        if (!current()) return;
        this.session = null;
        this.release();
        this.events.onClosed?.(PROVIDER_ENDS.has(reason) ? 1000 : 1006, reason);
      },
    };
  }

  private delegate(name: string, callId: string, params: Record<string, unknown>): Promise<string> {
    const request = params.request;
    return new Promise(resolve => {
      this.pending.set(callId, resolve);
      void this.events.onDelegation?.([
        {
          id: callId,
          request: typeof request === 'string' ? request : null,
          call: { name, args: params },
        },
      ]);
    });
  }

  sendAudio(_pcm16: ArrayBuffer): void {
    // The SDK publishes the microphone through LiveKit.
  }

  sendText(text: string): void {
    if (!this.session) return;
    this.sent = [...this.sent, echoKey(text)].slice(-SENT_ECHO_LIMIT);
    this.session.sendUserMessage(text, { audio: true });
  }

  /** Whether a final user transcript is the echo of a text LIA sent (consumed once). */
  private takeEcho(text: string): boolean {
    const at = this.sent.indexOf(echoKey(text));
    if (at === -1) return false;
    this.sent = this.sent.filter((_, index) => index !== at);
    return true;
  }

  answerDelegation(
    id: string,
    result: string,
    _delivery: LiveDelivery,
    note: string | null = null
  ): void {
    const resolve = this.pending.get(id);
    if (!resolve) return;
    this.pending.delete(id);
    // The delivery note rides beside the result as a field of one JSON
    // string the mandate names (`tone`).
    resolve(note ? JSON.stringify({ result, tone: note }) : result);
  }

  setInputActive(on: boolean): void {
    void this.session?.setMicMuted(!on).catch(() => {
      this.events.onError?.(new Error('live_fishaudio_microphone'));
    });
  }

  async close(): Promise<void> {
    if (this.closing) return this.closing;
    this.generation += 1;
    this.release();
    const session = this.session;
    if (!session) return;
    const closing = session.end().then(() => {
      if (this.session === session) this.session = null;
    });
    this.closing = closing;
    try {
      await closing;
    } finally {
      if (this.closing === closing) this.closing = null;
    }
  }

  private dropVoice(): void {
    this.releaseVoice?.();
    this.releaseVoice = null;
  }

  /** Everything a connection holds besides the session itself. */
  private release(): void {
    if (this.activity) clearInterval(this.activity);
    this.activity = null;
    this.dropVoice();
    this.shown.clear();
    this.sent = [];
    // A call nobody will answer is released, not left to its timeout.
    for (const resolve of this.pending.values()) resolve('');
    this.pending.clear();
  }
}
