/** Indicative personal-key observations belong to a repetition, outside LIA's ledger. */
import type { TrainingPersonalLiveUsage } from '@/types/training';
import type { LiveStore } from '@/stores/liveStore';
import { meterCost, meterTotals, providerSeconds, type LiveMeter } from './meter';
import type { LiveRates, LiveVendorBill, TrainingLiveStart } from './types';

export interface TrainingConnectionUsage {
  meter: LiveMeter;
  rates: LiveRates | null;
  seconds: number;
  conversationId: string | null;
}

export interface TrainingPersonalUsage {
  sessionId: string;
  provider: string;
  tokens: number | null;
  euros: number | null;
  /** The amount is the LLM's share alone: the provider stated no total. */
  partial?: boolean;
  seconds: number;
  finalized?: boolean;
}

/** Only cumulative measurements leave the browser; the server owns tariffs and conversion. */
export function usageObservation(value: TrainingConnectionUsage) {
  const { meter } = value;
  return {
    reports: meter.reports,
    text_in: meter.textIn,
    audio_in: meter.audioIn,
    // The share of each the provider read from its cache: the server's mirror
    // bills it at the cache's rate, as this page does.
    cached_text_in: meter.cachedTextIn,
    cached_audio_in: meter.cachedAudioIn,
    text_out: meter.textOut,
    audio_out: meter.audioOut,
    thoughts: meter.thoughts,
    seconds: value.seconds,
  };
}

export function savedPersonalUsage(value: TrainingPersonalLiveUsage): TrainingPersonalUsage {
  return {
    sessionId: value.session_id,
    provider: value.provider,
    tokens: value.tokens,
    euros: value.cost_eur === null ? null : Number(value.cost_eur),
    partial: value.cost_partial === true,
    seconds: value.seconds,
    finalized: value.finalized,
  };
}

export function observeTrainingUsage(
  state: Pick<LiveStore, 'meter' | 'rates' | 'awakeMs' | 'liveSince'>,
  conversationId: string | null,
  now = Date.now()
): TrainingConnectionUsage {
  const elapsed =
    (state.awakeMs + (state.liveSince === null ? 0 : Math.max(0, now - state.liveSince))) / 1000;
  return {
    meter: { ...state.meter },
    rates: state.rates,
    seconds: providerSeconds(state.meter) ?? elapsed,
    conversationId,
  };
}

export function personalUsage(
  connection: Pick<TrainingLiveStart, 'session_id' | 'provider' | 'usd_eur_rate'>,
  observation: TrainingConnectionUsage | null,
  bill: LiveVendorBill | null
): TrainingPersonalUsage {
  return {
    sessionId: connection.session_id,
    provider: connection.provider,
    // An agent-bound session has no meter of its own: its vendor's bill states the tokens.
    tokens: reportedTokens(observation) ?? bill?.llm_tokens ?? null,
    euros: billedEuros(bill, connection.usd_eur_rate) ?? estimatedEuros(observation),
    partial: statesAShareAlone(bill),
    seconds: bill?.duration_seconds ?? observation?.seconds ?? 0,
  };
}

/** Whether a vendor bill prices the LLM's share and gives no total. */
function statesAShareAlone(bill: LiveVendorBill | null): boolean {
  return bill != null && bill.cost_usd == null && bill.llm_cost_usd != null;
}

/** The vendor's total where it states one, else the LLM's share alone. */
function billedEuros(bill: LiveVendorBill | null, usdEurRate: number): number | null {
  const stated = bill?.cost_usd ?? bill?.llm_cost_usd ?? null;
  return stated === null ? null : stated * usdEurRate;
}

function reportedTokens(observation: TrainingConnectionUsage | null): number | null {
  if (!observation?.meter.reports || observation.rates?.pricing_unit !== 'per_1m_tokens')
    return null;
  const totals = meterTotals(observation.meter);
  return totals.tokensIn + totals.tokensOut;
}

function estimatedEuros(observation: TrainingConnectionUsage | null): number | null {
  if (!observation?.rates) return null;
  if (observation.rates.pricing_unit === 'per_1m_tokens' && !observation.meter.reports) return null;
  return meterCost(observation.meter, observation.rates, observation.seconds)?.eur ?? null;
}

/** A replayed close replaces its own observation; another connection adds to this repetition. */
export function retainPersonalUsage(
  previous: readonly TrainingPersonalUsage[],
  next: TrainingPersonalUsage
): TrainingPersonalUsage[] {
  const same = (row: TrainingPersonalUsage) =>
    row.sessionId.replaceAll('-', '') === next.sessionId.replaceAll('-', '');
  const held = previous.find(same);
  const result = held && next.euros === null && held.euros !== null ? held : next;
  return [...previous.filter(row => !same(row)), result];
}
