import { associateTables, furnish, type Furnishing } from './house-authoring';
import { POND } from './house-layout';
import { GARDEN_TREES } from './garden-planting';
import { plantTree } from './tree-catalogue';
import type { Tone } from './types';

const POND_ID = `pond:${POND.x}:${POND.y}`;
const garden: Furnishing[] = [
  ['pond', POND.x, POND.y, POND.width, POND.height, 0.05, 'teal'],
  ['waterlily', 19.5, 69, 1, 0.8, 0.25, 'clay'],
  ['waterlily', 22, 71, 1, 0.8, 0.25, 'cream'],
  ['waterlily', 18.2, 70.6, 1, 0.8, 0.25, 'cream', 'frog-lily'],
  ['waterlily', 23.4, 68.2, 1, 0.8, 0.25, 'clay'],
  ['waterlily', 20.6, 72.4, 1, 0.8, 0.25, 'cream'],
  // A short boardwalk reaches the open water from the east bank; a boat is moored beyond it.
  ['pier', 22.6, 70.05, 3.5, 0.9, 0.08, 'clay', 'pond-pier', 1, undefined, POND_ID],
  ['rowboat', 17.5, 68.2, 1.7, 0.8, 0.3, 'teal', 'pond-boat', 1, undefined, POND_ID],
  ['table', 2, 51, 2, 1.5, 0.8, 'clay', 'terrace-table-c'],
  ['chair', 2.5, 49, 1, 1, 1.2, 'clay', 'terrace-chair-c-n', 1],
  ['chair', 2.5, 54, 1, 1, 1.2, 'clay', 'terrace-chair-c-s', 3],
  ['parasol', 5.3, 50, 3, 3, 3.9, 'teal'],
  ['bar', 10, 50, 7, 1.5, 1.3, 'clay'],
  ['table', 20, 51, 2, 1.5, 0.8, 'teal', 'terrace-table-a'],
  ['table', 26, 51, 2, 1.5, 0.8, 'teal', 'terrace-table-b'],
  ['chair', 20.5, 49, 1, 1, 1.2, 'teal', 'terrace-chair-a-n', 1],
  ['chair', 20.5, 54, 1, 1, 1.2, 'teal', 'terrace-chair-a-s', 3],
  ['chair', 26.5, 49, 1, 1, 1.2, 'teal', 'terrace-chair-b-n', 1],
  ['chair', 26.5, 54, 1, 1, 1.2, 'teal', 'terrace-chair-b-s', 3],
  ['parasol', 22.5, 49.5, 3, 3, 3.9, 'clay'],
  ['parasol', 35, 49.5, 3, 3, 3.9, 'amber'],
  ['lounger', 39, 50, 1, 3, 0.8, 'teal', 'sun-lounger-a', 1],
  ['lounger', 42, 50, 1, 3, 0.8, 'clay', 'sun-lounger-b', 1],
  ['herbarium', 7, 68, 3, 1.5, 2.3, 'sage', 'interests', 1, 'interests'],
  ['bench', 18, 76, 3, 1, 1.1, 'sage', 'pond-bench', 3],
  ['bench', 28, 68, 1, 3, 1.1, 'sage', 'pond-east', 2],
  // The garden seat looks south over the flower parterre and its birdbath.
  ['bench', 37, 61, 3, 1, 1.1, 'teal', 'garden-bench', 1],
  ['planter', 10, 54, 6, 1, 0.6, 'sage'],
  ['planter', 47, 54, 6, 1, 0.6, 'clay'],
  ['birdbath', 38, 67, 1, 1, 0.9, 'cream', 'garden-birdbath'],
  // The kitchen garden: someone to guard it, something to carry, something that spins.
  // In the open, between the beds and the walk: a tree in front of it would hide all it does.
  ['scarecrow', 14.3, 60.6, 0.6, 0.6, 2, 'clay', 'garden-scarecrow'],
  ['wheelbarrow', 4, 59.2, 1.2, 0.9, 0.6, 'sage'],
  // Beside the bed, clear of the willow's crown: the wheel is the whole point of it.
  ['pinwheel', 9.3, 59, 0.3, 0.3, 1.2, 'amber', 'garden-pinwheel'],
  ['beehive', 4.1, 64.1, 0.8, 0.8, 1.1, 'cream', 'hive-garden-a'],
  ['beehive', 4.1, 66.1, 0.8, 0.8, 1.1, 'cream', 'hive-garden-b'],
  // The orchard's hives on its west edge, by the lane: no crown stands in front of them.
  ['beehive', 87, 70, 0.8, 0.8, 1.1, 'cream', 'hive-orchard-a'],
  ['beehive', 87, 72, 0.8, 0.8, 1.1, 'cream', 'hive-orchard-b'],
  ['log', 8.2, 77.1, 1.6, 0.5, 0.36, 'sage'],
  // A plastic flamingo on the bank, three molehills on the best lawn, and the sign that forbids them.
  ['flamingo', 15.1, 70.3, 0.5, 0.3, 1.2, 'clay'],
  ['molehill', 35.5, 65.1, 0.7, 0.5, 0.3, 'clay', 'molehill-busy'],
  ['molehill', 36.6, 64.2, 0.7, 0.5, 0.3, 'clay'],
  ['molehill', 34.15, 66.3, 0.7, 0.5, 0.3, 'clay'],
  ['nomolesign', 35.0, 65.9, 0.4, 0.3, 1, 'clay'],
  ['log', 110.3, 77.4, 1.6, 0.5, 0.36, 'sage'],
];
for (const [x, y] of [
  [6, 58],
  [10, 58],
  [6, 61],
  [10, 61],
  [6, 74],
  [10, 74],
])
  garden.push(['vegetable', x, y, 2.5, 2, 1.2, 'sage']);

// Lanterns stand on the turf beside a route, a seat or a threshold; never on the way itself.
for (const [x, y] of [
  // The garden gate, where the walk leaves the terrace.
  [29.3, 55.3],
  [33.3, 55.3],
  // The far side of the walk, where a post hides nothing.
  [29.3, 61.3],
  [29.3, 67.3],
  // The crossing of the two walks.
  [29.3, 75.3],
  [33.3, 75.3],
  // The walk to the private studio and its door.
  [39.3, 75.3],
  [45.3, 75.3],
  [56.3, 76.3],
  [56.3, 79.3],
  // Stopping places.
  [21.3, 76.3],
  [13.3, 61.3],
  [40.3, 61.3],
  // The walk to the language quarter's gate, on the house's side of it.
  [61.3, 49.3],
  [63.3, 43.3],
  [63.3, 37.3],
  [63.3, 31.3],
  [63.3, 25.3],
  [63.3, 19.3],
  [63.3, 13.3],
])
  garden.push(['lamp', x, y, 0.4, 0.4, 2.2, 'amber']);
// Low lights mark the near edge of each walk, below the flowers.
for (const [x, y] of [
  [33.33, 59.85],
  [33.33, 63.75],
  [33.33, 71.65],
  [38.63, 79.33],
  [43.73, 79.33],
  [48.83, 79.33],
  [63.33, 55.33],
  [67.33, 55.33],
])
  garden.push([
    'pathlight',
    x,
    y,
    0.34,
    0.34,
    0.7,
    'amber',
    // The post the racing snail sets off from.
    x === 33.33 && y === 63.75 ? 'snail-post' : undefined,
  ]);
// Festoons run along the lawn's edge of the terrace and leave the garden gate open.
// Two spans of a run meet on ONE post: the second starts on the post the first ends on
// (a span is 11.6 long, its last post 0.1 thick), on either side of the gate.
for (const x of [2.2, 13.7, 36.7, 48.2])
  // One span carries a sock: somebody took it for a washing line.
  garden.push([
    'garland',
    x,
    55.35,
    11.6,
    0.3,
    2.8,
    'amber',
    x === 36.7 ? 'garland-laundry' : undefined,
  ]);

// Stone banks follow the natural stepped water edge, never a path through water.
for (const [dx, dy, width, depth, height] of [
  [2, -0.3, 0.9, 0.7, 0.55],
  [4, -0.4, 0.6, 0.5, 0.35],
  [6, -0.25, 0.8, 0.6, 0.45],
  [8, 1, 0.7, 0.55, 0.4],
  [9.5, 3, 0.9, 0.7, 0.6],
  [9, 5, 0.6, 0.5, 0.35],
  [7, 7.5, 0.8, 0.6, 0.45],
  [4, 7.8, 0.7, 0.55, 0.4],
  [1, 6, 0.9, 0.7, 0.55],
  [-0.3, 3, 0.7, 0.55, 0.4],
])
  garden.push(['rock', POND.x + dx, POND.y + dy, width, depth, height, 'cream']);
// Woodland boulders, each one off every route.
for (const [x, y] of [
  [-3.4, 24.6],
  [8.2, 2.2],
  [43.2, 2.4],
  [108.8, 70.2],
  [-2.6, 77.1],
])
  garden.push(['rock', x, y, 1.2, 1, 0.85, 'cream']);
for (const [dx, dy, key] of [
  [1, 1, 'reeds-dragonfly-a'],
  [8, 2],
  [2, 6],
  [6, 7, 'reeds-dragonfly-b'],
  [0.2, 4.2],
  [8.6, 5.8],
] as const)
  garden.push(['reeds', POND.x + dx, POND.y + dy, 0.8, 0.7, 1.1, 'sage', key]);

/** A drift of flowers: position, footprint, tone and, where visitors land, a stable key. */
type Drift = readonly [
  x: number,
  y: number,
  width: number,
  depth: number,
  tone: Tone,
  key?: string,
];
const drifts: Drift[] = [
  // The near border of the main walk, in a rhythm broken by its low lights.
  [33.15, 56.2, 0.9, 3.2, 'violet', 'border-walk-a'],
  [33.15, 60.5, 0.9, 2.8, 'cream', 'border-walk-b'],
  [33.15, 64.4, 0.9, 2.4, 'amber'],
  [33.15, 68.2, 0.9, 3, 'violet'],
  [33.15, 72.3, 0.9, 2.3, 'clay'],
  // The near border of the walk to the studio.
  [34.2, 79.15, 4, 0.9, 'clay'],
  [39.3, 79.15, 4, 0.9, 'cream'],
  [44.4, 79.15, 4, 0.9, 'violet'],
  [49.5, 79.15, 4, 0.9, 'amber'],
  // Daisies behind the far lanterns of the walk.
  [28.6, 59.2, 1.2, 1.4, 'sage'],
  [28.6, 65.6, 1.2, 1.2, 'sage'],
  // Banks of the pond: irises by the stones, a meadow drift to the south.
  [15, 67.5, 1, 1.2, 'amber'],
  [26.6, 67.2, 1.2, 1.4, 'teal'],
  [26.4, 72.6, 1.4, 1.2, 'amber'],
  [16.4, 74.4, 1.4, 1, 'teal'],
  [22.8, 75, 1.6, 1.2, 'cream', 'pond-drift-a'],
  [24.8, 75.6, 1.4, 1.2, 'sage', 'pond-drift-b'],
  // The kitchen garden and its hives.
  [5.3, 64.9, 1.6, 1.4, 'sage', 'hive-daisies'],
  [13.6, 58.4, 1.2, 1.6, 'amber'],
  [1.2, 59.2, 1.6, 1.6, 'cream'],
  // Under the terrace festoons.
  [3, 56, 3.2, 0.8, 'violet'],
  [6.6, 56, 3.2, 0.8, 'cream'],
  [10.2, 56, 3.2, 0.8, 'violet'],
  [15, 56, 3.2, 0.8, 'cream'],
  [18.6, 56, 3.2, 0.8, 'violet'],
  [22.2, 56, 3.2, 0.8, 'cream'],
  [36.9, 56, 3.2, 0.8, 'violet'],
  [40.5, 56, 3.2, 0.8, 'cream'],
  [44.1, 56, 3.2, 0.8, 'violet'],
  [49, 56, 3.2, 0.8, 'cream'],
  [52.6, 56, 3.2, 0.8, 'violet'],
  [56.2, 56, 3.2, 0.8, 'cream'],
  // The orchard floor and the meadow under the great oak.
  [91.4, 67.2, 2.4, 1.8, 'sage', 'orchard-daisies'],
  [95.4, 66.6, 2.4, 1.8, 'sage'],
  [93.4, 71.4, 2.4, 1.8, 'sage'],
  [97.2, 70.4, 2.4, 1.8, 'cream'],
  [100, 70, 2.4, 1.8, 'clay'],
  [102.5, 75.4, 2.4, 1.8, 'teal'],
  [109.5, 69.5, 2.4, 1.8, 'amber'],
  [97, 76, 2.4, 1.8, 'sage'],
  [94.4, 75.6, 2.4, 1.8, 'violet'],
  [110.4, 81, 2.4, 1.8, 'cream'],
  // Scattered accents in the woods and on the east lawn.
  [-1.6, 14, 1.4, 1.2, 'clay'],
  [20.4, 3, 1.4, 1.2, 'sage'],
  [47, 4.4, 1.4, 1.2, 'cream'],
  [61.8, 18, 1.4, 1.2, 'amber'],
  [62.6, 34.4, 1.4, 1.2, 'clay'],
  [64.6, 58.4, 1.6, 1.4, 'sage'],
  [60.4, 79.6, 1.4, 1.2, 'cream'],
];
// The parterre: eight beds in a ring around the birdbath, colours facing each other.
const PARTERRE = { x: 38.5, y: 67.5 };
(['clay', 'cream', 'violet', 'amber'] as const).forEach((tone, i) => {
  for (const turn of [i, i + 4]) {
    const angle = (turn * Math.PI) / 4;
    drifts.push([
      Math.round((PARTERRE.x + Math.cos(angle) * 2.6 - 0.6) * 100) / 100,
      Math.round((PARTERRE.y + Math.sin(angle) * 2.6 - 0.6) * 100) / 100,
      1.2,
      1.2,
      tone,
      'parterre-' + turn,
    ]);
  }
});
for (const [x, y, width, depth, tone, key] of drifts)
  garden.push(['flowers', x, y, width, depth, 0.5, tone, key]);

// Clipped box at the parterre's corners; flowering shrubs soften the walls that face the garden.
for (const [x, y, tone] of [
  [41, 70, 'sage'],
  [35.2, 70, 'sage'],
  [35.2, 64.2, 'sage'],
  [41, 64.2, 'sage'],
  [60.1, 8.1, 'violet'],
  [60.1, 11.1, 'sage'],
  [60.1, 14.1, 'cream'],
  [60.1, 19.1, 'clay'],
  [60.1, 22.1, 'sage'],
  [60.1, 25.1, 'teal'],
  [60.1, 30.1, 'violet'],
  [60.1, 33.1, 'sage'],
  [60.1, 38.1, 'clay'],
  [60.1, 41.1, 'cream'],
  [60.1, 44.1, 'sage'],
  [63.1, 64.1, 'teal'],
  [63.1, 67.1, 'cream'],
  [63.1, 70.1, 'violet'],
  [63.1, 73.1, 'sage'],
] as const)
  garden.push(['shrub', x, y, 0.8, 0.8, 1.1, tone]);

// Grasses, ferns and wild tufts gather where turf meets water, stone or a trunk.
for (const [x, y] of [
  [15.2, 71.2],
  [26.4, 71.4],
  [19, 74.6],
  [24.2, 65.2],
  [16.6, 65.3],
  [27.2, 69.6],
  [5.2, 79.3],
  [7.9, 80.2],
  [12.6, 81],
  [0.4, 80.4],
  [2.6, 76.4],
  [-3.4, 10.6],
  [-2.2, 26.2],
  [-3.6, 36.6],
  [-2.4, 47.2],
  [-3.2, 60.6],
  [-2.2, 72.6],
  [6, 2.4],
  [14.2, 2],
  [21.4, 4.2],
  [31.2, 1.8],
  [38.2, 4],
  [49.2, 4.4],
  [57.8, 4.2],
  [69.2, 5],
  [77, 4.6],
  [85.2, 4.6],
  [96.4, 68.4],
  [101.2, 72.6],
  [104.6, 68.2],
  [108.4, 77.6],
  [98.6, 79.2],
  [112.6, 66.4],
  [93.2, 82.6],
  [110.6, 74.2],
  [113.2, 77.4],
  [64.4, 66.6],
  [65.6, 76.4],
  [45.4, 68.6],
  [45.2, 71.6],
  [20.2, 62.2],
  [24.6, 63.2],
] as const)
  garden.push(['tallgrass', x, y, 0.8, 0.8, 1, 'sage']);
for (const [x, y] of [
  [10, 77.6],
  [2.4, 79.8],
  [109.4, 78.4],
  [86.2, 4.4],
  [-3.6, 29.4],
  [105.6, 70.6],
] as const)
  garden.push(['mushrooms', x, y, 0.8, 0.8, 0.3, 'clay']);

// A stepping-stone trail links the walk, the pond's north bank and the kitchen garden.
for (const [x, y] of [
  [29.1, 64.5],
  [27.9, 64.8],
  [26.7, 64.5],
  [25.5, 64.2],
  [24.3, 64.5],
  [23.1, 64.2],
  [21.9, 64.4],
  [20.7, 64.1],
  [19.5, 64.4],
  [18.3, 64.1],
  [17.1, 64.5],
  [15.9, 64.2],
  [14.7, 64.6],
  [13.6, 64.3],
  [33.7, 67.3],
  [34.8, 67.5],
] as const)
  garden.push(['steppingstone', x, y, 0.8, 0.6, 0.03, 'cream']);

export const HOUSE_GARDEN = associateTables(
  [
    ...furnish({ x: 0, y: 0 }, garden).map(prop =>
      prop.kind === 'lamp' ? { ...prop, blocking: true } : prop
    ),
    ...GARDEN_TREES.map(planting => plantTree(...planting)),
  ],
  {
    'terrace-table-a': ['terrace-chair-a-n', 'terrace-chair-a-s'],
    'terrace-table-b': ['terrace-chair-b-n', 'terrace-chair-b-s'],
    'terrace-table-c': ['terrace-chair-c-n', 'terrace-chair-c-s'],
  }
);
