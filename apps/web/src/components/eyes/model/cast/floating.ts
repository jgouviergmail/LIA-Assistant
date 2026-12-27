/** The two that float: Nimbo the cloud and Orbit the planet. */
import { bodyPaint } from '../body-paints';
import type { BodyLook } from '../gpu';
import { drawnFace } from './drawing';
import { BOW } from './shared';

export const nimboLook = (female: boolean): BodyLook => ({
  palette: {
    face: bodyPaint('cloud', '#f8f2f7', '#86cdfd', 1, '#ffead6', 0.85),
    satin: BOW,
  },
  face: drawnFace({
    ground: 888,
    size: 1,
    eyes: 0.49,
    mouth: 0.61,
    eye: 0.59265,
    gap: 0.01912,
    span: 0.62,
    female,
    brow: '#45445e',
    lip: '#2d161c',
  }),
});

export const orbitLook = (female: boolean): BodyLook => ({
  palette: {
    face: female
      ? bodyPaint('planet', '#4fb0bd', '#0d3f66', 1, '#19c99a', 0.9)
      : bodyPaint('planet', '#39b4c4', '#08407c', 1, '#16cfa0', 0.9),
    ring: bodyPaint('neon', '#34ecc8', '#08a98d', 1, '#dcfff2'),
    satin: BOW,
  },
  face: drawnFace({
    ground: female ? 958 : 888,
    size: female ? 0.94 : 1,
    eyes: 0.48,
    mouth: 0.6,
    eye: 0.59265,
    gap: 0.01912,
    span: 0.58,
    female,
    brow: '#0f202b',
    lip: '#1c1318',
  }),
});
