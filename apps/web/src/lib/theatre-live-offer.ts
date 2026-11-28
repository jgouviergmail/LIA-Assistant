import { liveErrorKey } from '@/lib/live/live-message';
import type { TrainingLiveStart } from '@/lib/live/types';
import type { TrainingWorkspace } from '@/types/training';

type LiveOffer = TrainingWorkspace['live'];

/** The refusals the server publishes that the person can act on, each said in its own words. */
const REASON_KEYS: Readonly<Record<string, string>> = {
  language_live_agent_language: 'languageQuarter.liveAgentLanguage',
  language_live_duration_spent: 'languageQuarter.durationSpent',
  training_live_disabled: 'theatre.live.reasons.training_live_disabled',
  training_live_connector_missing: 'theatre.live.reasons.training_live_connector_missing',
  training_pricing_unavailable: 'theatre.live.reasons.training_pricing_unavailable',
  // A scene, a pasted text or a resumed exchange too long for what a voice reads at its start.
  training_live_context_too_long: 'theatre.live.reasons.training_live_context_too_long',
};

/**
 * Why the voice rehearsal is not offered, as the translation key that says it;
 * null when it is offered. A refusal with no words of its own (or an offer not
 * read yet) keeps the general sentence: a failure is said, never guessed.
 */
export function liveOfferRefusalKey(offer: LiveOffer | undefined): string | null {
  if (offer?.available) return null;
  return (offer?.reason && REASON_KEYS[offer.reason]) || 'theatre.live.unavailable';
}

/**
 * The line saying where the voice connection stands. A connection the PROVIDER
 * closed says so, with the way back: the rehearsal was paused, not finished.
 */
export function liveStateKey(state: string, outcome: string | null): string {
  return state === 'closed' && outcome === 'provider_closed'
    ? 'theatre.live.interrupted'
    : `theatre.live.states.${state}`;
}

/** What the live store keeps of the last connection once it ended. */
interface EndedConnection {
  outcome: string | null;
  error: string | null;
  sessionId: string | null;
}

/**
 * Why the last voice start failed, as the translation key that says it; null
 * when none did. The state line only says the connection is closed: a refusal
 * names what the person can settle (`live.error.*`, the refusals every Live
 * start shares). The generic sentence is said of a start that opened nothing
 * only — a connection that had opened did start.
 */
export function liveStartFailureKey(live: EndedConnection): string | null {
  if (live.outcome !== 'error') return null;
  const key = (live.error && REASON_KEYS[live.error]) || liveErrorKey(live.error);
  return key !== 'live.error.start' || live.sessionId === null ? key : null;
}

/**
 * What an open voice connection owes the person, as the translation key that
 * says it; null when it owes nothing. A provider that named no voice of the
 * practised language speaks it with the accent of the usual voice: said, never
 * left for the ear to find. An older server says nothing of the voice.
 */
export function liveVoiceNoticeKey(
  connection: Pick<TrainingLiveStart, 'partner_voice_native'> | null
): string | null {
  return connection?.partner_voice_native === false ? 'languageQuarter.liveVoiceNotNative' : null;
}

/**
 * Why a rehearsal's microphone cannot connect now: the offer's own refusal
 * first, then a private connection still closing; null when it can connect.
 */
export function liveRefusalKey(
  workspace: Pick<TrainingWorkspace, 'live' | 'unfinished_live'> | undefined
): string | null {
  const refusal = liveOfferRefusalKey(workspace?.live);
  if (refusal !== null) return refusal;
  return workspace?.unfinished_live ? 'theatre.live.occupied' : null;
}
