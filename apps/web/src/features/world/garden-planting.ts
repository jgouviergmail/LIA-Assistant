import type { TreePresentation, TreeSpecies } from './types';

/** A trunk centre in house coordinates, with its explicit presentation. */
export type TreePlanting = readonly [
  x: number,
  y: number,
  species: TreeSpecies,
  maturity: TreePresentation['maturity'],
  variant: TreePresentation['variant'],
  /** Stable identity of a tree that hosts a small life. */
  key?: string,
];

/**
 * Tall crowns stand behind what a person looks at: north and west of the routes, the
 * seats and the water. Their near sides keep low planting, so nothing useful hides.
 */
const NORTH_WOOD: readonly TreePlanting[] = [
  [-4.5, 1.5, 'conifer', 'grand', 0],
  [-2.5, 2.5, 'conifer', 'mature', 1],
  [-4.5, 4.5, 'broadleaf', 'mature', 0],
  [-0.5, 1.5, 'birch', 'mature', 0],
  [1.5, 3.5, 'birch', 'young', 1],
  [4.5, 1.5, 'broadleaf', 'grand', 1],
  [7.5, 3.5, 'maple', 'mature', 0],
  [10.5, 1.5, 'conifer', 'mature', 0],
  [12.5, 2.5, 'conifer', 'young', 1],
  [15.5, 3.5, 'birch', 'mature', 1],
  [16.5, 1.5, 'birch', 'mature', 0],
  [18.5, 4.5, 'flowering', 'young', 0],
  // Three poplars mark the middle of the house like a quiet colonnade.
  [23.5, 1.5, 'poplar', 'mature', 0],
  [25.5, 1.5, 'poplar', 'mature', 1],
  [27.5, 1.5, 'poplar', 'mature', 0],
  [29.5, 3.5, 'broadleaf', 'mature', 0],
  [32.5, 2.5, 'maple', 'mature', 1],
  [35.5, 4.5, 'birch', 'young', 0],
  [36.5, 1.5, 'conifer', 'grand', 1],
  [39.5, 2.5, 'conifer', 'mature', 0],
  [41.5, 4.5, 'flowering', 'mature', 1],
  [45.5, 1.5, 'broadleaf', 'mature', 1],
  [47.5, 3.5, 'broadleaf', 'young', 0],
  [50.5, 2.5, 'birch', 'mature', 0],
  [52.5, 1.5, 'birch', 'mature', 1],
  [53.5, 4.5, 'maple', 'young', 1],
  [56.5, 2.5, 'pine', 'mature', 0],
  [59.5, 1.5, 'pine', 'grand', 1],
  [62.5, 3.5, 'conifer', 'mature', 1],
  [64.5, 1.5, 'conifer', 'mature', 0],
  [67.5, 3.5, 'maple', 'mature', 1],
  [70.5, 1.5, 'conifer', 'grand', 0],
  [73.5, 3.5, 'birch', 'mature', 0],
  [75.5, 1.5, 'birch', 'mature', 1],
  [78.5, 3.5, 'broadleaf', 'mature', 0],
  [81.5, 1.5, 'conifer', 'mature', 1],
  [83.5, 3.5, 'conifer', 'young', 0],
  [86.5, 2.5, 'broadleaf', 'grand', 1],
  [90.5, 4.5, 'maple', 'mature', 0],
];
const WEST_WOOD: readonly TreePlanting[] = [
  [-3.5, 8.5, 'birch', 'mature', 1],
  [-1.5, 10.5, 'birch', 'young', 0],
  [-4.5, 12.5, 'broadleaf', 'mature', 0],
  [-2.5, 15.5, 'maple', 'mature', 1],
  [-4.5, 18.5, 'conifer', 'mature', 0],
  [-3.5, 20.5, 'conifer', 'young', 1],
  [-1.5, 22.5, 'flowering', 'mature', 0],
  [-4.5, 27.5, 'broadleaf', 'grand', 0],
  [-2.5, 30.5, 'birch', 'mature', 0],
  [-1.5, 32.5, 'birch', 'young', 1],
  [-4.5, 34.5, 'maple', 'mature', 0],
  [-3.5, 38.5, 'pine', 'mature', 1],
  [-1.5, 41.5, 'flowering', 'young', 1],
  [-4.5, 43.5, 'conifer', 'mature', 1],
  [-2.5, 45.5, 'conifer', 'mature', 0],
  [-4.5, 48.5, 'broadleaf', 'mature', 1],
  [-2.5, 50.5, 'maple', 'mature', 0],
  [-4.5, 53.5, 'birch', 'mature', 1],
  [-1.5, 54.5, 'flowering', 'young', 0],
  [-3.5, 58.5, 'broadleaf', 'mature', 0],
  [-4.5, 62.5, 'conifer', 'mature', 0],
  [-2.5, 66.5, 'birch', 'mature', 1],
  [-4.5, 69.5, 'maple', 'grand', 0],
  [-1.5, 71.5, 'birch', 'young', 0],
  [-3.5, 74.5, 'conifer', 'mature', 1],
];
/** Cherry trees beside the vegetable beds, then the willow leaning over the water. */
const KITCHEN_AND_POND: readonly TreePlanting[] = [
  [2.5, 57.5, 'flowering', 'mature', 0],
  [2.5, 61.5, 'flowering', 'mature', 1],
  [2.5, 65.5, 'flowering', 'young', 0],
  [14.5, 66.5, 'willow', 'grand', 0],
  [26.5, 62.5, 'birch', 'mature', 0],
  [27.5, 60.5, 'birch', 'young', 1],
  // The grove behind the pond bench: one veteran and its younger company.
  [-4.5, 78.5, 'broadleaf', 'mature', 1],
  [-1.5, 80.5, 'pine', 'mature', 0],
  [-3.5, 82.5, 'conifer', 'young', 0],
  [1.5, 78.5, 'broadleaf', 'grand', 0, 'squirrel-grove'],
  [3.5, 77.5, 'birch', 'mature', 0],
  [4.5, 80.5, 'maple', 'mature', 1],
  [6.5, 78.5, 'birch', 'young', 1],
  [7.5, 81.5, 'conifer', 'mature', 0],
  [9.5, 79.5, 'flowering', 'young', 1],
  [11.5, 82.5, 'broadleaf', 'mature', 1],
  [0.5, 82.5, 'conifer', 'mature', 1],
  [15.5, 82.5, 'birch', 'mature', 1],
];
/** The terrace looks into the garden through small flowering crowns, never a wall of trunks. */
const GARDEN_HEART: readonly TreePlanting[] = [
  [15.5, 59.5, 'flowering', 'mature', 0],
  [18.5, 60.5, 'birch', 'mature', 1],
  [20.5, 58.5, 'birch', 'young', 0],
  [23.5, 61.5, 'maple', 'mature', 0],
  [26.5, 59.5, 'flowering', 'young', 1],
  // Behind the walk: a rhythm of young maples on the far side only.
  [28.5, 57.5, 'maple', 'young', 0],
  [28.5, 72.5, 'maple', 'young', 1],
  // Woodland edge against the private studio.
  [43.5, 63.5, 'conifer', 'mature', 0],
  [44.5, 66.5, 'broadleaf', 'mature', 1],
  [43.5, 70.5, 'birch', 'mature', 0],
  [44.5, 73.5, 'maple', 'young', 0],
  [36.5, 57.5, 'flowering', 'young', 0],
  [42.5, 58.5, 'flowering', 'young', 1],
  // The front edge stays low and open.
  [28.5, 82.5, 'maple', 'mature', 0],
  [33.5, 81.5, 'birch', 'young', 0],
  [36.5, 82.5, 'birch', 'mature', 1],
  [40.5, 81.5, 'flowering', 'mature', 0],
  [46.5, 82.5, 'maple', 'young', 1],
  [51.5, 81.5, 'flowering', 'young', 0],
];
/**
 * East of the house: a maple by the quarter's gate and a birch by the walk to it; south-east of
 * the town, the meadow: an orchard, one great oak, a birch stand and pines on the far rim.
 */
const EAST_LAWN: readonly TreePlanting[] = [
  [62.5, 25.5, 'maple', 'young', 0],
  [63.5, 38.5, 'birch', 'young', 0],
  [90.5, 65.5, 'flowering', 'mature', 0],
  [94.5, 64.5, 'flowering', 'mature', 1],
  [98.5, 65.5, 'flowering', 'young', 0],
  [92.5, 69.5, 'flowering', 'mature', 1],
  [96.5, 69.5, 'flowering', 'mature', 0],
  [100.5, 68.5, 'flowering', 'mature', 1],
  [90.5, 73.5, 'flowering', 'young', 1],
  [94.5, 73.5, 'flowering', 'mature', 0],
  [98.5, 72.5, 'flowering', 'mature', 1],
  [106.5, 72.5, 'broadleaf', 'grand', 0, 'squirrel-oak'],
  [120.5, 64.5, 'pine', 'mature', 0],
  [119.5, 69.5, 'pine', 'grand', 0],
  [120.5, 82.5, 'pine', 'mature', 1],
  [111.5, 76.5, 'birch', 'mature', 0],
  [113.5, 74.5, 'birch', 'mature', 1],
  [114.5, 78.5, 'birch', 'mature', 0],
  [116.5, 76.5, 'birch', 'young', 1],
  [112.5, 79.5, 'birch', 'young', 0],
  [118.5, 81.5, 'conifer', 'mature', 0],
  // South-east clearing, between the private studio and the theatre.
  [66.5, 59.5, 'broadleaf', 'mature', 0],
  [65.5, 63.5, 'flowering', 'mature', 1],
  [65.5, 72.5, 'birch', 'young', 0],
  [66.5, 80.5, 'broadleaf', 'mature', 0],
  [62.5, 82.5, 'birch', 'mature', 0],
  [58.5, 81.5, 'birch', 'young', 1],
];

export const GARDEN_TREES: readonly TreePlanting[] = [
  ...NORTH_WOOD,
  ...WEST_WOOD,
  ...KITCHEN_AND_POND,
  ...GARDEN_HEART,
  ...EAST_LAWN,
];
