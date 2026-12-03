import { getApiErrorCode, getApiErrorStatus } from '@/lib/api-error';

const REFUSALS: Readonly<Record<string, string>> = {
  NEWS_CONFLICT: 'conflict',
  NEWS_STALE_CURSOR: 'stale_cursor',
  NEWS_NOT_FOUND: 'not_found',
  NEWS_SOURCE_INVALID: 'source_invalid',
  NEWS_SOURCES_LIMIT: 'sources_limit',
  NEWS_TOPICS_LIMIT: 'topics_limit',
  NEWS_SAVED_LIMIT: 'saved_limit',
  NEWS_CONTENT_UNAVAILABLE: 'content_unavailable',
  NEWS_BUDGET_LIMIT: 'budget_limit',
  NEWS_PRICE_UNAVAILABLE: 'price_unavailable',
  NEWS_DISABLED: 'disabled',
  NEWS_BUSY: 'busy',
  NEWS_PLAN_TOO_LARGE: 'plan_too_large',
};
const STATUSES: Readonly<Record<number, string>> = {
  401: 'session',
  403: 'disabled',
  404: 'not_found',
  409: 'conflict',
  410: 'expired',
  422: 'invalid',
  429: 'rate_limit',
};
/** Error text may contain publisher/user input. Show only a declared, translated refusal. */
export function newsErrorKey(error: unknown): string {
  const reason =
    REFUSALS[getApiErrorCode(error) ?? ''] ??
    STATUSES[getApiErrorStatus(error) ?? 0] ??
    'unavailable';
  return `news.errors.${reason}`;
}
