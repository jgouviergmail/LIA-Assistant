/**
 * Tracked-imports guard — a module git holds never imports a file git does not hold.
 *
 * Measured 2026-11-29. The promotional film's seven shared components
 * (`tools/lia-motion/src/promo/parts/`: the bento chapters, the brand mark, the
 * companion, the cosmos, the thread, the kinetic type, the application chrome)
 * had never been in the repository. The root `.gitignore` carried the Python
 * template's `parts/` (a buildout directory) unanchored, so it matched the
 * film's folder too: every scene imported `../parts/...`, the working copy
 * rendered, and a fresh clone could not build the film. Nothing read it: the
 * film tool is not type-checked by CI, and an ignored file never shows in
 * `git status`.
 *
 * The INDEX says what a clone receives. This guard reads every tracked
 * JavaScript or TypeScript module of the repository with the compiler's own
 * pre-processor (`ts.preProcessFile`: static and dynamic imports, re-exports,
 * `require`, triple-slash references — never a specifier quoted in a string or
 * a comment) and refuses a relative one whose target git does not hold.
 * Dependencies (`node_modules`) are never tracked, by design, and are not read.
 */

import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const REPO_ROOT = path.resolve(__dirname, '../../../..');

/** The modules whose relative imports are resolved. */
const MODULE_EXTENSIONS = ['.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs'] as const;

/** What a specifier without an extension may name, in the order resolvers try. */
const IMPLICIT_EXTENSIONS = [...MODULE_EXTENSIONS, '.d.ts', '.json'] as const;

/** A compiled specifier names its TypeScript source (NodeNext resolution). */
const COMPILED_TO_SOURCE: Readonly<Record<string, readonly string[]>> = {
  '.js': ['.ts', '.tsx'],
  '.jsx': ['.tsx'],
  '.mjs': ['.mts'],
  '.cjs': ['.cts'],
};

function trackedFiles(): Set<string> {
  const listing = execFileSync('git', ['ls-files', '-z'], {
    cwd: REPO_ROOT,
    maxBuffer: 256 * 1024 * 1024,
  });
  return new Set(listing.toString('utf8').split('\0').filter(Boolean));
}

function isModule(file: string): boolean {
  return MODULE_EXTENSIONS.some(extension => file.endsWith(extension));
}

/** The relative specifiers a module names, as the compiler pre-processes it. */
export function relativeSpecifiers(source: string): string[] {
  const info = ts.preProcessFile(source, true, true);
  return [...info.importedFiles, ...info.referencedFiles]
    .map(reference => reference.fileName.split(/[?#]/, 1)[0])
    .filter(specifier => specifier.startsWith('./') || specifier.startsWith('../'));
}

/** Whether a relative specifier names a tracked file, the way a resolver reads it. */
export function resolves(
  importer: string,
  specifier: string,
  tracked: ReadonlySet<string>
): boolean {
  const target = path.posix.normalize(path.posix.join(path.posix.dirname(importer), specifier));
  if (target.split('/').includes('node_modules')) return true;
  const extension = path.posix.extname(target);
  const stem = target.slice(0, target.length - extension.length);
  const candidates = [
    target,
    ...(COMPILED_TO_SOURCE[extension] ?? []).map(source => stem + source),
    ...IMPLICIT_EXTENSIONS.map(implicit => target + implicit),
    ...IMPLICIT_EXTENSIONS.map(implicit => `${target}/index${implicit}`),
  ];
  return candidates.some(candidate => tracked.has(candidate));
}

function unresolvedImports(tracked: ReadonlySet<string>): string[] {
  const missing: string[] = [];
  for (const importer of [...tracked].sort()) {
    if (!isModule(importer)) continue;
    const absolute = path.join(REPO_ROOT, importer);
    if (!fs.existsSync(absolute)) continue; // tracked, deleted in the working tree
    for (const specifier of relativeSpecifiers(fs.readFileSync(absolute, 'utf8'))) {
      if (!resolves(importer, specifier, tracked)) missing.push(`${importer} -> ${specifier}`);
    }
  }
  return missing;
}

describe('every relative import of a tracked module is tracked', () => {
  it('refuses an import whose target git does not hold', () => {
    const missing = unresolvedImports(trackedFiles());
    expect(
      missing,
      'These tracked modules import files git does not hold, so a fresh clone cannot build them. ' +
        'Stage the files, or anchor the ignore rule that hides them (`git check-ignore -v <path>` names it).'
    ).toEqual([]);
  }, 120_000);

  it('reads the film that motivated it, so it is not vacuous', () => {
    const tracked = trackedFiles();
    const film = 'tools/lia-motion/src/promo/PromoFilm.tsx';
    expect(tracked.has(film)).toBe(true);
    const specifiers = relativeSpecifiers(fs.readFileSync(path.join(REPO_ROOT, film), 'utf8'));
    expect(specifiers.some(specifier => specifier.startsWith('./parts/'))).toBe(true);
    expect(specifiers.filter(specifier => !resolves(film, specifier, tracked))).toEqual([]);
  });
});

describe('the resolution the guard applies', () => {
  it('refuses a component git does not hold', () => {
    expect(
      resolves('film/scenes/Spaces.tsx', '../parts/Bento', new Set(['film/scenes/Spaces.tsx']))
    ).toBe(false);
  });

  it('resolves implicit extensions, folder indexes and compiled names', () => {
    const tracked = new Set([
      'film/parts/Bento.tsx',
      'film/timing.ts',
      'film/scenes/spaces/index.ts',
      'film/sound.ts',
    ]);
    const importer = 'film/scenes/Chapters.tsx';
    expect(resolves(importer, '../parts/Bento', tracked)).toBe(true);
    expect(resolves(importer, '../timing.ts', tracked)).toBe(true);
    expect(resolves(importer, './spaces', tracked)).toBe(true);
    expect(resolves(importer, '../sound.js', tracked)).toBe(true);
  });

  it('never reads a dependency as a missing file', () => {
    expect(
      resolves('scripts/catalogue.cjs', '../apps/web/node_modules/typescript', new Set())
    ).toBe(true);
  });

  it('reads imports, never a specifier quoted in a string or a comment', () => {
    const source = [
      "// import { gone } from './gone';",
      "/* export * from '../hidden' */",
      "import React from 'react';",
      "import { a } from '@/lib/a';",
      "import raw from './b?raw';",
      "export { c } from '../c';",
      "const d = await import('./d');",
      "const e = require('../e');",
      'const fixture = "import { f } from \'./f\';";',
      "const g = `export * from './g';`;",
      "const text = <p>J’ai fini, d'accord</p>;",
    ].join('\n');
    expect(relativeSpecifiers(source)).toEqual(['./b', '../c', './d', '../e']);
  });
});
