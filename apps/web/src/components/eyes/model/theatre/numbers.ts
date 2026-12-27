/**
 * Every number a body can be moved by, whoever gives it: a scene writes them as tracks, the
 * person's hand gives them as it goes. `L` and `R` are the viewer's left and right, as
 * everywhere in the rig. Lengths are units of the model, angles degrees.
 *
 * The value is what the number is worth when nobody gives it: what rests at 0 adds up, what
 * rests at 1 multiplies.
 */
export const NUMBERS = {
  // ---- where it is, and how it stands
  /** To the viewer's right, above the floor, towards the viewer. */
  x: 0,
  y: 0,
  z: 0,
  /** Its top goes to the right, its top comes forward, it turns to the right. Each has a second
   * voice, for a rocking laid over a longer move. */
  lean: 0,
  sway: 0,
  bow: 0,
  fold: 0,
  spin: 0,
  turn: 0,
  /** How far a rigid body sinks on its legs, then on its neck, from 0 to 1. */
  press: 0,
  sink: 0,
  /** Height against width of a soft body; the size of the whole; how thick it is. */
  sq: 1,
  big: 1,
  flat: 1,
  /** It trembles, by this much. */
  shake: 0,
  /** It falls on its side, from 0 to 1. */
  fall: 0,

  // ---- its head
  tilt: 0,
  nod: 0,
  yaw: 0,

  // ---- its legs: swung forward, spread, lifted
  pitchL: 0,
  pitchR: 0,
  outL: 0,
  outR: 0,
  liftL: 0,
  liftR: 0,

  // ---- its arms: raised, brought forward, bent, the bend turned to the viewer, the wrist
  raiseL: 0,
  raiseR: 0,
  forwardL: 0,
  forwardR: 0,
  bendL: 0,
  bendR: 0,
  twistL: 0,
  twistR: 0,
  wristL: 0,
  wristR: 0,

  // ---- its face, over the expression it wears
  gazeX: 0,
  gazeY: 0,
  /** Both lids, then each; an eye that opens when the other stays shut. */
  lids: 0,
  lidL: 0,
  lidR: 0,
  openL: 0,
  openR: 0,
  /** Eyes that smile. */
  glad: 0,
  brows: 0,
  browL: 0,
  browR: 0,
  frown: 0,
  frownL: 0,
  frownR: 0,
  pupils: 1,
  curve: 0,
  wide: 1,
  skew: 0,
  open: 0,
  glow: 1,
  /** A brow put back crooked: turned, then lifted; or gone. */
  crookL: 0,
  crookR: 0,
  crookHighL: 0,
  crookHighR: 0,
  baldL: 0,
  baldR: 0,
  /** One eye seen bigger. */
  zoomL: 1,
  zoomR: 1,
  /** The whole face smaller, and anywhere on its screen. */
  small: 1,
  aside: 0,
  above: 0,

  // ---- what is light on it: a leaf, a curl, a tie, then a ring, then a key
  leaf: 0,
  ringLean: 0,
  ringBow: 0,
  ringHigh: 0,
  key: 0,
  /** It no longer wears it. */
  bare: 0,
  /** What hangs no longer swings. */
  stiff: 0,
} as const;
export type BodyNumber = keyof typeof NUMBERS;
export const BODY_NUMBERS = Object.keys(NUMBERS) as readonly BodyNumber[];

/** Turns that may have gone all the way round: what is left of them is all that counts. */
export const TURNS: ReadonlySet<string> = new Set<BodyNumber>(['spin', 'turn', 'yaw']);

export type Numbers = Readonly<Partial<Record<BodyNumber, number>>>;
/** What a body is told at one instant. */
export type Reading = (name: BodyNumber) => number;

/** Two givers heard together. */
export const together = (name: BodyNumber, a: number, b: number | undefined): number => {
  if (b === undefined) return a;
  return NUMBERS[name] === 1 ? a * b : a + b;
};

/** What goes the other way when a scene is played facing the other side of the room. */
const FLIPPED: ReadonlySet<BodyNumber> = new Set([
  'x',
  'lean',
  'sway',
  'spin',
  'turn',
  'tilt',
  'yaw',
  'gazeX',
  'skew',
  'crookL',
  'crookR',
  'aside',
  'leaf',
  'ringLean',
]);
const isNumber = (name: string): name is BodyNumber => name in NUMBERS;
/** The number to read on the other side of the mirror. */
function across(name: BodyNumber): BodyNumber {
  const other = name.replace(/[LR]$/, side => (side === 'L' ? 'R' : 'L'));
  return isNumber(other) ? other : name;
}
const MIRROR = new Map(
  BODY_NUMBERS.map(name => [name, { name: across(name), sign: FLIPPED.has(name) ? -1 : 1 }])
);
/** The same reading, seen in a mirror. */
export const mirrored =
  (read: Reading): Reading =>
  name => {
    const there = MIRROR.get(name);
    return there ? there.sign * read(there.name) : 0;
  };
