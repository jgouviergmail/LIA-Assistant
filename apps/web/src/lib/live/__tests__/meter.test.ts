/**
 * The live meter (ADR-300 wave 3): the provider's own reports, folded and
 * priced by the declared tariff — a cost that is a claim or nothing.
 */
import { describe, expect, it } from 'vitest';

import {
  EMPTY_METER,
  accumulateUsage,
  bankConnection,
  geminiUsageReport,
  meterCost,
  meterTotals,
  openaiUsageReport,
  providerSeconds,
} from '../meter';
import type { LiveRates } from '../types';

const GEMINI_RATES: LiveRates = {
  pricing_unit: 'per_1m_tokens',
  input_unit_price: 0.75,
  output_unit_price: 4.5,
  audio_input_unit_price: 3,
  audio_output_unit_price: 12,
  usd_eur_rate: 0.9,
};
const GPT_LIVE_RATES: LiveRates = {
  pricing_unit: 'per_audio_minute',
  input_unit_price: 0.05,
  output_unit_price: 0,
  audio_input_unit_price: null,
  audio_output_unit_price: null,
  usd_eur_rate: 0.9,
};

/** A frame measured on a real session (2026-09-19): the first turn. */
const FRAME_1 = {
  promptTokenCount: 1227,
  responseTokenCount: 68,
  totalTokenCount: 1295,
  promptTokensDetails: [
    { modality: 'TEXT', tokenCount: 974 },
    { modality: 'AUDIO', tokenCount: 198 },
  ],
  responseTokensDetails: [{ modality: 'AUDIO', tokenCount: 48 }],
  thoughtsTokenCount: 115,
};
/**
 * A turn of a session whose camera is on: the frames come under `VIDEO`, an
 * image shown once under `IMAGE` — one rate for both on the vendor's list.
 */
const FRAME_SEEN = {
  promptTokenCount: 2000,
  responseTokenCount: 50,
  totalTokenCount: 2050,
  promptTokensDetails: [
    { modality: 'TEXT', tokenCount: 900 },
    { modality: 'AUDIO', tokenCount: 300 },
    { modality: 'VIDEO', tokenCount: 700 },
    { modality: 'IMAGE', tokenCount: 60 },
  ],
  responseTokensDetails: [{ modality: 'AUDIO', tokenCount: 50 }],
};
const FRAME_2 = {
  promptTokenCount: 1342,
  responseTokenCount: 160,
  totalTokenCount: 1502,
  promptTokensDetails: [
    { modality: 'TEXT', tokenCount: 1021 },
    { modality: 'AUDIO', tokenCount: 246 },
  ],
  responseTokensDetails: [{ modality: 'AUDIO', tokenCount: 160 }],
  thoughtsTokenCount: 72,
};

describe('geminiUsageReport', () => {
  it('reads a measured frame by modality, the unattributed prompt tokens as text', () => {
    const report = geminiUsageReport(FRAME_1);
    // 1227 prompt − 198 audio = 1029 text (974 listed + 55 unattributed).
    expect(report?.tokens).toEqual({
      textIn: 1029,
      audioIn: 198,
      videoIn: 0,
      textOut: 20,
      audioOut: 48,
      thoughts: 115,
      context: 1295,
    });
  });

  it('returns null on an empty or foreign frame', () => {
    expect(geminiUsageReport({})).toBeNull();
    expect(geminiUsageReport(null)).toBeNull();
    expect(geminiUsageReport('x')).toBeNull();
  });
});

describe('openaiUsageReport', () => {
  it('reads the seconds and the bounded window ratio', () => {
    expect(
      openaiUsageReport({
        type: 'session.usage.updated',
        usage: { seconds: 8 },
        context_window: { usage_ratio: 0.12 },
      })
    ).toEqual({ duration: { seconds: 8, contextRatio: 0.12 } });
    expect(openaiUsageReport({ usage: { seconds: 8 } })).toEqual({
      duration: { seconds: 8, contextRatio: null },
    });
    expect(
      openaiUsageReport({ context_window: { usage_ratio: 1.4 } })?.duration?.contextRatio
    ).toBe(1);
  });

  it('returns null when the event carries neither', () => {
    expect(openaiUsageReport({ type: 'session.usage.updated' })).toBeNull();
  });
});

describe('accumulateUsage', () => {
  it('adds tokens across turns and keeps the last context', () => {
    let meter = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_1)!);
    meter = accumulateUsage(meter, geminiUsageReport(FRAME_2)!);
    expect(meter.reports).toBe(2);
    expect(meter.textIn).toBe(1029 + 1096);
    expect(meter.audioIn).toBe(198 + 246);
    expect(meter.audioOut).toBe(48 + 160);
    expect(meter.thoughts).toBe(115 + 72);
    expect(meter.context).toBe(1502);
    expect(meterTotals(meter)).toEqual({ tokensIn: 2569, tokensOut: 20 + 48 + 160 + 187 });
  });

  it('replaces a duration and never moves it back', () => {
    let meter = accumulateUsage(EMPTY_METER, { duration: { seconds: 30, contextRatio: 0.1 } });
    meter = accumulateUsage(meter, { duration: { seconds: 12, contextRatio: null } });
    expect(meter.seconds).toBe(30);
    expect(meter.contextRatio).toBe(0.1);
  });

  it('banks a closed connection so the next one counts from zero ON TOP (ADR-329)', () => {
    // Each wake opens a NEW provider session whose own count restarts at zero:
    // without the bank, the bill would stand still until it caught up.
    let meter = accumulateUsage(EMPTY_METER, { duration: { seconds: 90, contextRatio: 0.2 } });
    meter = bankConnection(meter);
    expect(providerSeconds(meter)).toBe(90);
    meter = accumulateUsage(meter, { duration: { seconds: 10, contextRatio: 0.01 } });
    expect(providerSeconds(meter)).toBe(100);
    expect(meterCost(meter, GPT_LIVE_RATES)?.usd).toBeCloseTo(100 * (0.05 / 60), 12);
    // Tokens are per turn already: a bank leaves them added.
    const tokens = bankConnection(accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_1)!));
    expect(meterTotals(tokens).tokensIn).toBe(1227);
    // Nothing reported yet: no count.
    expect(providerSeconds(EMPTY_METER)).toBeNull();
  });
});

describe('a session whose camera is on', () => {
  const SEEING_RATES: LiveRates = { ...GEMINI_RATES, video_input_unit_price: 1 };

  it('counts the frames apart: never as text, never as audio', () => {
    // 2000 prompt − 300 audio − 760 video = 940 text (900 listed + 40 unattributed).
    expect(geminiUsageReport(FRAME_SEEN)?.tokens).toMatchObject({
      textIn: 940,
      audioIn: 300,
      videoIn: 760,
    });
    const meter = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_SEEN)!);
    // What was sent is still the whole prompt.
    expect(meterTotals(meter).tokensIn).toBe(2000);
  });

  it('prices the frames at the rate the tariff declares for them', () => {
    const meter = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_SEEN)!);
    const usd = (940 * 0.75 + 300 * 3 + 760 * 1 + 50 * 12) / 1_000_000;
    expect(meterCost(meter, SEEING_RATES)?.usd).toBeCloseTo(usd, 12);
  });

  it.each([
    ['declares none', { ...GEMINI_RATES, video_input_unit_price: null }],
    ['predates the rate', GEMINI_RATES],
  ])('gives no figure when the tariff %s — never one that prices them as text', (_why, rates) => {
    const meter = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_SEEN)!);
    expect(meterCost(meter, rates)).toBeNull();
    // A session that sent no frame is priced as before, whatever the tariff says of video.
    const blind = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_1)!);
    expect(meterCost(blind, rates)).not.toBeNull();
  });
});

describe('meterCost', () => {
  it('prices a token-billed session by modality, thoughts at the text output rate', () => {
    const meter = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_1)!);
    const cost = meterCost(meter, GEMINI_RATES);
    const usd = (1029 * 0.75 + 198 * 3 + (20 + 115) * 4.5 + 48 * 12) / 1_000_000;
    expect(cost?.usd).toBeCloseTo(usd, 12);
    expect(cost?.eur).toBeCloseTo(usd * 0.9, 12);
  });

  it('is unavailable — never partial — when audio was used and no audio rate is declared', () => {
    const meter = accumulateUsage(EMPTY_METER, geminiUsageReport(FRAME_1)!);
    const noAudio = {
      ...GEMINI_RATES,
      audio_input_unit_price: null,
      audio_output_unit_price: null,
    };
    expect(meterCost(meter, noAudio)).toBeNull();
    // Text only: the text rates suffice.
    const textOnly = accumulateUsage(EMPTY_METER, {
      tokens: {
        textIn: 100,
        audioIn: 0,
        videoIn: 0,
        textOut: 10,
        audioOut: 0,
        thoughts: 0,
        context: 110,
      },
    });
    expect(meterCost(textOnly, noAudio)?.usd).toBeCloseTo((100 * 0.75 + 10 * 4.5) / 1_000_000, 12);
  });

  it('prices a minute-billed session by the seconds it is handed, else the reported ones', () => {
    const meter = accumulateUsage(EMPTY_METER, { duration: { seconds: 90, contextRatio: null } });
    expect(meterCost(meter, GPT_LIVE_RATES)?.usd).toBeCloseTo(0.075, 12);
    expect(meterCost(meter, GPT_LIVE_RATES, 120)?.usd).toBeCloseTo(0.1, 12);
    expect(meterCost(EMPTY_METER, GPT_LIVE_RATES, 60)?.eur).toBeCloseTo(0.045, 12);
    expect(
      meterCost(EMPTY_METER, { ...GPT_LIVE_RATES, pricing_unit: 'per_audio_hour' }, 3600)?.usd
    ).toBeCloseTo(0.05, 12);
  });

  it('starts at zero', () => {
    expect(meterCost(EMPTY_METER, GEMINI_RATES)).toEqual({ usd: 0, eur: 0 });
  });
});
