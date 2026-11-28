import { describe, expect, it } from 'vitest';

import de from '../../../locales/de/translation.json';
import en from '../../../locales/en/translation.json';
import es from '../../../locales/es/translation.json';
import fr from '../../../locales/fr/translation.json';
import it_ from '../../../locales/it/translation.json';
import zh from '../../../locales/zh/translation.json';
import {
  liveOfferRefusalKey,
  liveRefusalKey,
  liveStartFailureKey,
  liveStateKey,
  liveVoiceNoticeKey,
} from '../theatre-live-offer';
import type { TrainingLiveStatus, TrainingWorkspace } from '@/types/training';

describe('liveStateKey', () => {
  it('says a connection the provider closed was interrupted, with the way back', () => {
    expect(liveStateKey('closed', 'provider_closed')).toBe('theatre.live.interrupted');
    expect(typeof en.theatre.live.interrupted).toBe('string');
    expect(typeof fr.theatre.live.interrupted).toBe('string');
  });

  it.each([
    ['closed', 'ended'],
    ['closed', null],
    ['active', 'provider_closed'],
    ['idle', null],
    ['opening', null],
  ])('names the plain state for %s after %s', (state, outcome) => {
    expect(liveStateKey(state, outcome)).toBe(`theatre.live.states.${state}`);
  });
});

describe('liveStartFailureKey', () => {
  it('says nothing while no start has failed', () => {
    expect(liveStartFailureKey({ outcome: null, error: null, sessionId: null })).toBeNull();
    expect(liveStartFailureKey({ outcome: 'ended', error: null, sessionId: 's' })).toBeNull();
    expect(
      liveStartFailureKey({ outcome: 'provider_closed', error: null, sessionId: 's' })
    ).toBeNull();
  });

  it.each([
    ['provider_refused', 'live.error.provider_refused'],
    ['agent_unpublished', 'live.error.agent_unpublished'],
    ['agent_draft_pending', 'live.error.agent_draft_pending'],
    ['session_in_progress', 'live.error.session_in_progress'],
    ['mint_rate_limited', 'live.error.mint_rate_limited'],
    // A training door's own refusals (`detail.error_code`), kept by the controller.
    ['language_live_agent_language', 'languageQuarter.liveAgentLanguage'],
    ['language_live_duration_spent', 'languageQuarter.durationSpent'],
  ])('names the refusal %s the start was given, in its own words', (error, key) => {
    expect(liveStartFailureKey({ outcome: 'error', error, sessionId: null })).toBe(key);
    expect(typeof resolve(en, key)).toBe('string');
    expect(typeof resolve(fr, key)).toBe('string');
  });

  it('says a start that opened nothing could not start, whatever it failed with', () => {
    expect(liveStartFailureKey({ outcome: 'error', error: 'HTTP 409', sessionId: null })).toBe(
      'live.error.start'
    );
    expect(liveStartFailureKey({ outcome: 'error', error: null, sessionId: null })).toBe(
      'live.error.start'
    );
  });

  it('never says « could not start » of a connection that had opened', () => {
    // Its state line already says it closed; the generic sentence would be false.
    expect(
      liveStartFailureKey({ outcome: 'error', error: 'live_socket_closed_1006', sessionId: 's' })
    ).toBeNull();
    // A reason with words of its own is said wherever it struck.
    expect(
      liveStartFailureKey({ outcome: 'error', error: 'provider_refused', sessionId: 's' })
    ).toBe('live.error.provider_refused');
  });
});

describe('liveVoiceNoticeKey', () => {
  it('says a provider named no voice of the practised language, in every language', () => {
    const key = liveVoiceNoticeKey({ partner_voice_native: false });

    expect(key).toBe('languageQuarter.liveVoiceNotNative');
    for (const table of [en, fr, de, es, it_, zh]) {
      const sentence = resolve(table, key ?? '');
      expect(typeof sentence).toBe('string');
      expect(String(sentence).length).toBeGreaterThan(20);
    }
  });

  it('says nothing of a voice of the language, an older server, or no connection', () => {
    expect(liveVoiceNoticeKey({ partner_voice_native: true })).toBeNull();
    expect(liveVoiceNoticeKey({})).toBeNull();
    expect(liveVoiceNoticeKey(null)).toBeNull();
  });
});

function offer(overrides: Partial<TrainingWorkspace['live']> = {}): TrainingWorkspace['live'] {
  return {
    available: false,
    provider: null,
    model: null,
    transport: 'websocket',
    reason: null,
    payer: 'personal_connector',
    ...overrides,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function resolve(table: unknown, key: string): unknown {
  return key
    .split('.')
    .reduce<unknown>((node, part) => (isRecord(node) ? node[part] : undefined), table);
}

describe('liveOfferRefusalKey', () => {
  it('says nothing when the voice rehearsal is offered', () => {
    expect(liveOfferRefusalKey(offer({ available: true, provider: 'fishaudio' }))).toBeNull();
  });

  it.each([
    ['training_live_disabled', 'theatre.live.reasons.training_live_disabled'],
    ['training_live_connector_missing', 'theatre.live.reasons.training_live_connector_missing'],
    ['training_pricing_unavailable', 'theatre.live.reasons.training_pricing_unavailable'],
  ])('says the refusal %s in its own words', (reason, key) => {
    expect(liveOfferRefusalKey(offer({ reason }))).toBe(key);
  });

  it('keeps the general sentence for a refusal with no words of its own, or an unread offer', () => {
    expect(liveOfferRefusalKey(offer({ reason: 'training_live_unsupported' }))).toBe(
      'theatre.live.unavailable'
    );
    expect(liveOfferRefusalKey(offer())).toBe('theatre.live.unavailable');
    expect(liveOfferRefusalKey(undefined)).toBe('theatre.live.unavailable');
  });

  it('says a private connection still closing once the offer itself is open', () => {
    const closing: TrainingLiveStatus = {
      session_id: 's',
      attempt_id: 'a',
      generation: 1,
      phase: 'draining',
      revoked: false,
      closed_at: null,
    };
    const open = offer({ available: true });
    expect(liveRefusalKey({ live: open, unfinished_live: closing })).toBe('theatre.live.occupied');
    expect(liveRefusalKey({ live: open, unfinished_live: null })).toBeNull();
    // The offer's own refusal comes first: it is the one the person can act on.
    expect(
      liveRefusalKey({
        live: offer({ reason: 'training_live_connector_missing' }),
        unfinished_live: null,
      })
    ).toBe('theatre.live.reasons.training_live_connector_missing');
  });

  it('names only keys every reader can translate', () => {
    for (const reason of [
      'training_live_disabled',
      'training_live_connector_missing',
      'training_pricing_unavailable',
      'training_live_unsupported',
    ]) {
      const key = liveOfferRefusalKey(offer({ reason }));
      expect(key).not.toBeNull();
      expect(typeof resolve(en, key ?? '')).toBe('string');
      expect(typeof resolve(fr, key ?? '')).toBe('string');
    }
  });
});
