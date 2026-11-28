import { describe, expect, it } from 'vitest';

import { describeVendorBill, formatUsd } from '../vendor-bill-view';
import type { LiveVendorBill } from '../types';

/** A translator that renders the key and its values, so the wording's PARTS are asserted. */
const t = ((key: string, values?: Record<string, unknown>) =>
  values ? `${key}(${Object.values(values).join(',')})` : key) as never;

const BILL: LiveVendorBill = {
  provider: 'elevenlabs',
  cost_usd: 0.1234,
  credits: 12,
  llm_credits: 4,
  llm_tokens: null,
  llm_cost_usd: null,
  call_credits: 8,
  platform_credits: 0,
  llm_model: 'gemini-3.6-flash',
  tts_model: 'eleven_v3_conversational',
  duration_seconds: 95,
};

describe('describeVendorBill', () => {
  it('the brand, the total in USD, the shares with their models, the duration', () => {
    const line = describeVendorBill(BILL, t, 'fr');
    expect(line).toContain('live.vendor_bill.total(ElevenLabs,0,1234 $)');
    expect(line).toContain(
      'live.vendor_bill.shares(4,8,gemini-3.6-flash,eleven_v3_conversational)'
    );
    expect(line).toContain('live.vendor_bill.duration(95)');
  });

  it('falls back to the credits, then to « unstated », and skips the shares it lacks', () => {
    const credits = describeVendorBill(
      { ...BILL, cost_usd: null, llm_credits: null, duration_seconds: null },
      t,
      'en'
    );
    expect(credits).toBe('live.vendor_bill.total(ElevenLabs,live.vendor_bill.credits(12))');
    const unstated = describeVendorBill({ ...BILL, cost_usd: null, credits: null }, t, 'en');
    expect(unstated).toContain('live.vendor_bill.unstated');
  });

  it('names the LLM’s share where the vendor prices nothing else, with its tokens', () => {
    // Measured 2026-11-25: a vendor whose record states the model's tokens and their
    // cost, and no total — the voice's share is not in it.
    const line = describeVendorBill(
      {
        ...BILL,
        provider: 'fishaudio',
        cost_usd: null,
        credits: null,
        llm_credits: null,
        call_credits: null,
        llm_tokens: 37498,
        llm_cost_usd: 0.0250838,
        llm_model: 'vendor/model',
      },
      t,
      'fr'
    );
    expect(line).toContain('live.vendor_bill.unstated');
    expect(line).toContain('live.vendor_bill.llm_share(0,0251 $,37\u202f498,vendor/model)');
    expect(line).not.toContain('live.vendor_bill.llm_tokens');
  });

  it('adds the LLM’s tokens beside a total, and nothing when the vendor states none', () => {
    const counted = describeVendorBill(
      { ...BILL, llm_tokens: 1306, llm_cost_usd: 0.0023 },
      t,
      'en'
    );
    expect(counted).toContain('live.vendor_bill.total(ElevenLabs,0.1234 $)');
    expect(counted).toContain('live.vendor_bill.llm_tokens(1,306)');
    expect(counted).not.toContain('live.vendor_bill.llm_share');
    expect(describeVendorBill(BILL, t, 'en')).not.toContain('llm_tokens');
  });

  it('formats the total in the locale with four decimals', () => {
    expect(formatUsd(0.05, 'en')).toBe('0.0500 $');
    expect(formatUsd(1.5, 'fr')).toBe('1,5000 $');
  });
});
