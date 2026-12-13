/**
 * Guard — every card wears ONE shell.
 *
 * Measured in a browser on 2026-11-23, over the real renderers' reference
 * corpus: 21 card families carried 12 different sets of corners and 11 of them
 * a thick side (a state colour the craft layer had already greyed out, a
 * spine, a top band, a doubled foot), each declared by its own family sheet.
 * The shell — the edge, the corners, the paper, the shadow, the inset — has one door,
 * `lia-cards-craft.css`, and the sheets that compose what is INSIDE a card may
 * not declare it on a card, nor hang a drawing on the card itself.
 *
 * jsdom applies no stylesheet, so this reads the CSS text; the painted result
 * is measured on the same corpus by `e2e/smoke/chat-card-alignment.spec.ts`.
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

import postcss, { type Rule } from 'postcss';
import { describe, expect, it } from 'vitest';

const STYLES = resolve(__dirname, '..');

/** The sheets of the current cards, the shell's door apart. */
const COMPOSITION_SHEETS = [
  'lia-cards.css',
  'lia-cards-people.css',
  'lia-cards-world.css',
  'lia-cards-knowledge.css',
  'lia-cards-location.css',
  'lia-cards-media.css',
  'lia-cards-material.css',
  'lia-cards-motion.css',
];
const SHELL_SHEET = 'lia-cards-craft.css';

/**
 * Roots the reference corpus does not carry: the card class itself, the two
 * confirmation cards (drawn from a description, `drafts/card_html.py`), the SMS
 * card and the Position card (each with a corpus of its own).
 */
const UNLISTED_ROOTS = [
  'lia-card',
  'lia-draft',
  'lia-draft-result',
  'lia-sms',
  'lia-places-position',
];

interface Reference {
  html: string;
}

/** `lia-event--accepted` is a state of the `lia-event` block; a part (`__`) is another name. */
const blockOf = (name: string): string => name.split('--')[0];

/** Every block the real renderers write on an element that is a card. */
function rootBlocksOf(references: Reference[]): Set<string> {
  const roots = new Set<string>(UNLISTED_ROOTS);
  for (const reference of references) {
    for (const match of reference.html.matchAll(/class="([^"]*)"/g)) {
      const names = match[1].split(/\s+/).filter(Boolean);
      if (!names.includes('lia-card')) continue;
      // `lia--nested-1` is a depth, a modifier of no block.
      for (const name of names) if (!name.startsWith('lia--')) roots.add(blockOf(name));
    }
  }
  return roots;
}

const ROOT_BLOCKS = rootBlocksOf(
  JSON.parse(
    readFileSync(
      join(process.cwd(), '../api/tests/unit/domains/agents/display/card_reference_corpus.json'),
      'utf8'
    )
  )
);

/**
 * The edge, the corners, the ground, the shadow and the silhouette, under every
 * spelling. A cut or a shape of the card is the shell's too: a family that
 * needs holes declares them through the shell's door (`--lia-card-cut`).
 */
const SHELL_PROPERTY =
  /^(border(-.+)?|background(-color|-image)?|box-shadow|mask(-.+)?|-webkit-mask(-.+)?|clip-path)$/;

/**
 * The inset is the shell's too. A family that lays bands against the edge may
 * only ZERO it, and then gives each band the shell's inset (`--lia-craft-pad`).
 */
const INSET_PROPERTY = /^padding(-.+)?$/;
const refused = (property: string, value: string): boolean =>
  SHELL_PROPERTY.test(property) || (INSET_PROPERTY.test(property) && value.trim() !== '0');

/** Split at the commas (or combinators) that sit outside any parenthesis or bracket. */
function splitOutside(text: string, isSeparator: (char: string) => boolean): string[] {
  const parts: string[] = [];
  let depth = 0;
  let current = '';
  for (const char of text) {
    if (char === '(' || char === '[') depth++;
    if (char === ')' || char === ']') depth--;
    if (depth === 0 && isSeparator(char)) {
      parts.push(current);
      current = '';
    } else {
      current += char;
    }
  }
  parts.push(current);
  return parts.map(part => part.trim()).filter(Boolean);
}

/** Drop `:has(…)` and `:not(…)`: they describe another element, or what this one is not. */
function withoutRelations(compound: string): string {
  let kept = '';
  let index = 0;
  while (index < compound.length) {
    const relation = /^:(has|not)\(/.exec(compound.slice(index));
    if (!relation) {
      kept += compound[index++];
      continue;
    }
    index += relation[0].length - 1;
    let depth = 0;
    do {
      if (compound[index] === '(') depth++;
      if (compound[index] === ')') depth--;
      index++;
    } while (depth > 0 && index < compound.length);
  }
  return kept;
}

const isRule = (node: { type: string } | undefined): node is Rule => node?.type === 'rule';

/** The compound a selector styles: its last one, a pseudo-element counted with its element. */
function subjectsOf(rule: Rule): string[] {
  const parent = isRule(rule.parent) ? subjectsOf(rule.parent) : [];
  return splitOutside(rule.selector, char => char === ',').flatMap(selector => {
    const compounds = splitOutside(selector, char => /[\s>+~]/.test(char));
    const subject = withoutRelations(compounds[compounds.length - 1] ?? '');
    return subject.includes('&')
      ? parent.map(inherited => subject.replace(/&/g, inherited))
      : [subject];
  });
}

const styledRoot = (subject: string): boolean =>
  [...subject.matchAll(/\.([\w-]+)/g)].some(match => ROOT_BLOCKS.has(blockOf(match[1])));

/** What a sheet declares on a card itself that only the shell's door may declare. */
function shellDeclarations(css: string): string[] {
  const found: string[] = [];
  postcss.parse(css).walkRules(rule => {
    const subjects = subjectsOf(rule).filter(styledRoot);
    if (subjects.length === 0) return;
    const drawsOnRoot = subjects.some(subject => /::?(before|after)\b/.test(subject));
    rule.each(node => {
      if (node.type !== 'decl') return;
      // A drawing hung on the card itself is refused whole, whatever it declares.
      if (drawsOnRoot || refused(node.prop, node.value)) {
        found.push(`${rule.selector.replace(/\s+/g, ' ')} { ${node.prop} }`);
      }
    });
  });
  return found;
}

describe('the card shell has one door', () => {
  it('knows the families the renderers really write', () => {
    for (const family of ['lia-task', 'lia-event', 'lia-email', 'lia-weather', 'lia-place']) {
      expect(ROOT_BLOCKS.has(family), family).toBe(true);
    }
    expect(ROOT_BLOCKS.size).toBeGreaterThan(20);
  });

  it.each([
    [
      'a side band',
      ".lia-response-wrapper[data-card-version='2'] { .lia-task { border-inline-start: 4px solid red; } }",
    ],
    ['cut corners', '.lia-event { border-radius: 0.3rem 1.2rem 1.2rem 0.3rem; }'],
    ['one corner', '.lia-reminder { border-end-end-radius: 1.3rem; }'],
    ['a ground of its own', '.lia-card.lia-draft { background: red; }'],
    ['a shadow', '.lia-email--unread { box-shadow: inset 3px 0 0 red; }'],
    ['a state colour', '.lia-event--accepted { border-left-color: green; }'],
    ['a family list', ':is(.lia-file, .lia-article) { background-color: red; }'],
    [
      'a root with a relation',
      '.lia-place:not(.lia-location):has(.lia-place__sheet) { border-radius: 1rem; }',
    ],
    ['a drawing on the card', '.lia-task::before { content: ""; }'],
    ['a nested drawing', '.lia-route { &::after { content: ""; } }'],
    ['an inset of its own', '.lia-event { padding: 1.5rem; }'],
    ['one side of the inset', '.lia-task { padding-inline-start: 2rem; }'],
    [
      'holes of its own',
      '.lia-event { mask: radial-gradient(circle, transparent 3px, #000 4px); }',
    ],
    ['a prefixed cut', '.lia-task { -webkit-mask-image: linear-gradient(red, blue); }'],
    ['a silhouette of its own', '.lia-contact { clip-path: inset(0 round 2rem); }'],
  ])('refuses %s on a card', (_name, css) => {
    expect(shellDeclarations(css)).toHaveLength(1);
  });

  it.each([
    ['bands laid against the edge', '.lia-contact { padding: 0; }'],
    ['the inset of a band', '.lia-contact > .lia-card-top { padding: var(--lia-craft-pad); }'],
    ['a part of the card', '.lia-event__date-sheet { border-radius: 0.5rem; background: red; }'],
    [
      'a part named through its card',
      '.lia-contact > .lia-card-top { border-bottom: 1px solid red; }',
    ],
    ['a drawing on a part', '.lia-event__date-sheet::after { content: ""; background: red; }'],
    ['what holds a card', '.lia-nested:has(.lia-task) { border-left: 2px solid red; }'],
    [
      'its material through the doors',
      '.lia-event { --lia-card-art: url("/cards/v1/grain.webp"); --lia-card-room-top: 0.9rem; }',
    ],
  ])('lets a family compose %s', (_name, css) => {
    expect(shellDeclarations(css)).toEqual([]);
  });

  it.each(COMPOSITION_SHEETS)('%s declares nothing of the shell', sheet => {
    expect(shellDeclarations(readFileSync(resolve(STYLES, sheet), 'utf8'))).toEqual([]);
  });

  it('gives every card its edge, its corners and its paper from one rule', () => {
    const shell: Rule[] = [];
    postcss.parse(readFileSync(resolve(STYLES, SHELL_SHEET), 'utf8')).walkRules(rule => {
      const rounds = rule.some(node => node.type === 'decl' && node.prop === 'border-radius');
      if (rounds && subjectsOf(rule).some(styledRoot)) shell.push(rule);
    });

    expect(shell).toHaveLength(1);
    const selector = shell[0].selector.replace(/\s+/g, ' ');
    expect(selector).toContain(".lia-response-wrapper[data-card-version='2'] .lia-card");
    expect(selector).toContain('.lia-card:is(.lia-draft, .lia-draft-result)');
    const declared = new Map<string, string>();
    shell[0].each(node => {
      if (node.type === 'decl') declared.set(node.prop, node.value);
    });
    expect(declared.get('border-width')).toBe('1px');
    expect(declared.get('border-radius')).toBe('var(--lia-craft-radius)');
    // ONE paper for every card; a family's material lies over it, through the door.
    expect(declared.get('background')).toBe('var(--lia-card-art, none), var(--lia-craft-paper)');
    expect(declared.get('box-shadow')).toBe('none');
    expect(declared.get('padding')).toBe('var(--lia-craft-pad)');
    // The room a picture needs at the top of a padded card (a binding, a pin).
    expect(declared.get('padding-block-start')).toBe(
      'calc(var(--lia-craft-pad) + var(--lia-card-room-top, 0px))'
    );
    expect(declared.has('padding-block')).toBe(false);
    // One secondary ink for every card, a quarter of the way to the main ink.
    for (const token of [
      '--color-muted-foreground',
      '--lia-craft-muted',
      '--lia-text-secondary',
      '--lia-text-muted',
    ]) {
      expect(declared.get(token), token).toBe('var(--lia-card-muted)');
    }
    // Holes are cut only where an engine can cut them: elsewhere today's card.
    const cuts: string[] = [];
    shell[0].walkAtRules('supports', atRule => {
      if (atRule.params.trim() !== '(mask-image: none)') return;
      atRule.walkDecls('mask', declaration => {
        cuts.push(declaration.value);
      });
    });
    expect(cuts).toEqual(['var(--lia-card-cut, none)']);
  });

  /** Every declaration of `property` at the sheet's `:root` or on a given selector. */
  function declarationsOf(selector: string, property: string): string[] {
    const values: string[] = [];
    postcss.parse(readFileSync(resolve(STYLES, SHELL_SHEET), 'utf8')).walkRules(rule => {
      if (rule.selector.replace(/\s+/g, ' ') !== selector) return;
      rule.each(node => {
        if (node.type === 'decl' && node.prop === property) values.push(node.value);
      });
    });
    return values;
  }

  it("reads the secondary ink where the card's theme is known", () => {
    // Captured on an ancestor: a custom property that read itself on the card
    // would be a cycle, and the card would lose its four inks at once.
    const ink = 'color-mix(in oklab, var(--color-muted-foreground) 74%, var(--color-foreground))';
    expect(declarationsOf(':root', '--lia-card-muted')).toEqual([ink]);
    expect(
      declarationsOf(".lia-response-wrapper[data-card-version='2']", '--lia-card-muted')
    ).toEqual([ink]);
  });

  it("mixes the account's colour into the paper in oklab", () => {
    // In oklch the hue is interpolated along the shorter arc: the warm paper
    // (hue 80) turned the default accent (hue 240) to beige (hue 99 at 12 %).
    expect(declarationsOf(':root', '--lia-craft-tint')).toEqual([
      'color-mix(in oklab, var(--color-primary) 12%, var(--color-card))',
    ]);
    expect(declarationsOf(':root', '--lia-craft-soft')).toEqual([
      'color-mix(in oklab, var(--color-primary) 5%, var(--color-card))',
    ]);
  });
});

/**
 * A card's title, under each of the names the renderers give it: the card's own
 * title, a reminder's words (the reminder IS its words), a weather card's place.
 */
const TITLE_PARTS = ['lia-card-top__title', 'lia-reminder__label', 'lia-weather__city'];

/**
 * A title a family may still size, with its reason. Everything else reads the
 * one size of the shell's door (owner rule 2026-11-24): measured that morning,
 * the families wrote 14, 18, 20.8, 22.4, 24, 25.6, 28 and 40 px titles.
 */
const TITLE_SIZE_EXCEPTIONS: Record<string, string> = {
  '.lia-sms .lia-card-top__title':
    "a sender's name, as the e-mail's: the message under it is the card's headline",
};

const namesTitle = (subject: string): boolean =>
  [...subject.matchAll(/\.([\w-]+)/g)].some(match => TITLE_PARTS.includes(match[1]));

/** Every size a sheet gives a title itself: `font-size`, or a `font` shorthand. */
function titleSizes(css: string): string[] {
  const found: string[] = [];
  postcss.parse(css).walkRules(rule => {
    if (!subjectsOf(rule).some(namesTitle)) return;
    const selector = rule.selector.replace(/\s+/g, ' ');
    // A list is excused only when each of its selectors naming a title is.
    const excused = selectorsOf(rule)
      .filter(part => namesTitle(part))
      .every(part => part in TITLE_SIZE_EXCEPTIONS);
    rule.each(node => {
      if (node.type !== 'decl' || !/^font(-size)?$/.test(node.prop)) return;
      if (node.prop === 'font-size' && excused) return;
      found.push(`${selector} { ${node.prop}: ${node.value} }`);
    });
  });
  // The door's own token, set again by a family, would size every title it holds.
  postcss.parse(css).walkDecls('--lia-craft-title-size', node => {
    const selector = isRule(node.parent) ? node.parent.selector.replace(/\s+/g, ' ') : '(root)';
    found.push(`${selector} { ${node.prop}: ${node.value} }`);
  });
  return found;
}

/** The selectors of a rule's list, as written, one space between compounds. */
const selectorsOf = (rule: Rule): string[] =>
  splitOutside(rule.selector, char => char === ',').map(part => part.replace(/\s+/g, ' '));

describe('a card title has one size', () => {
  it.each([
    ['a family title', '.lia-contact > .lia-card-top .lia-card-top__title { font-size: 1.75rem; }'],
    ['a nested title', '.lia-event__invitation { .lia-card-top__title { font-size: 1.6rem; } }'],
    ['a reminder', '.lia-reminder__label { font-size: calc(1.5rem * var(--lia-text-scale, 1)); }'],
    ['a place of weather', '.lia-weather .lia-weather__city { font-size: var(--lia-text-base); }'],
    ['a shorthand', '.lia-article .lia-card-top__title { font: 500 1.75rem/1.15 inherit; }'],
    ["the door's token set again", '.lia-task { --lia-craft-title-size: 2rem; }'],
  ])('refuses %s sized by its family', (_name, css) => {
    expect(titleSizes(css)).toHaveLength(1);
  });

  it('lets a family shape a title otherwise', () => {
    expect(titleSizes('.lia-article .lia-card-top__title { line-height: 1.2; }')).toEqual([]);
    expect(titleSizes('.lia-task--completed .lia-card-top__title { color: grey; }')).toEqual([]);
  });

  it.each(COMPOSITION_SHEETS)('%s sizes no title', sheet => {
    expect(titleSizes(readFileSync(resolve(STYLES, sheet), 'utf8'))).toEqual([]);
  });

  it('gives every title the one size, a step smaller on a narrow card', () => {
    const shell = postcss.parse(readFileSync(resolve(STYLES, SHELL_SHEET), 'utf8'));
    const sizes: string[] = [];
    const sized = new Set<string>();
    const sizing: string[] = [];
    shell.walkDecls('--lia-craft-title-size', declaration => {
      sizes.push(declaration.value);
    });
    shell.walkRules(rule => {
      rule.each(node => {
        if (node.type !== 'decl' || node.prop !== 'font-size') return;
        if (node.value !== 'var(--lia-craft-title-size)') return;
        sizing.push(rule.selector);
        for (const subject of subjectsOf(rule))
          for (const part of TITLE_PARTS) if (subject.includes(`.${part}`)) sized.add(part);
      });
    });
    expect(sized).toEqual(new Set(TITLE_PARTS));
    // The confirmation cards, outside the answer's wrapper, read the same size.
    expect(sizing.some(selector => selector.includes('.lia-draft-result'))).toBe(true);
    // A wide card and a narrow one: two steps of one scale, both following the
    // text size of the settings (the narrow step is declared once per kind of
    // container: the answer's cards, a confirmation card).
    expect(new Set(sizes).size).toBe(2);
    for (const size of sizes)
      expect(size).toMatch(/^calc\([\d.]+rem \* var\(--lia-text-scale, 1\)\)$/);
    const [wide, narrow] = sizes.map(size => parseFloat(size.slice('calc('.length)));
    expect(narrow).toBeLessThan(wide);
    expect(wide).toBeLessThanOrEqual(1.25);
  });

  it('keeps no exception nobody uses', () => {
    const declared = new Set<string>();
    for (const sheet of COMPOSITION_SHEETS)
      postcss.parse(readFileSync(resolve(STYLES, sheet), 'utf8')).walkDecls('font-size', node => {
        if (isRule(node.parent)) for (const part of selectorsOf(node.parent)) declared.add(part);
      });
    for (const selector of Object.keys(TITLE_SIZE_EXCEPTIONS))
      expect(declared.has(selector), selector).toBe(true);
  });
});

/**
 * A typeface a card sheet may still name, with its reason. Everything else is
 * the font of the person's settings (owner rule 2026-11-24): a card is shaped
 * by size, weight, case and spacing, never by a face of its own.
 */
const TYPEFACE_EXCEPTIONS: Record<string, string> = {
  '.lia-place-details':
    "drawn inside Google's map window, which brings its own font: the person's is put back",
  '.lia-place-details__title': "the same window: the person's font, put back",
  '.lia-google-attribution': "Google's attribution is written in the face its terms name",
};

/** Every typeface a sheet chooses: `font-family` beyond `inherit`, or a `font` shorthand naming one. */
function typefaceChoices(css: string): string[] {
  const found: string[] = [];
  postcss.parse(css).walkDecls(/^font(-family)?$/, declaration => {
    const value = declaration.value.trim();
    if (value === 'inherit') return;
    const rule = declaration.parent;
    const selector = isRule(rule) ? rule.selector.replace(/\s+/g, ' ') : '(no rule)';
    if (declaration.prop === 'font-family' && selector in TYPEFACE_EXCEPTIONS) return;
    found.push(`${selector} { ${declaration.prop}: ${value} }`);
  });
  return found;
}

describe('a card reads in the font of the settings', () => {
  it.each([
    ['a display face on a title', '.lia-card-top__title { font-family: Georgia, serif; }'],
    ['a face behind a token', '.lia-weather__temp { font-family: var(--lia-craft-display-font); }'],
    ['a shorthand', '.lia-route-summary dd { font: 600 1.2rem Georgia, serif; }'],
  ])('refuses %s', (_name, css) => {
    expect(typefaceChoices(css)).toHaveLength(1);
  });

  it('lets a sheet hand the font down', () => {
    expect(typefaceChoices('.lia-document-preview > pre { font-family: inherit; }')).toEqual([]);
    expect(typefaceChoices('.lia-route-map__toolbar button { font: inherit; }')).toEqual([]);
  });

  it.each([...COMPOSITION_SHEETS, SHELL_SHEET, 'lia-route-map.css'])(
    '%s chooses no typeface',
    sheet => {
      expect(typefaceChoices(readFileSync(resolve(STYLES, sheet), 'utf8'))).toEqual([]);
    }
  );

  it('keeps no exception nobody uses', () => {
    const cards = readFileSync(resolve(STYLES, 'lia-cards.css'), 'utf8');
    const named = new Set<string>();
    postcss.parse(cards).walkDecls('font-family', declaration => {
      if (isRule(declaration.parent)) named.add(declaration.parent.selector);
    });
    for (const selector of Object.keys(TYPEFACE_EXCEPTIONS)) {
      expect(named.has(selector), selector).toBe(true);
    }
  });
});
