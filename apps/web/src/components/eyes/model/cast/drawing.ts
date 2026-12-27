/**
 * Measures taken on the drawn companions, brought to the size of their models. A drawing is
 * read on a board of 1000 pixels; its living face was placed by the style sheet, in em.
 */
import type { SkinFace } from '../faces';

/** One unit of a model is 414 pixels of a drawing of 1254, seen on a board of 1000. */
const BOARD_UNIT = (414 * 1000) / 1254;
/** The drawing is shown at 113 % of a frame of 2.6 em. */
const BOARD_EM = 1000 / (2.6 * 1.13);

interface DrawnFace {
  /** Pixel of the ground on the board, and how much the model is reduced. */
  readonly ground: number;
  readonly size: number;
  /** Heights of the eyes and of the mouth, as shares of the frame. */
  readonly eyes: number;
  readonly mouth: number;
  /** Width of one eye's square and the gap between the two, in em, as the sheet gives them. */
  readonly eye: number;
  readonly gap: number;
  readonly span: number;
  readonly female: boolean;
  readonly brow: string;
  readonly lip: string;
  /** How high above the eyes a brow may climb, when something ends there. */
  readonly ceiling?: number;
}

/** The painted eye fills this much of its square: wide, then tall for each gender. */
const PAINTED = { wide: 0.827, male: 0.67, female: 0.866 } as const;

export function drawnFace(d: DrawnFace): SkinFace {
  const unit = BOARD_UNIT / d.size;
  const em = (value: number) => (value * BOARD_EM) / unit;
  const high = (share: number) => (d.ground - 500 - (share - 0.5) * 2.6 * BOARD_EM) / unit;
  const half = em(d.eye / 2);
  const tall = half * (d.female ? PAINTED.female : PAINTED.male);
  const k = (half * PAINTED.wide) / 0.25;
  return {
    kind: 'skin',
    eyeX: em((d.eye + d.gap) / 2),
    eyeZ: high(d.eyes),
    eyeHalfWidth: half * PAINTED.wide,
    eyeHalfHeight: tall,
    browHeight: tall + (d.female ? 0.078 : 0.106) * k,
    browHalf: 0.205 * k,
    browRadius: (d.female ? 0.0225 : 0.028) * k,
    browBend: 0.013 * k,
    browClearance: (d.female ? 0.044 : 0.054) * k,
    browCeiling: d.ceiling ?? tall + 0.34 * k,
    lashes: d.female,
    mouthZ: high(d.mouth),
    mouthHalf: em(d.span * MOUTH_SHARE),
    mouthTall: em(MOUTH_FRAME / 2),
    browInk: d.brow,
    lashInk: '#1d2650',
    lipInk: d.lip,
  };
}

/** Half the mouth's frame, as a share of the sheet's span: the sheet draws it at rest. */
const MOUTH_SHARE = 0.39;
/** Height of that frame in em, the same on every companion. */
const MOUTH_FRAME = 0.45;
