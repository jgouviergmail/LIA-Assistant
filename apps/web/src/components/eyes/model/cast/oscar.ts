/** Oscar, the butler: skin, silver hair, navy cloth, cream and white, a crimson tie. */
import { bodyPaint } from '../body-paints';
import type { BodyLook } from '../gpu';
import { drawnFace } from './drawing';
import { BOW } from './shared';

const SKIN = bodyPaint('skin', '#ffcda6', '#d4502f', 0.5, '#f78f78', 0.12);

export const oscarLook = (female: boolean): BodyLook => ({
  palette: {
    face: SKIN,
    skin: SKIN,
    hair: female
      ? bodyPaint('hair', '#dccfc8', '#6e5d58', 1, '#fff2e4', 0.24)
      : bodyPaint('hair', '#dad4d6', '#6a5d62', 1, '#fff6ee', 0.24),
    suit: bodyPaint('cloth', '#3c3a5c', '#1d1c33', 0.35, '#7c7aa8', 0.22),
    vest: bodyPaint('cloth', '#fff4e0', '#dcc7a4', 0.2, '#ffffff', 0.14),
    shirt: bodyPaint('cloth', '#ffffff', '#d8d2d6', 0.2, '#ffffff', 0.12),
    glove: bodyPaint('cloth', '#fbf7f6', '#c5bcc2', 0.3, '#ffffff', 0.16),
    shoe: bodyPaint('varnish', '#17161b', '#0b0a0d', 1.5),
    gilt: bodyPaint('metal', '#f0aa35', '#7a470c', 0.45, '#ffe7a6', 0.16),
    tie: bodyPaint('satin', '#a3163f', '#4c0820', 0.9, '#f2a0b4', 0.16),
    pearl: bodyPaint('pearl', '#ffffff', '#c9bcc0', 1.2, '#ffd9e4', 0.6),
    satin: BOW,
  },
  face: drawnFace({
    ground: female ? 956 : 952,
    size: 0.94,
    eyes: female ? 0.354 : 0.336,
    // A little lower than on the drawing: here the nose stands out, and a pout would touch it.
    mouth: female ? 0.512 : 0.502,
    eye: 0.385,
    gap: 0.075,
    span: 0.54,
    female,
    brow: '#6a5754',
    lip: '#5d2620',
  }),
});
