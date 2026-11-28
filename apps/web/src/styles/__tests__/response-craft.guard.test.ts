/**
 * Guard — the page a model writes (`.lia-response`, ADR-177).
 *
 * Three properties of that stylesheet are invisible to every component test
 * (jsdom applies no stylesheet) and are pinned here, on the CSS text:
 *
 * 1. Containment. Production, 2026-11-23: a key-value list the model never
 *    closed laid a whole briefing out as the cells of its grid — a 461 px empty
 *    column on a desktop, 76 elements cut past a phone's bubble. The server now
 *    repairs such an answer before anyone reads it; an answer archived before
 *    that reaches this sheet as it was written, and must degrade, not explode.
 * 2. The bubble decides, not the screen. The chat column is a fraction of the
 *    viewport, so a viewport query recomposes a component at the wrong width.
 * 3. Contrast. Every tinted pairing the craft layer mixes reads at WCAG AA on
 *    the five themes, light, dark and OLED. The mixes are read from the sheet:
 *    a percentage changed there is measured here.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import postcss, { type AtRule, type Rule } from 'postcss';
import { describe, expect, it } from 'vitest';

import {
  type Palette,
  type Rgb,
  allPalettes,
  blend,
  contrast,
  oledPalettes,
} from './contrast-math';

const sheet = postcss.parse(readFileSync(resolve(__dirname, '../lia-components.css'), 'utf8'));

/** Every rule of the sheet with the at-rules it sits in. */
function allRules(): { rule: Rule; within: AtRule[] }[] {
  const found: { rule: Rule; within: AtRule[] }[] = [];
  sheet.walkRules(rule => {
    const within: AtRule[] = [];
    for (let parent = rule.parent; parent && parent.type !== 'root'; parent = parent.parent) {
      if (parent.type === 'atrule') within.push(parent as AtRule);
    }
    found.push({ rule, within });
  });
  return found;
}

/** The class itself, never `.lia-response-wrapper`, which is a card's. */
const RESPONSE_CLASS = /\.lia-response(?![\w-])/;
const responseRules = allRules().filter(({ rule }) =>
  rule.selectors.some(selector => RESPONSE_CLASS.test(selector))
);

/** The value a property takes in the rules matching `selector` exactly, last one winning. */
function declared(selector: string, property: string): string | undefined {
  let value: string | undefined;
  for (const { rule, within } of responseRules) {
    if (within.length > 0 || !rule.selectors.includes(selector)) continue;
    rule.walkDecls(property, declaration => {
      value = declaration.value;
    });
  }
  return value;
}

describe('the model-authored page — containment', () => {
  const keyValueColumns = responseRules.flatMap(({ rule }) => {
    if (!rule.selectors.includes('.lia-response .lia-kv')) return [];
    const values: string[] = [];
    rule.walkDecls('grid-template-columns', declaration => {
      values.push(declaration.value);
    });
    return values;
  });

  it('never lets a child widen the value track of a key-value list', () => {
    expect(keyValueColumns.length).toBeGreaterThan(0);
    for (const columns of keyValueColumns) {
      expect(columns).toContain('minmax(0, 1fr)');
      // A bare `1fr` is `minmax(auto, 1fr)`: a table's minimum width becomes the track's.
      expect(columns.replace(/minmax\(0, 1fr\)/g, '')).not.toMatch(/\b1fr\b/);
    }
  });

  it('gives a block that is neither a label nor a value the whole row', () => {
    const selector = '.lia-response .lia-kv > :not(dt):not(dd)';
    expect(declared(selector, 'grid-column')).toBe('1 / -1');
    expect(declared(selector, 'min-width')).toBe('0');
  });
});

describe('the model-authored page — the person chooses the font', () => {
  it('chooses no typeface: an answer reads in the font of the settings, code alone in monospace', () => {
    // Owner rule 2026-11-24: the sheet shapes an answer by size, weight, case
    // and spacing. A display face on headings and figures overrode the font the
    // person picked in their settings.
    const chosen: string[] = [];
    for (const { rule } of responseRules) {
      rule.walkDecls(/^font(-family)?$/, declaration => {
        const value = declaration.value.trim();
        if (declaration.prop === 'font-family' && /^(inherit|var\(--lia-font-mono\))$/.test(value))
          return;
        chosen.push(`${rule.selector} { ${declaration.prop}: ${value} }`);
      });
    }
    expect(chosen).toEqual([]);
    // The guard reads something: the page still states that it inherits.
    expect(declared('.lia-response', 'font-family')).toBe('inherit');
  });
});

describe('the model-authored page — its words run the bubble', () => {
  it('gives no component a ceiling on the width of its words', () => {
    // Owner decision 2026-11-24: a lead title stopped at 34em and left the rest of
    // a wide bubble empty. A page may bound a component to its container (`100%`),
    // never to a measure of its own.
    const ceilings: string[] = [];
    for (const { rule } of responseRules) {
      rule.walkDecls(/^max-(width|inline-size)$/, declaration => {
        if (/^(100%|none)$/.test(declaration.value.trim())) return;
        ceilings.push(`${rule.selector} { ${declaration.prop}: ${declaration.value} }`);
      });
    }
    expect(ceilings).toEqual([]);
  });
});

describe('the model-authored page — the bubble decides', () => {
  it('is a size container once it is a composed page', () => {
    // An answer of plain paragraphs is none: a contained box lends its
    // shrink-to-fit bubble no width (globals.css, `.message-bubble-assistant`).
    expect(declared('.lia-response', 'container-type')).toBeUndefined();
    expect(declared('.lia-response:has(> :not(p))', 'container-type')).toBe('inline-size');
  });

  it('recomposes no component on the width of the screen', () => {
    const onViewport = responseRules.filter(({ within }) =>
      within.some(at => at.name === 'media' && /\b(?:min|max)-width\b/.test(at.params))
    );
    expect(onViewport.map(({ rule }) => rule.selector)).toEqual([]);
  });
});

// --- contrast ------------------------------------------------------------------

function hexToRgb(hex: string): Rgb {
  const value = hex.replace('#', '');
  return [0, 2, 4].map(offset => parseInt(value.slice(offset, offset + 2), 16) / 255) as Rgb;
}

/** The fixed semantic tones of the card vocabulary, read from the sheet's `:root`. */
function semanticTone(name: string): Rgb {
  let hex: string | undefined;
  sheet.walkRules(':root', rule => {
    rule.walkDecls(`--lia-${name}`, declaration => {
      hex ??= declaration.value;
    });
  });
  if (!hex) throw new Error(`--lia-${name} is not declared in :root`);
  return hexToRgb(hex);
}

const TONES: Record<string, Rgb> = {
  info: semanticTone('info'),
  success: semanticTone('success'),
  warning: semanticTone('warning'),
  danger: semanticTone('danger'),
};

/** What the craft tokens resolve to in a palette (`lia-cards-craft.css`, `:root`). */
function craftTokens(palette: Palette, tone: Rgb): Record<string, Rgb> {
  return {
    '--lia-craft-paper': palette.card,
    '--lia-craft-ink': palette['card-foreground'],
    '--lia-craft-muted': palette['muted-foreground'],
    '--lia-craft-accent': palette.primary,
    '--lia-tone': tone,
  };
}

const MIX = /^color-mix\(in srgb, var\((--[a-z-]+)\) (\d+)%, var\((--[a-z-]+)\)\)$/;

/** Evaluate `var(--token)` or `color-mix(in srgb, var(--a) N%, var(--b))`. */
function colour(value: string | undefined, tokens: Record<string, Rgb>): Rgb {
  if (!value) throw new Error('the craft layer no longer declares this colour');
  const token = /^var\((--[a-z-]+)\)$/.exec(value)?.[1];
  if (token) return tokens[token];
  const mix = MIX.exec(value);
  if (!mix) throw new Error(`not a colour this guard can measure: ${value}`);
  return blend(tokens[mix[1]], tokens[mix[3]], Number(mix[2]) / 100);
}

const palettes: Record<string, Palette> = { ...allPalettes(), ...oledPalettes() };
const cases = Object.entries(palettes).flatMap(([paletteName, palette]) =>
  Object.entries(TONES).map(([toneName, tone]) => ({ paletteName, toneName, palette, tone }))
);

describe('the model-authored page — what other surfaces rely on', () => {
  it('keeps a section heading a block of inline content', () => {
    // A model writes emphasis, a chip or code inside a heading: in a flex or
    // grid container each run would become an item of its own, parted by the gap.
    expect(declared('.lia-response h2', 'display')).toBeUndefined();
  });

  it('draws secondary text in the token the public surfaces override', () => {
    // The landing's demonstration and the showroom set `--lia-text-secondary`
    // to the main text colour for their own contrast: a rule that reads the
    // muted colour by another name escapes that override.
    const escaped = responseRules.filter(({ rule }) => {
      let found = false;
      rule.walkDecls(declaration => {
        if (declaration.value.includes('--lia-craft-muted')) found = true;
      });
      return found;
    });
    expect(escaped.map(({ rule }) => rule.selector)).toEqual([]);
  });
});

describe('the model-authored page — contrast of the craft layer', () => {
  it.each(cases)(
    'a toned figure reads on its tile ($paletteName, $toneName)',
    ({ palette, tone }) => {
      const tokens = craftTokens(palette, tone);
      const tile = colour(
        declared(".lia-response .lia-stat[class*='lia-stat--']", 'background'),
        tokens
      );
      const figure = colour(
        declared(".lia-response .lia-stat[class*='lia-stat--'] .lia-stat__value", 'color'),
        tokens
      );
      expect(contrast(figure, tile)).toBeGreaterThanOrEqual(4.5);
      const label = colour(declared('.lia-response .lia-stat__label', 'color'), tokens);
      expect(contrast(label, tile)).toBeGreaterThanOrEqual(4.5);
    }
  );

  it.each(cases)(
    'a callout reads on its wash, and its sign is seen ($paletteName, $toneName)',
    ({ palette, tone }) => {
      const tokens = craftTokens(palette, tone);
      const wash = colour(declared('.lia-response .lia-callout', 'background'), tokens);
      expect(contrast(tokens['--lia-craft-ink'], wash)).toBeGreaterThanOrEqual(4.5);
      const sign = colour(
        declared('.lia-response .lia-callout .lia-callout__title::before', 'background'),
        tokens
      );
      // The character drawn on the disc is text, small: 4.5:1.
      const character = colour(
        declared('.lia-response .lia-callout .lia-callout__title::before', 'color'),
        tokens
      );
      expect(contrast(character, sign)).toBeGreaterThanOrEqual(4.5);
      // A graphical object: 3:1 (WCAG 1.4.11).
      expect(contrast(sign, wash)).toBeGreaterThanOrEqual(3);
    }
  );

  it.each(Object.entries(palettes))('a table head reads on its band (%s)', (_name, palette) => {
    const tokens = craftTokens(palette, TONES.info);
    const band = colour(declared('.lia-response th', 'background'), tokens);
    const text = colour(declared('.lia-response th', 'color'), tokens);
    expect(contrast(text, band)).toBeGreaterThanOrEqual(4.5);
  });
});
