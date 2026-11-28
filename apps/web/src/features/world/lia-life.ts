/**
 * LIA's own day in the world: authored haunts, a seeded choice and bounded pauses.
 * It calls no model, stores nothing and sends nothing: it decides where LIA goes, a few
 * stops ahead, and when it speaks. All it reads is what the scene already shows: the
 * hour, the sky and whether LIA is at work. What LIA says there is an authored line, or
 * one written for those stops (`lia-remarks.ts`). A local companion only.
 */
import { facingFromMotion, headingFromMotion } from './art/actor-direction';
import type { Atmosphere } from './atmosphere';
import { cosmeticPropTarget, type CosmeticActionId } from './cosmetic-interactions';
import { SITE_OFFSET_X } from './definition';
import type { LiaFeeling, LiaFeelingCue } from './lia-feelings';
import { BRUSHES } from './prop-antics';
import { findRoute, isWalkable } from './navigation';
import { compilePoseSlots, type PoseSlot } from './pose-slots';
import type { Simulation } from './simulation';
import type { Point, PropKind, WorldDefinition, WorldProp } from './types';
import { catAt, gnomeAt } from './world-life';

/** What the companion knows of the hour and the sky; never a private value. */
export interface Ambience {
  phase: Atmosphere['phase'];
  weather: Atmosphere['weather'];
  sunny: boolean;
}
export const NEUTRAL_AMBIENCE: Ambience = Object.freeze({
  phase: 'unknown',
  weather: 'neutral',
  sunny: false,
});

type Where =
  /** An authored object; `plays` names another kind nearby that LIA sets off instead. */
  | { key: string; plays?: PropKind }
  | { kind: PropKind; plays?: PropKind }
  /** A standing point in house coordinates, the way LIA looks from it, what it sets off. */
  | {
      at: readonly [x: number, y: number];
      look: readonly [x: number, y: number];
      plays?: PropKind;
    }
  | { roaming: 'cat' | 'gnome' };
interface Haunt {
  /** Stable identity; also names the lines LIA may say there. */
  id: string;
  where: Where;
  outdoors: boolean;
  /** Seconds LIA lingers, shortest and longest. */
  stay: readonly [number, number];
  /** How many authored lines belong to this place. */
  lines: number;
  /** Sets off the object's own decorative response on arrival. */
  play?: boolean;
  /** What crosses LIA's face when it gets there. */
  feels?: LiaFeeling;
  /**
   * LIA may rest there instead of standing: on a free seat of the authored furniture, or,
   * for a bare standing point, stretched out on the ground.
   */
  rest?: 'sit' | 'lie';
  when?: 'day' | 'night';
  weight?: number;
}

/** Every place LIA may decide to go. A place absent from a world is simply never chosen. */
export const LIA_HAUNTS: readonly Haunt[] = [
  {
    id: 'fountain',
    feels: 'glad',
    where: { kind: 'fountain' },
    outdoors: false,
    stay: [8, 14],
    lines: 2,
    play: true,
  },
  {
    id: 'board',
    feels: 'curious',
    where: { key: 'peers' },
    outdoors: false,
    stay: [6, 11],
    lines: 1,
  },
  {
    id: 'library',
    feels: 'curious',
    where: { key: 'books-1' },
    outdoors: false,
    stay: [9, 16],
    lines: 2,
  },
  {
    id: 'billiards',
    feels: 'cheeky',
    where: { kind: 'billiards' },
    outdoors: false,
    stay: [8, 14],
    lines: 2,
    play: true,
  },
  {
    id: 'arcade',
    feels: 'wonder',
    where: { key: 'arcade-tic-tac-toe' },
    outdoors: false,
    stay: [7, 12],
    lines: 2,
  },
  {
    id: 'jukebox',
    feels: 'music',
    where: { key: 'radio' },
    outdoors: false,
    stay: [7, 12],
    lines: 2,
  },
  {
    id: 'cafe',
    feels: 'glad',
    where: { at: [55.5, 41.5], look: [56.8, 41.5] },
    outdoors: false,
    stay: [8, 13],
    lines: 2,
  },
  {
    id: 'workshop',
    feels: 'curious',
    where: { kind: 'machine' },
    outdoors: false,
    stay: [8, 13],
    lines: 2,
    play: true,
  },
  {
    id: 'gym',
    feels: 'dizzy',
    where: { key: 'workout-1' },
    outdoors: false,
    stay: [7, 11],
    lines: 2,
  },
  {
    id: 'mirror',
    feels: 'cheeky',
    where: { at: [1.5, 14.5], look: [0.3, 14.5] },
    outdoors: false,
    stay: [6, 10],
    lines: 1,
  },
  {
    id: 'telescope',
    feels: 'wonder',
    where: { key: 'weather' },
    outdoors: false,
    stay: [10, 16],
    lines: 2,
    when: 'night',
  },
  {
    id: 'crystal',
    feels: 'wonder',
    where: { key: 'routines' },
    outdoors: false,
    stay: [7, 12],
    lines: 1,
  },
  {
    id: 'cat',
    feels: 'love',
    where: { roaming: 'cat' },
    outdoors: false,
    stay: [8, 13],
    lines: 2,
    play: true,
  },
  {
    id: 'restroom',
    where: { at: [30.5, 45.5], look: [29.5, 45.5] },
    outdoors: false,
    stay: [5, 8],
    lines: 1,
    weight: 0.5,
  },
  {
    id: 'archives',
    feels: 'dozing',
    where: { key: 'archive-1' },
    outdoors: false,
    stay: [7, 12],
    lines: 1,
  },
  {
    id: 'meeting',
    feels: 'dozing',
    where: { key: 'meeting-boss' },
    outdoors: false,
    stay: [6, 10],
    lines: 1,
  },
  {
    id: 'terrace',
    feels: 'glad',
    where: { at: [13.5, 52.5], look: [13.5, 51] },
    outdoors: true,
    stay: [8, 13],
    lines: 2,
  },
  {
    id: 'lounger',
    feels: 'dozing',
    where: { key: 'sun-lounger-a' },
    outdoors: true,
    stay: [9, 15],
    lines: 1,
    when: 'day',
    rest: 'lie',
  },
  {
    id: 'lantern',
    feels: 'curious',
    where: { at: [30.5, 56.5], look: [29.5, 55.5] },
    outdoors: true,
    stay: [6, 10],
    lines: 2,
    when: 'night',
  },
  {
    id: 'pier',
    feels: 'glad',
    where: { at: [23.5, 70.5], look: [20.5, 70], plays: 'pond' },
    outdoors: true,
    stay: [12, 20],
    lines: 3,
    weight: 1.6,
  },
  {
    id: 'pond',
    feels: 'glad',
    where: { key: 'pond-bench' },
    outdoors: true,
    stay: [9, 15],
    lines: 2,
    rest: 'sit',
  },
  {
    id: 'birdbath',
    feels: 'curious',
    play: true,
    where: { key: 'garden-birdbath' },
    outdoors: true,
    stay: [7, 12],
    lines: 1,
  },
  {
    id: 'flowers',
    feels: 'love',
    where: { key: 'parterre-2' },
    outdoors: true,
    stay: [8, 13],
    lines: 2,
  },
  {
    id: 'scarecrow',
    feels: 'cheeky',
    play: true,
    where: { key: 'garden-scarecrow' },
    outdoors: true,
    stay: [7, 12],
    lines: 2,
  },
  {
    id: 'hives',
    feels: 'startled',
    play: true,
    where: { key: 'hive-garden-a' },
    outdoors: true,
    stay: [6, 10],
    lines: 2,
    when: 'day',
  },
  {
    id: 'kitchen-garden',
    feels: 'curious',
    where: { at: [9.5, 63.5], look: [9.5, 62], plays: 'vegetable' },
    outdoors: true,
    stay: [8, 13],
    lines: 2,
  },
  {
    id: 'oak',
    feels: 'dizzy',
    play: true,
    where: { key: 'squirrel-oak' },
    outdoors: true,
    stay: [10, 16],
    lines: 2,
  },
  {
    id: 'orchard',
    feels: 'glad',
    where: { at: [96.5, 67.5], look: [96.5, 69.5] },
    outdoors: true,
    stay: [8, 13],
    lines: 1,
    when: 'day',
  },
  {
    id: 'stage',
    feels: 'wonder',
    where: { key: 'theatre-stage', plays: 'spotlight' },
    outdoors: false,
    stay: [9, 15],
    lines: 2,
  },
  {
    id: 'studio-door',
    where: { at: [54.5, 76.5], look: [54.5, 75] },
    outdoors: true,
    stay: [5, 8],
    lines: 1,
    weight: 0.5,
  },
  {
    id: 'edge',
    feels: 'dizzy',
    where: { at: [22.5, 83.4], look: [23.5, 84.4] },
    outdoors: true,
    stay: [8, 13],
    lines: 2,
    weight: 0.7,
  },
  {
    id: 'gnome',
    feels: 'curious',
    play: true,
    where: { roaming: 'gnome' },
    outdoors: true,
    stay: [6, 10],
    lines: 2,
    weight: 0.8,
  },
  // Places where LIA simply rests, when it feels like it.
  {
    id: 'garden-seat',
    feels: 'glad',
    where: { key: 'garden-bench' },
    outdoors: true,
    stay: [10, 18],
    lines: 1,
    rest: 'sit',
  },
  {
    id: 'hall-bench',
    feels: 'dozing',
    where: { key: 'hall-south' },
    outdoors: false,
    stay: [9, 16],
    lines: 1,
    rest: 'sit',
  },
  {
    id: 'sofa',
    feels: 'dozing',
    where: { key: 'media-sofa-n' },
    outdoors: false,
    stay: [10, 18],
    lines: 1,
    rest: 'sit',
  },
  {
    id: 'clouds',
    feels: 'glad',
    where: { at: [104.5, 62.5], look: [104.5, 61.5] },
    outdoors: true,
    stay: [14, 24],
    lines: 2,
    rest: 'lie',
    when: 'day',
  },
  {
    id: 'stars',
    feels: 'wonder',
    where: { at: [27.5, 75.5], look: [26.5, 74.5] },
    outdoors: true,
    stay: [16, 26],
    lines: 2,
    rest: 'lie',
    when: 'night',
  },
  // The little theatre: a seat in the house, and what the last company left in the wings.
  {
    id: 'theatre-seat',
    feels: 'wonder',
    where: { key: 'theatre-seats-left-front' },
    outdoors: false,
    stay: [12, 20],
    lines: 2,
    rest: 'sit',
  },
  {
    id: 'wings',
    feels: 'startled',
    play: true,
    where: { kind: 'proptrunk' },
    outdoors: false,
    stay: [7, 12],
    lines: 2,
  },
  // The garden's small jokes are worth a detour.
  {
    id: 'flamingo',
    feels: 'cheeky',
    play: true,
    where: { kind: 'flamingo' },
    outdoors: true,
    stay: [6, 11],
    lines: 2,
  },
  {
    id: 'moles',
    feels: 'cross',
    play: true,
    where: { kind: 'nomolesign' },
    outdoors: true,
    stay: [7, 12],
    lines: 2,
  },
  // The language quarter: a bench before the bandstand, the station's clock, the café's terrace.
  {
    id: 'bandstand',
    feels: 'glad',
    where: { key: 'quarter-bench-bandstand' },
    outdoors: true,
    stay: [12, 18],
    lines: 2,
    rest: 'sit',
    when: 'day',
  },
  {
    id: 'station',
    feels: 'wonder',
    where: { at: [70.2, 13.8], look: [72.5, 11.6] },
    outdoors: true,
    stay: [8, 13],
    lines: 2,
  },
  {
    id: 'bistro',
    feels: 'glad',
    where: { key: 'quarter-cafe-a-w' },
    outdoors: true,
    stay: [10, 16],
    lines: 2,
    rest: 'sit',
    when: 'day',
  },
];
/**
 * What LIA makes of its person's pranks, when one is played within its sight: which face,
 * and how many lines it has about it.
 */
export const LIA_REACTIONS = {
  bees: { feels: 'startled', lines: 2 },
  mole: { feels: 'glad', lines: 2 },
  gnome: { feels: 'glad', lines: 2 },
  flamingo: { feels: 'cheeky', lines: 1 },
  saucer: { feels: 'startled', lines: 2 },
  jack: { feels: 'startled', lines: 2 },
  tree: { feels: 'cheeky', lines: 2 },
  crow: { feels: 'glad', lines: 1 },
  limelight: { feels: 'wonder', lines: 2 },
  splash: { feels: 'cross', lines: 2 },
  disco: { feels: 'music', lines: 1 },
  carrot: { feels: 'glad', lines: 1 },
  meddling: { feels: 'curious', lines: 3 },
} as const satisfies Record<string, { feels: LiaFeeling; lines: number }>;
export type LiaReaction = keyof typeof LIA_REACTIONS;
/** Which of its reactions each response of the scene calls for; the others leave LIA cold. */
const REACTS_TO: Partial<Record<CosmeticActionId, LiaReaction>> = {
  hive: 'bees',
  mole: 'mole',
  gnome: 'gnome',
  flamingo: 'flamingo',
  saucer: 'saucer',
  trunk: 'jack',
  tree: 'tree',
  scarecrow: 'crow',
  spotlight: 'limelight',
  birdbath: 'splash',
  boat: 'splash',
  frog: 'splash',
  garland: 'disco',
  vegetable: 'carrot',
  pinwheel: 'meddling',
  nudge: 'meddling',
};
/** LIA notices what happens within this many tiles of it. */
export const LIA_NOTICES_WITHIN = 9;
/** How long a passing feeling stays on its face, in seconds. */
const FEELING_SECONDS = 5;
/** Lines that belong to a moment rather than a place. */
export const LIA_MOODS = {
  rain: 2,
  snow: 1,
  fog: 1,
  night: 2,
  morning: 2,
  evening: 1,
  greet: 3,
  busy: 2,
} as const;

export interface LiaLife {
  /** Seeded generator state: the same seed lives the same day. */
  seed: number;
  haunt: string | null;
  stage: 'idle' | 'going' | 'staying';
  /** Scene time at which the present pause ends. */
  until: number;
  /** Where LIA looks while it stays. */
  focus: Point | null;
  /** The seat or the patch of ground LIA means to rest on at its present haunt. */
  seat: PoseSlot | null;
  recent: string[];
  glance: number;
  spoke: number;
  greeted: number;
  wasBusy: boolean;
  /** One-shot intents for the presentation layer; it clears what it has served. */
  play: string | null;
  quip: string | null;
  feel: LiaFeelingCue | null;
  /** What LIA's eyes are on for a moment, when something happened beside it. */
  attention: { at: Point; until: number } | null;
  /** Scene time of the last tap it gave something on its way. */
  tapped: number;
  /** The stops LIA means to make next, nearest first: words can be written for them ahead. */
  plan: string[];
  /** The sky the plan was drawn under; a change of weather or of night draws it again. */
  planned: string;
  /** Stops a written line is ready for: LIA then speaks there, rather than at random. */
  scripted: ReadonlySet<string>;
}
/** How many stops ahead LIA knows where it is going. */
export const LIA_PLAN_AHEAD = 12;
const UNSCRIPTED: ReadonlySet<string> = new Set();
export function createLiaLife(seed: number): LiaLife {
  return {
    seed: seed >>> 0 || 1,
    haunt: null,
    stage: 'idle',
    until: 0.4,
    focus: null,
    seat: null,
    recent: [],
    glance: 0,
    spoke: -30,
    greeted: -120,
    wasBusy: false,
    play: null,
    quip: null,
    feel: null,
    attention: null,
    tapped: -TAP_EVERY,
    plan: [],
    planned: '',
    scripted: UNSCRIPTED,
  };
}
function random(life: LiaLife): number {
  let t = (life.seed = (life.seed + 0x6d2b79f5) >>> 0);
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
const night = (ambience: Ambience) => ambience.phase === 'night' || ambience.phase === 'evening';
const wet = (ambience: Ambience) => ambience.weather === 'rain' || ambience.weather === 'snow';

interface Place {
  haunt: Haunt;
  /** Centre of what LIA looks at. */
  focus: Point;
  stands: readonly Point[];
  /** Identifier of the decorative object LIA may set off. */
  play: string | null;
  /** Where LIA may rest there, if it chooses to and nobody has taken it. */
  seat: PoseSlot | null;
}
type Scene = Pick<Simulation, 'world' | 'navigation' | 'time' | 'player' | 'visitors'>;
const seats = new WeakMap<WorldDefinition, readonly PoseSlot[]>();
function seatsOf(world: WorldDefinition): readonly PoseSlot[] {
  let found = seats.get(world);
  if (!found) seats.set(world, (found = compilePoseSlots(world)));
  return found;
}
/** A seat belongs to whoever sits there: the person and the visitors always come first. */
function taken(sim: Pick<Simulation, 'player' | 'visitors'>, seat: PoseSlot): boolean {
  return (
    sim.player.pose?.id === seat.id || sim.visitors.some(visitor => visitor.pose?.id === seat.id)
  );
}
function freeSeat(sim: Scene, prop: WorldProp, kind: PoseSlot['kind']): PoseSlot | null {
  return (
    seatsOf(sim.world).find(
      seat =>
        seat.prop === prop.id &&
        seat.kind === kind &&
        !taken(sim, seat) &&
        isWalkable(sim.navigation, seat.approach)
    ) ?? null
  );
}
function beside(prop: WorldProp): Point[] {
  const middleX = Math.floor(prop.x + prop.width / 2) + 0.5,
    middleY = Math.floor(prop.y + prop.depth / 2) + 0.5;
  return [
    { x: middleX, y: Math.ceil(prop.y + prop.depth) + 0.5 },
    { x: Math.ceil(prop.x + prop.width) + 0.5, y: middleY },
    { x: middleX, y: Math.floor(prop.y) - 0.5 },
    { x: Math.floor(prop.x) - 0.5, y: middleY },
  ];
}
function around(point: Point): Point[] {
  const x = Math.floor(point.x) + 0.5,
    y = Math.floor(point.y) + 0.5;
  return [
    { x, y: y + 1 },
    { x: x + 1, y },
    { x: x - 1, y },
    { x, y: y - 1 },
  ];
}
type At = Extract<Where, { at: unknown }>;
type Roaming = Extract<Where, { roaming: unknown }>;
type Furnished = Exclude<Where, At | Roaming>;
/** The object of a kind that stands nearest a point: the one LIA can actually reach. */
function nearestOf(sim: Scene, kind: PropKind, to: Point): string | null {
  let best: WorldProp | null = null,
    reach = Infinity;
  for (const prop of sim.world.props) {
    if (prop.kind !== kind) continue;
    const far = distance({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 }, to);
    if (far < reach) [best, reach] = [prop, far];
  }
  return best?.id ?? null;
}
/** A standing point of the map; with a rest, a bare patch of ground LIA lies on. */
function placeAt(sim: Scene, haunt: Haunt, where: At): Place {
  const stand = { x: where.at[0] + SITE_OFFSET_X, y: where.at[1] };
  const played = where.plays;
  return {
    haunt,
    focus: { x: where.look[0] + SITE_OFFSET_X, y: where.look[1] },
    stands: [stand],
    play: played ? nearestOf(sim, played, stand) : null,
    seat: haunt.rest
      ? {
          id: 'lia:' + haunt.id,
          prop: '',
          kind: haunt.rest,
          position: stand,
          approach: stand,
          facing: 1,
          elevation: 0.04,
        }
      : null,
  };
}
/** Wherever the cat or the gnome is at this instant. */
function placeOfRoamer(sim: Scene, haunt: Haunt, where: Roaming): Place | null {
  const roamer =
    where.roaming === 'cat' ? catAt(sim.world, sim.time) : gnomeAt(sim.world, sim.time);
  if (!roamer) return null;
  const focus = { x: roamer.x + roamer.width / 2, y: roamer.y + roamer.depth / 2 };
  return { haunt, focus, stands: around(focus), play: haunt.play ? roamer.id : null, seat: null };
}
/** An authored object: LIA takes a free seat of it, or stands beside it. */
function placeOfProp(sim: Scene, haunt: Haunt, where: Furnished): Place | null {
  const prop = sim.world.props.find(item =>
    'key' in where ? item.key === where.key : item.kind === where.kind
  );
  if (!prop) return null;
  const seat = haunt.rest ? freeSeat(sim, prop, haunt.rest) : null;
  const focus = { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 };
  const played = where.plays ? nearestOf(sim, where.plays, focus) : haunt.play ? prop.id : null;
  return { haunt, focus, stands: seat ? [seat.approach] : beside(prop), play: played, seat };
}
/** Resolve a haunt in this world at this instant; null when the world does not hold it. */
export function locateHaunt(sim: Scene, haunt: Haunt): Place | null {
  const where = haunt.where;
  const place =
    'at' in where
      ? placeAt(sim, haunt, where)
      : 'roaming' in where
        ? placeOfRoamer(sim, haunt, where)
        : placeOfProp(sim, haunt, where);
  if (!place) return null;
  const stands = place.stands.filter(point => isWalkable(sim.navigation, point));
  return stands.length ? { ...place, stands } : null;
}
function appeal(haunt: Haunt, ambience: Ambience, from: Point, to: Point): number {
  let value = haunt.weight ?? 1;
  if (haunt.when === 'night') value *= night(ambience) ? 3 : 0.12;
  if (haunt.when === 'day' && night(ambience)) return 0;
  // Rain sends LIA indoors; a stroll under the stars stays possible, just rarer.
  if (haunt.outdoors) value *= wet(ambience) ? 0.06 : ambience.phase === 'night' ? 0.55 : 1.25;
  // Near places are likelier than far ones: a day reads as errands, not as ping-pong.
  return value / (1 + distance(from, to) / 12);
}
/** How far LIA reaches for something to fiddle with, in tiles. */
export const FIDGET_REACH = 2.4;
/** On how many of its glances it gives in, when something is within reach. */
const FIDGET_CHANCE = 0.3;
/** How close LIA passes to scenery to give it a tap on its way, in tiles. */
export const TAP_REACH = 0.95;
/** Seconds before it taps something again: a habit, not a compulsion. */
export const TAP_EVERY = 9;
interface Pokeable {
  id: string;
  at: Point;
  /** It already bends when anybody walks through it: a tap in passing would say it twice. */
  bends: boolean;
}
const pokeable = new WeakMap<WorldDefinition, readonly Pokeable[]>();
/** The plain scenery of a world that answers a poke: what LIA may fiddle with. */
function pokeableOf(world: WorldDefinition): readonly Pokeable[] {
  let found = pokeable.get(world);
  if (!found) {
    found = world.props
      .filter(prop => cosmeticPropTarget(prop)?.action === 'nudge')
      .map(prop => ({
        id: prop.id,
        at: { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 },
        bends: prop.kind in BRUSHES,
      }));
    pokeable.set(world, found);
  }
  return found;
}
/**
 * Whether this glance is one LIA fiddles on. A pure function of the instant, drawn from
 * no seed: LIA lives the same day, stop for stop, with or without scenery in reach.
 */
function fidgets(sim: Simulation): boolean {
  const share = Math.sin(sim.time * 12.9898 + sim.bip.position.x * 78.233) * 43758.5453;
  return share - Math.floor(share) < FIDGET_CHANCE;
}
/** Poke the nearest scenery within reach, looking at it; false when nothing is there. */
function fidget(sim: Simulation, life: LiaLife): boolean {
  let found: Pokeable | null = null,
    reach = FIDGET_REACH;
  for (const item of pokeableOf(sim.world)) {
    const far = distance(item.at, sim.bip.position);
    if (far < reach) [found, reach] = [item, far];
  }
  if (!found) return false;
  look(sim, found.at);
  life.play = found.id;
  life.feel = { feeling: 'cheeky', seconds: 2.5 };
  return true;
}
/**
 * On its way somewhere, LIA gives a tap to the scenery it passes within arm's reach: the
 * rock, the lamp post, the side table. Not more often than `TAP_EVERY`, and drawn from no
 * seed: its day is the same, tap or no tap.
 */
function tapInPassing(sim: Simulation, life: LiaLife): void {
  if (sim.time - life.tapped < TAP_EVERY) return;
  for (const item of pokeableOf(sim.world)) {
    if (item.bends || distance(item.at, sim.bip.position) > TAP_REACH) continue;
    life.play = item.id;
    life.tapped = sim.time;
    return;
  }
}
/** Leave a seat by the side it was reached from; standing is always possible. */
function standUp(sim: Simulation): void {
  const seat = sim.bip.pose;
  if (!seat) return;
  sim.bip.pose = null;
  if (isWalkable(sim.navigation, seat.approach)) sim.bip.position = { ...seat.approach };
}
/** Draw one stop from a point, leaving out what was just visited or is already planned. */
function draw(sim: Simulation, life: LiaLife, from: Point, avoid: readonly string[]): Place | null {
  const ambience = sim.ambience ?? NEUTRAL_AMBIENCE;
  const options = LIA_HAUNTS.filter(haunt => !avoid.includes(haunt.id)).flatMap(haunt => {
    const place = locateHaunt(sim, haunt);
    const weight = place ? appeal(haunt, ambience, from, place.focus) : 0;
    return place && weight > 0 ? [{ place, weight }] : [];
  });
  let pick = random(life) * options.reduce((sum, option) => sum + option.weight, 0);
  return (options.find(option => (pick -= option.weight) <= 0) ?? options.at(-1))?.place ?? null;
}
const placeOf = (sim: Simulation, id: string | undefined): Place | null => {
  const haunt = LIA_HAUNTS.find(item => item.id === id);
  return haunt ? locateHaunt(sim, haunt) : null;
};
/**
 * Keep the itinerary drawn ahead: each stop is chosen from the one before it, as a
 * departure would choose it. A change of weather or of night draws the day again.
 */
function replenish(sim: Simulation, life: LiaLife): void {
  const ambience = sim.ambience ?? NEUTRAL_AMBIENCE,
    sky = `${wet(ambience)}:${night(ambience)}`;
  if (life.planned !== sky) {
    life.plan = [];
    life.planned = sky;
  }
  let from = placeOf(sim, life.plan.at(-1))?.focus ?? sim.bip.position;
  while (life.plan.length < LIA_PLAN_AHEAD) {
    const place = draw(sim, life, from, [...life.recent, ...life.plan].slice(-7));
    if (!place) break;
    life.plan.push(place.haunt.id);
    from = place.focus;
  }
}
/** Whatever was on LIA's face belonged to where it was: it leaves with a plain one. */
const PLAIN: LiaFeelingCue = Object.freeze({ feeling: 'plain', seconds: 0 });
function depart(sim: Simulation, life: LiaLife): void {
  standUp(sim);
  life.seat = null;
  life.feel = PLAIN;
  replenish(sim, life);
  life.stage = 'idle';
  life.until = sim.time + 2;
  const next = life.plan.shift();
  if (!next) {
    life.recent = [];
    return;
  }
  // A stop that left the scene since it was planned is simply skipped.
  const place = placeOf(sim, next);
  if (!place) return;
  life.recent = [...life.recent, place.haunt.id].slice(-7);
  const stands = [...place.stands].sort(
    (a, b) => distance(a, sim.bip.position) - distance(b, sim.bip.position)
  );
  for (const stand of stands) {
    const route = findRoute(sim.navigation, sim.bip.position, stand);
    if (!route.length && distance(stand, sim.bip.position) > 0.3) continue;
    sim.bip.path = route;
    life.haunt = place.haunt.id;
    life.stage = 'going';
    life.focus = place.focus;
    life.play = null;
    // If it feels like it: now and then LIA would rather stay on its feet.
    life.seat = place.seat && random(life) < 0.85 ? place.seat : null;
    return;
  }
}
function look(sim: Simulation, at: Point): void {
  const direction = { x: at.x - sim.bip.position.x, y: at.y - sim.bip.position.y };
  if (Math.hypot(direction.x, direction.y) < 0.05) return;
  sim.bip.facing = facingFromMotion(direction);
  sim.bip.heading = headingFromMotion(direction, sim.bip.heading ?? sim.bip.facing * 2);
}
function say(sim: Simulation, life: LiaLife, group: string, lines: number, gap = 34): void {
  if (!lines || sim.time - life.spoke < gap) return;
  life.spoke = sim.time;
  life.quip = group + '.' + Math.floor(random(life) * lines);
}
function mood(ambience: Ambience): keyof typeof LIA_MOODS | null {
  if (ambience.weather === 'rain') return 'rain';
  if (ambience.weather === 'snow') return 'snow';
  if (ambience.weather === 'fog') return 'fog';
  if (ambience.phase === 'night') return 'night';
  if (ambience.phase === 'evening') return 'evening';
  return ambience.phase === 'dawn' || ambience.phase === 'morning' ? 'morning' : null;
}
function arrive(sim: Simulation, life: LiaLife): void {
  const haunt = LIA_HAUNTS.find(item => item.id === life.haunt);
  const place = haunt ? locateHaunt(sim, haunt) : null;
  if (!haunt || !place || !life.focus) {
    life.stage = 'idle';
    life.until = sim.time + 1.5;
    return;
  }
  const [shortest, longest] = haunt.stay;
  life.stage = 'staying';
  life.until = sim.time + shortest + random(life) * (longest - shortest);
  life.glance = sim.time + 3 + random(life) * 3;
  const seat = life.seat;
  if (seat && !taken(sim, seat)) {
    // The seat is still free: LIA settles in and lingers a little longer.
    sim.bip.pose = seat;
    sim.bip.position = { ...seat.position };
    sim.bip.facing = seat.facing;
    sim.bip.heading = seat.facing * 2;
    life.until += 6 + random(life) * 8;
  } else look(sim, life.focus);
  life.play = place.play;
  // A rest is felt for as long as it lasts; anything else crosses the face and goes.
  if (haunt.feels)
    life.feel = {
      feeling: haunt.feels,
      seconds: sim.bip.pose ? life.until - sim.time : FEELING_SECONDS,
    };
  const ambience = sim.ambience ?? NEUTRAL_AMBIENCE,
    moment = mood(ambience);
  // Mostly a word about the place; now and then about the hour or the sky instead.
  // When lines were written for its next stops, LIA speaks where they were written.
  if (moment && random(life) < 0.28) say(sim, life, 'moods.' + moment, LIA_MOODS[moment]);
  else if (life.scripted.size ? life.scripted.has(haunt.id) : random(life) < 0.72)
    say(sim, life, 'haunts.' + haunt.id, haunt.lines);
}
function stay(sim: Simulation, life: LiaLife): void {
  const seat = sim.bip.pose;
  if (seat && taken(sim, seat)) {
    // Someone wants this place: LIA gives it up at once and goes on with its day.
    standUp(sim);
    life.until = sim.time;
    return;
  }
  const near = distance(sim.player.position, sim.bip.position);
  if (near < 2.4 && sim.time - life.greeted > 150) {
    // Someone walks up: LIA turns to them if it stands, and may say so.
    life.greeted = sim.time;
    if (!seat) look(sim, sim.player.position);
    life.glance = sim.time + 3.5;
    if (!seat) life.feel = { feeling: 'glad', seconds: 3 };
    say(sim, life, 'moods.greet', LIA_MOODS.greet, 12);
    return;
  }
  // Seated or stretched out, LIA keeps its place and its bearing.
  if (seat || sim.time < life.glance || !life.focus) return;
  life.glance = sim.time + 3 + random(life) * 4;
  // A glance away, then back to what it came for.
  const away = random(life) < 0.35;
  if (!away) {
    // Back to what it came for; or, now and then, its hands are faster than its manners
    // and it pokes whatever stands within reach.
    if (!(fidgets(sim) && fidget(sim, life))) look(sim, life.focus);
  } else if (near < 7) look(sim, sim.player.position);
  else sim.bip.facing = ((sim.bip.facing + (random(life) < 0.5 ? 1 : 3)) % 4) as 0 | 1 | 2 | 3;
}

/** Advance LIA's own life by one simulation step. Following and held approaches bypass it. */
export function stepLiaLife(sim: Simulation): void {
  const life = sim.life;
  if (sim.bipBusy) {
    // Real work for its person comes first: LIA stops where it stands and thinks.
    if (!life.wasBusy) {
      sim.bip.path = [];
      life.stage = 'idle';
      say(sim, life, 'moods.busy', LIA_MOODS.busy, 20);
    }
    life.wasBusy = true;
    life.until = sim.time + 1.5;
    return;
  }
  life.wasBusy = false;
  if (life.stage === 'going') {
    if (!sim.bip.path.length) arrive(sim, life);
    else tapInPassing(sim, life);
    return;
  }
  if (life.stage === 'staying' && sim.time < life.until) {
    stay(sim, life);
    return;
  }
  if (sim.time >= life.until) depart(sim, life);
}
/**
 * Following or a held conversation interrupts the day: LIA gets up, and its day resumes
 * afterwards from where it stands.
 */
export function interruptLiaLife(sim: Simulation): void {
  const life = sim.life;
  standUp(sim);
  if (life.stage === 'idle' && !life.haunt) return;
  life.stage = 'idle';
  life.haunt = null;
  life.focus = null;
  life.seat = null;
  life.play = null;
  life.feel = PLAIN;
  life.until = sim.time + 0.8;
}
/**
 * Something was just set off by the person within LIA's sight: its eyes go there, a
 * feeling crosses its face and, now and then, it has a word to say about it. Standing idle
 * it turns to look; seated, walking or called, only its eyes move. Busy, it sees nothing.
 */
export function noticeLia(sim: Simulation, action: CosmeticActionId, at: Point): void {
  const reaction = REACTS_TO[action];
  const life = sim.life;
  if (!reaction || sim.bipBusy || distance(at, sim.bip.position) > LIA_NOTICES_WITHIN) return;
  const { feels, lines } = LIA_REACTIONS[reaction];
  life.attention = { at: { ...at }, until: sim.time + 3 };
  life.feel = { feeling: feels, seconds: 3.5 };
  if (life.stage === 'staying' && !sim.bip.pose) {
    look(sim, at);
    life.glance = sim.time + 3.2;
  }
  say(sim, life, 'reactions.' + reaction, lines, 22);
}
