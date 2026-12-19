import { describe, expect, it } from 'vitest';
import { EMPTY_METER } from '../meter';
import {
  observeTrainingUsage,
  personalUsage,
  retainPersonalUsage,
  savedPersonalUsage,
  usageObservation,
} from '../training-usage';
import type { LiveRates, LiveVendorBill } from '../types';

const connection = { session_id: 'first', provider: 'gemini', usd_eur_rate: 0.9 };
const rates: LiveRates = {
  pricing_unit: 'per_1m_tokens',
  input_unit_price: 1,
  output_unit_price: 2,
  audio_input_unit_price: 3,
  audio_output_unit_price: 4,
  usd_eur_rate: 0.9,
};

describe('personal Live consumption per rehearsal', () => {
  it('merges persisted UUIDs with native hex identities without double counting', () => {
    const saved = savedPersonalUsage({
      session_id: '415c4216-f3c7-4fa9-b09c-c2b25bc1a398',
      provider: 'gemini',
      tokens: 200,
      cost_eur: '0.002',
      seconds: 20,
      finalized: true,
    });
    const rows = retainPersonalUsage([saved], {
      ...saved,
      sessionId: saved.sessionId.replaceAll('-', ''),
    });
    expect(rows).toHaveLength(1);
    expect(rows[0].euros).toBe(0.002);
  });
  it('publishes cumulative counters without client tariffs or money', () => {
    const report = usageObservation({
      meter: { ...EMPTY_METER, textIn: 50, cachedTextIn: 30, reports: 1 },
      rates,
      seconds: 10,
      conversationId: 'private',
    });
    // The cached share travels beside its modality: the server's mirror bills it at
    // the cache's rate, as the page does.
    expect(report).toEqual({
      reports: 1,
      text_in: 50,
      audio_in: 0,
      cached_text_in: 30,
      cached_audio_in: 0,
      text_out: 0,
      audio_out: 0,
      thoughts: 0,
      seconds: 10,
    });
  });
  it('adds resumed connections once and counts audio and reasoning tokens at their own prices', () => {
    const observed = observeTrainingUsage(
      {
        meter: {
          ...EMPTY_METER,
          textIn: 100,
          audioIn: 200,
          textOut: 30,
          audioOut: 40,
          thoughts: 10,
          reports: 1,
        },
        rates,
        awakeMs: 1000,
        liveSince: 2000,
      },
      'provider-1',
      5000
    );
    const first = personalUsage(connection, observed, null);
    expect(first).toMatchObject({ tokens: 380, seconds: 4 });
    expect(first.euros).toBeCloseTo(0.000846);
    const second = { ...first, sessionId: 'second' };
    const rows = retainPersonalUsage(retainPersonalUsage([first], second), second);
    expect(rows).toHaveLength(2);
    expect(rows.reduce((total, row) => total + (row.tokens ?? 0), 0)).toBe(760);
  });
  it('does not invent tokens for duration billing or a zero token bill before a report', () => {
    const observed = observeTrainingUsage(
      {
        meter: { ...EMPTY_METER, seconds: 12 },
        rates: { ...rates, pricing_unit: 'per_audio_minute', input_unit_price: 0.05 },
        awakeMs: 0,
        liveSince: 0,
      },
      null,
      30000
    );
    const result = personalUsage({ ...connection, provider: 'openai' }, observed, null);
    expect(result).toMatchObject({ tokens: null, seconds: 12 });
    expect(result.euros).toBeCloseTo(0.009);
    expect(
      personalUsage(connection, { ...observed, rates, meter: EMPTY_METER }, null).euros
    ).toBeNull();
  });
  it('uses only the vendor’s stated amount, converts it with the native rate and preserves it on close replay', () => {
    const bill: LiveVendorBill = {
      provider: 'elevenlabs',
      cost_usd: 0.12,
      credits: 12,
      llm_credits: null,
      llm_tokens: null,
      llm_cost_usd: null,
      call_credits: null,
      platform_credits: null,
      llm_model: null,
      tts_model: null,
      duration_seconds: 9,
    };
    const absent = personalUsage({ ...connection, provider: 'elevenlabs' }, null, null);
    expect(absent.euros).toBeNull();
    const reported = personalUsage({ ...connection, provider: 'elevenlabs' }, null, bill);
    expect(reported).toMatchObject({ tokens: null, seconds: 9 });
    expect(reported.euros).toBeCloseTo(0.108);
    expect(retainPersonalUsage([reported], absent)).toEqual([reported]);
    expect(reported.partial).toBe(false);
  });
  it('takes an agent session’s tokens from its vendor’s bill and says a share is a share', () => {
    // 25 Nov 2026: « tokens not reported, cost unavailable » was shown of sessions whose
    // vendor stated the model's tokens and what it billed for them.
    const bill: LiveVendorBill = {
      provider: 'fishaudio',
      cost_usd: null,
      credits: null,
      llm_credits: null,
      llm_tokens: 37498,
      llm_cost_usd: 0.025,
      call_credits: null,
      platform_credits: null,
      llm_model: 'vendor/model',
      tts_model: null,
      duration_seconds: 153,
    };
    const shown = personalUsage({ ...connection, provider: 'fishaudio' }, null, bill);
    expect(shown).toMatchObject({ tokens: 37498, seconds: 153, partial: true });
    expect(shown.euros).toBeCloseTo(0.0225);
    // The same line read back from the server, in a later visit.
    const saved = savedPersonalUsage({
      session_id: 'first',
      provider: 'fishaudio',
      tokens: 37498,
      cost_eur: '0.0225',
      cost_partial: true,
      seconds: 153,
      finalized: true,
    });
    expect(saved).toMatchObject({ tokens: 37498, euros: 0.0225, partial: true });
  });
});
