/**
 * The name of each kind of knowledge-space document, and the way its lost
 * original comes back (ADR-395 §7): every key the two tables name resolves in
 * the six languages, carries no placeholder left for a caller to forget, and
 * an unknown kind off the wire is never treated as a known one.
 */
import { describe, expect, it } from 'vitest';

import de from '@/../locales/de/translation.json';
import en from '@/../locales/en/translation.json';
import es from '@/../locales/es/translation.json';
import fr from '@/../locales/fr/translation.json';
import it_ from '@/../locales/it/translation.json';
import zh from '@/../locales/zh/translation.json';
import {
  ORIGINAL_RECOVERY_KEYS,
  SOURCE_TYPE_LABEL_KEYS,
  isDocumentSourceType,
} from '@/lib/rag-spaces/source-types';

const LOCALES = { en, fr, de, es, it: it_, zh } as const;

function resolve(catalogue: unknown, key: string): unknown {
  let node: unknown = catalogue;
  for (const part of key.split('.')) {
    if (node === null || typeof node !== 'object' || !(part in node)) return undefined;
    node = (node as Record<string, unknown>)[part];
  }
  return node;
}

describe('knowledge-space source types', () => {
  it('name the same kinds in both tables', () => {
    expect(Object.keys(ORIGINAL_RECOVERY_KEYS).sort()).toEqual(
      Object.keys(SOURCE_TYPE_LABEL_KEYS).sort()
    );
  });

  it.each(Object.entries(LOCALES))('resolve every key in %s, as a whole sentence', (_, locale) => {
    for (const key of [
      ...Object.values(SOURCE_TYPE_LABEL_KEYS),
      ...Object.values(ORIGINAL_RECOVERY_KEYS),
    ]) {
      const value = resolve(locale, key);
      expect(typeof value, key).toBe('string');
      expect(String(value).trim(), key).not.toBe('');
      expect(String(value), key).not.toContain('{{');
    }
  });

  it('tells a known kind from one a newer server might send', () => {
    expect(isDocumentSourceType('mail')).toBe(true);
    expect(isDocumentSourceType('bookmark')).toBe(true);
    expect(isDocumentSourceType('calendar')).toBe(false);
    // An inherited name of every object is not a kind.
    expect(isDocumentSourceType('toString')).toBe(false);
  });

  it('never sends a synced copy to an upload, in English and in French', () => {
    expect(resolve(en, ORIGINAL_RECOVERY_KEYS.drive)).toBe(
      'An administrator can fetch it again from Drive.'
    );
    expect(resolve(fr, ORIGINAL_RECOVERY_KEYS.mail)).toBe(
      'Un administrateur peut le récupérer de nouveau depuis Gmail.'
    );
    expect(resolve(en, ORIGINAL_RECOVERY_KEYS.upload)).toBe('Add it again.');
  });
});
