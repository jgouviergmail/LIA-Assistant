/**
 * The swatch of an accent is the accent: what a person is shown before choosing a
 * colour is the colour the application takes once they have.
 *
 * The stylesheet owns the colours (`styles/globals.css`); the swatches restate
 * them for the choices that cannot nest a `data-theme` (the dark variant of an
 * accent is selected on the element carrying BOTH the accent and `.dark`). This
 * guard holds the copy to its source: the settings' own table had drifted from
 * it in every light value before it was moved here (2026-12-24).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import { withoutComments } from '@/styles/__tests__/css-text';

import { COLOR_THEME_SWATCHES, COLOR_THEMES, DEFAULT_COLOR_THEME } from '../color-themes';

const css = withoutComments(readFileSync(resolve(__dirname, '../../styles/globals.css'), 'utf8'));

/** A selector as a pattern, standing alone: `.dark` is not the end of `[data-theme='x'].dark`. */
const alone = (selector: string) =>
  `(?<![\\w\\]'\\-.:)])${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`;

/**
 * @param selector - The selector (or at-rule) whose block declares the accent.
 * @returns The `--color-primary` that block declares.
 */
function primaryOf(selector: string): string {
  const found = new RegExp(`${alone(selector)}\\s*\\{[^}]*?--color-primary:\\s*([^;]+);`).exec(css);
  if (!found) throw new Error(`no --color-primary declared by ${selector}`);
  return found[1].trim();
}

/** The blocks that give an accent its colour, in light then in dark. */
function declared(theme: string): { light: string; dark: string } {
  if (theme === DEFAULT_COLOR_THEME) {
    return { light: primaryOf('@theme'), dark: primaryOf('.dark') };
  }
  return {
    light: primaryOf(`[data-theme='${theme}']`),
    dark: primaryOf(`[data-theme='${theme}'].dark`),
  };
}

describe('the swatches of the accents', () => {
  it('are one per accent', () => {
    expect(Object.keys(COLOR_THEME_SWATCHES).sort()).toEqual([...COLOR_THEMES].sort());
  });

  it.each(COLOR_THEMES)('draw %s in the colour the stylesheet gives it', theme => {
    expect(COLOR_THEME_SWATCHES[theme]).toEqual(declared(theme));
  });

  it('read five different colours in each mode: a swatch tells its accent apart', () => {
    for (const mode of ['light', 'dark'] as const) {
      const colours = COLOR_THEMES.map(theme => COLOR_THEME_SWATCHES[theme][mode]);
      expect(new Set(colours).size).toBe(COLOR_THEMES.length);
    }
  });
});
