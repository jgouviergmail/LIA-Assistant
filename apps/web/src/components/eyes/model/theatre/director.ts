/**
 * Who decides what a companion plays, and when.
 *
 * Nothing here ticks and nothing here draws. The rig says that one of its little scenes is due
 * (one clock for both, `rig/sketches.ts`), the page says what just happened, and the director
 * answers with a scene or with nothing. It knows how lively the person wants their companion,
 * what was played lately, and how much room there is around it: a scene whose story would
 * happen outside the window is played facing the other side, or not at all.
 */
import type { EyeExpression } from '../../expression-engine';
import type { Liveliness } from '../../liveliness';
import type { RigSituation } from '../../rig/runtime';
import { SKETCH_EXPRESSIONS } from '../../rig/sketches';
import type { Anatomy } from './anatomy';
import { aloneWith, SCENES, type SceneName } from './repertoire';
import type { Scene } from './scene';

/** What may begin a scene. */
export type Occasion =
  /** A quiet moment, told by the rig's clock. */
  | 'turn'
  /** The person sent a message; an action LIA was asked for is done. */
  | 'sent'
  | 'accomplished'
  /** The person comes back to the page; sees the companion for the first time today. */
  | 'returned'
  | 'greets'
  /** It was just chosen, or unfolded. */
  | 'arrives'
  /** The person's hand: one poke too many, the hand it held out. */
  | 'sulk'
  | 'met';

/** The window around the middle of its frame, in em, and how big one em is. */
export interface Room {
  readonly left: number;
  readonly right: number;
  readonly above: number;
  readonly em: number;
}
export interface Cue {
  readonly name: SceneName;
  /** Facing the other side of the room. */
  readonly mirrored: boolean;
  readonly occasion: Occasion;
}

/** How often each occasion is taken. What the person's hand asks for is never drawn. */
const ODDS: Readonly<Record<Liveliness, Readonly<Record<Occasion, number>>>> = {
  discreet: {
    turn: 0,
    sent: 0,
    accomplished: 0,
    returned: 0,
    greets: 0,
    arrives: 1,
    sulk: 1,
    met: 1,
  },
  lively: {
    turn: 0.4,
    sent: 0.3,
    accomplished: 0.6,
    returned: 0.4,
    greets: 1,
    arrives: 1,
    sulk: 1,
    met: 1,
  },
  theatrical: {
    turn: 0.75,
    sent: 0.6,
    accomplished: 1,
    returned: 0.75,
    greets: 1,
    arrives: 1,
    sulk: 1,
    met: 1,
  },
};

/** What an occasion plays; a turn draws among the scenes of this body. */
const PLAYS: Readonly<Record<Exclude<Occasion, 'turn'>, SceneName>> = {
  sent: 'message',
  accomplished: 'triumphs',
  returned: 'caught',
  greets: 'waves',
  arrives: 'arrives',
  sulk: 'sulk',
  met: 'met',
};

/** An event that comes again and again is not celebrated each time: seconds between two. */
const APART: Readonly<Partial<Record<Occasion, number>>> = {
  sent: 150,
  accomplished: 60,
  returned: 600,
};

/** What must be seen of an ordinary scene, in em around its middle. */
const SEEN = { left: 1.35, right: 1.35, above: 1.5 } as const;
/** Under this size, what a small companion holds is only a few dots. */
const LEGIBLE_EM = 28;
/** The scenes that tell something with small things. */
const SMALL_PRINT: ReadonlySet<Occasion> = new Set(['turn', 'sent', 'returned']);
/** How many of the last scenes are not drawn again at once. */
const HISTORY = 3;
/** Its own scene is the one people remember it by. */
const SIGNATURE = 2;

/** Whether the story of a scene can be seen from here, and facing which side. */
export function sideFor(scene: Scene, room: Room): boolean | null {
  const { left, right, above } = { ...SEEN, ...scene.seen };
  if (room.above < above) return null;
  if (room.left >= left && room.right >= right) return false;
  if (!scene.oneSided && room.left >= right && room.right >= left) return true;
  return null;
}

/** While LIA works on what was just asked, until the answer is being written. */
const WAITING: ReadonlySet<EyeExpression> = new Set([
  'attentive',
  'thinking',
  'searching',
  'focused',
]);
/** The page takes a moment to say that it is waiting, in seconds. */
const TOLD_WITHIN = 1.2;

/** Whether a scene may go on, whatever the page is now doing with the face. */
export function goesOn(occasion: Occasion, now: RigSituation, since: number): boolean {
  const { context } = now;
  if (occasion === 'sent')
    // the face follows the answer from its first word: it was « attentive » before, then it
    // thought, and it is attentive again
    return since < TOLD_WITHIN || (WAITING.has(now.expression) && now.expression !== 'attentive');
  if (occasion === 'accomplished') return !context.attending && !context.activity;
  // what the person themself brought about wakes it up; a quiet moment does not
  return !now.taken && (occasion !== 'turn' || SKETCH_EXPRESSIONS.has(now.expression));
}

/** What was played lately. */
export interface Playbill {
  turns: number;
  recent: readonly SceneName[];
  readonly last: Map<Occasion, number>;
}
export const createPlaybill = (): Playbill => ({ turns: 0, recent: [], last: new Map() });

export interface World {
  readonly anatomy: Pick<Anatomy, 'name'>;
  readonly random: () => number;
  readonly liveliness: () => Liveliness;
  /** From 0, never met, to 1, an old friend: a friend holds out its hand more often. */
  readonly closeness: () => number;
  readonly playbill?: Playbill;
}

export function createDirector({
  anatomy,
  random,
  liveliness,
  closeness,
  playbill = createPlaybill(),
}: World) {
  const alone = aloneWith(anatomy);
  const own = alone[alone.length - 1];

  const weightOf = (name: SceneName) => {
    if (name === own) return SIGNATURE;
    return name === 'offered' ? 0.6 + 1.4 * closeness() : 1;
  };
  /** One of the scenes that can be seen from here, the last ones set aside. */
  const draw = (room: Room): SceneName | null => {
    const able = alone.filter(name => sideFor(SCENES[name], room) !== null);
    const fresh = able.filter(name => !playbill.recent.includes(name));
    const from = fresh.length > 0 ? fresh : able;
    let left = random() * from.reduce((total, name) => total + weightOf(name), 0);
    for (const name of from) {
      left -= weightOf(name);
      if (left <= 0) return name;
    }
    return from[from.length - 1] ?? null;
  };
  /** The first quiet moment always brings a scene: it is what says someone is there. */
  const taken = (occasion: Occasion) => {
    const level = liveliness();
    const first = occasion === 'turn' && playbill.turns === 0 && level !== 'discreet';
    const odds = first ? 1 : ODDS[level][occasion];
    return odds > 0 && random() < odds;
  };

  return {
    /** Whether this occasion may bring anything, for the life the person chose. */
    heeds: (occasion: Occasion) => ODDS[liveliness()][occasion] > 0,
    /** What to play now for this occasion, or `null`. `now` in seconds. */
    cue(occasion: Occasion, room: Room, now: number): Cue | null {
      if (SMALL_PRINT.has(occasion) && room.em < LEGIBLE_EM) return null;
      const before = playbill.last.get(occasion) ?? -Infinity;
      if (now - before < (APART[occasion] ?? 0)) return null;
      if (!taken(occasion)) return null;
      const name = occasion === 'turn' ? draw(room) : PLAYS[occasion];
      if (!name) return null;
      const side = sideFor(SCENES[name], room);
      if (side === null) return null;
      playbill.last.set(occasion, now);
      if (occasion === 'turn') {
        playbill.turns += 1;
        playbill.recent = [...playbill.recent, name].slice(-HISTORY);
      }
      return { name, mirrored: side, occasion };
    },
  };
}
export type Director = ReturnType<typeof createDirector>;
