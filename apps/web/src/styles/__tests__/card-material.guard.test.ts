/**
 * Guard — the material of the cards (owner 2026-12-12, ADR-332 amendment).
 *
 * Every family's texture and illustrations live in ONE sheet,
 * `lia-cards-material.css`, read by the shell through its doors
 * (`--lia-card-art`, `--lia-card-cut`, `--lia-card-room-top`). What holds it, read on the CSS text (jsdom applies
 * no stylesheet; the painted result is measured by
 * `e2e/smoke/chat-card-material.spec.ts`):
 *
 * - the whole sheet sits under ONE media query, so forced colours and a request
 *   for more contrast take the material off as a whole, never half of it;
 * - a hole, and a picture drawn through a mask, sit under
 *   `@supports (mask-image: none)`: an engine without masks keeps today's card
 *   instead of solid rectangles;
 * - no `light-dark()` (inside a custom property it drops every declaration
 *   reading it on an engine that lacks it), no hue mixed in oklch (the warm
 *   paper turns a blue to beige), no typeface, no `!important`;
 * - the doors are declared in this sheet only.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve } from 'node:path';

import postcss, {
  type AtRule,
  type ChildNode,
  type Container,
  type Declaration,
  type Document as CssDocument,
} from 'postcss';
import { describe, expect, it } from 'vitest';

const STYLES = resolve(__dirname, '..');
const PICTURES = resolve(__dirname, '../../../public/cards/v1');
const MATERIAL_SHEET = 'lia-cards-material.css';
const MATERIAL_MEDIA = '(forced-colors: none) and (prefers-contrast: no-preference)';
const CUT_SUPPORT = '(mask-image: none)';
const DOORS = ['--lia-card-art', '--lia-card-cut', '--lia-card-room-top'];
const CUT_PROPERTY = /^(-webkit-)?mask(-.+)?$|^--lia-card-cut$/;

const normalise = (text: string): string => text.replace(/\s+/g, ' ').trim();

/** The at-rules a node sits in, innermost first. */
function atRulesOf(node: ChildNode): AtRule[] {
  const found: AtRule[] = [];
  // A rule's parent is a container; a container's may be a document, which ends the walk.
  let parent: Container | CssDocument | undefined = node.parent;
  for (; parent && parent.type !== 'root'; parent = parent.parent) {
    if (parent.type === 'atrule') found.push(parent as AtRule);
  }
  return found;
}

const within = (node: ChildNode, name: string, params: string): boolean =>
  atRulesOf(node).some(atRule => atRule.name === name && normalise(atRule.params) === params);

/** Where a declaration stands, as a reader finds it. */
function where(declaration: Declaration): string {
  const parent = declaration.parent;
  const selector =
    parent?.type === 'rule' ? normalise((parent as { selector: string }).selector) : '(at-rule)';
  return `${selector} { ${declaration.prop} }`;
}

/** Every statement of the sheet that would stay on when the material is taken off. */
function outsideMaterial(css: string): string[] {
  const found: string[] = [];
  const root = postcss.parse(css);
  root.each(node => {
    if (node.type === 'comment') return;
    if (
      node.type === 'atrule' &&
      node.name === 'media' &&
      normalise(node.params) === MATERIAL_MEDIA
    )
      return;
    found.push(node.type === 'rule' ? normalise(node.selector) : `@${(node as AtRule).name}`);
  });
  return found;
}

/** Every cut, or picture drawn through a mask, that an engine without masks would paint solid. */
function bareCuts(css: string): string[] {
  const found: string[] = [];
  postcss.parse(css).walkDecls(declaration => {
    if (!CUT_PROPERTY.test(declaration.prop)) return;
    if (!within(declaration, 'supports', CUT_SUPPORT)) found.push(where(declaration));
  });
  return found;
}

/** What the material may never write. */
function forbidden(css: string): string[] {
  const found: string[] = [];
  postcss.parse(css).walkDecls(declaration => {
    const value = declaration.value;
    if (/\blight-dark\(/.test(value)) found.push(`${where(declaration)}: light-dark()`);
    if (/\bin\s+oklch\b/.test(value)) found.push(`${where(declaration)}: oklch mix`);
    if (/^font(-family)?$/.test(declaration.prop)) found.push(`${where(declaration)}: typeface`);
    if (declaration.important) found.push(`${where(declaration)}: !important`);
  });
  // `&` cannot stand for a pseudo-element: a rule nested in one is dropped.
  postcss.parse(css).walkRules(rule => {
    const parent = rule.parent;
    if (parent?.type !== 'rule' || !rule.selector.includes('&')) return;
    const outer = normalise((parent as { selector: string }).selector);
    if (/::?(before|after)\b/.test(outer))
      found.push(`${outer} { ${normalise(rule.selector)} }: & on a pseudo-element`);
  });
  return found;
}

/** Every door a sheet declares. */
function doorsDeclared(css: string): string[] {
  const found: string[] = [];
  postcss.parse(css).walkDecls(declaration => {
    if (DOORS.includes(declaration.prop)) found.push(where(declaration));
  });
  return found;
}

const material = (): string => readFileSync(resolve(STYLES, MATERIAL_SHEET), 'utf8');
const wrap = (css: string): string => `@media ${MATERIAL_MEDIA} { ${css} }`;

describe('the material comes off as a whole', () => {
  it.each([
    ['a family left outside', '.lia-email { --lia-card-art: none; }'],
    ['a picture left outside', '.lia-place .lia-card-top::after { content: ""; }'],
    ['another query', '@media (min-width: 40rem) { .lia-email { --lia-card-art: none; } }'],
  ])('refuses %s', (_name, css) => {
    expect(outsideMaterial(css)).toHaveLength(1);
  });

  it('lets the sheet hold its families under the one query', () => {
    expect(outsideMaterial(`/* a note */ ${wrap('.lia-email { --lia-card-art: none; }')}`)).toEqual(
      []
    );
  });

  it('holds every family of the sheet under the one query', () => {
    expect(outsideMaterial(material())).toEqual([]);
  });
});

describe('a hole is cut only where an engine can cut it', () => {
  it.each([
    ['a bare cut', wrap('.lia-event { --lia-card-cut: radial-gradient(red, blue); }')],
    [
      'a picture through a bare mask',
      wrap('.lia-place .lia-card-top::after { mask: url(x.svg); }'),
    ],
    [
      'a prefixed mask',
      wrap('.lia-place .lia-card-top::after { -webkit-mask-image: url(x.svg); }'),
    ],
  ])('refuses %s', (_name, css) => {
    expect(bareCuts(css)).toHaveLength(1);
  });

  it('lets a cut stand behind its test', () => {
    expect(
      bareCuts(
        wrap(
          `@supports ${CUT_SUPPORT} { .lia-event { --lia-card-cut: radial-gradient(red, blue); } }`
        )
      )
    ).toEqual([]);
  });

  it('keeps every cut of the sheet behind its test', () => {
    expect(bareCuts(material())).toEqual([]);
  });
});

describe("the material reads the theme, the person's font and nothing forced", () => {
  it.each([
    ['light-dark()', '.lia-email { --lia-material-ink: light-dark(#000, #fff); }'],
    [
      'a hue mixed in oklch',
      '.lia-task { --x: color-mix(in oklch, var(--color-primary) 10%, white); }',
    ],
    ['a typeface', '.lia-draft > .lia-card-top::after { font-family: serif; }'],
    ['a font shorthand', '.lia-news .lia-card-top__subtitle { font: 600 1rem Georgia; }'],
    ['a forced value', '.lia-email { --lia-card-art: none !important; }'],
    [
      'a night value nested in a picture',
      '.lia-place .lia-card-top::after { .dark & { color: red; } }',
    ],
  ])('refuses %s', (_name, css) => {
    expect(forbidden(css)).toHaveLength(1);
  });

  it('writes none of them', () => {
    expect(forbidden(material())).toEqual([]);
  });
});

describe('the doors are declared by the material alone', () => {
  const otherSheets = readdirSync(STYLES).filter(
    name => name.endsWith('.css') && name !== MATERIAL_SHEET
  );

  it('finds a door declared elsewhere', () => {
    expect(doorsDeclared('.lia-task { --lia-card-room-top: 1rem; }')).toHaveLength(1);
  });

  it('reads the other sheets', () => {
    expect(otherSheets).toEqual(
      expect.arrayContaining(['lia-cards-craft.css', 'lia-cards-people.css'])
    );
  });

  it.each(otherSheets)('%s declares no door', sheet => {
    expect(doorsDeclared(readFileSync(resolve(STYLES, sheet), 'utf8'))).toEqual([]);
  });

  it('opens every door the shell reads, and no other', () => {
    // A door nobody opens is code nobody runs; a name the shell never reads
    // would be a material that paints nothing.
    const opened = new Set(
      doorsDeclared(material()).map(found => found.replace(/^.*\{ (.*) \}$/, '$1'))
    );
    expect([...opened].sort()).toEqual([...DOORS].sort());
  });

  it('is read after every family sheet and before the motion', () => {
    const globals = readFileSync(resolve(STYLES, 'globals.css'), 'utf8');
    const position = (name: string): number => globals.indexOf(`@import './${name}';`);
    expect(position(MATERIAL_SHEET)).toBeGreaterThan(position('lia-cards-media.css'));
    expect(position(MATERIAL_SHEET)).toBeGreaterThan(position('lia-cards-location.css'));
    expect(position(MATERIAL_SHEET)).toBeLessThan(position('lia-cards-motion.css'));
    expect(position('lia-cards-media.css')).toBeGreaterThan(0);
  });
});

/** Every picture the sheet names, by its file name under /cards/v1/. */
function picturesNamed(css: string): Set<string> {
  return new Set(
    [...css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/url\('\/cards\/v1\/([\w.-]+)'\)/g)].map(
      match => match[1]
    )
  );
}

describe('the pictures are files the application ships', () => {
  const shipped = readdirSync(PICTURES).sort();

  it('ships exactly the pictures the sheet names', () => {
    expect(shipped).toEqual([...picturesNamed(material())].sort());
  });

  it('names a picture in one spelling only', () => {
    // A relative or quoted-otherwise url would escape both the listing above
    // and the folder the application serves.
    const urls = [
      ...material()
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .matchAll(/url\(([^)]*)\)/g),
    ];
    for (const [, target] of urls) expect(target, target).toMatch(/^'\/cards\/v1\/[\w.-]+'$/);
  });

  it.each(shipped.filter(name => name.endsWith('.svg')))(
    '%s is a still, self-contained drawing',
    name => {
      const text = readFileSync(resolve(PICTURES, name), 'utf8');
      expect(text.startsWith('<svg xmlns="http://www.w3.org/2000/svg"')).toBe(true);
      expect(text).toMatch(/viewBox="[\d.\s-]+"/);
      // No script, handler, link, embedded picture, style or animation of its own.
      expect(text).not.toMatch(
        /<script|\son[a-z]+=|href=|<image|<foreignObject|<style|<animate|<set\b/i
      );
      expect(Buffer.byteLength(text)).toBeLessThanOrEqual(2 * 1024);
    }
  );

  it.each(shipped.filter(name => name.endsWith('.webp')))('%s is a small WebP texture', name => {
    const bytes = readFileSync(resolve(PICTURES, name));
    expect(bytes.subarray(0, 4).toString('latin1')).toBe('RIFF');
    expect(bytes.subarray(8, 12).toString('latin1')).toBe('WEBP');
    expect(statSync(resolve(PICTURES, name)).size).toBeLessThanOrEqual(12 * 1024);
  });

  it('ships drawings and textures only', () => {
    for (const name of shipped) expect(name, name).toMatch(/\.(svg|webp)$/);
  });
});
