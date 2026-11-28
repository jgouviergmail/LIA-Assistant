import { project } from '../geometry';
import { treeStature, treeStyleOf } from '../tree-catalogue';
import type { Quality, Rect, WorldProp } from '../types';
import { spriteFrame, type Sprite } from './painter';

/**
 * Texels per scene pixel a house of the language quarter is baked at, at most. A house is large
 * and drawn in broad flat faces: at 1.5 it stays sharp at walking zoom for little more than half
 * the memory of the furniture's density (a 6 by 6 house: 1.8 MB instead of 3.2 MB).
 */
const ARCHITECTURE_RATIO = 1.5;

/** The world bakes the same textures in low and balanced modes. */
export function usesDenseTextures(quality: Quality): boolean {
  return quality === 'high';
}

/** Texels per scene pixel a prop is baked at: the quality's density, a house no more than its own. */
export function bakeRatio(prop: Pick<WorldProp, 'kind'>, quality: Quality): number {
  const ratio = usesDenseTextures(quality) ? 2 : 1.5;
  return prop.kind === 'storefront' ? Math.min(ratio, ARCHITECTURE_RATIO) : ratio;
}

/**
 * Pixels a house of the quarter overhangs its footprint on each side: the corners of its eaves
 * (up to 35 px) and the flared lip of a Chinese roof (58 px) reach past the frame's own margin.
 */
const HOUSE_SPREAD = 40;

/** Pixels a prop's artwork overhangs its footprint frame on each side: crowns and eaves do. */
export function propSpread(prop: WorldProp): number {
  if (prop.kind === 'tree') return treeStature(treeStyleOf(prop)).spread;
  return prop.kind === 'storefront' ? HOUSE_SPREAD : 0;
}

/** The one allocation of a prop's sprite: painting, culling, indexing, occlusion and picking agree. */
export function propFrame(prop: WorldProp): Omit<Sprite, 'canvas'> {
  return spriteFrame(prop.width, prop.depth, Math.max(prop.height, 2.5), propSpread(prop));
}

/** That allocation in projected scene pixels. */
export function propBounds(prop: WorldProp): Rect {
  const at = project(prop),
    frame = propFrame(prop);
  return {
    x: at.x - frame.anchorX,
    y: at.y - frame.anchorY,
    width: frame.width,
    height: frame.height,
  };
}
