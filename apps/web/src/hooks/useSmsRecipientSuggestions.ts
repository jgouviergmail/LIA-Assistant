'use client';

/**
 * The lines suggested for the SMS recipient being typed (spec 2026-11-18, § 5.6).
 *
 * Like « Send by e-mail »'s (`useRecipientSuggestions`): one request per pause in typing, and
 * only the answer to the query in the field NOW is returned — an older list is one Enter away
 * from the wrong number. A query that is a number is asked from its third digit, whatever the
 * published name minimum: the server reads it as a line and says what kind it is.
 */
import { RECIPIENT_SUGGESTIONS_DEBOUNCE_MS } from '@/hooks/useRecipientSuggestions';
import { useApiQuery } from './useApiQuery';
import { useDebounce } from './useDebounce';
import { readsAsNumber } from '@/lib/sms/sending';
import type { SmsRecipientSuggestions } from '@/types/sms';

const NOTHING: SmsRecipientSuggestions = {
  query: '',
  suggestions: [],
  typed: null,
  truncated: false,
};

/**
 * @param query - The recipient being typed.
 * @param enabled - Sending is offered and activated for this account.
 * @param minChars - The published shortest name query.
 * @returns The suggestions and the typed number's reading for exactly this query, or none.
 */
export function useSmsRecipientSuggestions(
  query: string,
  enabled: boolean,
  minChars: number
): SmsRecipientSuggestions {
  const settled = useDebounce(query, RECIPIENT_SUGGESTIONS_DEBOUNCE_MS);
  const long = settled.trim().length >= minChars || readsAsNumber(settled);
  const ask = enabled && settled === query && long;
  const { data } = useApiQuery<SmsRecipientSuggestions>('/sms/recipients', {
    componentName: 'SmsRecipientSuggestions',
    enabled: ask,
    params: { q: settled },
  });
  if (!enabled || data === undefined || data.query !== query) return NOTHING;
  return data;
}
