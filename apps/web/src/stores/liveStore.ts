'use client';

/**
 * Observable state of the live session (ADR-299, spec A11): what the banner
 * draws and what the eyes read. `voiceState` reuses the voice mode's
 * vocabulary so the expression engine needs no new input — `recording` while
 * the person speaks, `speaking` while LIA does, `processing` while a
 * delegation runs.
 *
 * The controller (`lib/live/session-controller.ts`) is the only writer; the
 * status moves through the machine (`apply`), never by assignment.
 */

import type { ActivityRecord, Activity } from '@/components/eyes/activity';
import { create } from 'zustand';

import { LIVE_CAPTIONS_MAX } from '@/lib/constants';
import {
  isSessionOpen,
  transition,
  type LiveEvent,
  type LiveStatus,
} from '@/lib/live/session-machine';
import { EMPTY_METER, accumulateUsage, bankConnection, type LiveMeter } from '@/lib/live/meter';
import { CAMERA_OFF, type LiveCameraView } from '@/lib/live/session-camera';
import type { WakeListenerState } from '@/lib/audio/wake-word/listener';
import type {
  LiveOutcome,
  LiveRates,
  LiveVendorBill,
  LiveSessionMode,
  LiveTranscriptRole,
  LiveUsageReport,
  LiveVideoInput,
} from '@/lib/live/types';
import type { VoiceModeState } from '@/stores/voiceModeStore';
import type { ConversationSelection } from '@/types/conversation';

export interface LiveCaption {
  role: LiveTranscriptRole;
  /** What the line shows. */
  text: string;
  /** Everything the line heard: it is re-shown from it as fragments arrive (ADR-373). */
  heard: string;
  /** Epoch milliseconds of the first fragment of this line. */
  at: number;
}

/** A line shows what it heard unless told otherwise. */
const asHeard = (heard: string): string => heard;

export interface LiveStore {
  lastActivity: ActivityRecord | null;
  recordActivity: (event: Activity) => void;
  status: LiveStatus;
  purpose: 'ordinary' | 'training';
  voiceState: VoiceModeState;
  sessionId: string | null;
  startNoticeShown: boolean;
  /** The source view remains mounted while its Live session is open. */
  discussion: ConversationSelection | null;
  /** The last lines said on either side, bounded (`LIVE_CAPTIONS_MAX`). */
  captions: LiveCaption[];
  muted: boolean;
  delegating: boolean;
  outcome: LiveOutcome | null;
  error: string | null;
  /** The provider's own word on a close it decided (code and reason), for the toast (ADR-300 wave 3). */
  detail: string | null;
  /** Milliseconds before the provider closes the connection, when announced. */
  timeLeftMs: number | null;
  /** Seconds of silence left before the session ends, during the announced last stretch. */
  idleCountdownSeconds: number | null;
  /** The session's cap (epoch ms), moved by every extension. */
  expiresAt: number | null;
  /** The extension dialog is up. */
  extensionOffered: boolean;
  /** What one explicit extension adds, from the API's published bound. */
  extensionMinutes: number;
  extensions: number;
  /** The session model's declared tariff, published by the start (ADR-300 wave 3). */
  rates: LiveRates | null;
  /** The camera's policy where the session may offer it (ADR-299 amendment 2026-12-04). */
  video: LiveVideoInput | null;
  /** The person's camera, as its owner (the controller) publishes it. */
  camera: LiveCameraView;
  /** The platform prices nothing of this session: the meter shows the clock alone (the vendor's bill comes at the end). */
  vendorBilled: boolean;
  /** What the provider billed the person for the session that just ended — shown once, never recorded. */
  vendorBill: LiveVendorBill | null;
  /** The connector's spend ceiling for this session (euros), if any: the meter draws it. */
  budgetEur: number | null;
  /** The provider's usage reports folded together — the banner's indicative meter. */
  meter: LiveMeter;
  /** Epoch ms of the current awake stretch's `live` status, for a duration-billed meter. */
  liveSince: number | null;
  /** The completed awake stretches (ms): the clock measures time AWAKE (ADR-329). */
  awakeMs: number;
  /**
   * The completed stretches (ms) the person's camera was shared on a wire that carries it
   * as a track: what a time-billed tariff prices the camera by (ADR-299 amendment 2026-12-18).
   */
  videoSharedMs: number;
  /** Epoch ms the current sharing stretch began; null while the camera is not on the wire. */
  videoSharedSince: number | null;
  /** Epoch ms the session went to sleep; null while awake. */
  standbySince: number | null;
  /** Epoch ms an unbroken sleep ends the session (``expired``). */
  standbyDeadline: number | null;
  /** How many times this session went to sleep. */
  standbys: number;
  /** The wake word's own state while asleep: loading its model, listening, or unavailable. */
  wakeWordState: WakeListenerState;
  /** The phrase that wakes the session, once its model is loaded. */
  wakePhrase: string | null;
  /**
   * A wake the session could not complete while it stays asleep: the API's
   * error code, null for the network. A fresh object per refusal, so the
   * banner tells a repeated refusal again.
   */
  wakeRefusal: { code: string | null } | null;
  /**
   * A start asked outside the chat page (the header menu): the chat page's
   * session consumes it on mount. A module store survives the client-side
   * navigation, and so does the click's user activation.
   */
  pendingStart: LiveSessionMode | null;
  pendingStartOwner: string | null;
  /** What this session is: delegating to the chat, or direct (ADR-300 wave 4). */
  mode: LiveSessionMode;
  requestStart: (mode?: LiveSessionMode, ownerId?: string) => void;
  consumeStart: (ownerId?: string) => LiveSessionMode | null;
  begin: (
    sessionId: string | null,
    mode?: LiveSessionMode,
    discussion?: ConversationSelection,
    purpose?: 'ordinary' | 'training'
  ) => void;
  apply: (event: LiveEvent) => void;
  claimStartNotice: (sessionId: string) => boolean;
  setVoiceState: (state: VoiceModeState) => void;
  /**
   * Appends to the last caption of the same role while a turn grows, else opens a
   * new one; `show` turns everything the line heard into what it shows (on a
   * `cues` session, the words without their tags — ADR-373).
   */
  pushCaption: (
    role: LiveTranscriptRole,
    text: string,
    newTurn: boolean,
    show?: (heard: string) => string
  ) => void;
  setMuted: (muted: boolean) => void;
  setDelegating: (delegating: boolean) => void;
  setTimeLeft: (ms: number | null) => void;
  setIdleCountdown: (seconds: number | null) => void;
  setExpiry: (expiresAt: number | null, extensions: number) => void;
  setExtensionMinutes: (minutes: number) => void;
  offerExtension: (offered: boolean) => void;
  setRates: (rates: LiveRates | null, budgetEur: number | null) => void;
  setVideo: (video: LiveVideoInput | null) => void;
  setCamera: (camera: LiveCameraView) => void;
  setVendorBill: (bill: LiveVendorBill | null) => void;
  setVendorBilled: (vendorBilled: boolean) => void;
  reportUsage: (report: LiveUsageReport) => void;
  /** The session became live: the meter's clock starts once per awake stretch, never on a reconnection. */
  markLive: (at: number) => void;
  /** The wire carries the camera from `at`: its minutes count (idempotent while shared). */
  startVideoShare: (at: number) => void;
  /** The camera left the wire at `at`: the stretch is banked (a no-op when none runs). */
  stopVideoShare: (at: number) => void;
  /** The connection closed for a standby: the awake time and the connection's seconds are banked. */
  enterStandby: (sleep: { at: number; deadline: number }) => void;
  /** A wake opens a new connection. */
  leaveStandby: () => void;
  setWakeWord: (state: WakeListenerState, phrase: string | null) => void;
  refuseWake: (code: string | null) => void;
  /** The refusal was told to the person. */
  clearWakeRefusal: () => void;
  finish: (outcome: LiveOutcome, error?: string | null, detail?: string | null) => void;
  /** The outcome was told to the person (a toast): clear it so a later mount stays quiet. */
  acknowledge: () => void;
  reset: () => void;
}

const INITIAL = {
  lastActivity: null as ActivityRecord | null,
  status: 'idle' as LiveStatus,
  purpose: 'ordinary' as const,
  voiceState: 'idle' as VoiceModeState,
  sessionId: null,
  startNoticeShown: false,
  discussion: null,
  captions: [],
  muted: false,
  delegating: false,
  outcome: null,
  error: null,
  detail: null,
  timeLeftMs: null,
  idleCountdownSeconds: null,
  expiresAt: null,
  extensionOffered: false,
  extensionMinutes: 0,
  extensions: 0,
  rates: null,
  video: null as LiveVideoInput | null,
  camera: CAMERA_OFF,
  vendorBilled: false,
  vendorBill: null,
  budgetEur: null,
  meter: EMPTY_METER,
  liveSince: null,
  awakeMs: 0,
  videoSharedMs: 0,
  videoSharedSince: null as number | null,
  standbySince: null as number | null,
  standbyDeadline: null as number | null,
  standbys: 0,
  wakeWordState: 'idle' as WakeListenerState,
  wakePhrase: null as string | null,
  wakeRefusal: null as { code: string | null } | null,
  pendingStart: null,
  pendingStartOwner: null,
  mode: 'delegated' as LiveSessionMode,
};

export const useLiveStore = create<LiveStore>((set, get) => ({
  ...INITIAL,
  requestStart: (mode = 'delegated', ownerId) =>
    set({ pendingStart: mode, pendingStartOwner: ownerId ?? null }),
  consumeStart: ownerId => {
    const { pendingStart: mode, pendingStartOwner: owner } = get();
    if (mode === null) return null;
    set({ pendingStart: null, pendingStartOwner: null });
    return owner !== null && owner !== ownerId ? null : mode;
  },
  recordActivity: event => set({ lastActivity: { event, at: Date.now() } }),
  begin: (sessionId, mode = 'delegated', discussion, purpose = 'ordinary') =>
    set({
      ...INITIAL,
      sessionId,
      mode,
      purpose,
      discussion: discussion ?? null,
      status: 'minting',
    }),
  apply: event => set(state => ({ status: transition(state.status, event) })),
  claimStartNotice: sessionId => {
    const state = get();
    if (state.status !== 'live' || state.sessionId !== sessionId || state.startNoticeShown)
      return false;
    set({ startNoticeShown: true });
    return true;
  },
  setVoiceState: voiceState => set({ voiceState }),
  pushCaption: (role, text, newTurn, show = asHeard) =>
    set(state => {
      const last = state.captions[state.captions.length - 1];
      if (last && last.role === role && !newTurn) {
        const heard = last.heard + text;
        const merged = { ...last, heard, text: show(heard) };
        return { captions: [...state.captions.slice(0, -1), merged] };
      }
      const captions = [...state.captions, { role, text: show(text), heard: text, at: Date.now() }];
      return { captions: captions.slice(-LIVE_CAPTIONS_MAX) };
    }),
  setMuted: muted => set({ muted }),
  setDelegating: delegating => set({ delegating }),
  setTimeLeft: timeLeftMs => set({ timeLeftMs }),
  setIdleCountdown: seconds =>
    set(state =>
      state.idleCountdownSeconds === seconds ? state : { idleCountdownSeconds: seconds }
    ),
  setExpiry: (expiresAt, extensions) => set({ expiresAt, extensions }),
  setExtensionMinutes: extensionMinutes => set({ extensionMinutes }),
  offerExtension: extensionOffered => set({ extensionOffered }),
  setRates: (rates, budgetEur) => set({ rates, budgetEur }),
  setVideo: video => set({ video }),
  setCamera: camera => set({ camera }),
  setVendorBilled: vendorBilled => set({ vendorBilled }),
  setVendorBill: bill => set({ vendorBill: bill }),
  reportUsage: report => set(state => ({ meter: accumulateUsage(state.meter, report) })),
  markLive: at => set(state => (state.liveSince === null ? { liveSince: at } : state)),
  startVideoShare: at =>
    set(state => (state.videoSharedSince === null ? { videoSharedSince: at } : state)),
  stopVideoShare: at =>
    set(state => (state.videoSharedSince === null ? state : bankVideoShare(state, at))),
  enterStandby: ({ at, deadline }) =>
    set(state => ({
      ...bankVideoShare(state, at),
      status: transition(state.status, 'standby'),
      awakeMs: state.awakeMs + (state.liveSince === null ? 0 : Math.max(0, at - state.liveSince)),
      liveSince: null,
      standbySince: at,
      standbyDeadline: deadline,
      standbys: state.standbys + 1,
      meter: bankConnection(state.meter),
      voiceState: 'idle',
      delegating: false,
      muted: false,
      timeLeftMs: null,
      idleCountdownSeconds: null,
    })),
  leaveStandby: () =>
    set(state => ({
      status: transition(state.status, 'wake'),
      standbySince: null,
      standbyDeadline: null,
    })),
  setWakeWord: (wakeWordState, wakePhrase) => set({ wakeWordState, wakePhrase }),
  refuseWake: code => set({ wakeRefusal: { code } }),
  clearWakeRefusal: () => set({ wakeRefusal: null }),
  finish: (outcome, error = null, detail = null) =>
    set(state => ({
      // The camera left with the connection: its minutes stop with the session.
      ...bankVideoShare(state, Date.now()),
      lastActivity: null,
      status: 'ended',
      voiceState: 'idle',
      outcome,
      error,
      detail,
      delegating: false,
      timeLeftMs: null,
      idleCountdownSeconds: null,
      expiresAt: null,
      extensionOffered: false,
      standbySince: null,
      standbyDeadline: null,
      wakeWordState: 'idle',
      wakePhrase: null,
      wakeRefusal: null,
      // The controller released the camera before the end; no stream outlives it.
      video: null,
      camera: CAMERA_OFF,
    })),
  acknowledge: () => set({ outcome: null, error: null, detail: null }),
  reset: () => set(INITIAL),
}));

/** The sharing stretch running at `at`, banked: the camera's minutes stop counting. */
function bankVideoShare(
  state: Pick<LiveStore, 'videoSharedMs' | 'videoSharedSince'>,
  at: number
): Pick<LiveStore, 'videoSharedMs' | 'videoSharedSince'> {
  if (state.videoSharedSince === null) {
    return { videoSharedMs: state.videoSharedMs, videoSharedSince: null };
  }
  return {
    videoSharedMs: state.videoSharedMs + Math.max(0, at - state.videoSharedSince),
    videoSharedSince: null,
  };
}

/**
 * True while a live session claims the microphone (ADR-258's one-owner rule):
 * the wake-word loop and the push-to-talk stand aside, like they do for a
 * meeting recording.
 */
export function useLiveHoldsMicrophone(): boolean {
  return useLiveStore(state => isSessionOpen(state.status));
}

/**
 * The voice state the expression engine reads: the live session's while it
 * holds the microphone (`recording` while the person speaks, `speaking` while
 * LIA does, `processing` during a delegation), the voice mode's otherwise —
 * so the eyes need no new input (ADR-299, spec A11).
 */
export function effectiveVoiceState(voiceModeState: VoiceModeState): VoiceModeState {
  const live = useLiveStore.getState();
  return isSessionOpen(live.status) ? live.voiceState : voiceModeState;
}
