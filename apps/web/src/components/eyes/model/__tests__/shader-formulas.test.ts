/**
 * What a formula of the shaders may write. GLSL leaves some results to the graphics card: what
 * one card draws, another leaves black, and no desktop shows it.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const FOLDER = join(process.cwd(), 'src/components/eyes/model/shaders');
const SOURCES = readdirSync(FOLDER)
  .filter(name => name.endsWith('.ts'))
  .map(name => [name, readFileSync(join(FOLDER, name), 'utf8')] as const);

/** What each `pow(…)` of a source is raised to, as it is written. */
function powers(source: string): string[] {
  const found: string[] = [];
  for (let from = source.indexOf('pow('); from >= 0; from = source.indexOf('pow(', from + 1)) {
    let depth = 0,
      comma = -1,
      end = -1;
    for (let i = from + 3; i < source.length && end < 0; i += 1) {
      if (source[i] === '(') depth += 1;
      else if (source[i] === ')') {
        depth -= 1;
        if (depth === 0) end = i;
      } else if (source[i] === ',' && depth === 1) comma = i;
    }
    if (comma >= 0 && end >= 0) found.push(source.slice(comma + 1, end).trim());
  }
  return found;
}
/** A power of two is a square: `pow` of a negative number is undefined, a product is not. */
const squares = (source: string) => powers(source).filter(power => /^2\.?0*$/.test(power));

describe('the formulas of the shaders', () => {
  it('are read as they are written', () => {
    expect(SOURCES.length).toBeGreaterThanOrEqual(7);
    expect(powers('exp(-pow((m.y - down - 4.2) / 2.9, 2.)) + pow(max(r.z, 0.), 5.)')).toEqual([
      '2.',
      '5.',
    ]);
    expect(squares('pow(rim, 2.4) * pow(key, 11.) + pow(1. - s.facing, 2.9)')).toEqual([]);
    expect(squares('exp(-pow((m.y - down - 4.2) / 2.9, 2.0)) * pow(x, 2)')).toEqual(['2.0', '2']);
  });

  it.each(SOURCES)('%s writes a square as a product, never as a power', (_name, source) => {
    expect(squares(source)).toEqual([]);
  });
});
