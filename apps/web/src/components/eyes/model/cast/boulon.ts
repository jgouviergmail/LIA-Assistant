/** Boulon: orange enamel, bronze and brass; its face is painted on a cream plate. */
import { bodyPaint, type Palette } from '../body-paints';
import { drawnFace } from './drawing';
import { BOW } from './shared';

export const BOULON_PALETTE: Palette = {
  enamel: bodyPaint('enamel', '#f27a16', '#ad4209', 0.9, '#ffb868', 0.6),
  face: bodyPaint('enamel', '#f2dfc0', '#cfa77c', 0.5, '#fff3dc', 0.35),
  bronze: bodyPaint('metal', '#b36e3d', '#3c2010', 0.16, '#ffcb9b', 0.1),
  brass: bodyPaint('metal', '#eca02c', '#6e3c08', 0.22, '#ffe08e', 0.14),
  /** Rivets, buttons and the little knobs: a darker gold. */
  gilt: bodyPaint('metal', '#d68f36', '#54300c', 0.3, '#ffdc94', 0.14),
  shadow: bodyPaint('metal', '#54371f', '#170e08', 0.1),
  satin: BOW,
};

export const boulonFace = (female: boolean) =>
  drawnFace({
    ground: 925,
    size: 0.94,
    eyes: 0.43,
    mouth: 0.55,
    eye: female ? 0.425 : 0.535,
    gap: 0.06,
    span: 0.58,
    female,
    brow: '#6c4634',
    // The cream plate ends there.
    ceiling: female ? 0.31 : 0.335,
    lip: '#3a1c12',
  });
