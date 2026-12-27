/**
 * The public pages' intro texts put each sentence on its own line (owner, 2026-12-20: « aller à
 * la ligne après chaque point »). The break lives in the text (`\n`, drawn by
 * `whitespace-pre-line` where the text is shown), so it holds in all six languages and survives
 * every translation: a translator who joins two sentences with a space is refused here.
 */

import { describe, expect, it } from 'vitest';

import deTree from '../../../../../locales/de/translation.json';
import enTree from '../../../../../locales/en/translation.json';
import esTree from '../../../../../locales/es/translation.json';
import frTree from '../../../../../locales/fr/translation.json';
import itTree from '../../../../../locales/it/translation.json';
import zhTree from '../../../../../locales/zh/translation.json';

/** The intro texts of several sentences, by dotted key. */
export const SENTENCE_PER_LINE_KEYS = [
  'landing.home.hero.lede',
  'landing.home.day.footer',
  'landing.home.why.lede',
  'showroom.access.mosaic.lede',
  'showroom.access.after.lede',
  'showroom.access.paused_note',
  'showroom.access.email.body',
] as const;

const LOCALES = {
  fr: frTree,
  en: enTree,
  de: deTree,
  es: esTree,
  it: itTree,
  zh: zhTree,
} as const;

function read(tree: unknown, dotted: string): string {
  let node: unknown = tree;
  for (const part of dotted.split('.')) {
    if (typeof node !== 'object' || node === null || !(part in node)) {
      throw new Error(`missing ${dotted}`);
    }
    node = (node as Record<string, unknown>)[part];
  }
  if (typeof node !== 'string') throw new Error(`${dotted} is not a text`);
  return node;
}

describe('one sentence per line in the intro texts', () => {
  it.each(Object.entries(LOCALES))('%s breaks the line after each sentence', (_lng, tree) => {
    for (const key of SENTENCE_PER_LINE_KEYS) {
      const text = read(tree, key);
      // A sentence end followed by spaces (not a line break) and a capital is two sentences
      // on one line.
      expect(text, key).not.toMatch(/[.!?…][^\S\n]+(?=\p{Lu})/u);
      expect(text.split('\n').length, key).toBeGreaterThan(1);
    }
  });
});
