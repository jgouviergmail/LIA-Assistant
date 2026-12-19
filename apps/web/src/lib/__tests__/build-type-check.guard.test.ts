/**
 * The production build type-checks the shipped code, and only the lint checks the tests.
 *
 * Since 16.5, `next build` runs the project-local `tsc` on the configuration
 * `typescript.tsconfigPath` names, whole: tests included, where the in-process checker
 * of 16.4 left them out. With them the build ran out of the CI runner's default 4 GB
 * heap, in the E2E job and in the production image alike (2026-12-19); without them it
 * peaks at 2.8 GB. The guard reads what TypeScript itself expands from each
 * configuration, never the spelling of a glob: the build reads no test file and no
 * route type of a running dev server, and drops nothing else the lint checks.
 */

import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const WEB = path.resolve(__dirname, '../../..');
const BUILD_CONFIG = 'tsconfig.build.json';

/** A test file, as Next's in-process checker recognised one before 16.5. */
const TEST_FILE = /(?:^|\/)__(?:tests|mocks)__\/|\.(?:test|spec)\.[^/]+$/;
/** The route types of a dev server, which a build never reads. */
const DEV_ROUTE_TYPES = /^\.next\/dev\/types\//;
/** The test runner's own configuration. */
const TEST_RUNNER_CONFIG = 'vitest.config.mts';

/** The files a configuration hands to `tsc`, relative to apps/web. */
function rootsOf(configFile: string): string[] {
  const parsed = ts.getParsedCommandLineOfConfigFile(
    path.join(WEB, configFile),
    {},
    {
      ...ts.sys,
      onUnRecoverableConfigFileDiagnostic: diagnostic => {
        throw new Error(ts.flattenDiagnosticMessageText(diagnostic.messageText, '\n'));
      },
    }
  );
  if (!parsed) throw new Error(`${configFile} could not be read`);
  return parsed.fileNames.map(file => path.relative(WEB, file).split(path.sep).join('/'));
}

describe('the build type-checks the shipped code', () => {
  it('names its own configuration', async () => {
    const { default: config } = await import('../../../next.config');
    expect(config.typescript?.tsconfigPath).toBe(BUILD_CONFIG);
  });

  it('reads no test file, where the lint reads every one', () => {
    const linted = rootsOf('tsconfig.json');
    const built = rootsOf(BUILD_CONFIG);
    // The detector sees the tests where they are: the lint's own configuration.
    expect(linted.filter(file => TEST_FILE.test(file)).length).toBeGreaterThan(1000);
    expect(built.filter(file => TEST_FILE.test(file) || DEV_ROUTE_TYPES.test(file))).toEqual([]);
    expect(built).not.toContain(TEST_RUNNER_CONFIG);
  });

  it('drops nothing else the lint checks', () => {
    const built = new Set(rootsOf(BUILD_CONFIG));
    const dropped = rootsOf('tsconfig.json').filter(
      file =>
        !built.has(file) &&
        !TEST_FILE.test(file) &&
        !DEV_ROUTE_TYPES.test(file) &&
        file !== TEST_RUNNER_CONFIG
    );
    expect(dropped).toEqual([]);
  });
});
