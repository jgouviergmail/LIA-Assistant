'use client';

/**
 * The one mobile line a person's name finds among their contacts, when it is the only one
 * (owner 2026-12-14: « le contact de la réponse doit déjà être validé »).
 *
 * An answer to an SMS whose sender is a NAME (what an iPhone gives for a contact it knows)
 * starts with that line chosen: who it goes to stands validated, a chip showing its line, and
 * the person may still take it back. Never a guess — several lines, a list the server cut, or
 * a typed number choose nothing, and the field opens on the search instead. Asked once, with
 * the search the field itself would run (`/sms/recipients`), before the field opens.
 */
import { useApiQuery } from '@/hooks/useApiQuery';
import type { SmsRecipient } from '@/components/sms/SmsRecipientField';
import type { SmsRecipientSuggestions } from '@/types/sms';

export interface SoleRecipient {
  /** Whether the search answered, or could not run: the field may open. */
  settled: boolean;
  /** The one line found, when there is exactly one. */
  sole: SmsRecipient | null;
}

/**
 * @param name The name the answered SMS came from.
 * @param enabled Whether to look (a thread's own line needs no search; a name shorter than the
 *   published shortest query is never searched).
 * @returns Whether the field may open, and the line to start with.
 */
export function useSmsSoleRecipient(name: string, enabled: boolean): SoleRecipient {
  const { data, loading } = useApiQuery<SmsRecipientSuggestions>('/sms/recipients', {
    componentName: 'SmsSoleRecipient',
    enabled,
    params: { q: name },
  });
  if (!enabled) return { settled: true, sole: null };
  if (loading) return { settled: false, sole: null };
  const only =
    data && !data.truncated && !data.typed?.line && data.suggestions.length === 1
      ? data.suggestions[0]
      : null;
  return { settled: true, sole: only ? { line: only.line, name: only.name } : null };
}
