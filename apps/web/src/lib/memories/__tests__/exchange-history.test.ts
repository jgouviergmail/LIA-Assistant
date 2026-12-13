/**
 * The exchange history's answer, read through its schema (ADR-416, ADR-411): what
 * the API sends is read, a field added later is no refusal, a figure that is no
 * whole number is.
 */

import { describe, expect, it } from 'vitest';

import { exchangeHistorySchema } from '../exchange-history';

/** As `GET /exchange-history/settings` sends it (`ExchangeHistorySettingsResponse`). */
const SETTINGS = {
  enabled: true,
  retention_days: 90,
  retention_days_min: 1,
  retention_days_max: 36500,
  search_min_chars: 2,
  search_max_chars: 200,
  total: 134,
};

describe('exchangeHistorySchema', () => {
  it('reads the settings the API sends, and a field added later is no refusal', () => {
    expect(exchangeHistorySchema.parse(SETTINGS)).toEqual(SETTINGS);
    expect(exchangeHistorySchema.safeParse({ ...SETTINGS, added_later: 1 }).success).toBe(true);
  });

  it.each([
    ['a count that is no whole number', { retention_days: 12.5 }],
    ['a count sent as text', { retention_days: '90' }],
    ['a total that is no whole number', { total: 1.5 }],
    ['a switch that is no boolean', { enabled: 'yes' }],
  ])('refuses %s', (_what, wrong) => {
    expect(exchangeHistorySchema.safeParse({ ...SETTINGS, ...wrong }).success).toBe(false);
  });

  it('refuses an answer that lost a figure the screen shows', () => {
    const { total: _total, ...withoutTotal } = SETTINGS;
    expect(exchangeHistorySchema.safeParse(withoutTotal).success).toBe(false);
  });
});
