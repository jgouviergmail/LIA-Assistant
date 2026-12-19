/**
 * What the production build type-checks reaches only what it installs (deploy of 2026-12-15).
 *
 * `next build` type-checks the shipped code under `src/` (`tsconfig.build.json`) and
 * `task lint:frontend` every file under it, its tests included (`tsconfig.json`), and each checks
 * every module those files import, wherever it lives: `exclude` keeps a file out of the starting
 * set, never out of an import's reach. A unit test sharing an e2e fixture pulls the fixture, and
 * whatever it imports, into the lint's check; a shipped module, into the build's. The workstation
 * resolves a package the e2e suite installs (its `e2e/node_modules` sits in the tree, the dev
 * container mounts it); neither the production builder (`**\/node_modules` is outside its context,
 * and it installs the web package alone) nor the CI's lint (the pnpm workspace, which the e2e
 * suite is not part of) ever does. Measured: `e2e/fixtures/clock.ts` imported `@playwright/test`
 * for one type, every local check passed, and the production build died at « Running
 * TypeScript » (TS2307), when it still checked the tests.
 *
 * From `src/`, the guard follows each relative import that leaves it, module after module, and
 * refuses a package a module it reached imports unless the web package declares it (or its
 * `@types`) or Node ships it.
 */
import fs from 'node:fs';
import { builtinModules } from 'node:module';
import path from 'node:path';
import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const WEB_ROOT = path.resolve(__dirname, '../..');

/** What a specifier may name, in the order the compiler tries: as written, then completed. */
const COMPLETIONS = ['', '.ts', '.tsx', '.d.ts', '/index.ts', '/index.tsx'] as const;

/** A file tree: the text of a file, or undefined where there is none. */
type ReadFile = (file: string) => string | undefined;

/** Every module and type package a source names, as the compiler pre-processes it. */
function specifiers(source: string): string[] {
  const info = ts.preProcessFile(source, true, true);
  return [...info.importedFiles, ...info.typeReferenceDirectives].map(
    reference => reference.fileName.split(/[?#]/, 1)[0]
  );
}

/** The package a bare specifier names: its scope and name, never a subpath. */
function packageOf(specifier: string): string {
  const parts = specifier.split('/');
  return specifier.startsWith('@') ? parts.slice(0, 2).join('/') : parts[0];
}

/** The `@types` package that types a package (`@scope/name` → `@types/scope__name`). */
function typesOf(name: string): string {
  return `@types/${name.startsWith('@') ? name.slice(1).replace('/', '__') : name}`;
}

/** Whether the builder resolves a bare specifier: Node ships it, or the web package declares it. */
function installed(specifier: string, declared: ReadonlySet<string>): boolean {
  const name = packageOf(specifier);
  return (
    specifier.startsWith('node:') ||
    builtinModules.includes(name) ||
    declared.has(name) ||
    declared.has(typesOf(name))
  );
}

function resolve(read: ReadFile, from: string, specifier: string): string | undefined {
  const base = path.resolve(path.dirname(from), specifier);
  return COMPLETIONS.map(completion => base + completion).find(file => read(file) !== undefined);
}

/**
 * Every bare import of a module outside `src/`, reached from `starts` by relative imports, that the
 * builder would not resolve: `module -> specifier`, the module relative to `root`.
 */
export function undeclaredReach(
  read: ReadFile,
  root: string,
  starts: readonly string[],
  declared: ReadonlySet<string>
): string[] {
  const srcRoot = path.join(root, 'src');
  const outside = (file: string) => !file.startsWith(srcRoot + path.sep);
  const reached: string[] = [];
  const seen = new Set<string>();
  const follow = (from: string, specifier: string) => {
    const target = resolve(read, from, specifier);
    if (target && outside(target) && !seen.has(target)) {
      seen.add(target);
      reached.push(target);
    }
  };
  for (const start of starts) {
    for (const specifier of specifiers(read(start) ?? '')) {
      if (specifier.startsWith('.')) follow(start, specifier);
    }
  }
  const refused: string[] = [];
  // `reached` grows while it is read: each module adds the ones it imports.
  for (let index = 0; index < reached.length; index += 1) {
    const importer = reached[index];
    for (const specifier of specifiers(read(importer) ?? '')) {
      if (specifier.startsWith('.')) follow(importer, specifier);
      else if (!specifier.startsWith('@/') && !installed(specifier, declared)) {
        const shown = path.relative(root, importer).split(path.sep).join('/');
        refused.push(`${shown} -> ${specifier}`);
      }
    }
  }
  return refused;
}

function readFile(file: string): string | undefined {
  try {
    return fs.statSync(file).isFile() ? fs.readFileSync(file, 'utf8') : undefined;
  } catch {
    return undefined;
  }
}

function sourceFiles(directory: string): string[] {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) return entry.name === 'node_modules' ? [] : sourceFiles(full);
    return /\.tsx?$/.test(entry.name) ? [full] : [];
  });
}

function webPackages(): Set<string> {
  const manifest: {
    dependencies?: Record<string, string>;
    devDependencies?: Record<string, string>;
  } = JSON.parse(fs.readFileSync(path.join(WEB_ROOT, 'package.json'), 'utf8'));
  return new Set([
    ...Object.keys(manifest.dependencies ?? {}),
    ...Object.keys(manifest.devDependencies ?? {}),
  ]);
}

describe('what the production build type-checks reaches only what it installs', () => {
  it('refuses a package a fixture shared with a unit test imports, the web not installing it', () => {
    const root = path.resolve('/web');
    const files = new Map([
      [path.join(root, 'src/a.test.ts'), "import { pinned } from '../e2e/fixtures/clock';"],
      [
        path.join(root, 'e2e/fixtures/clock.ts'),
        [
          "import type { BrowserContext } from '@playwright/test';",
          "import { fs } from 'node:fs';",
          "import { z } from 'zod';",
          "import { mock } from './mock';",
        ].join('\n'),
      ],
      [path.join(root, 'e2e/fixtures/mock.ts'), "import AxeBuilder from '@axe-core/playwright';"],
    ]);
    const reach = undeclaredReach(
      file => files.get(file),
      root,
      [path.join(root, 'src/a.test.ts')],
      new Set(['zod'])
    );
    expect(reach).toEqual([
      'e2e/fixtures/clock.ts -> @playwright/test',
      'e2e/fixtures/mock.ts -> @axe-core/playwright',
    ]);
  });

  // It reads and pre-processes every file under src/ (5,100 on 2026-12-19): 21.6 s on the CI
  // runner, past the suite's 15 s default. The limit is a hang detector sized from that measure.
  it('reaches, from src/, no package the web package does not install', () => {
    const starts = sourceFiles(path.join(WEB_ROOT, 'src'));
    expect(starts.length).toBeGreaterThan(0);
    expect(
      undeclaredReach(readFile, WEB_ROOT, starts, webPackages()),
      'A module outside src/ that a file under src/ imports is type-checked by the production ' +
        'build or the CI lint, which install the web package alone: type what it needs ' +
        'structurally, or move the import out of the module src/ reaches.'
    ).toEqual([]);
  }, 60_000);
});
