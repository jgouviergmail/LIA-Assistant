/** Durable Media gestures: a retained original cost is never the cost of polling. */
import type { LLMUsage } from './llm-usage';
import type { SearchResponse, TonightResponse, TranslationResponse, WhyResponse } from './media';

export type MediaOperation = 'tonight' | 'search' | 'why' | 'translate';
export interface MediaAIResults {
  tonight: TonightResponse;
  search: SearchResponse;
  why: WhyResponse;
  translate: TranslationResponse;
}
export interface MediaAIReceipt<K extends MediaOperation = MediaOperation> {
  request_id: string;
  operation: K;
  state: 'admitted' | 'succeeded' | 'failed' | 'unknown';
  deadline: string;
  result_available: boolean;
  result: MediaAIResults[K] | null;
  original_usage: LLMUsage | null;
  cost_known: boolean;
  response_origin: 'generated' | 'held' | 'no_model' | null;
  replayed: boolean;
  error_code: string | null;
}
export interface MediaAIMetadata {
  timeout_seconds: Record<MediaOperation, number>;
  poll_budget_seconds: number;
}
