import { getApiCommandErrorCode, getApiErrorStatus } from '@/lib/api-error';

/**
 * The sentence key for a request of the language store that did not go through.
 *
 * The store refuses with a closed code (`detail.error_code`, `language_learning/errors.py`); the
 * locales word each one under `languageQuarter.errors`, a backend guard holding the two tables in
 * step, so this reader never re-lists the codes. A code nobody worded yet, a failure with no answer
 * and an unknown status read as the general sentence; a person going faster than the door allows
 * is asked to wait.
 *
 * @param error - Anything a `catch` block received.
 * @param known - Whether the locales word a key (`i18n.exists`).
 * @returns The translation key to show.
 */
export function languageRefusalKey(error: unknown, known: (key: string) => boolean): string {
  if (getApiErrorStatus(error) === 429) return 'languageQuarter.errors.rate_limited';
  const code = getApiCommandErrorCode(error);
  const key = code ? `languageQuarter.errors.${code}` : null;
  return key && known(key) ? key : 'languageQuarter.errors.generic';
}
