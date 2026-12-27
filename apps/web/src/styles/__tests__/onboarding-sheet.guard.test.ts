/**
 * The guided tour's sheet (`styles/onboarding.css`): its words keep their ink.
 *
 * The tour is where a newcomer picks an accent, and its sheet tints its own grounds with that
 * accent: a wash under a memory, under the foot of the home page in miniature, under the
 * « Démonstration » tag, and a stage mixed from two neutrals. The browser journey scans the
 * steps in the default accent alone, and a scan cannot measure words over a ground that carries
 * a picture (the stage's dots). So the pairs are measured here, from the sheet's own figures
 * and the stylesheet's own tokens, in the five accents and the three depths.
 *
 * And no rule dims a box that holds words: an element's `opacity` composites its text against
 * whatever is behind it, where `text-opacity.guard.test.ts` only reads the classes of a
 * component. A step « not reached yet » was dimmed to 0.6 until 2026-12-24: its name read at
 * 3.4 and its sentence at 2.4 in the light theme, for as long as the scene played.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  type Palette,
  type Rgb,
  allPalettes,
  blend,
  contrast,
  mixOklab,
  oledPalettes,
} from './contrast-math';
import { withoutComments } from './css-text';

const sheet = withoutComments(readFileSync(resolve(__dirname, '../onboarding.css'), 'utf-8'));

interface Rule {
  selectors: readonly string[];
  declarations: string;
}

/** Every rule of the sheet, whatever it is nested in; the steps of a keyframe are not rules. */
const RULES: readonly Rule[] = [...sheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map(([, selectors, declarations]) => ({
    selectors: selectors.split(',').map(selector => selector.trim().replace(/\s+/g, ' ')),
    declarations,
  }))
  .filter(rule => !rule.selectors.every(selector => /^(from|to|[\d.]+%)$/.test(selector)));

/** The declarations of the first rule written for a selector: the one no container narrows. */
function declarationsOf(selector: string): string {
  const rule = RULES.find(candidate => candidate.selectors.includes(selector));
  if (!rule) throw new Error(`${selector} has no rule in onboarding.css any more`);
  return rule.declarations;
}

/** The share a rule's ground takes of a colour, read from the sheet: a figure moved there moves here. */
function share(selector: string, ground: RegExp): number {
  const figure = ground.exec(declarationsOf(selector))?.[1];
  if (figure === undefined) throw new Error(`${selector} no longer draws the ground ${ground}`);
  return Number(figure) / 100;
}

const washOf = (selector: string) =>
  share(
    selector,
    /background(?:-color)?:\s*color-mix\(in oklab, var\(--color-primary\) (\d+)%, transparent\)/
  );

const AA = 4.5;
/** A glyph is a graphical object (WCAG 1.4.11). */
const NON_TEXT = 3;

/** What `opacity` is allowed to dim, and why it holds no word of the tour. */
const DIMMED_ON_PURPOSE: Readonly<Record<string, string>> = {
  'body:has(.tour-frame) .lia-eyes-widget':
    'the floating companion, unseen while the tour presents it: none of the tour’s words',
  '.tour-day-rail svg':
    'the glyph of a part of the day that is not the current one: its word, beside it, keeps its ink',
};

describe('the guided tour’s sheet', () => {
  it('dims no box that holds words', () => {
    const dimmed = RULES.flatMap(rule => {
      const figure = /(?:^|;)\s*opacity:\s*([\d.]+)/.exec(rule.declarations)?.[1];
      return figure !== undefined && Number(figure) < 1 ? rule.selectors : [];
    });

    expect(
      dimmed.filter(selector => !(selector in DIMMED_ON_PURPOSE)),
      'a dimmed box composites its words against what is behind it: say the state another way'
    ).toEqual([]);
    // An allowance nothing uses any more is removed with the rule it allowed.
    expect(Object.keys(DIMMED_ON_PURPOSE).filter(selector => !dimmed.includes(selector))).toEqual(
      []
    );
  });

  it('mixes two colours as the browser does', () => {
    const [white, black]: [Rgb, Rgb] = [
      [1, 1, 1],
      [0, 0, 0],
    ];
    const near = (a: Rgb, b: Rgb) => a.every((channel, i) => Math.abs(channel - b[i]) < 0.002);

    expect(near(mixOklab(white, black, 1), white)).toBe(true);
    expect(near(mixOklab(white, black, 0), black)).toBe(true);
    // Half of white and black in OKLab is the grey of lightness one half: #636363.
    expect(near(mixOklab(white, black, 0.5), [0.388, 0.388, 0.388])).toBe(true);
  });

  describe('keeps the ink of its words on every ground it tints', () => {
    const figures = {
      fact: washOf('.tour-fact'),
      foot: washOf('.tour-home-foot'),
      tag: washOf('.tour-tag'),
      mark: washOf('.tour-fact-mark'),
      glyph: washOf('.tour-tile-icon'),
      stage: share(
        '.tour-stage',
        /background-color:\s*color-mix\(in oklab, var\(--color-muted\) (\d+)%, var\(--color-background\)\)/
      ),
      next: share(
        '.tour-next',
        /background:\s*color-mix\(in oklab, var\(--color-card\) (\d+)%, transparent\)/
      ),
    };

    const pairsOf = (p: Palette): readonly (readonly [string, Rgb, Rgb, number])[] => {
      const stage = mixOklab(p['muted'], p['background'], figures.stage);
      return [
        [
          'the date of a memory, on its wash',
          p['muted-foreground'],
          blend(p['primary'], p['card'], figures.fact),
          AA,
        ],
        [
          'the companion’s sentence, at the foot of the home page',
          p['muted-foreground'],
          blend(p['primary'], p['background'], figures.foot),
          AA,
        ],
        [
          '« Démonstration », over a window',
          p['primary'],
          blend(p['primary'], p['background'], figures.tag),
          AA,
        ],
        [
          '« Démonstration », over a bar',
          p['primary'],
          blend(p['primary'], p['card'], figures.tag),
          AA,
        ],
        [
          'the name of a tone, over the stage',
          p['primary'],
          blend(p['primary'], stage, figures.tag),
          AA,
        ],
        ['a secondary word, on the stage', p['muted-foreground'], stage, AA],
        ['the part of the day, on the stage', p['primary'], stage, AA],
        [
          'a fact of an answer, on its mark',
          p['foreground'],
          blend(p['primary'], p['card'], figures.mark),
          AA,
        ],
        [
          'the next steps, on their card over the stage',
          p['muted-foreground'],
          blend(p['card'], stage, figures.next),
          AA,
        ],
        [
          'a glyph in its square, on a card',
          p['primary'],
          blend(p['primary'], p['card'], figures.glyph),
          NON_TEXT,
        ],
        [
          'a glyph in its square, on the stage',
          p['primary'],
          blend(p['primary'], stage, figures.glyph),
          NON_TEXT,
        ],
      ];
    };

    const palettes = Object.entries({ ...allPalettes(), ...oledPalettes() });

    it('reads the five accents in their three depths', () => {
      expect(palettes).toHaveLength(15);
    });

    it.each(palettes)('%s', (_name, palette) => {
      const failures = pairsOf(palette)
        // `!(ratio >= floor)`: an unread figure yields NaN, which is under no floor.
        .filter(([, ink, ground, floor]) => !(contrast(ink, ground) >= floor))
        .map(
          ([label, ink, ground, floor]) =>
            `${label}: ${contrast(ink, ground).toFixed(2)} < ${floor}`
        );

      expect(failures).toEqual([]);
    });
  });
});
