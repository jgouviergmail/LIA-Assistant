/**
 * LiveSessionController — one session, from the mint to the closing card
 * (ADR-299, spec A6 and A7).
 *
 * Owns the transport, the microphone, the player and the delegation bridge;
 * publishes everything the banner and the eyes read into `useLiveStore`; and
 * speaks to the chat through the bindings it is handed (the chat's own
 * `sendMessage` is the door — never a request of this controller's own).
 *
 * A DIRECT session (ADR-300 wave 4) builds no bridge: every function call the
 * provider hands over is a lookup, posted to the API's tool door on the
 * session and answered on the same call id — the phone's own line, in the
 * browser. Its exchanges are voice-only, archived like any other.
 *
 * It is a plain class so the orchestration is tested without React and reads
 * as a sequence of small steps; `useLiveSession` is the thin hook around it.
 *
 * Three facts measured on 2026-09-18 shape it: a used credential cannot
 * reconnect (every reconnection asks the API for a fresh one), a text pushed
 * after a tool call is spoken (a late delegation answer is delivered that
 * way), and the provider announces its disconnection (`goAway`) early enough
 * to reconnect before it.
 *
 * The one-owner-of-the-microphone rule (ADR-258) is enforced by the CALLER,
 * which refuses to start while a meeting records; this controller pauses
 * nothing.
 *
 * A session sleeps (ADR-329) on the silence clock, a page hidden past its
 * grace or the person's button, and wakes on its phrase or the button: the
 * policy is `LiveStandby`'s, this controller lends it the wire — closed for a
 * sleep (nothing of the provider runs or bills), reopened on the wake's
 * credential.
 */
import { parseActivity } from '@/components/eyes/activity';
import { inferToneFromContent, REGISTER_EXPRESSIONS, toneAmplitude } from '@/components/eyes/tone';
import { useEyesSignalsStore } from '@/stores/eyesSignalsStore';
import type { Language } from '@/i18n/settings';
import { getApiErrorCode } from '@/lib/api-error';
import { trainingRefusalCode } from '@/lib/training-refusal';
import { LIVE_GO_AWAY_MARGIN_MS, LIVE_IDLE_COUNTDOWN_MS } from '@/lib/constants';
import type { Message } from '@/types/chat';
import { meterCost, providerSeconds, sharedVideoSeconds } from '@/lib/live/meter';
import { useLiveStore } from '@/stores/liveStore';

import { ActivityClock } from './activity-clock';
import {
  countCameras,
  startCameraCapture,
  type CameraCapture,
  type CameraCaptureOptions,
} from './camera-capture';
import { heardText } from './cue-strip';
import { observeTrainingUsage } from './training-usage';
import { DelegationBridge, type ReadAnswer } from './delegation';
import type { MicCapture, MicCaptureOptions } from './mic-capture';
import { OpeningTimings } from './opening-timings';
import type { PcmPlayerDiagnostics } from './pcm-player';
import {
  LIVE_END_DETAIL_MAX_CHARS,
  closeDecision,
  closeDetail,
  isSessionGone,
  isSessionOpen,
} from './session-machine';
import { LiveCamera } from './session-camera';
import { LiveStandby, type LiveWakeListener, type LiveWakeListenerOptions } from './standby';
import { isAppleMobile } from './support';
import type { LiveTransport } from './transport';
import type { TrainingLiveDestination } from './training-destination';
import type {
  LiveConfigResponse,
  LiveCredential,
  LiveEndResponse,
  LiveDelegation,
  LiveExtendResponse,
  LiveInteractionStatus,
  LiveOfferResponse,
  LiveOutcome,
  LiveSessionMode,
  LiveSessionStart,
  LiveDestinationStart,
  LiveFinality,
  LiveStandbyReason,
  LiveToolCallResponse,
  LiveTranscriptRole,
  LiveTurnResponse,
  LiveVideoInput,
} from './types';
import type { ConversationSelection } from '@/types/conversation';

/** What a delegated turn tells the chat beside the request. */
export interface LiveSpokenMeta {
  live_session_id: string;
  spoken_text: string | null;
}

/** The chat's doors, as the page hands them over. */
export interface LiveChatBindings {
  /** Omitted only while a legacy Main view has not resolved its first discussion. */
  readonly target?: ConversationSelection;
  /** The workspace retains these doors until this session finishes. */
  onStart?: () => void;
  sendMessage: (content: string, meta: LiveSpokenMeta) => Promise<void>;
  /** The chat's own Stop: cancels the running turn (ADR-117). */
  stop: () => Promise<void>;
  appendMessage: (message: Message) => void;
  /** The last answer as the thread holds it once the stream's final state is committed. */
  readAnswer: () => Promise<ReadAnswer>;
}

/** The player's surface, so a test can hand a fake. */
export interface LivePlayer {
  readonly isSpeaking: boolean;
  warmup(): Promise<void>;
  enqueue(pcm16: ArrayBuffer, sampleRate: number): void;
  flush(): void;
  dispose(): void;
  onSpeakingChange(listener: (speaking: boolean) => void): void;
  /** A real generation-complete signal; a transcript's quiet is not audio EOF. */
  finishProduction?(): void;
  attachRemoteStream?(stream: MediaStream): () => void;
  /** Lends the player's running context to a voice another sink plays, for the face. */
  tapStream?(stream: MediaStream): () => void;
  nativeSpeaking?(speaking: boolean): void;
  prepareNativeResponse?(): void;
  onAudibleChange?(listener: (speaking: boolean) => void): void;
  diagnostics?(): PcmPlayerDiagnostics | null;
}

export interface LiveApi {
  get<T>(url: string): Promise<T>;
  post<T>(url: string, body?: unknown, options?: { keepalive?: boolean }): Promise<T>;
}

export interface LiveControllerDeps {
  api: LiveApi;
  createTransport: (provider: string, audioTransport?: 'websocket' | 'webrtc') => LiveTransport;
  createPlayer: (purpose?: 'ordinary' | 'training') => LivePlayer;
  startMic: (options: MicCaptureOptions) => Promise<MicCapture>;
  /** Whether this browser can hold a session — asked before anything is minted. */
  isSupported: () => boolean;
  /**
   * The person's camera, opened only when they turn it on (ADR-299 amendment
   * 2026-12-04); the page's own when not handed.
   */
  startCamera?: (options: CameraCaptureOptions) => Promise<CameraCapture>;
  /** How many cameras the device has: whether « switch camera » is offered. */
  countCameras?: () => Promise<number>;
  chat: LiveChatBindings | null;
  /** The wake word of a sleeping session (ADR-329); null where this browser cannot run it. */
  createWakeListener: (options: LiveWakeListenerOptions) => LiveWakeListener | null;
  /** The language whose phrase wakes a session, or null when none ships. */
  wakeLanguage: () => Language | null;
  /** The ready chime, once a session its phrase woke can hear. */
  chime: () => void;
  /**
   * Resolves once the person's speaking avatar is ready to carry the voice, or
   * has given up, or at its bound: the provider is connected only then, so no
   * reply is spoken by the local player while the face still connects.
   */
  awaitAvatar?: () => Promise<void>;
  /** The clock an opening's stages are measured on (latency lot 0); `Date.now` when not handed. */
  now?: () => number;
}

interface TurnBuffer {
  user: string;
  assistant: string;
  startedAt: number;
  /** The turn handed a request to LIA: its rows belong to the chat turn. */
  delegated: boolean;
}

interface LiveClosing {
  outcome: LiveOutcome;
  error: string | null;
  detail: string | null;
}

interface LiveOpening {
  submitted: boolean;
  closing: LiveClosing | null;
}

const LIVE_TURN_TYPE = 'live_turn';
const LIVE_SUMMARY_TYPE = 'live_session_summary';
/** Leave the browser time to complete a WebSocket handshake before a token's opening deadline. */
const LIVE_CONNECT_MARGIN_MS = 15_000;

/** What `POST /live/sessions/{id}/turns` takes: the two bounded texts and the exchange's span. */
interface TurnBody {
  user_text: string | null;
  assistant_text: string | null;
  started_at: string;
  ended_at: string;
}

/** The exchange as a turn body, or null when nothing was said on either side. */
export function turnBody(turn: TurnBuffer, maxChars: number): TurnBody | null {
  const user_text = turn.user.trim().slice(0, maxChars) || null;
  const assistant_text = turn.assistant.trim().slice(0, maxChars) || null;
  if (!user_text && !assistant_text) return null;
  return {
    user_text,
    assistant_text,
    started_at: new Date(turn.startedAt || Date.now()).toISOString(),
    ended_at: new Date().toISOString(),
  };
}

function freshTurn(): TurnBuffer {
  return { user: '', assistant: '', startedAt: 0, delegated: false };
}

export class LiveSessionController {
  private readonly store = useLiveStore;
  /** The immutable origin captured before the first asynchronous step of a start. */
  private chat: LiveChatBindings | null;
  private nextChat: LiveChatBindings | null;
  private transport: LiveTransport | null = null;
  private player: LivePlayer | null = null;
  /** Output activity is independent of delayed captions and tool progress. */
  private outputSpeaking = false;
  private mic: MicCapture | null = null;
  private pendingCapture: Promise<MicCapture> | null = null;
  private bridge: DelegationBridge | null = null;
  private clock: ActivityClock | null = null;
  private session: LiveDestinationStart | null = null;
  private training: TrainingLiveDestination | null = null;
  private trainingAction: 'pause' | 'stop' = 'stop';
  private openingTask: Promise<void> | null = null;
  private endingTask: Promise<void> | null = null;
  private opening: LiveOpening | null = null;
  /** How long the current session's first opening took, stage by stage (latency lot 0). */
  private openingTimings: OpeningTimings | null = null;
  private config: LiveConfigResponse | null = null;
  private handle: string | null = null;
  /** The provider's own conversation id, when its wire named one (ElevenLabs). */
  private providerConversationId: string | null = null;
  private attempts = 0;
  /**
   * The provider's own word on the last close it caused (`close 1007: …`), kept for the
   * end's detail: a session that reconnected, or failed to, still tells the API's log why.
   */
  private lastProviderClose: string | null = null;
  /** Bumped at every connection; events of an older socket are ignored. */
  private generation = 0;
  private turn: TurnBuffer = freshTurn();
  /** The next caption opens a new line (a turn just completed). */
  private captionBreak = false;
  private timers: Partial<
    Record<'hidden' | 'expiry' | 'extension' | 'goAway' | 'budget', ReturnType<typeof setTimeout>>
  > = {};
  private ending = false;
  private awaitingMicrophone = false;
  private pageIsHidden = false;
  private readonly sleeper: LiveStandby;
  /** The person's camera: its one owner, its state published for the screen. */
  private readonly camera: LiveCamera;
  /** The camera's changes on a track wire, applied one at a time (`attachVideoTrack`). */
  private videoChanges: Promise<void> = Promise.resolve();

  constructor(private readonly deps: LiveControllerDeps) {
    this.chat = deps.chat;
    this.nextChat = deps.chat;
    this.camera = new LiveCamera({
      start: deps.startCamera ?? startCameraCapture,
      countCameras: deps.countCameras ?? countCameras,
      send: jpeg => this.sendVideoFrame(jpeg),
      carriesTrack: () => typeof this.transport?.setVideoTrack === 'function',
      attach: track => this.attachVideoTrack(track),
      publish: view => this.store.getState().setCamera(view),
    });
    this.sleeper = new LiveStandby(
      {
        api: deps.api,
        createWakeListener: deps.createWakeListener,
        wakeLanguage: deps.wakeLanguage,
        chime: deps.chime,
      },
      {
        close: () => this.closeForSleep(),
        conversationId: () => this.providerConversationId,
        forgetConversation: () => {
          this.providerConversationId = null;
        },
        open: (credential, resume) => this.openAfterSleep(credential, resume),
        armExpiry: (expiresAt, extensions) => this.armExpiry(expiresAt, extensions),
        end: (outcome, error) => this.end(outcome, error ?? null),
      }
    );
  }

  // -- public surface --------------------------------------------------------

  /** A view change affects the next session; an open session keeps its original doors. */
  setChat(chat: LiveChatBindings): void {
    this.nextChat = chat;
  }

  /** Open a session: the click that calls this is the user gesture the player needs. */
  async start(mode: LiveSessionMode = 'delegated'): Promise<void> {
    return this.startDestination(mode, null);
  }

  /** The same microphone, player, transport and account slot, with no chat bindings. */
  async startTraining(destination: TrainingLiveDestination): Promise<void> {
    return this.startDestination('direct', destination);
  }

  private startDestination(
    mode: LiveSessionMode,
    training: TrainingLiveDestination | null
  ): Promise<void> {
    const status = this.store.getState().status;
    if (status !== 'idle' && status !== 'ended') return Promise.resolve();
    const task = this.openDestination(mode, training);
    this.openingTask = task;
    return task.finally(() => {
      if (this.openingTask === task) this.openingTask = null;
    });
  }

  private async openDestination(
    mode: LiveSessionMode,
    training: TrainingLiveDestination | null
  ): Promise<void> {
    const status = this.store.getState().status;
    if (status !== 'idle' && status !== 'ended') return;
    const chat = training ? null : this.nextChat;
    if (!chat && !training) return;
    this.chat = chat;
    this.training = training;
    this.trainingAction = 'stop';
    if (!this.deps.isSupported()) {
      // No request leaves: nothing is claimed, minted or counted for a
      // browser that could not open the socket or the microphone anyway.
      this.store.getState().finish('error', 'unsupported_browser');
      return;
    }
    this.ending = false;
    this.turn = freshTurn();
    this.handle = null;
    this.providerConversationId = null;
    this.attempts = 0;
    this.lastProviderClose = null;
    const purpose = training ? 'training' : 'ordinary';
    const player = this.deps.createPlayer(purpose);
    this.player = player;
    const opening: LiveOpening = { submitted: false, closing: null };
    this.opening = opening;
    this.beginOpeningTimings(training);
    let session: LiveDestinationStart;
    try {
      chat?.onStart?.();
      this.store.getState().begin(null, mode, chat?.target, purpose);
      const minted = await this.mint(opening, mode, chat, player);
      if (!minted) return;
      session = minted;
      this.opening = null;
      this.session = minted;
      if (opening.closing) {
        const { outcome, error, detail } = opening.closing;
        await this.finishSession(outcome, error, detail);
        return;
      }
      this.activate(minted, chat, player);
    } catch (error) {
      await this.settleOpeningFailure(opening, training, error);
      return;
    }
    await this.establishInitialConnection(session);
  }

  private async settleOpeningFailure(
    opening: LiveOpening,
    training: TrainingLiveDestination | null,
    error: unknown
  ): Promise<void> {
    if (training && !this.session && opening.submitted) await training.recover();
    if (opening.closing) {
      if (this.opening === opening) this.finishOpening(opening.closing);
      return;
    }
    this.opening = null;
    // A training door refuses in the command envelope (`detail.error_code`), a
    // Live one in its own: read only as the opening's door, the code keeps its
    // words (production 2026-11-20: every refused language start read « could
    // not start »).
    const code = training ? trainingRefusalCode(error) : getApiErrorCode(error);
    if (this.session) await this.finishSession('error', code ?? String(error), null);
    else this.failStart(error, code);
  }

  private async mint(
    opening: LiveOpening,
    mode: LiveSessionMode,
    chat: LiveChatBindings | null,
    player: LivePlayer
  ): Promise<LiveDestinationStart | null> {
    // Side by side (latency lot 2026-12-17): the player's warmup starts inside the
    // click's gesture either way, and the configuration does not wait for it.
    const [, config] = await Promise.all([
      player.warmup(),
      this.deps.api.get<LiveConfigResponse>('/live/config'),
    ]);
    if (opening.closing) return null;
    this.config = config;
    this.store.getState().setExtensionMinutes(config.extension_minutes);
    opening.submitted = true;
    if (this.training) return this.training.open(this.deps.api);
    return this.deps.api.post<LiveSessionStart>('/live/sessions', {
      mode,
      ...chat?.target,
      audio_transport: isAppleMobile() ? 'webrtc' : 'websocket',
    });
  }

  /** A rehearsal closes through its own door: only an ordinary session reports its opening. */
  private beginOpeningTimings(training: TrainingLiveDestination | null): void {
    this.openingTimings = training ? null : new OpeningTimings(this.deps.now);
  }

  private activate(
    session: LiveDestinationStart,
    chat: LiveChatBindings | null,
    player: LivePlayer
  ): void {
    // The API answered the start with the session's credential.
    this.openingTimings?.mark('minted');
    this.store.getState().begin(
      session.session_id,
      session.mode,
      session.purpose === 'training'
        ? undefined
        : {
            conversation_id: session.conversation_id,
            conversation_revision: session.conversation_revision,
          },
      session.purpose === 'training' ? 'training' : 'ordinary'
    );
    this.store.getState().apply('minted');
    this.store.getState().setRates(session.rates, session.session_budget_eur);
    this.store.getState().setVendorBilled(session.capabilities.vendor_billed);
    // Where the API published no camera policy, the screen offers none.
    this.store.getState().setVideo(session.video ?? null);
    this.bindPlayer(player);
    // A direct session delegates nothing: no bridge, the chat's doors unused.
    this.bridge = session.mode === 'direct' || !chat ? null : this.buildBridge(session, chat);
    this.transport = this.deps.createTransport(session.provider, session.audio_transport);
    if (this.transport.audio.ownership === 'managed' && !player.attachRemoteStream) {
      player.dispose();
      this.player = null;
    }
  }

  /** Prepare the provider's audio, then open its first credentialed connection. */
  private async establishInitialConnection(session: LiveDestinationStart): Promise<void> {
    const transport = this.transport;
    if (!transport) return;
    // The face connects while the microphone is asked for; the provider is
    // connected once both are there, so the first reply is the face's.
    const avatar = this.training
      ? Promise.resolve()
      : (this.deps.awaitAvatar?.() ?? Promise.resolve());
    // The microphone BEFORE the connection: a native transport carries the
    // track in its offer, and a refused microphone must open no socket.
    if (transport.audio.ownership !== 'managed' && !(await this.openMicrophoneAfterPrompt())) {
      return;
    }
    await avatar;
    this.openingTimings?.mark('media');
    if (this.ownsSession(session)) await this.openInitialSocket(session, transport);
  }

  private ownsSession(session: LiveDestinationStart): boolean {
    return this.session === session && !this.ending;
  }

  private async openInitialSocket(
    session: LiveDestinationStart,
    transport: LiveTransport
  ): Promise<void> {
    try {
      this.awaitingMicrophone = transport.audio.ownership === 'managed';
      const credential = await this.firstCredential(session);
      if (!this.ownsSession(session)) return;
      await this.connect(credential);
      if (this.ownsSession(session)) this.armExpiry(session.expires_at, 0);
    } catch (error) {
      if (!this.ownsSession(session)) return;
      // Minted and claimed server-side: close the books, name the reason.
      const denied =
        error instanceof Error &&
        (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError');
      await this.end(denied ? 'mic_denied' : 'error', getApiErrorCode(error) ?? String(error));
    } finally {
      if (this.session === session) this.awaitingMicrophone = false;
    }
  }

  /**
   * Prolong the session on the person's explicit word (unlimited, each
   * explicit). Resolves false when the API refused — the session then ends at
   * its cap as planned.
   */
  async extend(): Promise<boolean> {
    if (this.training) return false;
    const session = this.session;
    if (!session || this.ending) return false;
    this.store.getState().offerExtension(false);
    let extended: LiveExtendResponse;
    try {
      extended = await this.deps.api.post<LiveExtendResponse>(
        `/live/sessions/${session.session_id}/extend`,
        {}
      );
    } catch (error) {
      if (isSessionGone(error)) void this.end('superseded');
      return false;
    }
    if (this.store.getState().status === 'standby') {
      // Asleep the cap does not run: it is kept for the wake, and a wake it
      // refused runs now.
      this.store.getState().setExpiry(Date.parse(extended.expires_at), extended.extensions);
      await this.sleeper.extended(session.session_id);
      return true;
    }
    this.armExpiry(extended.expires_at, extended.extensions);
    // Measured 2026-09-19: the provider closes an open connection at its
    // credential's expiry — the fresh credential is ridden at once, on the
    // resumption handle, rather than waiting for the cut.
    if (extended.credential) await this.reconnect(extended.credential);
    return true;
  }

  /** The person let the dialog go: the session ends at its cap. */
  declineExtension(): void {
    this.store.getState().offerExtension(false);
  }

  /** Put the session to sleep (ADR-329): nothing of the provider runs or bills until a wake. */
  async standby(reason: LiveStandbyReason = 'manual'): Promise<void> {
    const session = this.session;
    if (!session || this.ending) return;
    if (this.training) {
      this.trainingAction = 'pause';
      await this.end(reason === 'hidden' ? 'hidden' : reason === 'idle' ? 'idle_timeout' : 'ended');
      return;
    }
    await this.sleeper.enter(session.session_id, reason);
  }

  /** Wake a sleeping session on the person's word (its phrase wakes it by itself). */
  async wake(): Promise<void> {
    if (this.training) return;
    const session = this.session;
    if (!session || this.ending || this.store.getState().status !== 'standby') return;
    // Resume during the button's gesture, before the credential/network await.
    try {
      await this.player?.warmup();
    } catch {
      await this.end('error', null, 'live_audio_resume_failed');
      return;
    }
    await this.sleeper.wake(session.session_id, 'manual');
  }

  /**
   * End the session: close the wire, the microphone and the player, archive
   * the turn, close the books. `error` is the coded reason the store shows
   * (`live.error.*`); `detail` is the technical word — a provider's close
   * code and reason — LOGGED by the API and never shown, because an outcome
   * alone (« provider_closed ») left a session that died in five seconds
   * unexplained (measured 2026-09-19).
   */
  end(
    outcome: LiveOutcome = 'ended',
    error: string | null = null,
    detail: string | null = null
  ): Promise<void> {
    if (this.endingTask) return this.endingTask;
    const task = this.finishSession(outcome, error, detail);
    this.endingTask = task;
    return task.finally(() => {
      if (this.endingTask === task) this.endingTask = null;
    });
  }

  private async finishSession(
    outcome: LiveOutcome,
    error: string | null,
    detail: string | null
  ): Promise<void> {
    if (this.ending) return;
    const session = this.session;
    if (!session) {
      this.cancelOpening({ outcome, error, detail });
      if (this.training) await this.openingTask;
      return;
    }
    this.ending = true;
    this.store.getState().apply('end');
    let audioDiagnostics: PcmPlayerDiagnostics | null;
    try {
      audioDiagnostics = await this.closeMedia();
    } catch (failure) {
      this.training?.closeUnconfirmed(failure);
      this.ending = false;
      return;
    }
    await this.archiveTurn();
    // A session that resumed after a close the provider caused still says that close.
    await this.closeBooks(
      session,
      outcome,
      detail ?? error ?? this.lastProviderClose,
      audioDiagnostics
    );
    this.store.getState().finish(outcome, error, detail);
    this.release();
  }

  private async closeMedia(): Promise<PcmPlayerDiagnostics | null> {
    this.camera.stop();
    this.clearTimers();
    this.sleeper.dispose();
    this.clock?.stop();
    this.generation += 1;
    this.mic?.mute(true);
    this.player?.flush();
    const stopped = await Promise.allSettled([
      this.mic?.stop(),
      this.transport?.close(),
      this.training
        ? this.pendingCapture?.then(
            capture => capture.stop(),
            () => undefined
          )
        : undefined,
    ]);
    if (this.training && stopped.some(result => result.status === 'rejected')) {
      throw new Error('training_live_close_unconfirmed');
    }
    const audioDiagnostics = this.player?.diagnostics?.() ?? null;
    this.player?.dispose();
    this.setSpeaking(false);
    return audioDiagnostics;
  }

  /**
   * The API says a session's books closed — the person ended it from another tab or
   * device (one voice session at a time, owner rule 2026-12-16). When it is THIS page's
   * session, its provider connection is cut at once: a vendor billing by the minute
   * would otherwise run until this page's next request to the API.
   */
  endedElsewhere(sessionId: string): void {
    const session = this.session;
    if (!session || session.session_id !== sessionId || this.ending) return;
    void this.end('superseded');
  }

  /** Stop the delegated turn through the session's own discussion, then close. */
  async stopAll(): Promise<void> {
    await Promise.all([this.chat?.stop(), this.end('ended')]);
  }

  toggleMute(): void {
    // Asleep the session holds no microphone of its own to mute.
    if (this.store.getState().status === 'standby') return;
    this.setMuted(!this.store.getState().muted);
  }

  /**
   * The person's camera, on or off (ADR-299 amendment 2026-12-04): turned on only
   * on a live session whose policy the API published — a model that sees, under a
   * tariff that prices its images. A refusal is published, never thrown.
   */
  async toggleCamera(): Promise<void> {
    if (this.camera.status !== 'off') {
      this.camera.stop();
      return;
    }
    // The policy the OPEN connection honours: a track wire that negotiated no video has none.
    const { video: policy, status } = this.store.getState();
    if (!policy || status !== 'live') return;
    await this.camera.turnOn(policy);
  }

  /** The device's other camera (front, back). */
  async switchCamera(): Promise<void> {
    const policy = this.store.getState().video;
    if (policy) await this.camera.switchFacing(policy);
  }

  /**
   * The camera's track onto the session's connection, or off it (null), one change at a
   * time: a turn-off landing while a turn-on is in flight is applied after it, so the
   * connection never keeps a camera the person turned off (ADR-299 amendment
   * 2026-12-18). Its minutes count from the change the wire carried to the change that
   * took it back; the model is told each one in the published words.
   */
  private attachVideoTrack(track: MediaStreamTrack | null): Promise<void> {
    const change = this.videoChanges.then(async () => {
      const transport = this.transport;
      if (track === null) {
        this.store.getState().stopVideoShare(Date.now());
        await transport?.setVideoTrack?.(null, this.cameraLine('camera_stopped'));
        return;
      }
      if (!transport?.setVideoTrack || this.store.getState().status !== 'live') {
        throw new Error('live_video_unavailable');
      }
      await transport.setVideoTrack(track, this.cameraLine('camera_shared'));
      this.store.getState().startVideoShare(Date.now());
    });
    // The queue outlives a refused change; the caller hears the refusal.
    this.videoChanges = change.catch(() => undefined);
    return change;
  }

  /** A camera notice of the published config, or nothing to say (an older server). */
  private cameraLine(key: 'camera_shared' | 'camera_stopped'): string | null {
    return this.config?.camera_lines?.[key] ?? null;
  }

  /** The camera policy THIS connection honours: a track wire that negotiated no video offers none. */
  private videoPolicyFor(transport: LiveTransport): LiveVideoInput | null {
    const policy = this.session?.video ?? null;
    if (policy && transport.setVideoTrack && !transport.videoTrackReady) return null;
    return policy;
  }

  /** An image reaches the provider only while the session is live: never into a reconnection. */
  private sendVideoFrame(jpeg: ArrayBuffer): void {
    const policy = this.session?.video ?? null;
    if (!policy || this.store.getState().status !== 'live') return;
    this.transport?.sendVideoFrame?.(jpeg, policy.resolution);
  }

  /** The page went hidden (or came back): a hidden page past the grace puts the session to sleep. */
  pageHidden(hidden: boolean): void {
    this.pageIsHidden = hidden;
    // A camera nobody looks at is a camera nobody should have on: off at once,
    // the person turns it on again when they come back. One still OPENING is let
    // land: the system's permission sheet can hide the page meanwhile (measured
    // for the microphone on iOS, below), and a page that stays hidden puts the
    // session — its camera with it — to sleep past the grace.
    if (hidden && this.camera.status === 'on') this.camera.stop();
    this.clearTimer('hidden');
    this.sleeper.pageHidden(hidden);
    // iOS may mark the page hidden while its system microphone permission
    // sheet is open. The grace starts after that sheet has returned a stream.
    if (!hidden || !this.config || this.awaitingMicrophone) return;
    this.timers.hidden = setTimeout(
      () => this.onHiddenPastGrace(),
      this.config.hidden_grace_seconds * 1000
    );
  }

  /** A live session sleeps; one still connecting ends (nothing to keep yet); one asleep stays. */
  private onHiddenPastGrace(): void {
    const status = this.store.getState().status;
    if (status === 'live') void this.standby('hidden');
    else if (status === 'connecting' || status === 'reconnecting') void this.end('hidden');
  }

  // -- standby wire -----------------------------------------------------------

  /**
   * The standby's wire, closed: the clocks stopped, the socket and the
   * microphone released, the queued voice dropped, the turn archived (a
   * DIRECT session's words reach the record before the standby drains it).
   * The player is kept for the wake. False when the session went away meanwhile.
   */
  private async closeForSleep(): Promise<boolean> {
    const session = this.session;
    // Asleep nothing is sent, nothing billed: the camera goes with the socket.
    this.camera.stop();
    this.clearTimers();
    this.clock?.stop();
    this.clock = null;
    // A late event of the closed socket reaches nothing.
    this.generation += 1;
    this.captionBreak = true;
    this.store.getState().offerExtension(false);
    await this.transport?.close().catch(() => undefined);
    await this.mic?.stop().catch(() => undefined);
    this.mic = null;
    this.player?.flush();
    this.setSpeaking(false);
    await this.archiveTurn();
    return !this.ending && this.session === session;
  }

  /** The standby's wire, reopened on a wake's credential: the microphone, then the connection. */
  private async openAfterSleep(credential: LiveCredential, resume: boolean): Promise<boolean> {
    const transport = this.transport;
    if (!transport || this.ending) return false;
    const managed = transport.audio.ownership === 'managed';
    if (!this.mic && !managed && !(await this.openMicrophoneAfterPrompt())) return false;
    if (!resume) this.handle = null;
    this.attempts = 0;
    this.awaitingMicrophone = managed;
    try {
      // A wake word also resumes the already gesture-unlocked contexts.
      await this.player?.warmup();
      // The face reconnects at the wake too: it is ready before the voice.
      await this.deps.awaitAvatar?.();
      if (this.ending) return false;
      await this.connect(credential);
    } finally {
      this.awaitingMicrophone = false;
    }
    return !this.ending;
  }

  // -- start ------------------------------------------------------------------

  private cancelOpening(closing: LiveClosing): void {
    const opening = this.opening;
    if (!opening || opening.closing) return;
    opening.closing = closing;
    this.store.getState().apply('end');
    this.player?.dispose();
    this.player = null;
    // A submitted mint must be settled: the response can acknowledge a claim
    // that the client still owns even after its view has closed.
    if (!opening.submitted) this.finishOpening(closing);
  }

  private finishOpening({ outcome, error, detail }: LiveClosing): void {
    this.opening = null;
    this.release();
    this.store.getState().finish(outcome, error, detail);
  }

  private failStart(error: unknown, code: string | undefined): void {
    const message = error instanceof Error ? error.message : String(error);
    this.store.getState().finish('error', code ?? message);
    this.generation += 1;
    void this.transport?.close().catch(() => undefined);
    this.player?.dispose();
    this.release();
  }

  /**
   * The page is going away (`pagehide`): no unmount effect runs there, and a
   * session left open on the server would refuse the person's next start (one
   * voice session at a time, ADR-301 amendment 2026-12-16) until its cap. Its
   * end leaves on a request that outlives the page; the turn in progress is not
   * archived, and a rehearsal closes through its own door.
   */
  leavePage(): void {
    const session = this.session;
    if (!session || this.ending || session.purpose === 'training') return;
    this.ending = true;
    void this.deps.api
      .post(
        `/live/sessions/${session.session_id}/end`,
        {
          outcome: 'ended',
          detail: 'page_closed',
          provider_conversation_id: this.providerConversationId,
        },
        { keepalive: true }
      )
      .catch(() => undefined);
  }

  /** A system permission sheet is part of opening the mic, not a hidden live session. */
  private async openMicrophoneAfterPrompt(): Promise<boolean> {
    const session = this.session;
    const transport = this.transport;
    if (!session || !transport) return false;
    const ownsCapture = () => this.ownsSession(session) && this.transport === transport;
    const audio = transport.audio;
    let capture: MicCapture | null = null;
    this.awaitingMicrophone = true;
    try {
      this.pendingCapture = this.deps.startMic({
        sampleRate: audio.inputRate,
        chunkSamples: Math.round((audio.inputRate * audio.chunkMs) / 1000),
        pcm: audio.ownership === 'pcm',
        onChunk: pcm => {
          if (capture && this.mic === capture && ownsCapture()) transport.sendAudio(pcm);
        },
      });
      capture = await this.pendingCapture;
    } catch (error) {
      if (ownsCapture()) {
        const detail = error instanceof Error ? `${error.name}: ${error.message}` : String(error);
        const denied =
          error instanceof Error &&
          (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError');
        await this.end(denied ? 'mic_denied' : 'error', null, detail);
      }
      return false;
    } finally {
      this.pendingCapture = null;
      if (this.session === session) this.awaitingMicrophone = false;
    }
    if (!ownsCapture()) {
      await capture.stop().catch(() => undefined);
      return false;
    }
    this.mic = capture;
    if (this.pageIsHidden) this.pageHidden(true);
    return true;
  }

  /** Refresh a credential whose opening window was spent on the permission sheet. */
  private async firstCredential(session: LiveDestinationStart): Promise<LiveCredential> {
    if (Date.now() + LIVE_CONNECT_MARGIN_MS < Date.parse(session.connect_deadline_at)) {
      return session;
    }
    if (this.training) throw new Error('training_live_connection_spent');
    return this.deps.api.post<LiveCredential>(
      `/live/sessions/${session.session_id}/credential`,
      {}
    );
  }

  private bindPlayer(player: LivePlayer): void {
    player.onSpeakingChange(speaking => {
      if (!speaking && this.player === player) this.training?.playbackDrained();
      if (this.player === player && !this.ending) this.setSpeaking(speaking);
    });
    player.onAudibleChange?.(audible => {
      if (audible && this.player === player && !this.ending) {
        this.training?.audio();
        this.training?.played();
      }
    });
  }

  /** The provider's voice started or stopped — from the player or a native transport. */
  private setSpeaking(speaking: boolean): void {
    const wasSpeaking = this.outputSpeaking;
    this.outputSpeaking = speaking;
    if (speaking) {
      this.clock?.hold('speaking');
    } else {
      this.clock?.release('speaking');
    }
    // An idle output callback must not erase the person's current recording.
    if (speaking || wasSpeaking) {
      this.setVoiceState(this.store.getState().delegating ? 'processing' : 'idle');
    }
  }

  /** Audible speech owns the face until output stops, even if a caption arrives late. */
  private setVoiceState(state: 'idle' | 'recording' | 'processing'): void {
    this.store.getState().setVoiceState(this.outputSpeaking ? 'speaking' : state);
  }

  private buildBridge(session: LiveDestinationStart, chat: LiveChatBindings): DelegationBridge {
    return new DelegationBridge({
      send: (request, spokenText) =>
        chat.sendMessage(request, {
          live_session_id: session.session_id,
          spoken_text: spokenText,
        }),
      stop: chat.stop,
      readAnswer: chat.readAnswer,
      lines: {
        timed_out: this.config?.delegation_lines.timed_out ?? '',
        result_cut: this.config?.delegation_lines.result_cut ?? '',
        superseded: this.config?.delegation_lines.superseded ?? '',
        empty_request: this.config?.delegation_lines.empty_request ?? '',
        failed: this.config?.delegation_lines.failed,
      },
      superseded: id => {
        // Closed towards the voice without a word: the newer request answers.
        if (this.transport?.isOpen) {
          this.transport.answerDelegation(
            id,
            this.config?.delegation_lines.superseded ?? '',
            'silent'
          );
        }
      },
      toneLines: this.config?.tone_lines ?? {},
      timeoutMs: session.delegation_timeout_seconds * 1000,
      resultMaxTokens: session.delegation_result_max_tokens,
      delivery: session.preferences.result_delivery === 'when_idle' ? 'when_idle' : 'now',
      late: result => {
        if (this.transport?.isOpen) this.transport.sendText(result);
      },
      idle: () => {
        // A turn that outlived its wait ends here, long after the tool
        // response went out: the banner must stop saying LIA is working.
        const state = this.store.getState();
        state.setDelegating(false);
        if (state.voiceState === 'processing') this.setVoiceState('idle');
        this.clock?.release('delegating');
      },
    });
  }

  private setMuted(muted: boolean): void {
    this.mic?.mute(muted);
    // The provider is told its own way (activity markers, a stream end).
    this.transport?.setInputActive(!muted);
    this.store.getState().setMuted(muted);
  }

  // -- connection -------------------------------------------------------------

  private async connect(credential: LiveCredential): Promise<void> {
    const transport = this.transport;
    if (!transport) return;
    const session = this.session;
    if (!session) return;
    const generation = ++this.generation;
    const fresh = (): boolean => generation === this.generation && !this.ending;
    let openingSent = false;
    await transport.connect(
      {
        credential: credential.credential,
        setup: credential.setup,
        toolNames: session.tool_names,
        resumptionHandle: this.handle,
        capabilities: session.capabilities,
        microphone: transport.audio.ownership === 'native' ? (this.mic?.stream ?? null) : null,
        // A track wire negotiates the camera now, for the person to share it later,
        // and holds the track to the published pace and edge.
        video: session.video ?? null,
        // An offer connection: the SDP is exchanged by the API on the person's
        // key, once per credential (the nonce is consumed server-side).
        exchangeOffer:
          credential.connection === 'offer'
            ? (nonce, sdp) =>
                this.deps.api
                  .post<LiveOfferResponse>(
                    session.purpose === 'training'
                      ? `/training/live/${session.session_id}/offer`
                      : `/live/sessions/${session.session_id}/offer`,
                    { credential: nonce, sdp }
                  )
                  .then(answer => answer.sdp)
            : undefined,
      },
      {
        onReady: () => {
          if (!fresh()) return;
          // What the provider's answer accepted: no camera control where it took none.
          this.store.getState().setVideo(this.videoPolicyFor(transport));
          this.openingTimings?.mark('connected');
          this.attempts = 0;
          this.store.getState().apply('setup_complete');
          this.store.getState().setTimeLeft(null);
          this.store.getState().markLive(Date.now());
          this.startClock();
          this.startBudgetClock();
          this.training?.ready();
          if (session.purpose === 'training' && session.opening_text && !openingSent) {
            openingSent = true;
            transport.sendText(session.opening_text);
          }
        },
        onUsage: report => {
          if (!fresh()) return;
          this.store.getState().reportUsage(report);
          this.checkBudget();
        },
        onAudio: pcm => {
          if (!fresh()) return;
          this.training?.audio();
          this.player?.enqueue(pcm, transport.audio.outputRate);
        },
        ...(this.player?.attachRemoteStream
          ? {
              onRemoteStream: (stream: MediaStream) =>
                fresh() ? (this.player?.attachRemoteStream?.(stream) ?? (() => {})) : () => {},
            }
          : {}),
        onSpeakingChange: speaking => {
          if (!fresh()) return;
          if (this.player?.nativeSpeaking) this.player.nativeSpeaking(speaking);
          else this.setSpeaking(speaking);
        },
        onInteractionStatus: status => {
          if (fresh()) this.onInteractionStatus(status);
        },
        onTranscript: (role, text) => {
          if (fresh()) this.onTranscript(role, text);
        },
        onTurnComplete: finality => {
          if (fresh()) this.onTurnComplete(finality);
        },
        onGenerationComplete: () => {
          if (fresh()) this.player?.finishProduction?.();
        },
        onInterrupted: () => {
          if (!fresh()) return;
          this.training?.interrupt();
          this.player?.flush();
          this.setSpeaking(false);
          this.setVoiceState('recording');
        },
        onDelegation: delegations => (fresh() ? this.onDelegation(delegations) : undefined),
        onDelegationCancelled: ids => {
          if (fresh()) this.bridge?.cancel(ids);
        },
        onResumption: handle => {
          // A stale socket's late update would point the next reconnection at
          // an older point of the conversation.
          if (fresh() && !this.training) this.handle = handle;
        },
        onProviderConversation: conversationId => {
          if (fresh()) this.providerConversationId = conversationId;
        },
        onGoAway: timeLeftMs => {
          if (fresh()) this.onGoAway(timeLeftMs);
        },
        onClosed: (code, reason) => {
          if (fresh()) this.onClosed(code, reason);
        },
        onError: () => undefined,
      }
    );
  }

  private onGoAway(timeLeftMs: number): void {
    this.store.getState().setTimeLeft(timeLeftMs);
    this.clearTimer('goAway');
    this.timers.goAway = setTimeout(
      () => (this.training ? this.endTrainingByProvider() : void this.reconnect()),
      Math.max(0, timeLeftMs - LIVE_GO_AWAY_MARGIN_MS)
    );
  }

  /**
   * A connection the PROVIDER closed is not the person's decision to finish:
   * the rehearsal pauses and stays resumable, where only their Stop ends it.
   * Measured in production 2026-11-18: an agent that never joined its room
   * closed the connection after fifteen seconds, and each exercise was FINISHED
   * before its first word.
   */
  private endTrainingByProvider(): void {
    this.trainingAction = 'pause';
    void this.end('provider_closed');
  }

  private onClosed(code: number, reason = ''): void {
    if (this.training) {
      this.endTrainingByProvider();
      return;
    }
    const decision = closeDecision(code, this.handle, this.attempts);
    if (decision !== 'reconnect') {
      void this.end(decision, null, closeDetail(code, reason));
      return;
    }
    this.lastProviderClose = closeDetail(code, reason);
    // An image may be what the provider refused: the resumed connection gets none, or
    // every image closes it again (production 2026-12-04, eleven reconnections in forty
    // seconds). The person turns the camera on again once the session is back.
    this.camera.interrupt();
    void this.reconnect();
  }

  /** Reopen the connection on the resumption handle, with a credential minted for it or a fresh one. */
  private async reconnect(minted?: LiveCredential): Promise<void> {
    if (this.training) return;
    const session = this.session;
    if (!session || this.ending) return;
    this.attempts += 1;
    this.store.getState().apply('socket_closed');
    this.generation += 1;
    if (this.transport?.audio.ownership === 'managed') {
      await this.transport.close().catch(() => undefined);
      // SDK-only output has no local tail; the old wire's callbacks are stale.
      if (!this.player) this.setSpeaking(false);
    } else {
      void this.transport?.close().catch(() => undefined);
    }
    try {
      const credential =
        minted ??
        (await this.deps.api.post<LiveCredential>(
          `/live/sessions/${session.session_id}/credential`,
          {}
        ));
      await this.connect(credential);
    } catch {
      const decision = closeDecision(1006, this.handle, this.attempts);
      if (decision === 'reconnect') void this.reconnect();
      else
        void this.end(
          decision,
          null,
          this.lastProviderClose
            ? `reconnect failed after ${this.lastProviderClose}`
            : 'reconnect failed'
        );
    }
  }

  // -- turns ------------------------------------------------------------------

  private onTranscript(role: LiveTranscriptRole, text: string): void {
    if (this.training) {
      this.training.transcript(role, text);
      this.clock?.touch();
      return;
    }
    if (!this.turn.startedAt) this.turn.startedAt = Date.now();
    if (role === 'user') {
      this.player?.prepareNativeResponse?.();
      this.turn.user += text;
      if (!this.store.getState().delegating) this.setVoiceState('recording');
    } else {
      this.turn.assistant += text;
    }
    this.store.getState().pushCaption(role, text, this.captionBreak, this.shownAs(role));
    this.captionBreak = false;
    // Words either way are activity (LIA's speech is also a hold while it plays).
    this.clock?.touch();
  }

  /**
   * What a line of this role shows: on a `cues` session, the voice's words
   * without the tags its engine performed and never spoke (ADR-373); otherwise
   * what was transcribed — a bracket there is words.
   */
  private shownAs(role: LiveTranscriptRole): ((heard: string) => string) | undefined {
    return role === 'assistant' && this.session?.expression === 'cues' ? heardText : undefined;
  }

  private onTurnComplete(finality: LiveFinality = 'provider_turn_complete'): void {
    this.captionBreak = true;
    if (this.training) {
      this.training.turn(finality);
      this.turn = freshTurn();
      this.settleVoiceState();
      return;
    }
    // A model that reports its idle status speaks several utterances per
    // task: only its IDLE ends the exchange (Extended Thinking, documented).
    if (this.session?.capabilities.reports_idle) return;
    void this.archiveTurn();
    this.settleVoiceState();
  }

  private onInteractionStatus(status: LiveInteractionStatus): void {
    if (status === 'in_progress') {
      const state = this.store.getState();
      if (state.voiceState === 'idle' || state.voiceState === 'recording') {
        this.setVoiceState('processing');
      }
      this.clock?.hold('provider');
      return;
    }
    this.clock?.release('provider');
    if (!this.training && this.session?.capabilities.reports_idle) void this.archiveTurn();
    this.settleVoiceState();
  }

  /** Nothing is being said or done: the face rests. */
  private settleVoiceState(): void {
    if (!this.outputSpeaking && !this.player?.isSpeaking && !this.store.getState().delegating) {
      this.setVoiceState('idle');
    }
  }

  private async onDelegation(delegations: LiveDelegation[]): Promise<void> {
    if (this.training) {
      await this.end('error', 'training_live_tool_refused');
      return;
    }
    if (this.session?.mode === 'direct') return this.onLookups(delegations);
    const bridge = this.bridge;
    if (!bridge) return;
    for (const delegation of delegations) {
      this.turn.delegated = true;
      const spoken = this.turn.user.trim() || null;
      this.store.getState().setDelegating(true);
      this.setVoiceState('processing');
      this.clock?.hold('delegating');
      const result = await bridge.handle(delegation, spoken);
      this.store.getState().setDelegating(bridge.busy);
      if (!bridge.busy) this.clock?.release('delegating');
      if (result && this.transport?.isOpen) {
        this.transport.answerDelegation(result.id, result.result, result.delivery, result.note);
      }
    }
  }

  /**
   * A DIRECT session's function calls: each one a lookup the API runs on the
   * session (`POST /live/sessions/{id}/tools`), its text — a result or the
   * refusal the voice says — answered on the same call id, spoken at once.
   * The turn stays voice-only: nothing reaches the chat, the exchange is
   * archived like any other. A door that cannot be reached is answered with
   * the browser-held line; a session the API no longer holds closes this tab.
   */
  private async onLookups(delegations: LiveDelegation[]): Promise<void> {
    const session = this.session;
    if (!session) return;
    for (const delegation of delegations) {
      if (!delegation.call) continue;
      this.store.getState().setDelegating(true);
      this.setVoiceState('processing');
      this.clock?.hold('delegating');
      const text = await this.runLookup(session, delegation.call.name, delegation.call.args);
      this.store.getState().setDelegating(false);
      this.clock?.release('delegating');
      if (text === null) return;
      if (this.transport?.isOpen) this.transport.answerDelegation(delegation.id, text, 'now');
    }
  }

  /** The tool door's text, the browser-held line on a failure, null once the session is gone. */
  private async runLookup(
    session: LiveDestinationStart,
    name: string,
    args: Record<string, unknown>
  ): Promise<string | null> {
    try {
      const endpoint = `/live/sessions/${session.session_id}/tools`;
      const answer = await this.deps.api.post<LiveToolCallResponse>(endpoint, {
        name,
        arguments: args,
      });
      if (this.session?.session_id !== session.session_id || this.ending) return null;
      const activity = parseActivity(answer.activity, { method: 'POST', endpoint });
      if (activity) this.store.getState().recordActivity(activity);
      return answer.text;
    } catch (error) {
      if (isSessionGone(error) && !this.ending) {
        void this.end('superseded');
        return null;
      }
      return this.config?.direct_lines.lookup_failed ?? '';
    }
  }

  /**
   * A voice-only exchange becomes two visible rows, at once; a delegated one
   * nothing. A DIRECT session posts its exchanges to the same door, which
   * KEEPS them in the record (no row, no id back) until the end, when they
   * become the person's own turn (ADR-301): the captions stay in the banner
   * meanwhile.
   */
  private async archiveTurn(): Promise<void> {
    const session = this.session;
    const turn = this.turn;
    this.turn = freshTurn();
    if (this.training || session?.purpose === 'training') return;
    if (!session || turn.delegated) return;
    const body = turnBody(turn, session.turn_text_max_chars);
    if (!body) return;
    // The server hears the turn as transcribed (it removes and counts the tags);
    // what the chat shows at once is what the archive will hold.
    const shown =
      body.assistant_text && session.expression === 'cues'
        ? { ...body, assistant_text: heardText(body.assistant_text) || null }
        : body;
    if (shown.assistant_text) {
      const tone = inferToneFromContent({
        content: shown.assistant_text,
        isError: false,
        hasArtifacts: false,
      });
      useEyesSignalsStore
        .getState()
        .setReaction(REGISTER_EXPRESSIONS[tone.register], toneAmplitude(tone), tone.accent);
    }
    try {
      const ids = await this.deps.api.post<LiveTurnResponse>(
        `/live/sessions/${session.session_id}/turns`,
        body
      );
      this.appendArchived(session, shown, ids);
    } catch (error) {
      // The record is gone: a newer session of this account superseded this
      // one (or the cap and its grace passed). This tab must not keep talking
      // as if it were the session — close it, named.
      if (isSessionGone(error) && !this.ending) {
        void this.end('superseded');
        return;
      }
      // Otherwise the provider keeps the exchange in its own context; the
      // thread misses a row the next reload cannot recover. Nothing else to do.
    }
  }

  /** The archived rows join the thread at once, each under the id the server gave it. */
  private appendArchived(session: LiveSessionStart, body: TurnBody, ids: LiveTurnResponse): void {
    const at = new Date();
    if (body.user_text && ids.user_message_id) {
      this.chat?.appendMessage(this.row(ids.user_message_id, 'user', body.user_text, at, session));
    }
    if (body.assistant_text && ids.assistant_message_id) {
      this.chat?.appendMessage(
        this.row(ids.assistant_message_id, 'assistant', body.assistant_text, at, session)
      );
    }
  }

  private row(
    id: string,
    role: LiveTranscriptRole,
    content: string,
    at: Date,
    session: LiveSessionStart
  ): Message {
    return {
      id,
      role,
      content,
      timestamp: at,
      metadata: {
        type: LIVE_TURN_TYPE,
        live_session_id: session.session_id,
        run_id: session.run_id,
      },
    };
  }

  // -- end --------------------------------------------------------------------

  private async closeBooks(
    session: LiveDestinationStart,
    outcome: LiveOutcome,
    detail: string | null,
    audioDiagnostics: PcmPlayerDiagnostics | null
  ): Promise<void> {
    if (this.training) {
      await this.training.close(
        this.trainingAction,
        observeTrainingUsage(this.store.getState(), this.providerConversationId)
      );
      return;
    }
    try {
      // The figures of the card are the server's (exact, ADR-185): the
      // client only says how the session ended — and why, in technical words.
      const opening = this.openingTimings?.report() ?? null;
      const summary = await this.deps.api.post<LiveEndResponse>(
        `/live/sessions/${session.session_id}/end`,
        {
          outcome,
          detail: detail ? detail.slice(0, LIVE_END_DETAIL_MAX_CHARS) : null,
          ...(audioDiagnostics ? { audio_diagnostics: audioDiagnostics } : {}),
          provider_conversation_id: this.providerConversationId,
          ...(opening ? { opening } : {}),
        }
      );
      if (summary.summary_message_id) {
        this.chat?.appendMessage(this.summaryRow(session, outcome, summary));
      }
      // The vendor's own bill, on the person's key: shown once, recorded nowhere.
      if (summary.vendor_bill) this.store.getState().setVendorBill(summary.vendor_bill);
    } catch {
      // The record may be gone (a session past its cap and grace): the books
      // are closed server-side by expiry, and the store still names the outcome.
    }
  }

  private summaryRow(
    session: LiveDestinationStart,
    outcome: LiveOutcome,
    summary: LiveEndResponse
  ): Message {
    const usage = summary.usage;
    return {
      id: summary.summary_message_id ?? `live-summary-${session.session_id}`,
      role: 'assistant',
      content: '',
      timestamp: new Date(),
      ...(usage
        ? {
            tokensIn: usage.tokens_in,
            tokensOut: usage.tokens_out,
            tokensCache: usage.tokens_cache,
            costEur: usage.cost_eur,
            googleApiRequests: usage.google_api_requests,
          }
        : {}),
      metadata: {
        type: LIVE_SUMMARY_TYPE,
        live_session_id: session.session_id,
        run_id: session.run_id,
        live_summary: {
          outcome,
          duration_seconds: summary.duration_seconds,
          delegations: summary.delegations,
          voice_turns: summary.voice_turns,
          extensions: summary.extensions,
          standbys: summary.standbys,
          mode: session.mode,
          // A DIRECT session's relay fate at the closing (ADR-301); the row
          // is rewritten server-side once the relayed turn settles, and the
          // thread reloads on the notice.
          ...(summary.relay ? { relay: summary.relay } : {}),
        },
        ...(usage
          ? {
              tokens_in: usage.tokens_in,
              tokens_out: usage.tokens_out,
              tokens_cache: usage.tokens_cache,
              cost_eur: usage.cost_eur,
              google_api_requests: usage.google_api_requests,
            }
          : {}),
      },
    };
  }

  private release(): void {
    this.transport = null;
    this.mic = null;
    this.player = null;
    this.outputSpeaking = false;
    this.bridge = null;
    this.clock = null;
    this.session = null;
    this.training = null;
    this.handle = null;
    this.awaitingMicrophone = false;
    this.ending = false;
  }

  // -- timers -----------------------------------------------------------------

  /**
   * The silence clock: started once the session is open, kept across
   * reconnections. The MODEL's own timeout (owner decision 2026-09-19): 0
   * means the session never ends on silence.
   */
  private startClock(): void {
    if (this.clock) {
      this.clock.touch();
      return;
    }
    const seconds = this.session?.idle_timeout_seconds ?? 0;
    if (seconds <= 0) return;
    this.clock = new ActivityClock({
      idleMs: seconds * 1000,
      countdownMs: LIVE_IDLE_COUNTDOWN_MS,
      onCountdown: msLeft =>
        this.store.getState().setIdleCountdown(msLeft === null ? null : Math.ceil(msLeft / 1000)),
      onIdle: () => {
        // A clock that fired is spent: the next connection starts its own.
        this.clock = null;
        void this.standby('idle');
      },
    });
    this.clock.start();
  }

  /**
   * The cap: the session ends at `expiresAt`; `extension_prompt_seconds`
   * before it the extension is OFFERED (spec A8, explicit and unlimited in
   * number) — or, on a model whose cap is 0 (unlimited), taken SILENTLY: the
   * cap rolls on by extension slices and no dialog ever interrupts the person.
   */
  private armExpiry(expiresAt: string, extensions: number): void {
    this.clearTimer('expiry');
    this.clearTimer('extension');
    const at = new Date(expiresAt).getTime();
    if (!Number.isFinite(at)) return;
    this.store.getState().setExpiry(at, extensions);
    const inMs = Math.max(0, at - Date.now());
    this.timers.expiry = setTimeout(() => void this.end('expired'), inMs);
    if (this.training) return;
    const promptMs = (this.config?.extension_prompt_seconds ?? 0) * 1000;
    if (promptMs <= 0) return;
    const unlimited = this.session?.session_max_minutes === 0;
    this.timers.extension = setTimeout(
      () => {
        if (!isSessionOpen(this.store.getState().status)) return;
        if (unlimited) void this.extend();
        else this.store.getState().offerExtension(true);
      },
      Math.max(0, inMs - promptMs)
    );
  }

  /**
   * The spend ceiling the person set on the connector (ADR-300 wave 3): the
   * indicative meter ends the session when the cost it computes reaches it.
   * A token-billed model is checked on every usage report; a duration-billed
   * one tolls with the clock, so it is checked every second as well.
   */
  private checkBudget(): void {
    const state = this.store.getState();
    const { rates, budgetEur, meter, liveSince, awakeMs, status } = state;
    if (rates === null || budgetEur === null || !isSessionOpen(status)) return;
    // The time AWAKE: a sleep bills nothing (ADR-329).
    const now = Date.now();
    const awake = awakeMs + (liveSince === null ? 0 : now - liveSince);
    const cost =
      rates.pricing_unit === 'per_1m_tokens'
        ? meterCost(meter, rates)
        : meterCost(
            meter,
            rates,
            Math.max(providerSeconds(meter) ?? 0, Math.floor(awake / 1000)),
            // The camera's minutes, on a tariff that prices them (ADR-299 amendment 2026-12-18).
            sharedVideoSeconds(state.videoSharedMs, state.videoSharedSince, now)
          );
    if (cost !== null && cost.eur >= budgetEur) void this.end('budget_reached');
  }

  private startBudgetClock(): void {
    this.clearTimer('budget');
    const { rates, budgetEur } = this.store.getState();
    if (rates === null || budgetEur === null || rates.pricing_unit === 'per_1m_tokens') return;
    this.timers.budget = setInterval(() => this.checkBudget(), 1000);
  }

  private clearTimer(name: keyof typeof this.timers): void {
    const timer = this.timers[name];
    // One map for both kinds: an interval id clears through clearInterval.
    if (timer) {
      clearTimeout(timer);
      clearInterval(timer);
    }
    delete this.timers[name];
  }

  private clearTimers(): void {
    for (const name of Object.keys(this.timers) as Array<keyof typeof this.timers>) {
      this.clearTimer(name);
    }
  }
}
