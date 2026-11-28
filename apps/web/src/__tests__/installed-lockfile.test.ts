/**
 * The installed-versus-lockfile gate: what it reads out of the lockfile, and what it
 * calls drift. On 2026-11-18 a workstation still had i18next 26 installed when the
 * lockfile pinned 27: every local check was green, the production build was red.
 */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import { drift, pinnedVersions } from '../../scripts/installed-lockfile.mjs';

const LOCK = [
  "lockfileVersion: '9.0'",
  '',
  'importers:',
  '',
  '  .: {}',
  '',
  '  apps/mobile:',
  '    dependencies:',
  '      i18next:',
  '        specifier: 1.0.0',
  '        version: 1.0.0',
  '',
  '  apps/web:',
  '    dependencies:',
  "      '@dnd-kit/core':",
  '        specifier: 6.3.1',
  '        version: 6.3.1(react-dom@19.3.1(react@19.3.1))(react@19.3.1)',
  '      i18next:',
  '        specifier: 27.1.3',
  '        version: 27.1.3(typescript@6.0.3)',
  '      shared:',
  '        specifier: workspace:*',
  '        version: link:../../packages/shared',
  '      string-width-cjs:',
  '        specifier: npm:string-width@4.2.3',
  '        version: string-width@4.2.3',
  '    devDependencies:',
  '      vitest:',
  '        specifier: 4.1.12',
  '        version: 4.1.12',
  '    optionalDependencies:',
  '      fsevents:',
  '        specifier: 2.3.3',
  '        version: 2.3.3',
  '',
  'packages:',
  '',
  '  i18next@26.0.0:',
  '    resolution: {integrity: sha512-x}',
].join('\n');

describe('pinnedVersions', () => {
  it('reads the direct dependencies of one importer, peers and links set aside', () => {
    expect(pinnedVersions(LOCK, 'apps/web')).toEqual([
      { name: '@dnd-kit/core', version: '6.3.1', optional: false },
      { name: 'i18next', version: '27.1.3', optional: false },
      { name: 'string-width-cjs', version: '4.2.3', optional: false },
      { name: 'vitest', version: '4.1.12', optional: false },
      { name: 'fsevents', version: '2.3.3', optional: true },
    ]);
  });

  it('never reads another importer or the package index as this one', () => {
    expect(pinnedVersions(LOCK, 'apps/mobile')).toEqual([
      { name: 'i18next', version: '1.0.0', optional: false },
    ]);
    expect(() => pinnedVersions(LOCK, 'apps/absent')).toThrow('apps/absent');
    expect(() => pinnedVersions('packages: {}', 'apps/web')).toThrow('No importers');
  });

  it('reads the real lockfile of this repository', () => {
    const text = readFileSync(resolve(process.cwd(), '../../pnpm-lock.yaml'), 'utf8');
    const pinned = pinnedVersions(text, 'apps/web');
    expect(pinned.length).toBeGreaterThan(40);
    const manifest = JSON.parse(readFileSync(resolve(process.cwd(), 'package.json'), 'utf8'));
    // Every pinned name is a direct dependency the manifest declares.
    const declared = new Set(
      Object.keys({
        ...manifest.dependencies,
        ...manifest.devDependencies,
        ...manifest.optionalDependencies,
      })
    );
    for (const item of pinned) expect(declared.has(item.name), item.name).toBe(true);
    for (const item of pinned) expect(item.version, item.name).toMatch(/^\d+\.\d+\.\d+/);
  });
});

describe('drift', () => {
  const pinned = pinnedVersions(LOCK, 'apps/web');
  const at = (versions: Record<string, string>) => (name: string) => versions[name] ?? null;

  it('finds nothing when every package is installed as pinned', () => {
    expect(
      drift(
        pinned,
        at({
          '@dnd-kit/core': '6.3.1',
          i18next: '27.1.3',
          'string-width-cjs': '4.2.3',
          vitest: '4.1.12',
          fsevents: '2.3.3',
        })
      )
    ).toEqual([]);
  });

  it('names a package installed at another version, and one not installed at all', () => {
    expect(
      drift(
        pinned,
        at({ '@dnd-kit/core': '6.3.1', i18next: '26.4.7', 'string-width-cjs': '4.2.3' })
      )
    ).toEqual([
      { name: 'i18next', pinned: '27.1.3', installed: '26.4.7' },
      { name: 'vitest', pinned: '4.1.12', installed: null },
    ]);
  });

  it('lets an optional dependency be absent from this platform, never installed wrong', () => {
    const all = {
      '@dnd-kit/core': '6.3.1',
      i18next: '27.1.3',
      'string-width-cjs': '4.2.3',
      vitest: '4.1.12',
    };
    expect(drift(pinned, at(all))).toEqual([]);
    expect(drift(pinned, at({ ...all, fsevents: '2.3.2' }))).toEqual([
      { name: 'fsevents', pinned: '2.3.3', installed: '2.3.2' },
    ]);
  });
});
