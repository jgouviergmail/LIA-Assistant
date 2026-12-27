/** The little spirits: Mousse, Lumo and LIA's own, soft bodies the light goes through. */
import { bodyPaint, type Palette } from '../body-paints';
import type { BodyLook } from '../gpu';
import { drawnFace } from './drawing';
import { BOW } from './shared';

/** The body, its buds and its feet are of one matter; only the body carries the face. */
const soft = (paint: Palette[string], limb = paint) => ({ face: paint, skin: paint, limb });

const MOSS = {
  male: bodyPaint('jelly', '#48a86b', '#11462f', 1, '#c8f596', 0.8),
  female: bodyPaint('jelly', '#6cc093', '#1d5d42', 1, '#d3f7a6', 0.75),
} as const;
const LUMEN = {
  male: bodyPaint('jelly', '#f58f38', '#c06a24', 1, '#ffc04a', 1.1),
  female: bodyPaint('jelly', '#f5a263', '#cb8444', 1, '#ffcc60', 1.05),
} as const;
const PEARL = bodyPaint('pearl', '#ffffff', '#c3b9c2', 1, '#ffc6de', 0.75);

export function mossLook(female: boolean): BodyLook {
  const body = female ? MOSS.female : MOSS.male;
  return {
    palette: {
      ...soft(body),
      leaf: bodyPaint('jelly', '#46a553', '#0d4a25', 1, '#d8f58a', 0.7),
      vein: bodyPaint('jelly', '#8ed07a', '#3c8a47', 0.8, '#e6ffb0', 0.4),
      satin: BOW,
    },
    face: drawnFace({
      ground: female ? 934 : 914,
      size: female ? 0.94 : 1,
      eyes: 0.52405,
      mouth: 0.6543,
      eye: 0.59265,
      gap: 0.01912,
      span: 0.48,
      female,
      brow: '#1d4339',
      lip: '#231612',
    }),
  };
}

export function lumenLook(female: boolean): BodyLook {
  const body = female ? LUMEN.female : LUMEN.male;
  return {
    palette: {
      ...soft(body),
      gold: bodyPaint('jelly', '#ffd48c', '#e8953a', 1, '#ffab1c', 1.2),
      bead: bodyPaint('varnish', '#efe5d2', '#cfbd9c', 1),
      satin: BOW,
    },
    face: drawnFace({
      ground: female ? 916 : 897,
      size: female ? 0.94 : 1,
      eyes: 0.52405,
      mouth: 0.6543,
      eye: 0.59265,
      gap: 0.01912,
      span: 0.48,
      female,
      brow: '#5b3a2f',
      lip: '#2c1510',
    }),
  };
}

export function spiritLook(female: boolean): BodyLook {
  return {
    palette: { ...soft(PEARL), pearl: PEARL, satin: BOW },
    face: drawnFace({
      ground: female ? 923 : 897,
      size: female ? 0.94 : 1,
      eyes: 0.52405,
      mouth: 0.6543,
      eye: 0.59265,
      gap: 0.01912,
      span: 0.48,
      female,
      brow: '#2c2944',
      lip: '#24151a',
    }),
  };
}
