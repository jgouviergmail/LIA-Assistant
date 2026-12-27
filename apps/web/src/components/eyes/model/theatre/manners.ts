/**
 * How each body carries itself: what its drawing decided and no measure can tell. Everything
 * that can be read on the model is measured instead (`anatomy.ts`), for both genders.
 */

/** Who is close to whom: a scene may play differently in a family, or belong to one alone. */
export type Family = 'robot' | 'butler' | 'sprite' | 'floating' | 'screen';

export interface Manner {
  readonly family: Family;
  /** How far the head goes by itself, in degrees; `null`: the head is the body. */
  readonly neck: { readonly tilt: number; readonly nod: number; readonly yaw: number } | null;
  /** What the head must keep covering around the neck: radii, as shares of half the trunk's
   * width. */
  readonly collar: readonly number[];
  /** A soft body squashes and stretches; a rigid one sinks on its legs and its neck. */
  readonly soft: boolean;
  readonly stands: 'feet' | 'base' | 'air';
  readonly arms: 'limbs' | 'buds' | null;
  /** Where the middle of the hand is, from the elbow (0) to its end (1). */
  readonly palm: number;
  /** How deep the legs and the neck may sink into the body. */
  readonly give: { readonly legs: number; readonly neck: number };
  /** What its light part does: a leaf or a curl wobbles, a key winds, a ring turns around it, a
   * tie stays at the collar. */
  readonly extra: 'wobbles' | 'winds' | 'orbits' | 'tied' | null;
  /** Where it puts a message away. */
  readonly slot: 'lid' | 'pocket' | 'belly' | 'ring' | 'glass';
  /** How it meets the person's hand: with its own, or with its brow when it has none. */
  readonly five: 'hand' | 'brow' | 'ring';
}

/** Nothing stops a robot's head. */
export const ALL_AROUND = 9999;
const NO_GIVE = { legs: 0, neck: 0 } as const;
const HEAD_IS_BODY = { neck: null, collar: [] } as const;

const sprite: Manner = {
  ...HEAD_IS_BODY,
  family: 'sprite',
  soft: true,
  stands: 'feet',
  arms: 'buds',
  palm: 0.5,
  give: NO_GIVE,
  extra: 'wobbles',
  slot: 'belly',
  five: 'brow',
};
const floating: Manner = {
  ...HEAD_IS_BODY,
  family: 'floating',
  soft: true,
  stands: 'air',
  arms: null,
  palm: 0.5,
  give: NO_GIVE,
  extra: null,
  slot: 'belly',
  five: 'brow',
};

export const MANNERS = {
  bip: {
    family: 'robot',
    neck: { tilt: 13, nod: 10, yaw: ALL_AROUND },
    collar: [0.54, 0.69, 0.8],
    soft: false,
    stands: 'feet',
    arms: 'limbs',
    palm: 0.64,
    give: { legs: 0.07, neck: 0.05 },
    extra: null,
    slot: 'lid',
    five: 'hand',
  },
  boulon: {
    ...HEAD_IS_BODY,
    family: 'robot',
    soft: false,
    stands: 'feet',
    arms: 'limbs',
    palm: 0.74,
    give: { legs: 0.07, neck: 0 },
    extra: 'winds',
    slot: 'lid',
    five: 'hand',
  },
  oscar: {
    family: 'butler',
    neck: { tilt: 14, nod: 14, yaw: 62 },
    collar: [0.22],
    soft: false,
    stands: 'feet',
    arms: 'limbs',
    palm: 0.755,
    give: { legs: 0.05, neck: 0.03 },
    extra: 'tied',
    slot: 'pocket',
    five: 'hand',
  },
  moss: sprite,
  lumen: sprite,
  spirit: { ...sprite, stands: 'base' },
  nimbo: floating,
  orbit: { ...floating, soft: false, extra: 'orbits', slot: 'ring', five: 'ring' },
  monitor: {
    ...HEAD_IS_BODY,
    family: 'screen',
    neck: { tilt: 11, nod: 18, yaw: ALL_AROUND },
    soft: false,
    stands: 'base',
    arms: null,
    palm: 0.5,
    give: { legs: 0, neck: 0.1 },
    extra: null,
    slot: 'glass',
    five: 'brow',
  },
} as const satisfies Record<string, Manner>;
export type BodyName = keyof typeof MANNERS;
