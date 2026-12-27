/** The little screen and the six faces it shows: one body, whoever wears it. */
import type { RigEyeStyleId } from '../../eye-styles';
import { bodyPaint, type Palette } from '../body-paints';
import type { PanelFace } from '../faces';
import type { BodyLook } from '../gpu';

const PALETTE: Palette = {
  shell: bodyPaint('varnish', '#fbf8f4', '#dcd6d3', 0.9),
  seal: bodyPaint('varnish', '#27303f', '#141a25', 0.5),
  housing: bodyPaint('varnish', '#39456a', '#232c48', 0.8),
  silver: bodyPaint('metal', '#dfe5ec', '#8c96a3', 0.35, '#ffffff', 0.18),
  light: bodyPaint('neon', '#5fe6ea', '#118f96', 1, '#e6ffff', 0),
  face: bodyPaint('panel', '#b8daec', '#8eb8d3', 1),
};

/** The panel on its body, as it was modelled (`scripts/assets/companions/monitor.py`). */
const PANEL = { middle: 1.385, wide: 0.925, tall: 0.555 } as const;
/** One em of the sheet, in units of the model. */
const SHEET_EM = 1.031;
/** The face hangs this much lower than on the page: its brows rest on the panel. */
const LOWERED = 0.115;
/** A brow thrown up climbs over the frame, and stops before its top. */
const FRAME_TOP = 0.735 - 0.06;

interface Drawing {
  /** Box of one eye and the gap between the two, in em. */
  readonly eye: readonly [number, number];
  readonly gap: number;
  /** How much the face is reduced on the screen. */
  readonly scale: number;
  readonly span: number;
  readonly mouthGap: number;
  readonly pupil: number;
  readonly drawing: 'solid' | 'stroke';
}
const solid = { scale: 0.42, mouthGap: 0.09, pupil: 0, drawing: 'solid' } as const;
const stroke = { ...solid, drawing: 'stroke' } as const;

const DRAWINGS: Readonly<Record<RigEyeStyleId, Drawing>> = {
  cozmo: { ...solid, eye: [1.3, 1.05], gap: 0.45, span: 0.92 },
  capsules: { ...solid, eye: [1, 1.4], gap: 0.55, span: 0.84, scale: 0.38 },
  billes: { ...solid, eye: [1.15, 1.15], gap: 0.5, span: 0.88, pupil: 0.38 },
  amande: { ...solid, eye: [1.1, 0.85], gap: 0.5, span: 0.86, mouthGap: 0.17 },
  traits: { ...stroke, eye: [0.42, 1.1], gap: 0.6, span: 0.8 },
  anneaux: { ...stroke, eye: [1.05, 1.05], gap: 0.5, span: 0.86, pupil: 0.34 },
};

/** Half the thickness of a brow, and how far above the eye it rests, in em of the face. */
const BROW = { half: 0.5, thick: 0.11, above: 0.25, clear: 0.08 } as const;

export function screenFace(style: RigEyeStyleId): PanelFace {
  const d = DRAWINGS[style];
  const em = d.scale * SHEET_EM;
  const [wide, tall] = d.eye;
  const top = PANEL.middle + PANEL.tall - (LOWERED + 0.02) * SHEET_EM;
  // The sheet pads the pair by 0.18 em, and hangs the mouth from the same corner.
  const eyeZ = top - (0.18 + tall / 2) * em;
  const ceiling = PANEL.middle + FRAME_TOP - eyeZ - BROW.thick * em;
  return {
    kind: 'panel',
    drawing: d.drawing,
    panelZ: PANEL.middle,
    panelWide: PANEL.wide,
    panelTall: PANEL.tall,
    em,
    eyeX: ((wide + d.gap) / 2) * em,
    eyeZ,
    eyeHalfWidth: (wide / 2) * em,
    eyeHalfHeight: (tall / 2) * em,
    pupil: (d.pupil / 2) * em,
    browHeight: (tall / 2 + BROW.above) * em,
    browHalf: Math.max(1.05, wide * 0.9) * BROW.half * em * 0.9,
    browRadius: BROW.thick * em,
    browBend: 0.042 * em,
    browClearance: BROW.clear * em,
    browCeiling: ceiling,
    // The ribbon hangs in a frame of 0.68 em, 0.06 em above the mouth's own line.
    mouthZ: top - (0.38 + tall + d.mouthGap + 0.28) * em,
    mouthHalf: (d.span / 2) * em,
    mouthTall: 0.34 * em,
  };
}

export const screenLook = (style: RigEyeStyleId): BodyLook => ({
  palette: PALETTE,
  face: screenFace(style),
});
