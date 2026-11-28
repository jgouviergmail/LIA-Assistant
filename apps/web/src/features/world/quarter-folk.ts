/**
 * The people of the language quarter (ADR-396): a keeper about every venue's door and eight
 * residents about the Grand-Place. Presentation only, like LIA's own day (`lia-life.ts`): they
 * call nothing, store nothing and send nothing; nobody else sees them, they stand in nobody's way
 * and give up their seat to whoever sits there. Each lives by a clock of its own, which stops
 * while it attends to the person who came near.
 *
 * Here a character is an identity (the server's cast id), a look, a place and what its hands do.
 * What it is called and what it says come from the cast the server publishes in the language the
 * quarter speaks (`GET /language/quarter`); the runtime puts them in its bubble.
 */
import type { ResidentId, VenueId } from '@/types/language';
import type { PracticeLanguage } from '@/types/training';
import { facingFromMotion, headingFromMotion, type Facing } from './art/actor-direction';
import type { AvatarAppearance } from './avatar-catalogue';
import type { PersonInteraction } from './decor-presentation';
import {
  BANDSTAND_FLOOR,
  CHESS_PLAYER_SEAT,
  QUARTER_STOREFRONTS,
  frontOf,
  isQuarterProp,
  quarterVenues,
} from './language-quarter';
import { MOVEMENT } from './movement';
import { findRoute, fits, isWalkable, nearbyWalkable, type Navigation } from './navigation';
import { compilePoseSlots, type PoseSlot } from './pose-slots';
import type { Simulation } from './simulation';
import type { Actor, Point, WorldDefinition } from './types';

/** A character of the quarter, under the id the server's cast gives it. */
export type FolkId = `keeper.${VenueId}` | `resident.${ResidentId}`;
/** What a character wears or carries, drawn with its body (`art/quarter-folk.ts`). */
export type FolkKit =
  | 'none'
  | 'apron'
  | 'guitar'
  | 'brush'
  | 'map'
  | 'book'
  | 'laptop'
  | 'bags'
  | 'leash';
/** What a character's hands do at its post or on its round. */
export type FolkWork =
  | 'tend'
  | 'type'
  | 'strum'
  | 'paint'
  | 'feed'
  | 'ponder'
  | 'read'
  /** Reading a map, the wrong way up now and then: the tourist's own. */
  | 'lost'
  | 'carry'
  | 'lead';
/** A stop on a round: where, how long the walker lingers there, and which way it faces. */
export interface FolkStop {
  readonly at: Point;
  readonly linger: number;
  /** The way it faces there, of eight; absent, the way it arrived. */
  readonly faces?: number;
  /** Turns its head about while it lingers: up and down a street, or somebody a little lost. */
  readonly looksAbout?: boolean;
}
/** Where a character spends its day. */
export type FolkPost =
  /** On its feet at one place, turned one way (`heading`, eight directions). */
  | { readonly kind: 'stand'; readonly at: Point; readonly heading: number }
  /** On a seat of the World anybody may take: its pose slot. */
  | { readonly kind: 'seat'; readonly slot: string }
  /**
   * On a seat that is part of a prop of its own (`key`), nobody else's; `approach`, where a
   * person stands to talk with it; `floor`, the raised floor the seat stands on, if any.
   */
  | {
      readonly kind: 'stool';
      readonly key: string;
      readonly at: Point;
      readonly approach: Point;
      readonly heading: number;
      readonly elevation: number;
      readonly floor?: number;
    }
  /** Round and round its stops, lingering a while at each; `pace` is a share of a walk. */
  | {
      readonly kind: 'stroll';
      readonly via: readonly Point[];
      readonly linger: number;
      readonly pace: number;
      /** Turns its head about while it lingers: somebody a little lost. */
      readonly looksAbout?: boolean;
    }
  /**
   * About its shop: a long while at its door, turned to the street, then a few steps to stops
   * near its house, a short while at each, and back to its door (owner's request, 24 Nov: « marcher
   * un peu dans un rayon limité de leur magasin puis revenir de temps en temps devant leur porte »).
   */
  | {
      readonly kind: 'round';
      readonly door: Point;
      readonly heading: number;
      /** Seconds at its door between two rounds. */
      readonly atDoor: number;
      readonly stops: readonly FolkStop[];
      readonly pace: number;
    };
export interface FolkSpec {
  readonly id: FolkId;
  readonly look: AvatarAppearance;
  readonly kit: FolkKit;
  readonly work: FolkWork;
  readonly post: FolkPost;
}

/** What a character of the quarter is called and how it greets, in the language it speaks. */
export interface FolkWords {
  readonly name: string;
  readonly greeting: string;
}
/** The quarter as it speaks one language: each venue's sign, each character's name and greeting. */
export interface QuarterSpeech {
  /** The language its people speak; null while only the interface's words are known. */
  readonly language: PracticeLanguage | null;
  readonly signs: Readonly<Partial<Record<VenueId, string>>>;
  readonly people: Readonly<Partial<Record<FolkId, FolkWords>>>;
}

/** How near the person comes before a character greets them, in tiles. */
export const FOLK_GREET_RADIUS = 2.2;
/** How near the person stays for a character to keep attending to them, in tiles. */
export const FOLK_ATTEND_RADIUS = 3;
/** How long a character attends to the person it greeted, at most, in seconds. */
export const FOLK_ATTEND_SECONDS = 20;
/** How long before the same character greets the person again, in seconds. */
export const FOLK_GREET_COOLDOWN = 60;
/** How long between two greetings, whoever gives them: one voice at a time. */
export const FOLK_GREET_SPACING = 2.5;
/** How long a greeting's wave lasts. */
const WAVE_SECONDS = 1.6;
/** Within this many tiles the musician has an audience, and plays to it. */
const FOLK_AUDIENCE_RADIUS = 7;
/** Within this many tiles of him his guitar is heard whole. */
const FOLK_AUDIENCE_FRONT = 2.5;
/** Alone, he tunes his guitar this long, every so often. */
const TUNING_EVERY = 14;
const TUNING_SECONDS = 1.2;
/** The tourist's map spends this long the wrong way up, every so often. */
const MAP_PUZZLE_EVERY = 26;
const MAP_PUZZLE_SECONDS = 4.5;
/** How far behind its walker the dog trots, in tiles. */
const DOG_LEASH = 1.15;
/** A keeper stands this far out from its facade, a step to the side of its door. */
const DOORSTEP = 0.62;
/** How far from its door a keeper's round takes it, at most, in tiles. */
export const KEEPER_ROUND_RADIUS = 3.5;
/** A keeper walks its round at this share of a walk, and lingers about this long at a stop. */
const KEEPER_PACE = 0.34;
const KEEPER_STOP = 4.5;
/** Seconds at its door between two rounds, give or take what tells the keepers apart. */
const KEEPER_DOOR = 13;
/** Seconds over which the characters' clocks are spread at the start of a visit. */
const CLOCK_SPREAD = 600;

function look(
  skin: AvatarAppearance['skin'],
  hair: AvatarAppearance['hair'],
  hairColor: AvatarAppearance['hair_color'],
  outfit: AvatarAppearance['outfit'],
  outfitColor: AvatarAppearance['outfit_color'],
  extra: Partial<Pick<AvatarAppearance, 'headwear' | 'headwear_color' | 'glasses'>> = {}
): AvatarAppearance {
  return Object.freeze({
    version: 1,
    skin,
    hair,
    hair_color: hairColor,
    outfit,
    outfit_color: outfitColor,
    headwear: 'none',
    headwear_color: 'charcoal',
    glasses: false,
    ...extra,
  });
}

/** Where a keeper stands at its door: a step west of it, just out from its facade. */
function doorstep(venue: VenueId): Point {
  const house = QUARTER_STOREFRONTS[venue];
  return { x: frontOf(house).x - 1, y: house.y + house.depth + DOORSTEP };
}

/**
 * A keeper's round about its house: from its door, turned to the street, before its window to
 * see its display, out in the street to look up and down it, at the other end of its front, and
 * back. Every second keeper goes the other way round; each stays a different while at its door.
 */
function aboutShop(venue: VenueId): FolkPost {
  const house = QUARTER_STOREFRONTS[venue];
  const facade = house.y + house.depth,
    door = doorstep(venue),
    middle = frontOf(house).x,
    turn = quarterVenues().indexOf(venue);
  // Along its own front, never before a neighbour's.
  const along = (x: number) => Math.min(house.x + house.width - 0.7, Math.max(house.x + 0.7, x));
  const stops: FolkStop[] = [
    { at: { x: along(door.x - 1.9), y: facade + 0.85 }, linger: KEEPER_STOP, faces: 6 },
    { at: { x: middle + 0.6, y: facade + 2.4 }, linger: KEEPER_STOP + 1, looksAbout: true },
    { at: { x: along(middle + 2), y: facade + 1.05 }, linger: KEEPER_STOP - 1 },
  ];
  return {
    kind: 'round',
    door,
    heading: 2,
    atDoor: KEEPER_DOOR + (turn % 5) * 2.5,
    stops: turn % 2 ? stops.reverse() : stops,
    pace: KEEPER_PACE,
  };
}
const MARKET = QUARTER_STOREFRONTS.market;
const KIOSK = QUARTER_STOREFRONTS.tourist_office;

interface Character {
  readonly look: AvatarAppearance;
  readonly kit: FolkKit;
  readonly work: FolkWork;
  readonly post: FolkPost;
}

/** One keeper per venue, at its door; each venue's own is declared, none is missing. */
const KEEPERS: Readonly<Record<VenueId, Character>> = {
  station: {
    look: look('walnut', 'short', 'charcoal', 'suit', 'blue', {
      headwear: 'cap',
      headwear_color: 'blue',
    }),
    kit: 'none',
    work: 'tend',
    post: aboutShop('station'),
  },
  post_office: {
    look: look('espresso', 'short', 'silver', 'suit', 'blue', { glasses: true }),
    kit: 'none',
    work: 'tend',
    post: aboutShop('post_office'),
  },
  hotel: {
    look: look('sand', 'short', 'brown', 'suit', 'charcoal'),
    kit: 'none',
    work: 'tend',
    post: aboutShop('hotel'),
  },
  bookshop: {
    look: look('espresso', 'curly', 'charcoal', 'dress', 'violet', { glasses: true }),
    kit: 'book',
    work: 'read',
    post: aboutShop('bookshop'),
  },
  boutique: {
    look: look('walnut', 'long', 'charcoal', 'dress', 'green'),
    kit: 'none',
    work: 'tend',
    post: aboutShop('boutique'),
  },
  bakery: {
    look: look('porcelain', 'curly', 'cream', 'dress', 'red'),
    kit: 'apron',
    work: 'tend',
    post: aboutShop('bakery'),
  },
  pharmacy: {
    look: look('sand', 'short', 'brown', 'suit', 'cream', { glasses: true }),
    kit: 'none',
    work: 'tend',
    post: aboutShop('pharmacy'),
  },
  cafe: {
    look: look('caramel', 'ponytail', 'brown', 'casual', 'charcoal'),
    kit: 'apron',
    work: 'tend',
    post: aboutShop('cafe'),
  },
  trattoria: {
    look: look('porcelain', 'short', 'silver', 'suit', 'charcoal'),
    kit: 'apron',
    work: 'tend',
    post: aboutShop('trattoria'),
  },
  tapas: {
    look: look('caramel', 'curly', 'charcoal', 'casual', 'red'),
    kit: 'apron',
    work: 'tend',
    post: aboutShop('tapas'),
  },
  pub: {
    look: look('porcelain', 'bald', 'red', 'casual', 'green'),
    kit: 'apron',
    work: 'tend',
    post: aboutShop('pub'),
  },
  teahouse: {
    look: look('sand', 'ponytail', 'charcoal', 'dress', 'blue'),
    kit: 'none',
    work: 'tend',
    post: aboutShop('teahouse'),
  },
  clinic: {
    look: look('porcelain', 'ponytail', 'red', 'suit', 'cream'),
    kit: 'book',
    work: 'read',
    post: aboutShop('clinic'),
  },
  agency: {
    look: look('caramel', 'short', 'charcoal', 'suit', 'violet'),
    kit: 'none',
    work: 'tend',
    post: aboutShop('agency'),
  },
  coworking: {
    look: look('espresso', 'curly', 'gold', 'casual', 'green', { glasses: true }),
    kit: 'laptop',
    work: 'read',
    post: aboutShop('coworking'),
  },
  noodles: {
    look: look('caramel', 'short', 'charcoal', 'casual', 'cream', {
      headwear: 'beanie',
      headwear_color: 'cream',
    }),
    kit: 'apron',
    work: 'tend',
    post: aboutShop('noodles'),
  },
  // Out before her stall's counter, calling to the square: behind it, its canvas would hide her.
  // Now and then along her counter to set out her produce, and out on the square to call to it.
  market: {
    look: look('sand', 'curly', 'silver', 'dress', 'orange', {
      headwear: 'hat',
      headwear_color: 'gold',
    }),
    kit: 'apron',
    work: 'tend',
    post: {
      kind: 'round',
      door: { x: MARKET.x + 0.45, y: MARKET.y + MARKET.depth + 0.5 },
      heading: 2,
      atDoor: 16,
      stops: [
        {
          at: { x: MARKET.x + MARKET.width - 1, y: MARKET.y + MARKET.depth + 0.6 },
          linger: KEEPER_STOP + 1.5,
          faces: 6,
        },
        {
          at: { x: MARKET.x + 2, y: MARKET.y + MARKET.depth + 2.3 },
          linger: KEEPER_STOP,
          looksAbout: true,
        },
      ],
      pace: KEEPER_PACE,
    },
  },
  // Beside the kiosk's window, the town's map held open for whoever comes by; now and then out on
  // the plaza to look for whoever looks lost, and to the kiosk's corner, before its pinned maps.
  tourist_office: {
    look: look('walnut', 'short', 'brown', 'casual', 'orange', {
      headwear: 'cap',
      headwear_color: 'orange',
    }),
    kit: 'map',
    work: 'read',
    post: {
      kind: 'round',
      door: { x: frontOf(KIOSK).x - 1.1, y: KIOSK.y + KIOSK.depth + 0.55 },
      heading: 1,
      atDoor: 18,
      stops: [
        {
          at: { x: frontOf(KIOSK).x + 0.6, y: KIOSK.y + KIOSK.depth + 2.4 },
          linger: KEEPER_STOP + 1.5,
          looksAbout: true,
        },
        {
          at: { x: KIOSK.x + KIOSK.width + 0.7, y: KIOSK.y + KIOSK.depth + 0.8 },
          linger: KEEPER_STOP,
          faces: 5,
        },
      ],
      pace: KEEPER_PACE,
    },
  },
};

/** The residents of the square, each at what the cast says they do there. */
const RESIDENTS: Readonly<Record<ResidentId, Character>> = {
  // At the easel south of the fountain, painting it: we see the canvas over his shoulder.
  painter: {
    look: look('sand', 'curly', 'brown', 'casual', 'blue', {
      headwear: 'hat',
      headwear_color: 'red',
    }),
    kit: 'brush',
    work: 'paint',
    post: { kind: 'stand', at: { x: 110.7, y: 54.3 }, heading: 6 },
  },
  // On the bench west of the fountain, feeding the pigeons at her feet.
  retiree: {
    look: look('porcelain', 'curly', 'silver', 'dress', 'violet', { glasses: true }),
    kit: 'none',
    work: 'feed',
    post: { kind: 'seat', slot: 'quarter-bench-fountain-w:1' },
  },
  // At the café's terrace, a laptop on her knees.
  student: {
    look: look('caramel', 'ponytail', 'charcoal', 'casual', 'violet'),
    kit: 'laptop',
    work: 'type',
    post: { kind: 'seat', slot: 'quarter-cafe-b-w:0' },
  },
  // South-east of the fountain, facing the square and whoever comes by, his guitar before him.
  musician: {
    look: look('espresso', 'curly', 'brown', 'casual', 'orange', {
      headwear: 'hat',
      headwear_color: 'brown',
    }),
    kit: 'guitar',
    work: 'strum',
    post: { kind: 'stand', at: { x: 115.6, y: 52.9 }, heading: 1 },
  },
  // Round the stalls and the fountain, along the park, her dog at her heels.
  dog_walker: {
    look: look('walnut', 'ponytail', 'brown', 'casual', 'green', {
      headwear: 'cap',
      headwear_color: 'green',
    }),
    kit: 'leash',
    work: 'lead',
    post: {
      kind: 'stroll',
      via: [
        { x: 90.5, y: 48.5 },
        { x: 90.5, y: 54.5 },
        { x: 120.5, y: 54.5 },
        { x: 120.5, y: 46.5 },
        { x: 104.5, y: 46.5 },
      ],
      linger: 2.5,
      pace: 0.5,
    },
  },
  // In the bandstand, at the board on its floor, facing an empty stool: the town's only concert.
  // He sits up the stage behind his board, turned to the camera, the table before him hiding his
  // knees; the empty stool before it waits for whoever comes up the steps to meet him.
  chess_player: {
    look: look('sand', 'bald', 'silver', 'casual', 'brown', { glasses: true }),
    kit: 'none',
    work: 'ponder',
    post: {
      kind: 'stool',
      key: 'quarter-bandstand',
      at: CHESS_PLAYER_SEAT,
      approach: { x: 81, y: 50.3 },
      heading: 1,
      // The stool's seat, half a tile above the stage.
      elevation: BANDSTAND_FLOOR + 0.5,
      floor: BANDSTAND_FLOOR,
    },
  },
  // About the entrance plaza with her map, stopping to look where she is.
  tourist: {
    look: look('porcelain', 'long', 'red', 'casual', 'blue', {
      headwear: 'hat',
      headwear_color: 'cream',
    }),
    kit: 'map',
    work: 'lost',
    post: {
      kind: 'stroll',
      via: [
        { x: 79.5, y: 32.5 },
        { x: 84.5, y: 33.5 },
        { x: 91.4, y: 41 },
      ],
      linger: 8,
      pace: 0.3,
      looksAbout: true,
    },
  },
  // From the market to the rue Haute and back, his shopping in both hands.
  neighbour: {
    look: look('espresso', 'short', 'charcoal', 'casual', 'red'),
    kit: 'bags',
    work: 'carry',
    post: {
      kind: 'stroll',
      via: [
        { x: frontOf(MARKET).x, y: frontOf(MARKET).y + 0.7 },
        { x: 106.5, y: 16.5 },
      ],
      linger: 4,
      pace: 0.42,
    },
  },
};

/** The residents of the square, in the order the server's cast lists them. */
export const QUARTER_RESIDENTS: readonly ResidentId[] = Object.keys(RESIDENTS).filter(
  (role): role is ResidentId => Object.hasOwn(RESIDENTS, role)
);

/** Every character of the quarter: the keepers in venue order, then the residents. */
export const QUARTER_FOLK: readonly FolkSpec[] = [
  ...quarterVenues().map((venue): FolkSpec => ({ id: `keeper.${venue}`, ...KEEPERS[venue] })),
  ...QUARTER_RESIDENTS.map((role): FolkSpec => ({ id: `resident.${role}`, ...RESIDENTS[role] })),
];

/** A stretch of a round, from one stop to the next, and the while spent at its start. */
interface Leg {
  readonly points: readonly Point[];
  readonly length: number;
  /** The way a walker faces as it arrives at the next stop. */
  readonly arrival: number;
  /** Seconds it lingers at the stop this stretch sets out from. */
  readonly linger: number;
  /** The way it faces while it lingers there; null, the way it arrived. */
  readonly faces: number | null;
  /** Turns its head about while it lingers there. */
  readonly looksAbout: boolean;
}
/** A round: closed, walked at its pace, lingering at every stop. */
export interface FolkRoute {
  readonly legs: readonly Leg[];
  /** Every point of the round, the first again at the end. */
  readonly points: readonly Point[];
  /** Tiles walked in one round. */
  readonly length: number;
  /** Tiles a second. */
  readonly speed: number;
  /** Seconds of a whole round, lingering included. */
  readonly period: number;
}
/** The dog that walks with the dog walker: where it is and how it goes. */
export interface FolkDog {
  position: Point;
  heading: number;
  walking: boolean;
  phase: number;
}
/** A place resolved against the World it lives in. */
type Place =
  | { readonly kind: 'stand'; readonly at: Point; readonly heading: number }
  | { readonly kind: 'sit'; readonly seat: PoseSlot; readonly shared: boolean }
  | { readonly kind: 'stroll'; readonly route: FolkRoute };

/** A character of the quarter in the scene: an actor nobody else sees. */
export interface Folk extends Actor {
  readonly id: FolkId;
  appearance: AvatarAppearance;
  readonly kit: FolkKit;
  readonly work: FolkWork;
  readonly place: Place;
  /** Its own round, for a stroller; null for whoever keeps one place. */
  readonly route: FolkRoute | null;
  /** What its hands do now; nothing at rest. */
  gesture?: PersonInteraction;
  /** Its own clock: it runs while the character lives its day and stops while it attends. */
  clock: number;
  /** When it last greeted the person, in scene time. */
  greeted: number;
  /** The dog at its heels, for the dog walker. */
  dog: FolkDog | null;
}

/** Whether an actor of the scene is one of the quarter's people. */
export function isFolk(actor: Actor): actor is Folk {
  return 'kit' in actor;
}

/** Whether a character is a resident of the square (a keeper stands for its venue). */
export function isResident(id: FolkId): id is `resident.${ResidentId}` {
  return id.startsWith('resident.');
}

/** Where a person meets a character: beside the seat it sits on, else where it stands. */
export function folkMeeting(folk: Pick<Folk, 'pose' | 'position'>): Point {
  return folk.pose?.approach ?? folk.position;
}

const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);

function polylineLength(points: readonly Point[]): number {
  let length = 0;
  for (let i = 1; i < points.length; i++) length += distance(points[i - 1], points[i]);
  return length;
}

function headingOf(points: readonly Point[]): number {
  const last = points.at(-1)!,
    before = points.at(-2) ?? last;
  return headingFromMotion({ x: last.x - before.x, y: last.y - before.y }, 2);
}

/** A round through its stops, every stretch found on the World's own grid. */
function compileRoute(
  id: FolkId,
  stops: readonly FolkStop[],
  pace: number,
  navigation: Navigation
): FolkRoute {
  // A stop a hair from a facade, where a body's width does not fit, is left and reached through
  // the nearest spot it fits on: the stop itself stays where the walker stands.
  const fitting = (at: Point) => nearbyWalkable(navigation, at) ?? at;
  const legs = stops.map((stop, index): Leg => {
    const to = stops[(index + 1) % stops.length].at;
    const found = findRoute(navigation, fitting(stop.at), fitting(to));
    // An authored round the World cannot walk is a broken quarter, never a character standing still.
    if (!found.length) throw new Error('quarter_folk_unreachable:' + id);
    const end = found.at(-1)!;
    const points = [{ ...stop.at }, ...found];
    if (end.x !== to.x || end.y !== to.y) points.push({ ...to });
    return {
      points,
      length: polylineLength(points),
      arrival: headingOf(points),
      linger: stop.linger,
      faces: stop.faces ?? null,
      looksAbout: stop.looksAbout === true,
    };
  });
  const length = legs.reduce((sum, leg) => sum + leg.length, 0);
  const speed = MOVEMENT.walk * pace;
  return {
    legs,
    points: [...legs.flatMap(leg => leg.points.slice(0, -1)), { ...stops[0].at }],
    length,
    speed,
    period: length / speed + legs.reduce((sum, leg) => sum + leg.linger, 0),
  };
}

/** A stroller's stops: each of its points, the same while at each. */
function strollStops(post: Extract<FolkPost, { kind: 'stroll' }>): FolkStop[] {
  return post.via.map(at => ({ at, linger: post.linger, looksAbout: post.looksAbout }));
}

/** A stop drawn this far along its front at most, when a lamp or a table stands on it. */
const SHIFTS = [0, 0.5, 1, 1.5] as const;

/** Whether nothing stands on the straight way between two points: a few steps, not a detour. */
function clearWay(navigation: Navigation, from: Point, to: Point): boolean {
  const steps = Math.ceil(Math.hypot(to.x - from.x, to.y - from.y) / 0.1);
  for (let step = 1; step <= steps; step++) {
    const share = step / steps;
    const at = { x: from.x + (to.x - from.x) * share, y: from.y + (to.y - from.y) * share };
    if (!isWalkable(navigation, at)) return false;
  }
  return true;
}

/**
 * Where a stop of a round is stood on: the stop itself or, when a lamp or a table stands there,
 * the nearest spot along the same front a body fits on, toward the door first, and reached from
 * the door in a few straight steps, never round the tables; null if there is none.
 */
function standable(navigation: Navigation, at: Point, door: Point): Point | null {
  const toward = at.x <= door.x ? 1 : -1;
  for (const shift of SHIFTS)
    for (const side of shift ? [toward, -toward] : [0]) {
      const spot = { x: at.x + shift * side, y: at.y };
      if (fits(navigation, spot) && clearWay(navigation, door, spot)) return spot;
    }
  return null;
}

/**
 * A keeper's stops: its door, turned the way it keeps watch, then each stop of its round that a
 * body can stand on, along its front.
 */
function roundStops(post: Extract<FolkPost, { kind: 'round' }>, navigation: Navigation) {
  return [
    { at: post.door, linger: post.atDoor, faces: post.heading },
    ...post.stops.flatMap(stop => {
      const at = standable(navigation, stop.at, post.door);
      return at ? [{ ...stop, at }] : [];
    }),
  ];
}

function resolvePlace(
  spec: FolkSpec,
  world: WorldDefinition,
  navigation: Navigation,
  seats: readonly PoseSlot[]
): Place {
  const post = spec.post;
  if (post.kind === 'stand') return post;
  if (post.kind === 'stroll')
    return {
      kind: 'stroll',
      route: compileRoute(spec.id, strollStops(post), post.pace, navigation),
    };
  if (post.kind === 'round')
    return {
      kind: 'stroll',
      route: compileRoute(spec.id, roundStops(post, navigation), post.pace, navigation),
    };
  if (post.kind === 'seat') {
    const seat = seats.find(slot => slot.id === post.slot);
    if (!seat) throw new Error('quarter_folk_seat_missing:' + spec.id);
    return { kind: 'sit', seat, shared: true };
  }
  const prop = world.props.find(item => item.key === post.key);
  if (!prop) throw new Error('quarter_folk_seat_missing:' + spec.id);
  const facing = facingFromMotion(directionOf(post.heading));
  return {
    kind: 'sit',
    shared: false,
    seat: {
      id: 'folk:' + spec.id,
      prop: prop.id,
      kind: 'sit',
      position: post.at,
      approach: post.approach,
      facing,
      heading: post.heading,
      elevation: post.elevation,
      floor: post.floor,
    },
  };
}

/** The unit step a heading points along. */
function directionOf(heading: number): Point {
  const angle = (heading * Math.PI) / 4;
  return { x: Math.round(Math.cos(angle) * 1e6) / 1e6, y: Math.round(Math.sin(angle) * 1e6) / 1e6 };
}

/** A start on its day for each character, the same for the same visit. */
function startClock(seed: number, index: number): number {
  const mixed = Math.imul((seed >>> 0) ^ Math.imul(index + 1, 0x9e3779b1), 0x85ebca6b) >>> 0;
  return (mixed / 2 ** 32) * CLOCK_SPREAD;
}

/**
 * The quarter's people for a World, each at the start of its day. A World without the quarter's
 * houses and furniture has nobody; a quarter whose authored places it does not hold refuses to
 * start, never a character standing where its seat or its round should be.
 */
export function createFolk(world: WorldDefinition, navigation: Navigation, seed: number): Folk[] {
  if (!world.props.some(isQuarterProp)) return [];
  const seats = compilePoseSlots(world);
  return QUARTER_FOLK.map((spec, index): Folk => {
    const place = resolvePlace(spec, world, navigation, seats);
    const route = place.kind === 'stroll' ? place.route : null;
    const folk: Folk = {
      id: spec.id,
      kit: spec.kit,
      work: spec.work,
      place,
      route,
      appearance: spec.look,
      position: { x: 0, y: 0 },
      path: [],
      facing: 1,
      heading: 2,
      walking: false,
      phase: 0,
      pose: null,
      clock: startClock(seed, index),
      greeted: -Infinity,
      dog:
        spec.kit === 'leash'
          ? { position: { x: 0, y: 0 }, heading: 2, walking: false, phase: 0 }
          : null,
    };
    live(NOBODY, folk, false, Infinity);
    return folk;
  });
}

/** Where a stroller is on its round: a point, the way it goes, how far it has walked. */
interface Stride {
  at: Point;
  toward: Point | null;
  travelled: number;
  /** The way it faced on arriving at the stop it lingers at; null while it walks. */
  arrival: number | null;
  /** Seconds it has lingered at that stop. */
  lingered: number;
  /** Whether it looks about while it lingers there. */
  looksAbout: boolean;
}

function walkLeg(leg: Leg, walked: number, travelled: number): Stride {
  let rest = walked;
  for (let i = 1; i < leg.points.length; i++) {
    const a = leg.points[i - 1],
      b = leg.points[i];
    const piece = distance(a, b);
    if (rest <= piece || i === leg.points.length - 1) {
      const share = piece ? Math.min(1, rest / piece) : 1;
      return {
        at: { x: a.x + (b.x - a.x) * share, y: a.y + (b.y - a.y) * share },
        toward: { x: b.x - a.x, y: b.y - a.y },
        travelled: travelled + walked,
        arrival: null,
        lingered: 0,
        looksAbout: false,
      };
    }
    rest -= piece;
  }
  return {
    at: { ...leg.points[0] },
    toward: null,
    travelled,
    arrival: null,
    lingered: 0,
    looksAbout: false,
  };
}

/** Where a round's clock puts its walker. */
function along(route: FolkRoute, clock: number): Stride {
  let t = ((clock % route.period) + route.period) % route.period;
  let travelled = 0;
  for (let index = 0; index < route.legs.length; index++) {
    const leg = route.legs[index];
    if (t < leg.linger) {
      const previous = route.legs[(index + route.legs.length - 1) % route.legs.length];
      return {
        at: { ...leg.points[0] },
        toward: null,
        travelled,
        arrival: leg.faces ?? previous.arrival,
        lingered: t,
        looksAbout: leg.looksAbout,
      };
    }
    t -= leg.linger;
    const walk = leg.length / route.speed;
    if (t < walk) return walkLeg(leg, t * route.speed, travelled);
    t -= walk;
    travelled += leg.length;
  }
  const last = route.legs.at(-1)!;
  return {
    at: { ...last.points.at(-1)! },
    toward: null,
    travelled,
    arrival: last.arrival,
    lingered: 0,
    looksAbout: false,
  };
}

/** The point a round passes at a given distance from its start. */
function pointAt(route: FolkRoute, walked: number): { at: Point; toward: Point } {
  let rest = ((walked % route.length) + route.length) % route.length;
  for (let i = 1; i < route.points.length; i++) {
    const a = route.points[i - 1],
      b = route.points[i];
    const piece = distance(a, b);
    if (rest <= piece) {
      const share = piece ? rest / piece : 0;
      return {
        at: { x: a.x + (b.x - a.x) * share, y: a.y + (b.y - a.y) * share },
        toward: { x: b.x - a.x, y: b.y - a.y },
      };
    }
    rest -= piece;
  }
  return { at: { ...route.points[0] }, toward: { x: 0, y: 1 } };
}

/** How somebody a little lost looks about while it stands at a stop. */
const LOOKS_ABOUT = [0, 2, -1, 1, -2] as const;

function stroll(folk: Folk, route: FolkRoute, attending: boolean): void {
  const stride = along(route, folk.clock);
  folk.position = stride.at;
  folk.walking = !attending && stride.toward !== null;
  folk.phase = (stride.travelled * 8) / 1.8;
  if (stride.toward) turn(folk, stride.toward);
  else if (stride.arrival !== null) {
    const glance = stride.looksAbout
      ? LOOKS_ABOUT[Math.floor(stride.lingered / 2.2) % LOOKS_ABOUT.length]
      : 0;
    setHeading(folk, (stride.arrival + glance + 8) % 8);
  }
  if (folk.dog) heel(folk.dog, route, stride, attending);
}

/** The dog: at its walker's heels on the move, sniffing about at a stop, sitting while she talks. */
function heel(dog: FolkDog, route: FolkRoute, stride: Stride, attending: boolean): void {
  const behind = pointAt(route, stride.travelled - DOG_LEASH);
  const side = Math.hypot(behind.toward.x, behind.toward.y) || 1;
  // Half a step to the walker's right of the line she walks.
  const right = { x: -behind.toward.y / side, y: behind.toward.x / side };
  const sniff = stride.toward || attending ? 0 : Math.sin(stride.lingered * 1.7) * 0.25;
  const next = {
    x: behind.at.x + right.x * (0.4 + sniff),
    y: behind.at.y + right.y * (0.4 + sniff),
  };
  const moved = { x: next.x - dog.position.x, y: next.y - dog.position.y };
  dog.walking = !attending && Math.hypot(moved.x, moved.y) > 1e-4;
  if (dog.walking) dog.heading = headingFromMotion(moved, dog.heading);
  dog.phase = (stride.travelled * 8) / 1.1 + (stride.toward ? 0 : stride.lingered * 3);
  dog.position = next;
}

/** The four-way facing of each of the eight headings, worked out once. */
const FACING_OF: readonly Facing[] = Array.from({ length: 8 }, (_, heading) =>
  facingFromMotion(directionOf(heading))
);
function setHeading(folk: Folk, heading: number): void {
  folk.heading = heading;
  folk.facing = FACING_OF[heading];
}
function turn(folk: Folk, toward: Point): void {
  if (Math.hypot(toward.x, toward.y) < 1e-6) return;
  folk.heading = headingFromMotion(toward, folk.heading ?? 2);
  folk.facing = facingFromMotion(toward);
}

/** What a character's day reads of the scene: where the person is, who sits where, the time. */
type Scene = Pick<Simulation, 'time'> & {
  player: Pick<Actor, 'position' | 'pose'>;
  visitors: readonly Pick<Actor, 'pose'>[];
};
/** The scene before anybody arrives: each character simply at its place. */
const NOBODY: Scene = { time: 0, player: { position: { x: -1, y: -1 }, pose: null }, visitors: [] };

/** A seat of the World belongs to whoever sits there: the person and the visitors come first. */
function seatTaken(sim: Scene, seat: PoseSlot): boolean {
  return (
    sim.player.pose?.id === seat.id || sim.visitors.some(visitor => visitor.pose?.id === seat.id)
  );
}

/** Whether a character of the quarter sits on this seat of the World now. */
export function folkHoldsSeat(sim: Pick<Simulation, 'folk'>, slot: string): boolean {
  return sim.folk.some(person => person.pose?.id === slot);
}

/** Puts a character at a point, copying it only when it moved: a step that changes nothing allocates nothing. */
function settle(folk: Folk, at: Point): void {
  if (folk.position.x !== at.x || folk.position.y !== at.y) folk.position = { ...at };
}

function sit(sim: Scene, folk: Folk, seat: PoseSlot, shared: boolean): void {
  folk.walking = false;
  // Somebody took its seat: it stands up beside it, where one sits down from.
  const yields = shared && seatTaken(sim, seat);
  folk.pose = yields ? null : seat;
  settle(folk, yields ? seat.approach : seat.position);
  setHeading(folk, seat.heading ?? seat.facing * 2);
}

/**
 * What a character's hands do at its work, by its own clock: two frames at most a gesture, each
 * frame one constant, so that a step allocates nothing for it.
 */
type Frames = readonly [PersonInteraction, PersonInteraction];
function frames(kind: 'wave' | 'tend' | 'type' | 'strum' | 'paint' | 'hold'): Frames {
  return [Object.freeze({ kind, phase: 0 }), Object.freeze({ kind, phase: 1 })];
}
const WAVE = frames('wave'),
  TEND = frames('tend'),
  TYPE = frames('type'),
  STRUM = frames('strum'),
  PAINT = frames('paint');
const frame = (gesture: Frames, t: number, every: number) => gesture[Math.floor(t / every) % 2];
const [HOLD, UPSIDE_DOWN] = frames('hold');
const CARRY: PersonInteraction = Object.freeze({ kind: 'carry' });
const LEAD: PersonInteraction = Object.freeze({ kind: 'lead' });
/** A toss to the pigeons: an arm's three reaches. */
const TOSS: readonly PersonInteraction[] = [0.09, 0.18, 0.4].map(phase =>
  Object.freeze({ kind: 'coin', phase })
);
const toss = (t: number) => TOSS[Math.min(TOSS.length - 1, Math.floor(t / 0.3))];
const CHIN: PersonInteraction = Object.freeze({ kind: 'chin' });
const WORK: Readonly<Record<FolkWork, (clock: number) => PersonInteraction | undefined>> = {
  tend: clock => {
    const t = clock % 7;
    return t < 4.6 ? undefined : frame(TEND, t, 0.45);
  },
  type: clock => (clock % 9 < 6.5 ? frame(TYPE, clock, 0.22) : undefined),
  strum: clock => frame(STRUM, clock, 0.3),
  paint: clock => {
    const t = clock % 6;
    return t < 3.6 ? frame(PAINT, t, 0.6) : undefined;
  },
  feed: clock => {
    const t = clock % 5;
    return t < 0.9 ? toss(t) : undefined;
  },
  ponder: clock => {
    const t = clock % 11;
    // Chin in hand, then sitting back a while: never a piece moved, never a hand over the board.
    return t < 8 ? CHIN : undefined;
  },
  read: () => HOLD,
  lost: clock => (clock % MAP_PUZZLE_EVERY < MAP_PUZZLE_SECONDS ? UPSIDE_DOWN : HOLD),
  carry: () => CARRY,
  lead: () => LEAD,
};
/** What leaves both hands free to wave: everything else is held through a greeting. */
const FREE_HANDS: ReadonlySet<FolkKit> = new Set(['none', 'apron', 'brush']);

/**
 * Its work; the musician plays to an audience only: alone, he tunes now and then. Who types on
 * the laptop on their knees holds it open once on their feet, their seat taken.
 */
function workOf(folk: Folk, near: number): PersonInteraction | undefined {
  // Between two stops of its round, a keeper's hands leave the counter and swing as it walks.
  if (folk.walking && folk.work === 'tend') return undefined;
  if (folk.work === 'type' && !folk.pose) return HOLD;
  if (folk.work === 'strum' && near > FOLK_AUDIENCE_RADIUS)
    return folk.clock % TUNING_EVERY < TUNING_SECONDS ? frame(STRUM, folk.clock, 0.3) : undefined;
  return WORK[folk.work](folk.clock);
}

function gestureOf(
  folk: Folk,
  attending: boolean,
  since: number,
  near: number
): PersonInteraction | undefined {
  if (!attending || !FREE_HANDS.has(folk.kit)) return workOf(folk, near);
  // It greets with a wave, then stays turned to the person, its work set aside.
  return since < WAVE_SECONDS ? frame(WAVE, since, 0.3) : undefined;
}

function live(sim: Scene, folk: Folk, attending: boolean, near: number): void {
  const place = folk.place;
  if (place.kind === 'stroll') stroll(folk, place.route, attending);
  else if (place.kind === 'sit') sit(sim, folk, place.seat, place.shared);
  else {
    settle(folk, place.at);
    folk.walking = false;
    setHeading(folk, place.heading);
  }
  // A character on its feet turns to the person it attends to; a seated one stays seated.
  if (attending && !folk.pose)
    turn(folk, {
      x: sim.player.position.x - folk.position.x,
      y: sim.player.position.y - folk.position.y,
    });
  folk.gesture = gestureOf(folk, attending, sim.time - folk.greeted, near);
}

function mayGreet(sim: Simulation, folk: Folk, near: number): boolean {
  return (
    sim.greetingsHeld !== true &&
    near <= FOLK_GREET_RADIUS &&
    sim.time - folk.greeted >= FOLK_GREET_COOLDOWN &&
    sim.time - sim.folkGreetedAt >= FOLK_GREET_SPACING
  );
}

/**
 * How loud the street musician is heard at a distance from him: whole within a few steps, fading
 * to nothing at the edge of his audience, by twentieths so that a step changes it rarely.
 */
export function audienceLevel(distance: number): number {
  const heard = (FOLK_AUDIENCE_RADIUS - distance) / (FOLK_AUDIENCE_RADIUS - FOLK_AUDIENCE_FRONT);
  return Math.round(Math.max(0, Math.min(1, heard)) * 20) / 20;
}

/**
 * Live the quarter's people by one step: each on its own clock, the one the person comes near
 * greeting them (`sim.folkGreeting`, for the runtime to show), one at a time; and how loud the
 * street musician is heard where the person stands (`sim.audience`).
 */
export function stepFolk(sim: Simulation, dt: number): void {
  const person = sim.player.position;
  sim.audience = 0;
  for (const folk of sim.folk) {
    const near = distance(folk.position, person);
    if (folk.work === 'strum') sim.audience = audienceLevel(near);
    if (mayGreet(sim, folk, near)) {
      folk.greeted = sim.time;
      sim.folkGreetedAt = sim.time;
      sim.folkGreeting = folk.id;
    }
    const attending = near <= FOLK_ATTEND_RADIUS && sim.time - folk.greeted < FOLK_ATTEND_SECONDS;
    if (!attending) folk.clock += dt;
    live(sim, folk, attending, near);
  }
}
