/** The files the guide's tests compare, read as they are on disk today. */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { isTranslationTree, type TranslationTree } from '@/i18n/scoped-translations';
import type { Language } from '@/i18n/settings';

import type { GuideTranslate } from '../references';
import type { GuideTexts } from '../texts';

/** One language of the guide, with the fingerprints of the French it translates. */
export type GuideFile = GuideTexts & { readonly src?: Readonly<Record<string, string>> };

function readJson<T>(...path: readonly string[]): T {
  return JSON.parse(readFileSync(join(process.cwd(), ...path), 'utf8')) as T;
}

/** The guide's words in one language. */
export function guideFile(lng: Language): GuideFile {
  return readJson('src', 'data', 'user-guide', 'text', `${lng}.json`);
}

/** The interface's labels in one language; an unknown key comes back as itself, as in i18next. */
export function labelsOf(lng: Language): GuideTranslate {
  const catalogue = readJson<TranslationTree>('locales', lng, 'translation.json');
  return key => {
    const label = key
      .split('.')
      .reduce<unknown>((node, part) => (isTranslationTree(node) ? node[part] : null), catalogue);
    return typeof label === 'string' ? label : key;
  };
}

/** Every string a value holds, however deep. */
export function stringsIn(value: unknown): readonly string[] {
  if (typeof value === 'string') return [value];
  if (Array.isArray(value)) return value.flatMap(stringsIn);
  return isTranslationTree(value) ? Object.values(value).flatMap(stringsIn) : [];
}
