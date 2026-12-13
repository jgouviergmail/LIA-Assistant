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
 *
 * Measured 2026-12-08: an import through a path alias (`@/lib/server-answer`) was
 * not read, so a change committed without the new module it imports passed here
 * and failed every clone. An aliased specifier is now mapped by the nearest
 * project's `tsconfig.json` (`compilerOptions.paths`) and resolved the same way.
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

/** Every specifier a module names, as the compiler pre-processes it, query left out. */
export function importSpecifiers(source: string): string[] {
  const info = ts.preProcessFile(source, true, true);
  return [...info.importedFiles, ...info.referencedFiles].map(
    reference => reference.fileName.split(/[?#]/, 1)[0]
  );
}

/** The relative specifiers a module names, as the compiler pre-processes it. */
export function relativeSpecifiers(source: string): string[] {
  return importSpecifiers(source).filter(
    specifier => specifier.startsWith('./') || specifier.startsWith('../')
  );
}

/** Whether a path of the repository names a tracked file, the way a resolver reads it. */
export function resolvesTarget(target: string, tracked: ReadonlySet<string>): boolean {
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

/** Whether a relative specifier names a tracked file, the way a resolver reads it. */
export function resolves(
  importer: string,
  specifier: string,
  tracked: ReadonlySet<string>
): boolean {
  return resolvesTarget(
    path.posix.normalize(path.posix.join(path.posix.dirname(importer), specifier)),
    tracked
  );
}

/** A path alias a project declares: what a specifier starts with, the folder it names. */
export interface PathAlias {
  prefix: string;
  target: string;
}

/**
 * The path aliases of every tracked TypeScript project, by the project's folder.
 *
 * Only the `prefix/*` form is read, the one the repository uses; a project that
 * inherits its aliases through `extends` is read through what it extends.
 */
export function projectAliases(tracked: ReadonlySet<string>): Map<string, PathAlias[]> {
  const read = (config: string): PathAlias[] => {
    const { config: parsed } = ts.readConfigFile(path.join(REPO_ROOT, config), ts.sys.readFile);
    const options = (parsed?.compilerOptions ?? {}) as {
      baseUrl?: string;
      paths?: Record<string, string[]>;
    };
    const folder = path.posix.dirname(config);
    const base = path.posix.join(folder, options.baseUrl ?? '.');
    const own = Object.entries(options.paths ?? {}).flatMap(([pattern, targets]) =>
      pattern.endsWith('/*') && targets[0]?.endsWith('/*')
        ? [
            {
              prefix: pattern.slice(0, -1),
              target: `${path.posix.normalize(path.posix.join(base, targets[0].slice(0, -2)))}/`,
            },
          ]
        : []
    );
    const parent = typeof parsed?.extends === 'string' ? parsed.extends : null;
    if (own.length || !parent?.startsWith('.')) return own;
    const inherited = path.posix.normalize(path.posix.join(folder, parent));
    return read(inherited.endsWith('.json') ? inherited : `${inherited}.json`);
  };
  const aliases = new Map<string, PathAlias[]>();
  for (const file of tracked) {
    if (path.posix.basename(file) !== 'tsconfig.json') continue;
    const declared = read(file);
    if (declared.length) aliases.set(path.posix.dirname(file), declared);
  }
  return aliases;
}

/** The path an aliased specifier names, by the nearest project's aliases; null if none applies. */
export function aliasTarget(
  importer: string,
  specifier: string,
  aliases: ReadonlyMap<string, readonly PathAlias[]>
): string | null {
  for (let folder = path.posix.dirname(importer); ; folder = path.posix.dirname(folder)) {
    const declared = aliases.get(folder);
    if (declared) {
      const alias = declared.find(candidate => specifier.startsWith(candidate.prefix));
      return alias
        ? path.posix.normalize(alias.target + specifier.slice(alias.prefix.length))
        : null;
    }
    if (folder === '.' || folder === '/' || !folder) return null;
  }
}

function unresolvedImports(tracked: ReadonlySet<string>): string[] {
  const aliases = projectAliases(tracked);
  const missing: string[] = [];
  for (const importer of [...tracked].sort()) {
    if (!isModule(importer)) continue;
    const absolute = path.join(REPO_ROOT, importer);
    if (!fs.existsSync(absolute)) continue; // tracked, deleted in the working tree
    for (const specifier of importSpecifiers(fs.readFileSync(absolute, 'utf8'))) {
      const relative = specifier.startsWith('./') || specifier.startsWith('../');
      const aliased = relative ? null : aliasTarget(importer, specifier, aliases);
      const found = relative
        ? resolves(importer, specifier, tracked)
        : aliased === null || resolvesTarget(aliased, tracked);
      if (!found) missing.push(`${importer} -> ${specifier}`);
    }
  }
  return missing;
}

describe('every relative or aliased import of a tracked module is tracked', () => {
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

  it('follows an alias to the folder the nearest project maps it to', () => {
    const aliases = new Map([
      ['web', [{ prefix: '@/', target: 'web/src/' }]],
      ['web/e2e', [{ prefix: '@/', target: 'web/src/' }]],
    ]);
    const tracked = new Set(['web/src/lib/kept.ts', 'web/src/lib/index.ts']);
    expect(aliasTarget('web/src/hooks/useThing.ts', '@/lib/kept', aliases)).toBe(
      'web/src/lib/kept'
    );
    expect(aliasTarget('web/e2e/smoke/a.spec.ts', '@/lib', aliases)).toBe('web/src/lib');
    // An import that matches no alias of its project is not the guard's to read.
    expect(aliasTarget('tools/film/a.tsx', '@/lib/kept', aliases)).toBeNull();
    expect(aliasTarget('web/src/a.ts', 'react', aliases)).toBeNull();
    // Resolved like a relative import: extensions, indexes, never an untracked file.
    expect(resolvesTarget('web/src/lib/kept', tracked)).toBe(true);
    expect(resolvesTarget('web/src/lib', tracked)).toBe(true);
    expect(resolvesTarget('web/src/lib/new-module', tracked)).toBe(false);
  });

  it('reads the aliases the repository declares, the web application among them', () => {
    const aliases = projectAliases(trackedFiles());
    expect(aliases.get('apps/web')).toEqual([{ prefix: '@/', target: 'apps/web/src/' }]);
    expect(aliases.get('apps/web/e2e')).toEqual([{ prefix: '@/', target: 'apps/web/src/' }]);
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
    expect(importSpecifiers(source)).toEqual(['react', '@/lib/a', './b', '../c', './d', '../e']);
  });
});
