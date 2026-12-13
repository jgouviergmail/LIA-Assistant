/**
 * A `translate`, `rotate` or `scale` the sheets declare reaches production (2026-12-13).
 *
 * Lightning CSS minifies every stylesheet of the production build, and it reads
 * `transform` as a shorthand of the three individual transform properties: one of
 * them declared BEFORE a `transform` it can read, in the same rule or in the rule
 * just before with the same selector, is DROPPED from the output
 * (`.a{translate:-50% 0;transform:none}` ships as `.a{transform:none}`). Development
 * does not minify, so the element is placed right there and wrong in production.
 * Measured on a production build: the night moon and the fitted fallback scarf hung
 * half their width aside. Both declarations survive when either holds a value
 * Lightning CSS cannot read (a `var(`, a CSS-wide keyword) or is `!important`.
 *
 * Write `transform: initial` for `none`, or fold the translate into the transform.
 */
import { readFileSync, readdirSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';

const SOURCE = join(process.cwd(), 'src');
const INDIVIDUAL = new Set(['translate', 'rotate', 'scale']);
const CSS_WIDE = new Set(['initial', 'inherit', 'unset', 'revert', 'revert-layer']);

interface Declaration {
  name: string;
  value: string;
  important: boolean;
}

function declarations(block: string): Declaration[] {
  return block
    .split(';')
    .filter(text => text.includes(':'))
    .map(text => {
      const [name, ...rest] = text.split(':');
      const raw = rest.join(':').trim();
      const important = /!\s*important\s*$/i.test(raw);
      return {
        name: name.trim().toLowerCase(),
        value: raw.replace(/!\s*important\s*$/i, '').trim(),
        important,
      };
    });
}

/** Whether Lightning CSS can read a value, so may fold or drop beside it. */
const readable = (declaration: Declaration) =>
  !declaration.important &&
  !declaration.value.includes('var(') &&
  !CSS_WIDE.has(declaration.value.toLowerCase());

/** An individual transform property the minifier drops: a readable `transform` follows it. */
function dropped(block: Declaration[]): string[] {
  return block.flatMap((declaration, index) =>
    INDIVIDUAL.has(declaration.name) &&
    readable(declaration) &&
    block.slice(index + 1).some(later => later.name === 'transform' && readable(later))
      ? [declaration.name]
      : []
  );
}

/** Each innermost rule of a sheet, merged with the rule just before it when the
 * minifier would merge them: the same selector, nothing but blanks between. */
function rules(css: string): { selector: string; line: number; block: Declaration[] }[] {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, comment => comment.replace(/[^\n]/g, ' '));
  const found: { selector: string; line: number; block: Declaration[]; end: number }[] = [];
  for (const match of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selector = match[1].trim().replace(/\s+/g, ' ');
    const start = match.index ?? 0;
    const block = declarations(match[2]);
    const previous = found.at(-1);
    const leading = match[1].length - match[1].trimStart().length;
    if (
      previous &&
      previous.selector === selector &&
      text.slice(previous.end, start + leading).trim() === ''
    ) {
      previous.block = [...previous.block, ...block];
      previous.end = start + match[0].length;
      continue;
    }
    found.push({
      selector,
      line: text.slice(0, start + leading).split('\n').length,
      block,
      end: start + match[0].length,
    });
  }
  return found;
}

function sheets(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) return entry.name === 'node_modules' ? [] : sheets(path);
    return entry.name.endsWith('.css') ? [path] : [];
  });
}

describe('individual transform properties beside a transform', () => {
  it('flags exactly what the minifier drops (measured on Lightning CSS, 2026-12-13)', () => {
    const offenders = (css: string) => rules(css).flatMap(rule => dropped(rule.block));
    // Dropped in the production output.
    expect(offenders('.a{left:50%;translate:-48% -48%;transform:none}')).toEqual(['translate']);
    expect(offenders('.a{translate:-50% 0;transform:translateZ(.28em)}')).toEqual(['translate']);
    expect(offenders('.a{rotate:10deg;transform:none}')).toEqual(['rotate']);
    expect(offenders('.a{scale:2;transform:none}')).toEqual(['scale']);
    expect(offenders('.a{translate:none;transform:none}')).toEqual(['translate']);
    expect(offenders('.a{translate:-50% 0}\n.a{transform:none}')).toEqual(['translate']);
    // Kept as written.
    expect(offenders('.a{translate:-50% 0;transform:initial}')).toEqual([]);
    expect(offenders('.a{transform:none;scale:1}')).toEqual([]);
    expect(offenders('.a{translate:calc(1px + var(--x)) 0;transform:none}')).toEqual([]);
    expect(offenders('.a{translate:-50% 0;transform:translate3d(var(--x),0,0)}')).toEqual([]);
    expect(offenders('.a{translate:-50% 0;transform:none!important}')).toEqual([]);
    expect(offenders('.a{translate:-50% 0}.b{color:red}.a{transform:none}')).toEqual([]);
  });

  it('no sheet declares one the production minifier would drop', () => {
    const offenders = sheets(SOURCE).flatMap(path =>
      rules(readFileSync(path, 'utf8')).flatMap(rule =>
        dropped(rule.block).map(
          name => `${relative(SOURCE, path)}:${rule.line} ${rule.selector} (${name})`
        )
      )
    );
    expect(offenders).toEqual([]);
  });
});
