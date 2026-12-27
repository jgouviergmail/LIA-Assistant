/**
 * Which translations of the user guide are behind their French.
 *
 * The guide's words live in `src/data/user-guide/text/<lng>.json`, French being
 * the source. Every other file opens with `src`: for each part of the guide (the
 * welcome, the first steps, the pages, one chapter), the fingerprint of the
 * French it translates. A French sentence that changes leaves its translations
 * behind, and `src/lib/user-guide/__tests__/texts.guard.test.ts` names them until
 * they are redone and recorded. Pure functions; the command is
 * `user-guide-stamp.mjs`.
 */
import { createHash } from 'node:crypto';

/** The language the others translate. */
export const GUIDE_SOURCE = 'fr';

/** The languages that translate it. */
export const GUIDE_TRANSLATIONS = ['en', 'de', 'es', 'it', 'zh'];

const STAMPS = /^\{\r?\n {2}"src": \{[^}]*\},\r?\n/;

/**
 * The parts a translation is redone and recorded by.
 *
 * @param {{ welcome: unknown, first_steps: unknown, pages: unknown, chapters: object }} texts
 *   - One language's file.
 * @returns {Record<string, unknown>} Each part under its name: a chapter's is its id.
 */
export function guideParts({ welcome, first_steps, pages, chapters }) {
  return { welcome, first_steps, pages, ...chapters };
}

/**
 * What identifies a part's French.
 *
 * @param {unknown} part - A part, as the file holds it.
 * @returns {string} A short digest.
 */
export function fingerprint(part) {
  return createHash('sha256').update(JSON.stringify(part)).digest('hex').slice(0, 12);
}

/**
 * The parts whose French is no longer the one a language translated.
 *
 * @param {Parameters<typeof guideParts>[0]} source - The French file.
 * @param {{ src?: Record<string, string> }} translation - Another language's file.
 * @returns {string[]} Their names, in the guide's order.
 */
export function partsBehind(source, translation) {
  const stamps = translation.src ?? {};
  return Object.entries(guideParts(source))
    .filter(([name, part]) => stamps[name] !== fingerprint(part))
    .map(([name]) => name);
}

/**
 * The stamps of a translation once some of its parts have been redone. Built from
 * the parts that exist: the stamp of a removed chapter goes with it.
 *
 * @param {Parameters<typeof guideParts>[0]} source - The French file.
 * @param {{ src?: Record<string, string> }} translation - Another language's file.
 * @param {readonly string[]} redone - The parts translated again.
 * @returns {Record<string, string>} One stamp per part, in the guide's order.
 */
export function stampsAfter(source, translation, redone) {
  return Object.fromEntries(
    Object.entries(guideParts(source)).map(([name, part]) => [
      name,
      redone.includes(name) ? fingerprint(part) : (translation.src?.[name] ?? ''),
    ])
  );
}

/**
 * A file with its stamps replaced, and not another character changed.
 *
 * @param {string} text - The file.
 * @param {Record<string, string>} stamps - The new stamps, in the guide's order.
 * @returns {string} The file to write.
 */
export function withStamps(text, stamps) {
  if (!STAMPS.test(text)) throw new Error('The file does not open with its "src" object.');
  const eol = text.includes('\r\n') ? '\r\n' : '\n';
  const lines = Object.entries(stamps).map(([name, stamp]) => `    "${name}": "${stamp}"`);
  const block = ['{', '  "src": {', lines.join(`,${eol}`), '  },', ''].join(eol);
  return text.replace(STAMPS, () => block);
}
