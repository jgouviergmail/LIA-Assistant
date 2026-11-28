/**
 * How the scene shows the language quarter's people (`quarter-folk.ts`): their sprites, in a
 * bounded cache of their own so that they never evict the person's or a visitor's; the name each
 * shows when the person comes near; what a click on one of them opens.
 */
import { paintFolk } from './art/quarter-folk';
import type { Sprite } from './art/painter';
import { SpriteCache } from './art/sprite-cache';
import { umbrellaColours, umbrellaHold } from './art/umbrella';
import type { PersonInteraction } from './decor-presentation';
import { venueOfProp } from './language-quarter';
import {
  FOLK_ATTEND_RADIUS,
  QUARTER_FOLK,
  isResident,
  type Folk,
  type FolkId,
  type FolkWords,
} from './quarter-folk';
import type { SceneTarget } from './scene-interactions';
import type { Point, WorldDefinition } from './types';

/**
 * The quarter's people in view take a handful of images each: at rest, two frames of their work,
 * two of a greeting, four steps of a walk. Bounded apart from the person's own cache.
 */
const FOLK_SPRITE_BYTES = 6 * 1024 * 1024;
const FOLK_SPRITE_COUNT = 96;
/** A character's sprites are baked at the people's own density. */
const FOLK_RATIO = 1.5;

/** The gesture a still scene shows: the first frame of each, never a flicker between two. */
const STILL = new Map<PersonInteraction['kind'], PersonInteraction>();
function still(gesture: PersonInteraction | undefined): PersonInteraction | undefined {
  if (!gesture || !('phase' in gesture) || gesture.phase === 0) return gesture;
  let frozen = STILL.get(gesture.kind);
  if (!frozen) STILL.set(gesture.kind, (frozen = { ...gesture, phase: 0 }));
  return frozen;
}

function gestureKey(gesture: PersonInteraction | undefined): string {
  if (!gesture) return '-';
  return 'phase' in gesture ? gesture.kind + gesture.phase : gesture.kind;
}

export class FolkView {
  private readonly sprites = new SpriteCache(FOLK_SPRITE_BYTES, FOLK_SPRITE_COUNT);
  private people: Readonly<Partial<Record<FolkId, FolkWords>>> = {};
  /** Each keeper's house, by the keeper: a click on a keeper opens its venue. */
  private readonly houses: ReadonlyMap<string, string>;
  /** Each character's umbrella colour, shared out once over the whole quarter. */
  private readonly umbrellas = umbrellaColours(QUARTER_FOLK);
  constructor(world: WorldDefinition) {
    this.houses = new Map(
      world.props.flatMap(prop => {
        const venue = venueOfProp(prop);
        return venue ? [['keeper.' + venue, prop.id] as const] : [];
      })
    );
  }
  /** What the quarter's people are called in the language it speaks; nobody, until it is known. */
  setPeople(people: Readonly<Partial<Record<FolkId, FolkWords>>>): void {
    this.people = people;
  }
  /** What a click on a character opens: a keeper, its venue; a resident, a conversation. */
  target(folk: Folk): SceneTarget | null {
    if (isResident(folk.id)) return { kind: 'folk', id: folk.id };
    const house = this.houses.get(folk.id);
    return house ? { kind: 'object', id: house } : null;
  }
  /** The name a character shows: only near the person, and only once the quarter has words. */
  label(folk: Folk, person: Point): string | null {
    const name = this.people[folk.id]?.name;
    if (!name) return null;
    const near = Math.hypot(folk.position.x - person.x, folk.position.y - person.y);
    return near <= FOLK_ATTEND_RADIUS ? name : null;
  }
  /**
   * A character as it looks now: four steps of a walk, the frames of its gesture, its umbrella up
   * when `rain` falls on it.
   */
  sprite(folk: Folk, reducedMotion: boolean, rain = false): Sprite {
    const phase = folk.walking && !reducedMotion ? (Math.floor(folk.phase) % 8) & 6 : 0;
    const gesture = reducedMotion ? still(folk.gesture) : folk.gesture;
    const heading = folk.heading ?? folk.facing * 2;
    const pose = folk.pose ? folk.pose.kind + folk.pose.elevation : 'stand';
    const hold = rain ? umbrellaHold(folk.work) : null;
    const key =
      folk.id + ':' + heading + ':' + phase + ':' + pose + ':' + gestureKey(gesture) + ':' + hold;
    return this.sprites.get(key, () =>
      paintFolk(
        {
          appearance: folk.appearance,
          kit: folk.kit,
          heading,
          phase,
          pose: folk.pose,
          gesture,
          // The quarter's cast is the list the colours were shared out over: every one has its own.
          umbrella: hold ? { hold, colour: this.umbrellas.get(folk.id)! } : null,
        },
        FOLK_RATIO
      )
    );
  }
  get bytes(): number {
    return this.sprites.bytes;
  }
  clear(): void {
    this.sprites.clear();
  }
}
