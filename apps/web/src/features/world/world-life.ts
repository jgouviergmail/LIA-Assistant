/** Bounded cosmetic life; never participates in collisions, presence or private data. */
import type { Atmosphere } from './atmosphere';
import type { Quality, WorldDefinition, WorldProp } from './types';
import type { CosmeticTarget } from './cosmetic-interactions';
export interface AmbientAgent extends CosmeticTarget {
  readonly index: number;
  readonly pose: 'rest' | 'travel';
}
type Anchor = { x: number; y: number; elevation: number };
type Journey = readonly [Anchor, Anchor];
const GARDEN_BENCHES = ['pond-bench', 'pond-east', 'garden-bench'] as const;
/** Authored drifts a butterfly travels between, by their stable keys. */
const FLOWER_PAIRS = [
  ['parterre-0', 'parterre-1'],
  ['parterre-4', 'parterre-5'],
  ['border-walk-a', 'border-walk-b'],
  ['pond-drift-a', 'pond-drift-b'],
] as const;
/**
 * Where the garden gnome may stand, in house coordinates. It is never seen moving,
 * and it is always found in the open: beside a walk, a seat or something it seems
 * to be busy with, never behind a crown (a test holds every station clear of the
 * trees that stand in front of it). Now and then it tours the language quarter.
 */
const GNOME_SPOTS = [
  // On the lawn where the garden walk leaves the terrace: the first thing one meets.
  [29.2, 58.3],
  // On the bank beside the pier, facing the water like an angler without a rod.
  [26.4, 73.2],
  // In front of the birdbath, waiting for the birds to finish.
  [37.6, 69.2],
  // By the garden bench, as if it had just got up.
  [36.4, 62.6],
  // Next to the wheelbarrow it certainly did not push.
  [5.9, 61.3],
  // Beside the bench by the pond.
  [17.2, 76.4],
  // In front of the hives, supervising.
  [5.6, 65.2],
  // On the verge of the south walk, on the way to the house.
  [44.4, 75.4],
  // Under the station's clock, waiting for a train nobody has announced.
  [75.4, 13.6],
  // Before the pub's bench: its most loyal customer, who never orders.
  [80.4, 30],
  // Beside the tourist office, studying the timetable of a bus that does not exist.
  [94.6, 38.2],
  // At the foot of the bandstand, following the chess game as if it were a concert.
  [77.4, 50.2],
  // At the café's terrace, waiting to be served since spring.
  [98.6, 44.4],
] as const;
/** How many places the gnome visits; prime to its stride, so it reaches every one in turn. */
export const GNOME_STATIONS = GNOME_SPOTS.length;
export const GNOME_SECONDS = 75;
const journeys = new WeakMap<WorldDefinition, { birds: Journey[]; butterflies: Journey[] }>();
function gardenJourneys(world: WorldDefinition): { birds: Journey[]; butterflies: Journey[] } {
  const cached = journeys.get(world);
  if (cached) return cached;
  const byKey = new Map(world.props.filter(prop => prop.key).map(prop => [prop.key, prop]));
  const birds: Journey[] = GARDEN_BENCHES.flatMap(key => {
    const bench = byKey.get(key);
    if (!bench) return [];
    const alongX = bench.width > bench.depth;
    return [
      [0.35, 0.65].map(part => ({
        x: bench.x + bench.width * (alongX ? part : 0.5),
        y: bench.y + bench.depth * (alongX ? 0.5 : part),
        elevation: 0.62,
      })) as [Anchor, Anchor],
    ];
  });
  // The scarecrow frightens nobody: one bird hops between its arm and its hat.
  const scarecrow = byKey.get('garden-scarecrow');
  if (scarecrow)
    birds.push([
      { x: scarecrow.x - 0.1, y: scarecrow.y + 0.3, elevation: 1.3 },
      { x: scarecrow.x + 0.3, y: scarecrow.y + 0.3, elevation: 1.86 },
    ]);
  const bath = byKey.get('garden-birdbath');
  if (bath)
    birds.push([
      { x: bath.x + 0.2, y: bath.y + 0.5, elevation: 0.9 },
      { x: bath.x + 0.8, y: bath.y + 0.5, elevation: 0.9 },
    ]);
  const butterflies: Journey[] = FLOWER_PAIRS.flatMap(([first, second]) => {
    const a = byKey.get(first),
      b = byKey.get(second);
    if (!a || !b) return [];
    const point = (flower: WorldProp): Anchor => ({
      x: flower.x + flower.width / 2,
      y: flower.y + flower.depth / 2,
      elevation: flower.height,
    });
    return [[point(a), point(b)]];
  });
  const result = { birds, butterflies };
  journeys.set(world, result);
  return result;
}
/** Smooth wing-opening envelope, shared by both kinds of visitor. */
export function ambientWingAmount(time: number, index: number): number {
  const cycle = (((time + index * 11) % 64) + 64) % 64;
  const edge = (start: number, end: number) => Math.max(0, Math.min(1, cycle - start, end - cycle));
  const t = Math.max(edge(18, 26), edge(44, 52));
  return t * t * (3 - 2 * t);
}
/** Weights for three cached cat sprites, continuous across every change of pose. */
export function catPoseBlendAt(time: number): { rest: number; stretch: number; walk: number } {
  const phase = ((time % 28) + 28) % 28;
  const smooth = (t: number) => {
    const x = Math.max(0, Math.min(1, t));
    return x * x * (3 - 2 * x);
  };
  if (phase < 6) return { rest: 1, stretch: 0, walk: 0 };
  if (phase < 8) {
    const v = smooth((phase - 6) / 2);
    return { rest: 1 - v, stretch: v, walk: 0 };
  }
  if (phase < 9) return { rest: 0, stretch: 1, walk: 0 };
  if (phase < 11) {
    const v = smooth((phase - 9) / 2);
    return { rest: 0, stretch: 1 - v, walk: v };
  }
  if (phase < 19) return { rest: 0, stretch: 0, walk: 1 };
  if (phase < 21) {
    const v = smooth((phase - 19) / 2);
    return { rest: v, stretch: 0, walk: 1 - v };
  }
  return { rest: 1, stretch: 0, walk: 0 };
}
/** Shared paint/pick positions. These targets never enter authored collision geometry. */
export function ambientLifeAt(
  world: WorldDefinition,
  atmosphere: Atmosphere,
  time: number,
  quality: Quality,
  reduced: boolean
): readonly AmbientAgent[] {
  if (!Number.isFinite(time)) return [];
  const budget = lifeBudget(atmosphere, quality, reduced);
  if (!budget.birds && !budget.butterflies) return [];
  const anchors = gardenJourneys(world);
  const agent = (action: 'bird' | 'butterfly', index: number, [a, b]: Journey): AmbientAgent => {
    const cycle = (((time + index * 11) % 64) + 64) % 64;
    const travel = (cycle >= 18 && cycle < 26) || (cycle >= 44 && cycle < 52);
    const t =
      cycle < 18
        ? 0
        : cycle < 26
          ? (cycle - 18) / 8
          : cycle < 44
            ? 1
            : cycle < 52
              ? (52 - cycle) / 8
              : 0;
    const progress = t * t * (3 - 2 * t);
    const arc = Math.sin(Math.PI * progress);
    return {
      id: `ambient-${action}-${index}`,
      action,
      index,
      pose: travel ? 'travel' : 'rest',
      point: { x: a.x + (b.x - a.x) * progress, y: a.y + (b.y - a.y) * progress },
      elevation:
        a.elevation +
        (b.elevation - a.elevation) * progress +
        arc * (action === 'bird' ? 1.1 : 0.45),
    };
  };
  return [
    ...anchors.birds.slice(0, budget.birds).map((path, index) => agent('bird', index, path)),
    ...anchors.butterflies
      .slice(0, budget.butterflies)
      .map((path, index) => agent('butterfly', index, path)),
  ];
}
export function lifeBudget(
  a: Atmosphere,
  q: Quality,
  reduced: boolean
): { birds: number; butterflies: number } {
  if (reduced || !['morning', 'noon', 'afternoon'].includes(a.phase))
    return { birds: 0, butterflies: 0 };
  return { birds: q === 'low' ? 1 : 5, butterflies: a.sunny ? (q === 'low' ? 1 : 4) : 0 };
}
/** The gnome's present station: a pure function of the clock, shared by LIA and the scene. */
export function gnomeStation(time: number): number {
  if (!Number.isFinite(time)) return 0;
  // A fixed stride visits every station before it repeats, in no obvious order.
  return (Math.floor(Math.max(0, time) / GNOME_SECONDS) * 3) % GNOME_SPOTS.length;
}
export function gnomeAt(
  world: WorldDefinition,
  time: number,
  station = gnomeStation(time)
): WorldProp | null {
  const garden = world.zones.find(zone => zone.id === 'garden');
  if (!garden) return null;
  const [x, y] = GNOME_SPOTS[station % GNOME_SPOTS.length];
  // House coordinates follow the site margin the garden itself was authored with.
  const offset = garden.x - 5;
  return {
    id: 'ambient-gnome',
    kind: 'gnome',
    x: x + offset - 0.2,
    y: y - 0.2,
    width: 0.4,
    depth: 0.4,
    height: 0.85,
    tone: 'clay',
    blocking: false,
  };
}
export function catAt(world: WorldDefinition, time: number): WorldProp | null {
  const room = world.zones.find(z => z.id === 'divination');
  if (!room || !Number.isFinite(time)) return null;
  const points = [
    { x: 2.5, y: 4.5 },
    { x: 5.5, y: 4.5 },
    { x: 5.5, y: 9.5 },
    { x: 2.5, y: 9.5 },
  ];
  const clock = Math.max(0, time) % 112;
  const leg = Math.floor(clock / 28),
    legTime = clock % 28;
  const raw = Math.min(1, Math.max(0, (legTime - 10) / 10));
  const t = raw * raw * (3 - 2 * raw);
  const a = points[leg],
    b = points[(leg + 1) % 4];
  const facing = ((legTime >= 26 ? leg + 1 : leg) % 4) as 0 | 1 | 2 | 3;
  const width = facing % 2 === 0 ? 0.8 : 0.45,
    depth = facing % 2 === 0 ? 0.45 : 0.8;
  const weights = catPoseBlendAt(time);
  const height =
    weights.rest >= weights.stretch && weights.rest >= weights.walk
      ? 0.45
      : weights.stretch >= weights.walk
        ? 0.6
        : 0.75;
  return {
    id: 'ambient-cat',
    kind: 'cat',
    x: room.x + a.x + (b.x - a.x) * t - width / 2,
    y: room.y + a.y + (b.y - a.y) * t - depth / 2,
    width,
    depth,
    height,
    tone: 'violet',
    facing,
    blocking: false,
  };
}

/** At most two finite poses define one interpolated mesh at a shared center. */
export function catRenderLayers(
  cat: WorldProp,
  time: number
): { prop: WorldProp; alpha: number }[] {
  const phase = ((time % 28) + 28) % 28;
  const leg = Math.floor((((time % 112) + 112) % 112) / 28);
  const expectedFacing = (leg + (phase >= 26 ? 1 : 0)) % 4;
  const turnOffset = ((cat.facing ?? expectedFacing) - expectedFacing + 4) % 4;
  const oriented = (facing: number): 0 | 1 | 2 | 3 => ((facing + turnOffset) % 4) as 0 | 1 | 2 | 3;
  const center = { x: cat.x + cat.width / 2, y: cat.y + cat.depth / 2 };
  const variant = (facing: 0 | 1 | 2 | 3, height: number): WorldProp => {
    const width = facing % 2 === 0 ? 0.8 : 0.45,
      depth = facing % 2 === 0 ? 0.45 : 0.8;
    return {
      ...cat,
      facing,
      height,
      width,
      depth,
      x: center.x - width / 2,
      y: center.y - depth / 2,
    };
  };
  if (phase >= 24) {
    const t = (phase - 24) / 4,
      blend = t * t * (3 - 2 * t);
    return [
      { prop: variant(oriented(leg), 0.45), alpha: 1 - blend },
      { prop: variant(oriented(leg + 1), 0.45), alpha: blend },
    ].filter(layer => layer.alpha > 0);
  }
  const weights = catPoseBlendAt(time);
  const facing = oriented(leg);
  return [
    { height: 0.45, alpha: weights.rest },
    { height: 0.6, alpha: weights.stretch },
    { height: 0.75, alpha: weights.walk },
  ]
    .filter(layer => layer.alpha > 0)
    .map(layer => ({ prop: variant(facing, layer.height), alpha: layer.alpha }));
}
