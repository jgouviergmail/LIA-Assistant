/**
 * The e2e suite runs at ONE instant, E2E_NOW, never at the hour it is played.
 *
 * Journeys used to read the real clock, so each passed or failed by the hour CI reached it: the
 * inbox analysis dated a mail thirty minutes before `Date.now()` and lost its « today » when the
 * v7.0.0 run reached it at 00:01 Paris, a whole CI round lost (2026-12-14). The shared fixture now
 * shifts every page's `Date` to E2E_NOW (`e2e/fixtures/clock.ts`), and this guard holds the
 * suite to that present, by the AST:
 *
 * - `wall-clock`: no `Date.now()`, `new Date()` or `Date()` in the suite's Node code but in
 *   `fixtures/clock.ts`, the one door that maps the machine's clock onto the suite's present. A
 *   mock is dated with `e2eIso()` / `suiteNow()`, an elapsed time measured with
 *   `performance.now()`; the page's own code (a callback of `page.evaluate`, `waitForFunction`,
 *   `addInitScript`…) reads the shifted clock and stays free;
 * - `present-at-import`: `suiteNow()` / `suiteIso()` run while a journey runs, never as a module
 *   loads: nothing is pinned yet, so they would read the machine's clock (`e2eIso()` dates a fixed
 *   fact of a fixture);
 * - `install-without-instant`: a `clock.install` names its instant (none means the real clock);
 * - `outside-the-pin`: a spec that takes `test` straight from `@playwright/test` skips the shared
 *   fixture, so it shifts its context itself (`pinSuiteClock`);
 * - `unpinned-context`: a module opening a context of its own joins the journey's present
 *   (`joinSuiteClock` or `pinSuiteClock`);
 * - `real-clock-reason`: a journey on the real clock (`test.use({ realClock })`) says why, in a
 *   literal sentence.
 */
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const E2E = path.resolve(__dirname, '../../e2e');
/** The suite's own code: what the shared fixture pins. `native/` and `production/` have theirs. */
const SCOPES = ['smoke', 'a11y', 'capture', 'fixtures'];
/** The ONE module that reads the machine's clock: it computes the offset to the suite's present. */
const CLOCK_DOOR = 'fixtures/clock.ts';
/** The calls whose callback runs IN the page, on the page's (shifted) clock. */
const BROWSER_CALLBACKS = new Set([
  'evaluate',
  'evaluateAll',
  'evaluateHandle',
  'waitForFunction',
  'addInitScript',
  '$eval',
  '$$eval',
]);
/** A reason shorter than this names nothing. */
const MIN_REASON = 30;

type Rule =
  | 'wall-clock'
  | 'present-at-import'
  | 'install-without-instant'
  | 'outside-the-pin'
  | 'unpinned-context'
  | 'real-clock-reason';

interface Finding {
  line: number;
  rule: Rule;
}

function calleeName(call: ts.CallExpression | ts.NewExpression): string {
  const callee = call.expression;
  if (ts.isPropertyAccessExpression(callee)) return callee.name.text;
  if (ts.isIdentifier(callee)) return callee.text;
  return '';
}

/** Whether the node sits inside a callback the browser runs. */
function runsInPage(node: ts.Node): boolean {
  for (let current: ts.Node = node; current.parent; current = current.parent) {
    const parent = current.parent;
    if (
      (ts.isArrowFunction(current) || ts.isFunctionExpression(current)) &&
      ts.isCallExpression(parent) &&
      parent.arguments.some(argument => argument === current) &&
      BROWSER_CALLBACKS.has(calleeName(parent))
    ) {
      return true;
    }
  }
  return false;
}

function isDate(expression: ts.Expression): boolean {
  return ts.isIdentifier(expression) && expression.text === 'Date';
}

/** `Date.now()`, `new Date()` or `Date()`: the present of the machine running the code. */
function readsWallClock(node: ts.Node): boolean {
  if (ts.isNewExpression(node)) return isDate(node.expression) && !node.arguments?.length;
  if (!ts.isCallExpression(node)) return false;
  const callee = node.expression;
  if (isDate(callee)) return true;
  return (
    ts.isPropertyAccessExpression(callee) && isDate(callee.expression) && callee.name.text === 'now'
  );
}

/** `x.clock.install()` with no instant: the real clock, under fake timers. */
function installsWithoutInstant(node: ts.Node): boolean {
  if (!ts.isCallExpression(node)) return false;
  const callee = node.expression;
  if (!ts.isPropertyAccessExpression(callee) || callee.name.text !== 'install') return false;
  const owner = callee.expression;
  if (!ts.isPropertyAccessExpression(owner) || owner.name.text !== 'clock') return false;
  const [options] = node.arguments;
  if (!options) return true;
  return (
    ts.isObjectLiteralExpression(options) &&
    !options.properties.some(
      property => property.name && ts.isIdentifier(property.name) && property.name.text === 'time'
    )
  );
}

/** `test.use({ realClock: … })` whose value is not a literal sentence long enough to say why. */
function hasHollowRealClockReason(node: ts.Node): boolean {
  if (!ts.isPropertyAssignment(node)) return false;
  if (!ts.isIdentifier(node.name) || node.name.text !== 'realClock') return false;
  const options = node.parent;
  const call = options.parent;
  if (!ts.isCallExpression(call) || calleeName(call) !== 'use') return false;
  const value = node.initializer;
  if (value.kind === ts.SyntaxKind.NullKeyword) return false;
  const literal = ts.isStringLiteral(value) || ts.isNoSubstitutionTemplateLiteral(value);
  return !literal || value.text.trim().length < MIN_REASON;
}

/** The flowing present, read where no function encloses it: as the module loads. */
function readsPresentAtImport(node: ts.Node): boolean {
  if (!ts.isCallExpression(node)) return false;
  const name = calleeName(node);
  if (name !== 'suiteNow' && name !== 'suiteIso') return false;
  for (let current = node.parent; current; current = current.parent) {
    // A function body, an arrow, a method, an accessor or a class field runs later.
    if (ts.isFunctionLike(current) || ts.isPropertyDeclaration(current)) return false;
  }
  return true;
}

/** Whether the module takes `test` straight from `@playwright/test`. */
function importsBareTest(source: ts.SourceFile): ts.ImportDeclaration | undefined {
  return source.statements.filter(ts.isImportDeclaration).find(declaration => {
    const from = declaration.moduleSpecifier;
    const bindings = declaration.importClause?.namedBindings;
    return (
      ts.isStringLiteral(from) &&
      from.text === '@playwright/test' &&
      declaration.importClause?.phaseModifier !== ts.SyntaxKind.TypeKeyword &&
      bindings !== undefined &&
      ts.isNamedImports(bindings) &&
      bindings.elements.some(element => !element.isTypeOnly && element.name.text === 'test')
    );
  });
}

/** Every finding of one module, by rule and line. */
export function clockFindings(fileName: string, text: string): Finding[] {
  const source = ts.createSourceFile(
    fileName,
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TS
  );
  const findings: Finding[] = [];
  const called = new Set<string>();
  const lineOf = (node: ts.Node) =>
    source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
  let firstContext: ts.Node | undefined;

  const visit = (node: ts.Node): void => {
    if (readsWallClock(node) && !runsInPage(node))
      findings.push({ line: lineOf(node), rule: 'wall-clock' });
    if (readsPresentAtImport(node))
      findings.push({ line: lineOf(node), rule: 'present-at-import' });
    if (installsWithoutInstant(node))
      findings.push({ line: lineOf(node), rule: 'install-without-instant' });
    if (hasHollowRealClockReason(node))
      findings.push({ line: lineOf(node), rule: 'real-clock-reason' });
    if (ts.isCallExpression(node)) {
      const name = calleeName(node);
      called.add(name);
      if (name === 'newContext' && !runsInPage(node)) firstContext ??= node;
    }
    ts.forEachChild(node, visit);
  };
  visit(source);

  const pins = called.has('pinSuiteClock') || called.has('joinSuiteClock');
  if (firstContext && !pins)
    findings.push({ line: lineOf(firstContext), rule: 'unpinned-context' });
  const bare = importsBareTest(source);
  const isSpec = fileName.endsWith('.spec.ts');
  if (bare && isSpec && !called.has('pinSuiteClock')) {
    findings.push({ line: lineOf(bare), rule: 'outside-the-pin' });
  }
  return findings.sort((a, b) => a.line - b.line);
}

/**
 * The suite's TypeScript files and their findings, at COLLECTION: a test's budget cannot stop a
 * synchronous body, so a tree is read and parsed at module scope and the tests read memory
 * (`source-scan.ts`, rule 1). The dirent types come from `readdirSync` itself.
 */
const SUITE: ReadonlyArray<{ relative: string; findings: Finding[] }> = SCOPES.flatMap(scope =>
  readdirSync(path.join(E2E, scope), { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile() && entry.name.endsWith('.ts'))
    .map(entry => path.join(entry.parentPath, entry.name))
    .filter(file => !path.relative(E2E, file).split(path.sep).includes('node_modules'))
    .map(file => {
      const relative = path.relative(E2E, file).replaceAll(path.sep, '/');
      const findings = clockFindings(file, readFileSync(file, 'utf-8'));
      // The door reads the machine's clock by design: that read IS the offset to E2E_NOW.
      const door = relative === CLOCK_DOOR;
      return { relative, findings: findings.filter(f => !(door && f.rule === 'wall-clock')) };
    })
);

const rules = (fileName: string, lines: string[]) =>
  clockFindings(fileName, lines.join('\n')).map(finding => finding.rule);

describe('the e2e suite runs at one instant', () => {
  it('refuses the machine clock in Node code and lets the page read its own', () => {
    expect(rules('a.spec.ts', ['const at = Date.now();'])).toEqual(['wall-clock']);
    expect(rules('a.spec.ts', ['const at = new Date().toISOString();'])).toEqual(['wall-clock']);
    expect(rules('a.spec.ts', ['const label = String(Date());'])).toEqual(['wall-clock']);
    expect(
      rules('a.spec.ts', ['handler: route => route.fulfill({ json: { now: Date.now() } })'])
    ).toEqual(['wall-clock']);
    expect(rules('a.spec.ts', ['await expect.poll(() => Date.now() - started);'])).toEqual([
      'wall-clock',
    ]);
    // Dated by the suite, or read inside the page: nothing to say.
    expect(rules('a.spec.ts', ['const at = new Date(E2E_NOW - 60_000);'])).toEqual([]);
    expect(rules('a.spec.ts', ['const at = Date.parse("2026-12-16T11:00:00Z");'])).toEqual([]);
    expect(rules('a.spec.ts', ['const t = await page.evaluate(() => Date.now());'])).toEqual([]);
    expect(
      rules('a.spec.ts', ['await page.waitForFunction(() => new Date().getHours() > 1);'])
    ).toEqual([]);
    expect(
      rules('a.spec.ts', [
        'await page.addInitScript(() => { setTimeout(() => { window.t = Date.now(); }); });',
      ])
    ).toEqual([]);
    expect(
      rules('a.spec.ts', ['await row.evaluate(node => node.dataset.at = String(Date.now()));'])
    ).toEqual([]);
  });

  it('refuses the flowing present read as a module loads, nothing pinned yet', () => {
    expect(rules('a.spec.ts', ['const NOW = suiteNow();'])).toEqual(['present-at-import']);
    expect(rules('a.ts', ['export const shown = { created_at: suiteIso(-60_000) };'])).toEqual([
      'present-at-import',
    ]);
    // Read while the journey runs: a builder, a handler, a method, a class field.
    expect(rules('a.ts', ['export const shown = () => ({ created_at: suiteIso() });'])).toEqual([]);
    expect(rules('a.ts', ['function at() { return suiteNow() + 60_000; }'])).toEqual([]);
    expect(rules('a.ts', ['class Desk { opened = suiteIso(); }'])).toEqual([]);
    // A fixed fact of a fixture is dated from E2E_NOW, which any module may read.
    expect(rules('a.ts', ['export const created = e2eIso(-3_600_000);'])).toEqual([]);
  });

  it('refuses an install that names no instant', () => {
    expect(rules('a.spec.ts', ['await page.clock.install();'])).toEqual([
      'install-without-instant',
    ]);
    expect(rules('a.spec.ts', ['await page.clock.install({});'])).toEqual([
      'install-without-instant',
    ]);
    expect(rules('a.spec.ts', ['await page.clock.install({ time: E2E_NOW });'])).toEqual([]);
  });

  it('asks a spec outside the shared fixture to pin its page itself', () => {
    const bare = "import { test, expect } from '@playwright/test';";
    expect(rules('a.spec.ts', [bare, 'test("x", async ({ page }) => {});'])).toEqual([
      'outside-the-pin',
    ]);
    expect(
      rules('a.spec.ts', [
        bare,
        'test.beforeEach(async ({ page }) => { await pinSuiteClock(page); });',
      ])
    ).toEqual([]);
    // A fixture module may build on the bare test; a type import pins nothing either way.
    expect(rules('index.ts', [bare])).toEqual([]);
    expect(rules('a.spec.ts', ["import type { Page } from '@playwright/test';"])).toEqual([]);
  });

  it('asks a module opening its own context to join the present', () => {
    const open = 'const context = await browser.newContext(options);';
    expect(rules('device.ts', [open])).toEqual(['unpinned-context']);
    expect(rules('device.ts', [open, 'await joinSuiteClock(context);'])).toEqual([]);
  });

  it('asks a journey on the real clock to say why', () => {
    expect(rules('a.spec.ts', ["test.use({ realClock: 'needed' });"])).toEqual([
      'real-clock-reason',
    ]);
    expect(rules('a.spec.ts', ['test.use({ realClock: reason });'])).toEqual(['real-clock-reason']);
    expect(
      rules('a.spec.ts', [
        "test.use({ realClock: 'the third-party widget signs its requests with the real time' });",
      ])
    ).toEqual([]);
    // The option's own declaration in the shared fixture is no journey.
    expect(rules('index.ts', ['base.extend({ realClock: [null, { option: true }] });'])).toEqual(
      []
    );
  });

  it('holds the whole suite to its present', () => {
    expect(SUITE.length).toBeGreaterThan(300);
    // The door the exemption names exists: a renamed door would exempt nothing and say nothing.
    expect(SUITE.map(file => file.relative)).toContain(CLOCK_DOOR);
    const offending = SUITE.flatMap(({ relative, findings }) =>
      findings.map(finding => `${relative}:${finding.line} ${finding.rule}`)
    );
    expect(
      offending,
      'The suite runs at E2E_NOW (e2e/fixtures/clock.ts): date a mock with e2eIso()/suiteNow(), ' +
        'measure an elapsed time with performance.now(), name the instant of a clock.install, ' +
        'shift a page or a context outside the shared fixture, and give a real-clock journey its reason.'
    ).toEqual([]);
  });
});
