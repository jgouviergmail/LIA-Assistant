/**
 * Design-system contrast guard (audit AC-002).
 *
 * Parses the OKLCH theme tokens straight out of `globals.css` and verifies the
 * WCAG 2.x AA contrast of every real token pairing the UI produces — for the
 * 5 themes × light/dark — including the states axe cannot see in a static
 * scan: hover (`bg-primary/90` over card), soft tints (`bg-primary/15 text-primary`
 * nav items, `bg-destructive/10..20 text-destructive` alerts/toasts) and the
 * focus ring. Any palette edit that drops a pair below AA fails here, in unit
 * tests, before a browser scan ever runs.
 *
 * The pair matrix mirrors actual component usage:
 *  - button.tsx variants (solid + `/90` hover, soft `/15` tint + border),
 *  - alert.tsx / toaster.tsx (`text-success|destructive` on `/10../20` tints),
 *  - dashboard nav (`bg-primary/15 text-primary`),
 *  - body/muted text on background, card, muted, secondary, accent.
 *
 * Thresholds: 4.5:1 for normal text (WCAG 1.4.3 AA), 3:1 for the non-text
 * focus ring against the page background (WCAG 1.4.11).
 */

import { describe, it, expect } from 'vitest';

import {
  SETTINGS_GROUP_TONES,
  SETTINGS_TONE_BAND_ALPHA,
  SETTINGS_TONE_CHIP_ALPHA,
} from '../../lib/settings-group-tones';
import {
  type Palette,
  type Rgb,
  allPalettes,
  blend,
  contrast,
  css as cssSource,
  oklchToSrgb,
  oledPalettes,
} from './contrast-math';

// The home route overrides only the dark card material. Include that real
// swatch in the same AA pair matrix so every accent and semantic tone is guarded.
const homeCardHex = cssSource.match(
  /html\.dark:not\(\[data-oled\]\) \.dashboard-home\s*\{\s*--color-card:\s*#([0-9a-f]{6});/i
)?.[1];
if (!homeCardHex) throw new Error('Missing scoped dark home card material');
const homeChannel = (offset: number) => parseInt(homeCardHex.slice(offset, offset + 2), 16) / 255;
const homeCard: Rgb = [homeChannel(0), homeChannel(2), homeChannel(4)];
const homePalettes: Record<string, Palette> = Object.fromEntries(
  Object.entries(allPalettes())
    .filter(([name]) => name.endsWith('-dark'))
    .map(([name, palette]) => [`home-${name}`, { ...palette, card: homeCard }])
);
const palettes: Record<string, Palette> = { ...allPalettes(), ...oledPalettes(), ...homePalettes };

/**
 * Tailwind's cyan ramp, copied verbatim from `tailwindcss/theme.css`.
 *
 * The skill badge is the product's one remaining FIXED-palette chrome element:
 * cyan is the skill signal, in the chat and in the landing mockup alike, and it
 * deliberately does not follow the user's accent. `badge.tsx` records why the
 * other fixed variants were removed — they "ignore the five colour themes and
 * sit outside the contrast guard, which reads `--color-*` pairs only". This
 * block closes that hole for the one variant that legitimately stays fixed.
 */
const CYAN: Record<number, Rgb> = {
  400: oklchToSrgb(0.789, 0.154, 211.53),
  500: oklchToSrgb(0.715, 0.143, 215.221),
  600: oklchToSrgb(0.609, 0.126, 221.723),
  800: oklchToSrgb(0.45, 0.085, 224.283),
};

// --- The pair matrix ----------------------------------------------------------

interface Check {
  label: string;
  fg: (p: Palette) => Rgb;
  bg: (p: Palette) => Rgb;
  min: number;
}

const AA = 4.5;
const NON_TEXT = 3;

const CHECKS: Check[] = [
  // Body text on every neutral surface it sits on.
  {
    label: 'foreground on background',
    fg: p => p['foreground'],
    bg: p => p['background'],
    min: AA,
  },
  { label: 'card-foreground on card', fg: p => p['card-foreground'], bg: p => p['card'], min: AA },
  {
    label: 'popover-foreground on popover',
    fg: p => p['popover-foreground'],
    bg: p => p['popover'],
    min: AA,
  },
  {
    label: 'secondary-foreground on secondary',
    fg: p => p['secondary-foreground'],
    bg: p => p['secondary'],
    min: AA,
  },
  {
    label: 'accent-foreground on accent',
    fg: p => p['accent-foreground'],
    bg: p => p['accent'],
    min: AA,
  },
  // Muted text on every surface it is used on (worst: the muted tint itself).
  {
    label: 'muted-foreground on background',
    fg: p => p['muted-foreground'],
    bg: p => p['background'],
    min: AA,
  },
  {
    label: 'muted-foreground on card',
    fg: p => p['muted-foreground'],
    bg: p => p['card'],
    min: AA,
  },
  {
    label: 'muted-foreground on muted',
    fg: p => p['muted-foreground'],
    bg: p => p['muted'],
    min: AA,
  },
  // Dimmed text (`text-<token>/NN`) is NOT checked here: this matrix describes
  // pairs the UI actually produces, and no opacity below 100 survives in the
  // source. The invariant that keeps it that way — with the safe floor derived
  // from these same palettes rather than hardcoded — lives in
  // `text-opacity.guard.test.ts`.
  // Primary as text (links, outline/link buttons, icons-with-text).
  { label: 'primary on background', fg: p => p['primary'], bg: p => p['background'], min: AA },
  { label: 'primary on card', fg: p => p['primary'], bg: p => p['card'], min: AA },
  // Signature nav/soft pattern: primary text on its own 15% tint over background.
  {
    label: 'primary on primary/15 tint',
    fg: p => p['primary'],
    bg: p => blend(p['primary'], p['background'], 0.15),
    min: AA,
  },
  // A banded form's group titles (`FormSectionBands`): full ink on the same tint,
  // inside a dialog whose material is the background.
  {
    label: 'foreground on primary/15 tint (form section band)',
    fg: p => p['foreground'],
    bg: p => blend(p['primary'], p['background'], 0.15),
    min: AA,
  },
  // A chosen option card (`choiceGround`, `ui/option-card.tsx`): its description's grey on the
  // accent's wash over the CARD's ground. Over the page's ground the same wash left it at 4.28
  // in the light theme (axe, 2026-12-24), which is why the wash stands on the card.
  {
    label: 'muted-foreground on primary/10 wash over card (chosen option card)',
    fg: p => p['muted-foreground'],
    bg: p => blend(p['primary'], p['card'], 0.1),
    min: AA,
  },
  // Solid primary button + its /90 hover over the lightest underlay (card).
  {
    label: 'primary-foreground on primary',
    fg: p => p['primary-foreground'],
    bg: p => p['primary'],
    min: AA,
  },
  {
    label: 'primary-foreground on primary/90 hover',
    fg: p => p['primary-foreground'],
    bg: p => blend(p['primary'], p['card'], 0.9),
    min: AA,
  },
  // Destructive as text (form errors, alerts) + alert/toast self-tints up to /20.
  {
    label: 'destructive on background',
    fg: p => p['destructive'],
    bg: p => p['background'],
    min: AA,
  },
  { label: 'destructive on card', fg: p => p['destructive'], bg: p => p['card'], min: AA },
  {
    label: 'destructive on destructive/20 tint',
    fg: p => p['destructive'],
    bg: p => blend(p['destructive'], p['background'], 0.2),
    min: AA,
  },
  {
    label: 'destructive-foreground on destructive',
    fg: p => p['destructive-foreground'],
    bg: p => p['destructive'],
    min: AA,
  },
  {
    label: 'destructive-foreground on destructive/90 hover',
    fg: p => p['destructive-foreground'],
    bg: p => blend(p['destructive'], p['card'], 0.9),
    min: AA,
  },
  // Success as text (alerts, toasts) + self-tints, and the solid success button.
  { label: 'success on background', fg: p => p['success'], bg: p => p['background'], min: AA },
  {
    label: 'success on success/20 tint',
    fg: p => p['success'],
    bg: p => blend(p['success'], p['background'], 0.2),
    min: AA,
  },
  {
    label: 'success-foreground on success',
    fg: p => p['success-foreground'],
    bg: p => p['success'],
    min: AA,
  },
  {
    label: 'success-foreground on success/90 hover',
    fg: p => p['success-foreground'],
    bg: p => blend(p['success'], p['card'], 0.9),
    min: AA,
  },
  // Warning as text (alerts, badges, soft buttons) + its self-tints, and the
  // solid warning button (warning-foreground text).
  { label: 'warning on background', fg: p => p['warning'], bg: p => p['background'], min: AA },
  {
    label: 'warning on warning/20 tint',
    fg: p => p['warning'],
    bg: p => blend(p['warning'], p['background'], 0.2),
    min: AA,
  },
  {
    label: 'warning-foreground on warning',
    fg: p => p['warning-foreground'],
    bg: p => p['warning'],
    min: AA,
  },
  {
    label: 'warning-foreground on warning/90 hover',
    fg: p => p['warning-foreground'],
    bg: p => blend(p['warning'], p['card'], 0.9),
    min: AA,
  },
  // Ghost button hover: accent-foreground on accent/50 over background.
  {
    label: 'accent-foreground on accent/50 hover',
    fg: p => p['accent-foreground'],
    bg: p => blend(p['accent'], p['background'], 0.5),
    min: AA,
  },
  // Focus ring is a non-text indicator against the page background.
  {
    label: 'ring vs background (non-text)',
    fg: p => p['ring'],
    bg: p => p['background'],
    min: NON_TEXT,
  },
];

// --- Assertions ----------------------------------------------------------------

describe('design-system contrast guard (WCAG AA, all themes × modes)', () => {
  for (const [name, palette] of Object.entries(palettes)) {
    it(`${name}: every token pair meets its WCAG threshold`, () => {
      const failures: string[] = [];
      for (const check of CHECKS) {
        const fg = check.fg(palette);
        const bg = check.bg(palette);
        if (!fg || !bg) {
          failures.push(`${check.label}: token missing in ${name}`);
          continue;
        }
        const ratio = contrast(fg, bg);
        if (ratio < check.min) {
          failures.push(`${check.label}: ${ratio.toFixed(2)} < ${check.min}`);
        }
      }
      expect(failures, `\n${name} contrast failures:\n  ${failures.join('\n  ')}\n`).toEqual([]);
    });
  }

  /**
   * The skill badge (`SkillBadge`): cyan text on a `cyan-500/20` wash over the
   * assistant bubble, whose ground is the `card` token of the active palette.
   * Light and dark need DIFFERENT ramp steps — a single value cannot clear AA
   * on both a near-white and a near-black card, which is exactly how the
   * original `text-cyan-400` shipped at 1.39:1 in light mode.
   */
  describe('skill badge (fixed cyan palette, all themes × modes)', () => {
    for (const [name, palette] of Object.entries(palettes)) {
      const isDark = !name.endsWith('-light');
      const step = isDark ? 400 : 800;
      it(`${name}: cyan-${step} on cyan-500/20 over card meets AA`, () => {
        const ground = blend(CYAN[500], palette['card'], 0.2);
        const ratio = contrast(CYAN[step], ground);
        expect(
          ratio,
          `cyan-${step} on the badge wash in ${name}: ${ratio.toFixed(2)}`
        ).toBeGreaterThanOrEqual(AA);
      });
    }
  });

  /**
   * The sheen is a contrast parameter, not decoration: `.badge-glimmer` sweeps
   * a cyan band across a badge whose own text is cyan, so the WORST moment for
   * the reader is the band's peak — not the badge at rest. The alpha is read
   * out of `globals.css` rather than restated here, so loosening the CSS fails
   * this test instead of quietly dimming the label.
   */
  it('skill badge stays AA at the peak of the glimmer sheen', () => {
    const literal = /\.badge-glimmer\s*\{[^}]*rgb\(34 211 238 \/ ([\d.]+)\)/.exec(cssSource);
    expect(literal, '.badge-glimmer cyan sheen literal not found in globals.css').not.toBeNull();
    const alpha = Number(literal![1]);
    // rgb(34 211 238) — the sheen's own colour, as written in the stylesheet.
    const sheen: Rgb = [34 / 255, 211 / 255, 238 / 255];

    const failures: string[] = [];
    for (const [name, palette] of Object.entries(palettes)) {
      const wash = blend(CYAN[500], palette['card'], 0.2);
      const peak = blend(sheen, wash, alpha);
      const step = name.endsWith('-light') ? 800 : 400;
      const ratio = contrast(CYAN[step], peak);
      if (ratio < AA) failures.push(`${name}: ${ratio.toFixed(2)} < ${AA}`);
    }
    expect(
      failures,
      `\nglimmer peak contrast failures (alpha ${alpha}):\n  ${failures.join('\n  ')}\n`
    ).toEqual([]);
  });

  /**
   * Reduced motion must not merely stop the sheen: `animation: none` leaves the
   * gradient at its INITIAL position, which parks the bright band on the label.
   * The stop must also move it to the animation's end position.
   */
  it('parks the glimmer off the badge under prefers-reduced-motion', () => {
    const endPosition =
      /@keyframes badge-glimmer[\s\S]*?100%\s*\{\s*background-position:\s*([^;]+);/.exec(cssSource);
    expect(endPosition, 'badge-glimmer 100% keyframe not found').not.toBeNull();

    // Scoping a regex "inside the reduced-motion media query" is unreliable —
    // globals.css has several such blocks, and a lazy match walks into the
    // ordinary rule instead. Identify the stop rule by what it DOES: the
    // `.badge-glimmer` block that switches the animation off.
    const stopRule = [...cssSource.matchAll(/\.badge-glimmer\s*\{([^}]*)\}/g)]
      .map(m => m[1].replace(/\s+/g, ' '))
      .find(body => /animation:\s*none/.test(body));

    expect(stopRule, '.badge-glimmer has no rule that stops its animation').toBeDefined();
    expect(stopRule).toContain(`background-position: ${endPosition![1].trim()}`);
  });

  /**
   * Selected text: `foreground` over the accent-tinted selection ground.
   *
   * The alpha is read out of `globals.css` rather than restated, so darkening
   * the highlight fails here instead of quietly making selected text harder to
   * read than unselected text.
   */
  it('selected text stays AA on the accent-tinted highlight', () => {
    const literal = /::selection\s*\{[^}]*color-mix\(in oklch, var\(--color-primary\) (\d+)%/.exec(
      cssSource
    );
    expect(literal, '::selection primary mix not found in globals.css').not.toBeNull();
    const alpha = Number(literal![1]) / 100;

    const failures: string[] = [];
    for (const [name, palette] of Object.entries(palettes)) {
      const ground = blend(palette['primary'], palette['background'], alpha);
      const ratio = contrast(palette['foreground'], ground);
      if (ratio < AA) failures.push(`${name}: ${ratio.toFixed(2)} < ${AA}`);
    }
    expect(
      failures,
      `\nselection contrast failures (primary/${literal![1]}):\n  ${failures.join('\n  ')}\n`
    ).toEqual([]);
  });

  /**
   * The Tools' assist stars — the third fixed-palette chrome element (ADR-372).
   *
   * One sign of what LIA can do, so it follows no accent: resolved from the default palette of the
   * mode and measured against the ACTIVE palette's grounds. Threshold 3:1: a graphical object
   * (WCAG 1.4.11). The edge carries it, on every ground a star stands on: a page, a card, a list, a
   * button under the pointer, and a chip pressed.
   */
  describe('assist stars (fixed palette, all themes x modes)', () => {
    for (const [name, palette] of Object.entries(palettes)) {
      const tones = name.endsWith('-light') ? palettes['default-light'] : palettes['default-dark'];

      it(`${name}: the edge of a star clears 3:1 on every ground it stands on`, () => {
        const ink = tones['assist-star'];
        expect(ink, '--color-assist-star is not declared in globals.css').toBeDefined();
        const grounds: Record<string, Rgb> = {
          background: palette['background'],
          card: palette['card'],
          popover: palette['popover'],
          hovered: palette['accent'],
          pressed: blend(palette['primary'], palette['background'], 0.1),
        };
        const failures = Object.entries(grounds)
          .map(([ground, rgb]) => [ground, contrast(ink, rgb)] as const)
          .filter(([, ratio]) => ratio < NON_TEXT)
          .map(([ground, ratio]) => `${ground}: ${ratio.toFixed(2)} < ${NON_TEXT}`);

        expect(failures, `\n${name} assist-star failures:\n  ${failures.join('\n  ')}\n`).toEqual(
          []
        );
      });
    }

    it('keeps its yellow in both modes', () => {
      expect(palettes['default-light']['assist-star-fill']).toEqual(
        palettes['default-dark']['assist-star']
      );
    });
  });

  /**
   * The notice banner (ADR-406) — the fourth fixed-palette chrome element.
   *
   * One mustard strip whatever the accent AND the mode (owner decision 2026-12-07): its
   * tones are declared once, in `@theme`, and no mode overrides them. Its words sit on the
   * banner itself, so they are measured on the banner's own tones (AA, 4.5:1), at rest and
   * under the pointer; its edge tells it from every page ground (3:1, WCAG 1.4.11).
   */
  describe('notice banner (fixed palette, identical in every theme and mode)', () => {
    const tones = palettes['default-light'];
    const TONES = ['notice', 'notice-hover', 'notice-foreground', 'notice-muted', 'notice-edge'];

    it('declares its tones once, and no mode or accent of its own', () => {
      for (const tone of TONES) {
        expect(tones[tone], `--color-${tone} is not declared in @theme`).toBeDefined();
      }
      const overridden = Object.entries(palettes)
        .filter(([name]) => name !== 'default-light')
        .flatMap(([name, palette]) =>
          TONES.filter(tone => palette[tone] !== undefined).map(tone => `${name}: ${tone}`)
        );
      expect(overridden).toEqual([]);
    });

    it('its words clear AA on the banner, at rest and under the pointer', () => {
      const pairs: Record<string, number> = {
        'words on the banner': contrast(tones['notice-foreground'], tones['notice']),
        'secondary words on the banner': contrast(tones['notice-muted'], tones['notice']),
        'words on a control under the pointer': contrast(
          tones['notice-foreground'],
          tones['notice-hover']
        ),
        // The unfolded headline is a control: its time stays under the pointer that unfolded
        // it (axe, in the browser, 2026-12-07: 4.34:1 before this pair was measured).
        'secondary words on a control under the pointer': contrast(
          tones['notice-muted'],
          tones['notice-hover']
        ),
        // « Open » is the one solid control: the banner's own tones, inverted.
        'words of « open » under the pointer': contrast(
          tones['notice'],
          blend(tones['notice-foreground'], tones['notice'], 0.9)
        ),
      };
      const failures = Object.entries(pairs)
        .filter(([, ratio]) => ratio < AA)
        .map(([pair, ratio]) => `${pair}: ${ratio.toFixed(2)} < ${AA}`);

      expect(failures).toEqual([]);
    });

    for (const [name, palette] of Object.entries(palettes)) {
      it(`${name}: the banner's edge stands out from the page`, () => {
        const ratio = contrast(tones['notice-edge'], palette['background']);

        expect(ratio, `${name}: ${ratio.toFixed(2)} < ${NON_TEXT}`).toBeGreaterThanOrEqual(
          NON_TEXT
        );
      });
    }
  });

  /**
   * Settings group tones — the second fixed-palette chrome element.
   *
   * These deliberately do NOT follow the user's accent (see
   * `lib/settings-group-tones.ts` for why), which is exactly the condition
   * that put the skill badge's cyan in this file: a fixed palette outside the
   * guard is a palette nobody re-measures. They are declared as `--color-*`
   * tokens precisely so this block can read them rather than restate them.
   *
   * The tones are fixed, so they are resolved from the DEFAULT palette of the
   * mode and measured against the ACTIVE palette's card — which is the real
   * situation on an accent theme: the ground moves, the tone does not.
   *
   * Threshold is 3:1, not 4.5: the glyph is a non-text graphical object
   * (WCAG 1.4.11). The ground is the chip, i.e. the tone itself at
   * `SETTINGS_TONE_CHIP_ALPHA` over the card — blended here rather than
   * approximated by the bare card, because that blend is what the eye sees.
   */
  describe('settings group tones (fixed palette, all themes x modes)', () => {
    const tokenOf = (glyphClass: string) => glyphClass.replace(/^text-/, '');
    const GROUPS = Object.entries(SETTINGS_GROUP_TONES);

    it('declares a tone for every settings group', () => {
      // Completeness is the `Record` type at compile time; restated so a
      // `Partial`-weakening refactor reds a test rather than only a review.
      expect(GROUPS.length).toBeGreaterThanOrEqual(12);
    });

    for (const [name, palette] of Object.entries(palettes)) {
      const isLight = name.endsWith('-light');
      const tones = isLight ? palettes['default-light'] : palettes['default-dark'];

      it(`${name}: every group glyph clears 3:1 on its own chip`, () => {
        const failures: string[] = [];
        for (const [group, tone] of GROUPS) {
          const token = tokenOf(tone.glyph);
          const ink = tones[token];
          if (!ink) {
            failures.push(`${group}: --color-${token} is not declared in globals.css`);
            continue;
          }
          const chip = blend(ink, palette['card'], SETTINGS_TONE_CHIP_ALPHA);
          const ratio = contrast(ink, chip);
          if (ratio < NON_TEXT) failures.push(`${group}: ${ratio.toFixed(2)} < ${NON_TEXT}`);
        }
        expect(failures, `\n${name} settings-tone failures:\n  ${failures.join('\n  ')}\n`).toEqual(
          []
        );
      });
    }

    /**
     * The rail renders the same tones WITHOUT a chip: the glyph sits directly
     * on the page background, and on `accent/60` while a row is hovered. Below
     * `lg` the rail is the landing screen, so this is the only settings list a
     * phone ever shows — leaving its grounds unmeasured would have guarded the
     * surface that matters least.
     */
    for (const [name, palette] of Object.entries(palettes)) {
      const isLight = name.endsWith('-light');
      const tones = isLight ? palettes['default-light'] : palettes['default-dark'];

      it(`${name}: every group glyph clears 3:1 on the rail, at rest and hovered`, () => {
        const hover = blend(palette['accent'], palette['background'], 0.6);
        const failures: string[] = [];
        for (const [group, tone] of GROUPS) {
          const ink = tones[tone.glyph.replace(/^text-/, '')];
          if (!ink) {
            failures.push(`${group}: tone token missing`);
            continue;
          }
          for (const [where, ground] of [
            ['at rest', palette['background']],
            ['hovered', hover],
          ] as const) {
            const ratio = contrast(ink, ground);
            if (ratio < NON_TEXT) {
              failures.push(`${group} ${where}: ${ratio.toFixed(2)} < ${NON_TEXT}`);
            }
          }
        }
        expect(failures, `\n${name} rail-tone failures:\n  ${failures.join('\n  ')}\n`).toEqual([]);
      });
    }

    /**
     * The rail's group subtitles stand on a band of their own tone (owner request
     * 2026-12-11): the label is TEXT, so the floor is AA, measured on the band as the eye sees
     * it — the tone at `SETTINGS_TONE_BAND_ALPHA` over the page background — in every palette.
     */
    for (const [name, palette] of Object.entries(palettes)) {
      const isLight = name.endsWith('-light');
      const tones = isLight ? palettes['default-light'] : palettes['default-dark'];

      it(`${name}: full ink clears AA on every group band`, () => {
        const failures: string[] = [];
        for (const [group, tone] of GROUPS) {
          const ink = tones[tokenOf(tone.glyph)];
          if (!ink) {
            failures.push(`${group}: tone token missing`);
            continue;
          }
          const band = blend(ink, palette['background'], SETTINGS_TONE_BAND_ALPHA);
          const ratio = contrast(palette['foreground'], band);
          // `!(ratio >= AA)`, not `ratio < AA`: an unreadable alpha yields NaN, and `NaN < AA`
          // is false — the check would pass for no case at all (measured while writing it).
          if (!(ratio >= AA)) failures.push(`${group}: ${ratio.toFixed(2)} < ${AA}`);
        }
        expect(failures, `\n${name} band failures:\n  ${failures.join('\n  ')}\n`).toEqual([]);
      });
    }

    it('keeps every band on its group token, at the declared alpha', () => {
      const suffix = `/${Math.round(SETTINGS_TONE_BAND_ALPHA * 100)}`;
      for (const [group, tone] of GROUPS) {
        expect(tone.band, group).toBe(`bg-${tokenOf(tone.glyph)}${suffix}`);
      }
    });
    /**
     * Two groups that render side by side must not read as the same colour.
     * A tone table that passes contrast and still collides is a table that
     * looks coloured without being legible — the exact failure this change
     * exists to avoid.
     */
    /**
     * Distinctness is checked in BOTH modes, and that is not symmetry for its
     * own sake: the two lightnesses cut different slices of the sRGB gamut, so
     * hues that separate cleanly at 55% can collapse at 72%. Measured while
     * choosing them — a set optimised on light alone left two 0.113 apart in
     * dark, under this very floor.
     */
    it.each(['default-light', 'default-dark'])('keeps the twelve tones distinct in %s', name => {
      const tones = palettes[name];
      const inks = GROUPS.map(
        ([group, tone]) => [group, tones[tokenOf(tone.glyph)]] as const
      ).filter((entry): entry is readonly [string, Rgb] => Boolean(entry[1]));
      expect(inks, 'no settings tone token resolved').not.toHaveLength(0);

      const tooClose: string[] = [];
      for (let i = 0; i < inks.length; i++) {
        for (let j = i + 1; j < inks.length; j++) {
          const [a, ca] = inks[i];
          const [b, cb] = inks[j];
          // Euclidean distance in sRGB is crude, but it only has to catch
          // "these two are the same swatch", not rank near-neighbours.
          const d = Math.hypot(ca[0] - cb[0], ca[1] - cb[1], ca[2] - cb[2]);
          if (d < 0.12) tooClose.push(`${a} vs ${b}: ${d.toFixed(3)}`);
        }
      }
      expect(tooClose, `\ntones too close to tell apart:\n  ${tooClose.join('\n  ')}\n`).toEqual(
        []
      );
    });
  });

  it('parses all 20 palettes with the full token set', () => {
    // 5 accents x {light, dark, oled}. OLED palettes are merged onto their dark
    // base, so they must expose the FULL token set even though the CSS block
    // only overrides six neutrals.
    expect(Object.keys(palettes)).toHaveLength(20);
    for (const [name, palette] of Object.entries(palettes)) {
      for (const t of ['background', 'foreground', 'primary', 'muted-foreground', 'ring']) {
        expect(palette[t], `token --color-${t} missing in ${name}`).toBeDefined();
      }
    }
  });
});
