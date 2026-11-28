/** Reuse the typed, hermetic World authority in the isolated Playwright container. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import Module, { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const [repo, output, baseUrl = 'http://127.0.0.1:3137'] = process.argv.slice(2);
if (!repo || !output || !['127.0.0.1', 'localhost'].includes(new URL(baseUrl).hostname))
  throw new Error('Use REPO OUTPUT LOCAL_URL');
const packageRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(packageRoot, 'package.json'));
const ts = require('typescript');
// The compiled web tree mirrors the repository's layout beside a link to the real API
// tree: a fixture that reads a server file by its relative path (the Language Quarter's
// cast) reads the real one.
const mirror = path.join(packageRoot, 'world-compiled');
const compiled = path.join(mirror, 'apps', 'web');
fs.rmSync(mirror, { recursive: true, force: true });
fs.mkdirSync(path.join(mirror, 'apps'), { recursive: true });
fs.symlinkSync(path.join(repo, 'apps', 'api'), path.join(mirror, 'apps', 'api'), 'dir');
const options = {
  outDir: compiled,
  rootDir: path.join(repo, 'apps/web'),
  module: ts.ModuleKind.Node16,
  moduleResolution: ts.ModuleResolutionKind.Node16,
  target: ts.ScriptTarget.ES2022,
  strict: true,
  esModuleInterop: true,
  skipLibCheck: true,
  paths: {
    '@/*': [path.join(repo, 'apps/web/src/*')],
    zod: [path.join(packageRoot, 'node_modules/zod')],
    '@playwright/test': [path.join(packageRoot, 'node_modules/@playwright/test')],
  },
  typeRoots: [path.join(packageRoot, 'node_modules/@types')],
  types: ['node'],
};
const program = ts.createProgram(
  [path.join(repo, 'apps/web/e2e/capture/world-screenshot.ts')],
  options
);
const diagnostics = ts.getPreEmitDiagnostics(program);
if (diagnostics.length)
  throw new Error(
    ts.formatDiagnosticsWithColorAndContext(diagnostics, {
      getCanonicalFileName: n => n,
      getCurrentDirectory: () => packageRoot,
      getNewLine: () => '\n',
    })
  );
program.emit();
// TypeScript never rewrites an import path: the compiled fixtures keep their `@/` imports
// (the Language Quarter's data reaches `@/i18n/settings`). Resolve the alias as the
// application's bundler does, onto the compiled sources.
const resolveFilename = Module._resolveFilename;
Module._resolveFilename = function (request, ...rest) {
  const aliased = request.startsWith('@/') ? path.join(compiled, 'src', request.slice(2)) : request;
  return resolveFilename.call(this, aliased, ...rest);
};
const { captureWorld } = require(path.join(compiled, 'e2e/capture/world-screenshot.js'));
const { chromium } = require('@playwright/test');
const browserDir = fs.readdirSync('/ms-playwright').find(n => /^chromium-\d+$/.test(n));
const browser = await chromium.launch({
  executablePath: `/ms-playwright/${browserDir}/chrome-linux64/chrome`,
  args: ['--disable-background-networking'],
});
fs.mkdirSync(output, { recursive: true });
const page = await browser.newPage({
  viewport: { width: 1600, height: 1050 },
  locale: 'en-US',
  timezoneId: 'Europe/Paris',
  serviceWorkers: 'block',
});
try {
  const report = await captureWorld(page, baseUrl, output);
  const bytes = fs.readFileSync(path.join(output, 'lia-world.jpg'));
  report.images = [
    {
      file: 'lia-world.jpg',
      width: 1600,
      height: 1050,
      sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
    },
  ];
  report.capturedAt = new Date().toISOString();
  fs.writeFileSync(
    path.join(output, 'capture-report.json'),
    JSON.stringify(report, null, 2) + '\n'
  );
  console.log('Captured the real World with fictional people. Visual review required.');
} catch (error) {
  await page.screenshot({ path: path.join(output, 'failure.png') });
  console.error((await page.locator('body').innerText()).slice(0, 5000));
  throw error;
} finally {
  // Closing the page first ends what it owns (the mocked World socket's pulse).
  try {
    await page.close();
  } finally {
    await browser.close();
  }
}
