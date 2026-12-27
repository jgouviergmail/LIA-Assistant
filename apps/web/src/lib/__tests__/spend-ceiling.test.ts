/**
 * A spend ceiling's refusal is worded from its code, in every language.
 */
import { describe, expect, it } from 'vitest';

import {
  CEILING_MESSAGE_KEYS,
  INSTANCE_BUDGET_EXHAUSTED,
  USAGE_LIMIT_EXCEEDED,
  ceilingMessageKey,
} from '@/lib/spend-ceiling';
import de from '../../../locales/de/translation.json';
import en from '../../../locales/en/translation.json';
import es from '../../../locales/es/translation.json';
import fr from '../../../locales/fr/translation.json';
import itLocale from '../../../locales/it/translation.json';
import zh from '../../../locales/zh/translation.json';

/** The value a dotted key names in a locale, or undefined. */
function valueAt(locale: unknown, key: string): unknown {
  return key
    .split('.')
    .reduce<unknown>(
      (node, part) =>
        typeof node === 'object' && node !== null
          ? (node as Record<string, unknown>)[part]
          : undefined,
      locale
    );
}

describe('ceilingMessageKey', () => {
  it('names the sentence of the account limit', () => {
    expect(ceilingMessageKey(USAGE_LIMIT_EXCEEDED)).toBe('errors.chat.usage_limit_exceeded');
  });

  it('names another sentence for the instance pause', () => {
    expect(ceilingMessageKey(INSTANCE_BUDGET_EXHAUSTED)).toBe(
      'errors.chat.instance_budget_exhausted'
    );
  });

  it.each([undefined, null, '', 'stream_error', 'hitl_decision_stale', 42, {}, 'toString'])(
    'reads %j as no ceiling',
    code => {
      expect(ceilingMessageKey(code)).toBeUndefined();
    }
  );

  it('carries the codes the server names a ceiling by', () => {
    // Mirrors USAGE_LIMIT_EXCEEDED_ERROR_CODE and INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE
    // (apps/api/src/core/constants.py): a code renamed there reads as no ceiling here.
    expect(Object.keys(CEILING_MESSAGE_KEYS).sort()).toEqual([
      'instance_budget_exhausted',
      'usage_limit_exceeded',
    ]);
  });

  it.each(Object.values(CEILING_MESSAGE_KEYS))('%s is a sentence in the six languages', key => {
    for (const locale of [en, fr, de, es, itLocale, zh]) {
      const sentence = valueAt(locale, key);
      expect(typeof sentence).toBe('string');
      expect((sentence as string).trim().length).toBeGreaterThan(10);
    }
  });
});
