/**
 * A refused act of the inbox analysis, as the sentence to show: the Tools' own refusal when the
 * API named one (`workbenchRefusal`), else the act's generic failure.
 */
import type { TextTranslator } from '@/i18n/types';
import { workbenchRefusal } from '@/lib/workbench/errors';

export function refusalWords(
  t: TextTranslator,
  error: unknown,
  fallback = 'workbench.mail.act_failed'
): string {
  const refusal = workbenchRefusal(error);
  return refusal ? t(refusal.key, refusal.values ?? {}) : t(fallback);
}
