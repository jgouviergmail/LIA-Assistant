/**
 * Ignored-sources guard — git hides no source file of the two applications.
 *
 * Measured 2026-12-08. A route handler was written as `src/app/api/build/route.ts`.
 * The root `.gitignore` carries the Python template's `build/`, unanchored, so the
 * file matched it: it never showed in `git status`, would never have been committed,
 * and the deployment bundle (which carries `apps/web` as git holds it) would have
 * shipped without it. The route answered on the workstation, where the file exists,
 * and would have answered 404 everywhere else. Nothing imports a route file, so the
 * tracked-imports guard had nothing to follow either. The same rule would hide a
 * Python package named `build` under `apps/api/src`.
 *
 * A name is not a reason to disappear: whatever git ignores under either source tree
 * is refused here, bytecode caches apart. The repair is to rename the file or its
 * folder, or to anchor the rule that hides it (`git check-ignore -v <path>` names it).
 */

import { execFileSync } from 'node:child_process';
import path from 'node:path';

import { describe, expect, it } from 'vitest';

const REPO_ROOT = path.resolve(__dirname, '../../../..');
const SOURCE_TREES = ['apps/web/src', 'apps/api/src'] as const;
/** What an interpreter writes beside the sources, and git rightly ignores. */
const BYTECODE = /(?:^|\/)__pycache__\/|\.pyc$/;

/** Every file under the source trees that an ignore rule hides from git. */
function ignoredSources(): string[] {
  return execFileSync(
    'git',
    ['ls-files', '--others', '--ignored', '--exclude-standard', '--', ...SOURCE_TREES],
    { cwd: REPO_ROOT, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }
  )
    .split('\n')
    .filter(file => file && !BYTECODE.test(file));
}

describe('the application sources are whole in git', () => {
  it('hides no file of either source tree behind an ignore rule', () => {
    expect(
      ignoredSources(),
      'git ignores these source files, so a clone and a deployment never receive them: ' +
        'rename them, or anchor the rule that hides them (`git check-ignore -v <path>`).'
    ).toEqual([]);
  });

  it('leaves bytecode caches alone, and nothing else', () => {
    expect(BYTECODE.test('apps/api/src/core/__pycache__/config.cpython-314.pyc')).toBe(true);
    expect(BYTECODE.test('apps/api/src/core/stale.pyc')).toBe(true);
    expect(BYTECODE.test('apps/api/src/domains/build/__init__.py')).toBe(false);
    expect(BYTECODE.test('apps/web/src/app/api/build/route.ts')).toBe(false);
  });
});
