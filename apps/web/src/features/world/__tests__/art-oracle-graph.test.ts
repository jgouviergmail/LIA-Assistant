/**
 * The browser pixel oracle (`e2e/fixtures/world-art.ts`) loads the procedural art
 * from the trusted world source alone: a module it reaches may import nothing at
 * run time from outside this feature, and it refuses the whole page otherwise.
 * Playwright says so late, and with every art journey red at once; this walk says
 * it here, with the name of the import. It reads the oracle's own entry list, so
 * the two cannot disagree about what is walked.
 */
import { readFileSync } from 'node:fs';
import { dirname, relative, resolve, sep } from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const ROOT = resolve(process.cwd(), 'src/features/world');
const ORACLE = resolve(process.cwd(), 'e2e/fixtures/world-art.ts');

function oracleEntries(): string[] {
  const list = /for \(const entry of \[([\s\S]*?)\]\)/.exec(readFileSync(ORACLE, 'utf8'));
  if (!list) throw new Error('The art oracle no longer declares its entries as a list');
  return [...list[1].matchAll(/'([^']+\.ts)'/g)].map(match => match[1]);
}

/** Every run-time import the oracle would refuse, walking from the given modules. */
function refusedImports(entries: readonly string[]): string[] {
  const seen = new Set<string>();
  const refused: string[] = [];
  const visit = (name: string): void => {
    if (seen.has(name)) return;
    seen.add(name);
    const path = resolve(ROOT, name);
    if (!path.startsWith(ROOT + sep)) {
      refused.push(`${name} (outside the world source)`);
      return;
    }
    // The oracle's own reading: types are erased, what remains is loaded.
    const code = ts.transpileModule(readFileSync(path, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText;
    for (const [, reference] of code.matchAll(/require\(["']([^"']+)["']\)/g)) {
      if (!reference.startsWith('.')) refused.push(`${reference} (in ${name})`);
      else visit(relative(ROOT, resolve(dirname(path), reference + '.ts')).replaceAll('\\', '/'));
    }
  };
  entries.forEach(visit);
  return refused;
}

describe('the art oracle reaches the world source alone', () => {
  it('reads the entry list the oracle declares', () => {
    const entries = oracleEntries();
    expect(entries.length).toBeGreaterThanOrEqual(10);
    expect(entries).toEqual(expect.arrayContaining(['art/speech.ts', 'simulation.ts']));
  });

  it('sees an import the oracle refuses', () => {
    // The companion's atlas draws with the face rig: it is not part of the oracle.
    const refused = refusedImports(['art/lia-atlas.ts']);
    expect(refused.some(entry => entry.startsWith('@/components/eyes/'))).toBe(true);
    expect(refused.some(entry => entry.endsWith('(outside the world source)'))).toBe(true);
  });

  it('finds nothing to refuse from the oracle entries', () => {
    expect(refusedImports(oracleEntries())).toEqual([]);
  });
});
