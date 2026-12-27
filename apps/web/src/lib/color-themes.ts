/**
 * The accent themes, and the storage key they are remembered under.
 *
 * Extracted from `theme-context.tsx` so the blocking anti-FOUC script can share
 * the exact same list. A second, hand-typed copy inside a stringified script is
 * precisely the kind of duplication that goes stale silently: add a sixth
 * accent, forget the script, and that accent alone flashes on every load.
 *
 * Plain module (no `'use client'`) so a server component can import it without
 * dragging a client boundary along.
 */

export const COLOR_THEMES = ['default', 'ocean', 'forest', 'sunset', 'slate'] as const;

export type ColorThemeName = (typeof COLOR_THEMES)[number];

/**
 * The colour of each accent, in light and in dark: what a swatch shows before the accent is
 * chosen. The stylesheet owns these values (`--color-primary` of each theme block in
 * `styles/globals.css`); they are restated here because a swatch cannot borrow them: the dark
 * variant of an accent is selected on the element that carries BOTH the accent and `.dark`, so
 * a nested `data-theme` draws only the light one. `__tests__/color-themes.test.ts` holds each
 * value to the stylesheet's.
 */
export const COLOR_THEME_SWATCHES: Readonly<
  Record<ColorThemeName, { readonly light: string; readonly dark: string }>
> = {
  default: { light: 'oklch(47% 0.13 240)', dark: 'oklch(68% 0.2 250)' },
  ocean: { light: 'oklch(44.5% 0.14 185)', dark: 'oklch(72% 0.16 185)' },
  forest: { light: 'oklch(47% 0.1 145)', dark: 'oklch(68% 0.14 145)' },
  sunset: { light: 'oklch(49.5% 0.12 10)', dark: 'oklch(72% 0.15 10)' },
  slate: { light: 'oklch(49.5% 0.12 290)', dark: 'oklch(72% 0.14 290)' },
};

/** The accent that needs no `data-theme` attribute — it IS the base palette. */
export const DEFAULT_COLOR_THEME: ColorThemeName = 'default';

/** localStorage key holding the chosen accent. */
export const COLOR_THEME_STORAGE_KEY = 'color-theme';

export function isColorThemeName(value: unknown): value is ColorThemeName {
  return typeof value === 'string' && (COLOR_THEMES as readonly string[]).includes(value);
}
