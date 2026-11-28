import type { TreePresentation, TreeSpecies, WorldProp } from './types';

/** Trunk footprint in tiles: one walkable-grid cell, whatever the crown above it. */
export const TREE_FOOTPRINT = 0.6;

/** Painted extent of one species at mature scale, in sprite pixels above and beside the trunk. */
const SILHOUETTES: Record<TreeSpecies, { tall: number; wide: number }> = {
  broadleaf: { tall: 172, wide: 80 },
  birch: { tall: 178, wide: 48 },
  conifer: { tall: 198, wide: 54 },
  flowering: { tall: 136, wide: 72 },
  willow: { tall: 164, wide: 84 },
  maple: { tall: 162, wide: 70 },
  poplar: { tall: 222, wide: 30 },
  pine: { tall: 176, wide: 82 },
};
const SCALES: Record<TreePresentation['maturity'], number> = { young: 0.6, mature: 1, grand: 1.3 };

export interface TreeStature {
  /** Uniform painting scale of the mature drawing. */
  scale: number;
  /** Authored prop height in tiles; it allocates the sprite above the trunk. */
  height: number;
  /** Pixels a crown may reach beyond the footprint's own sprite frame, on each side. */
  spread: number;
  /** Crown half-width and height in pixels, shared by the cast shade and the fade test. */
  wide: number;
  tall: number;
}

/** One finite stature per species and maturity: the sprite, its bounds and its shade agree. */
export function treeStature(tree: TreePresentation): TreeStature {
  const scale = SCALES[tree.maturity];
  const { tall, wide } = SILHOUETTES[tree.species];
  const frameHalf = TREE_FOOTPRINT * 32 + 20;
  return {
    scale,
    tall: tall * scale,
    wide: wide * scale,
    height: Math.max(2.5, Math.ceil(((tall * scale - 14) / 32) * 10) / 10),
    spread: Math.max(0, Math.ceil(wide * scale + 10 - frameHalf)),
  };
}

/** A tree is planted by its trunk centre; the crown never widens what blocks the way. */
export function plantTree(
  x: number,
  y: number,
  species: TreeSpecies,
  maturity: TreePresentation['maturity'] = 'mature',
  variant: TreePresentation['variant'] = 0,
  key?: string
): WorldProp {
  const tree: TreePresentation = { species, maturity, variant };
  const left = Math.round((x - TREE_FOOTPRINT / 2) * 100) / 100;
  const top = Math.round((y - TREE_FOOTPRINT / 2) * 100) / 100;
  return {
    id: `tree:${left}:${top}`,
    kind: 'tree',
    x: left,
    y: top,
    width: TREE_FOOTPRINT,
    depth: TREE_FOOTPRINT,
    height: treeStature(tree).height,
    tone: 'sage',
    blocking: true,
    tree,
    ...(key ? { key } : {}),
  };
}

/** A tree authored without metadata keeps a small crown that fits any legacy allocation. */
export function treeStyleOf(prop: WorldProp): TreePresentation {
  return (
    prop.tree ?? {
      species: prop.tone === 'clay' ? 'flowering' : 'broadleaf',
      maturity: 'young',
      variant: 0,
    }
  );
}
