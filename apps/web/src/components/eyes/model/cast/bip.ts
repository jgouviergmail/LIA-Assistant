/** BIP: white and blue varnish, and a face of light behind dark glass. */
import { bodyPaint, type Palette } from '../body-paints';
import type { GlassFace } from '../faces';
import { BOW } from './shared';

export const BIP_PALETTE: Palette = {
  white: bodyPaint('varnish', '#f1f0ef', '#f1f0ef', 1),
  blue: bodyPaint('varnish', '#0065c9', '#0065c9', 1),
  face: bodyPaint('glass', '#070f1b', '#070f1b', 1),
  bezel: bodyPaint('varnish', '#171a1f', '#171a1f', 1),
  rubber: bodyPaint('varnish', '#16181d', '#16181d', 1),
  print: bodyPaint('varnish', '#1a66b3', '#1a66b3', 1),
  satin: BOW,
};

/** What differs from one BIP to the other: rounder eyes under their lashes, closer together on a
 * narrower glass, finer brows and a smaller mouth. */
const EYES = {
  male: {
    eyeX: 0.307,
    eyeHalfWidth: 0.2275,
    eyeHalfHeight: 0.1823,
    browHeight: 0.2637,
    browHalf: 0.1693,
    browRadius: 0.013,
    mouthHalf: 0.1716,
    lashes: false,
  },
  female: {
    eyeX: 0.276,
    eyeHalfWidth: 0.2055,
    eyeHalfHeight: 0.1965,
    browHeight: 0.2835,
    browHalf: 0.146,
    browRadius: 0.0115,
    mouthHalf: 0.15,
    lashes: true,
  },
} as const;

/** Where the features sit on the screen, read by the shader and by the rule of the brows. */
export const bipFace = (female: boolean): GlassFace => ({
  kind: 'glass',
  ...(female ? EYES.female : EYES.male),
  eyeZ: 1.3395,
  shutLine: 0.04,
  browBend: 0.0112,
  browClearance: 0.043,
  /** The black edge of the glass is near. */
  browCeiling: 0.405,
  mouthZ: 1.016,
  mouthSag: 0.07,
  /** How far a corner rises above the middle of the stroke, the other one sinking as much. */
  mouthFold: 0.09,
  /** How far the stroke goes down on a syllable. */
  mouthDip: 0.022,
  mouthRadius: 0.014,
});
