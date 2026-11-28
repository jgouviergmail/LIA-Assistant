/**
 * The small umbrella the quarter's people and LIA open when it rains and they are out under the
 * sky (owner's request, 24 Nov: « quand il pleut, que tous les avatars et LIA aient un petit
 * parapluie quand ils sont en extérieur, pas les avatars des utilisateurs »). The person's own
 * avatar and the visitors' never carry one: what they look like is theirs to choose.
 *
 * A character of the quarter holds it in the hand its work leaves free, that arm raised beside
 * its head, the canopy over it; the street musician, whose two hands play, wears his on his hat.
 * LIA holds its own up beside its big head, the colour of the one its face opens in the chat. All
 * of it is drawn into the bodies' own sprites and strokes: no texture of its own.
 */
import type { Atmosphere } from '../atmosphere';
import { AVATAR_COLORS, type AvatarAppearance } from '../avatar-catalogue';
import type { FolkWork } from '../quarter-folk';
import { keepsDry } from '../shelter';
import type { Actor, WorldDefinition } from '../types';
import type { MeshPoint } from './actor-mesh';
import { LIA_CUTOUTS } from './lia-cutout';
import { shade } from './painter';

/** Which hand holds a character's umbrella; a hat, when both hands are at work. */
export type UmbrellaHold = 'right' | 'left' | 'hat';

/** Whether a character is out under falling rain: it rains, and nothing covers it. */
export function underRain(
  world: WorldDefinition,
  weather: Atmosphere['weather'],
  actor: Pick<Actor, 'position' | 'pose'>
): boolean {
  return weather === 'rain' && !keepsDry(world, actor);
}

/**
 * Which hand a character holds its umbrella in: the one its work leaves free. The dog walker
 * holds her leash and the painter his brush in the right; the musician's two hands play.
 */
export function umbrellaHold(work: FolkWork): UmbrellaHold {
  if (work === 'strum') return 'hat';
  return work === 'lead' || work === 'paint' ? 'left' : 'right';
}

/** The umbrellas of the quarter, one colour each, told apart by who holds them. */
const CANOPIES = [
  '#c8462b',
  '#2f4f86',
  '#3f7a52',
  '#d9a13a',
  '#7a4b8c',
  '#2b7a78',
  '#2f3338',
  '#d65f8f',
  '#4b9bd3',
];
/**
 * How far apart an umbrella's colour stands from a hair's or a hat's under it, at least, on the
 * « redmean » measure (0 to 765): closer, the canopy reads as the hair it covers.
 */
export const UMBRELLA_APART = 170;

/** How far apart two colours look, on the « redmean » weighting of their channels. */
export function colourGap(a: string, b: string): number {
  const channels = (colour: string) => [1, 3, 5].map(at => parseInt(colour.slice(at, at + 2), 16));
  const [r1, g1, b1] = channels(a),
    [r2, g2, b2] = channels(b);
  const mean = (r1 + r2) / 2;
  return Math.sqrt(
    (2 + mean / 256) * (r1 - r2) ** 2 +
      4 * (g1 - g2) ** 2 +
      (2 + (255 - mean) / 256) * (b1 - b2) ** 2
  );
}

/** What of a character shows right under its umbrella: its hair, and the hat it wears. */
export type UmbrellaLook = Pick<
  AvatarAppearance,
  'hair' | 'hair_color' | 'headwear' | 'headwear_color'
>;

/**
 * The umbrellas of a cast: each character's colour, the same every time, never one its hair or
 * its hat is near, which the canopy would read as (owner, 25 Nov: « évite les parapluies de la
 * même couleur que les cheveux »), and the town's colours shared out evenly: each in turn takes,
 * of those that stand apart from its hair and its hat, the one the fewest hold so far.
 */
export function umbrellaColours(
  cast: readonly { readonly id: string; readonly look: UmbrellaLook }[]
): ReadonlyMap<string, string> {
  const held = new Map<string, number>(CANOPIES.map(colour => [colour, 0]));
  const colours = new Map<string, string>();
  for (const { id, look } of cast) {
    const under = [
      ...(look.hair === 'bald' ? [] : [AVATAR_COLORS[look.hair_color]]),
      ...(look.headwear === 'none' ? [] : [AVATAR_COLORS[look.headwear_color]]),
    ];
    let chosen = CANOPIES[0],
      fewest = Infinity;
    for (const colour of CANOPIES) {
      const count = held.get(colour) ?? 0;
      if (count >= fewest || under.some(other => colourGap(colour, other) < UMBRELLA_APART))
        continue;
      chosen = colour;
      fewest = count;
    }
    held.set(chosen, (held.get(chosen) ?? 0) + 1);
    colours.set(id, chosen);
  }
  return colours;
}

/** What draws an umbrella into a body's mesh: its boxes and its canopy's sloping panels. */
export interface UmbrellaMesh {
  box(x: number, y: number, z: number, w: number, d: number, h: number, color: string): void;
  slope(points: readonly MeshPoint[], color: string): void;
}

const WOOD = '#5b3a23';
const FERRULE = '#d9d2c3';
/**
 * The canopy, in a body's own frame: its rim over the head and any hat, a ring part way up that
 * rounds it, its tip; how far it reaches round, and in how many panels.
 */
export const CANOPY = { rim: 2.34, ring: 2.5, tip: 2.6, radius: 0.62, inner: 0.36, panels: 8 };
/** Where a canopy stands over its holder: between the hand that holds it and the head. */
const OVER: Readonly<Record<UmbrellaHold, { x: number; y: number }>> = {
  right: { x: 0.32, y: 0.5 },
  left: { x: 0.74, y: 0.5 },
  hat: { x: 0.53, y: 0.51 },
};
/** Where an arm's hand holds the shaft, beside the head, for an arm hanging at `x`. */
export function shaftOf(x: number): number {
  return x + 0.085;
}
/** How high the hand that holds the shaft stands, and the shaft's crook under it. */
const GRIP = 1.16;
const CROOK = 0.9;

/**
 * An umbrella in a body's mesh: the canopy in two tones of panels round its tip, its ferrule on
 * top and, held, the shaft from below the hand up under the canopy, its crook hooked below.
 * `x` is where the holding arm hangs; `bob`, how far the body sits above its standing height.
 */
export function meshUmbrella(
  mesh: UmbrellaMesh,
  hold: UmbrellaHold,
  x: number,
  bob: number,
  colour: string
): void {
  const { x: cx, y: cy } = OVER[hold];
  const ring = (radius: number, z: number, i: number): MeshPoint => {
    const angle = ((i % CANOPY.panels) / CANOPY.panels) * Math.PI * 2 + Math.PI / CANOPY.panels;
    return [cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius, z + bob];
  };
  const tip: MeshPoint = [cx, cy, CANOPY.tip + bob];
  for (let i = 0; i < CANOPY.panels; i++) {
    const tone = i % 2 ? shade(colour, -16) : colour;
    mesh.slope(
      [
        ring(CANOPY.radius, CANOPY.rim, i),
        ring(CANOPY.radius, CANOPY.rim, i + 1),
        ring(CANOPY.inner, CANOPY.ring, i + 1),
        ring(CANOPY.inner, CANOPY.ring, i),
      ],
      tone
    );
    mesh.slope(
      [ring(CANOPY.inner, CANOPY.ring, i), ring(CANOPY.inner, CANOPY.ring, i + 1), tip],
      shade(tone, 8)
    );
  }
  mesh.box(cx - 0.02, cy - 0.02, CANOPY.tip + bob, 0.04, 0.04, 0.09, FERRULE);
  if (hold === 'hat') {
    // Worn: a stem from the crown of the head, or of the hat over it, up under the canopy.
    mesh.box(cx - 0.025, cy - 0.025, 2.2 + bob, 0.05, 0.05, CANOPY.rim - 2.2, WOOD);
    return;
  }
  const shaft = shaftOf(x);
  mesh.box(shaft - 0.02, 0.48, CROOK + 0.06 + bob, 0.04, 0.04, CANOPY.ring - CROOK - 0.06, WOOD);
  // The crook under the hand, turned away from the body.
  mesh.box(shaft - 0.02, 0.48, CROOK + bob, 0.04, 0.16, 0.06, WOOD);
  mesh.box(shaft - 0.02, 0.6, CROOK + 0.06 + bob, 0.04, 0.04, 0.06, WOOD);
}

/** An arm raised beside the head, the hand round the shaft at `GRIP`, the sleeve at the side. */
export function umbrellaArm(
  mesh: Pick<UmbrellaMesh, 'box'>,
  x: number,
  bob: number,
  cloth: string,
  skin: string
): void {
  mesh.box(x, 0.32, 0.86 + bob, 0.17, 0.24, 0.3, cloth);
  mesh.box(x + 0.015, 0.46, 0.98 + bob, 0.14, 0.15, GRIP - 0.98 + 0.04, skin);
  mesh.box(x + 0.005, 0.42, GRIP + bob, 0.16, 0.18, 0.13, skin);
}

/** How high over its foot point a name plate stands over an umbrella, in scene pixels. */
export const UMBRELLA_PLATE = 100;
/** A name plate's height over a character's foot point, raised over its umbrella if it holds one. */
export function plateOver(offset: number, umbrella: boolean): number {
  return umbrella ? Math.max(offset, UMBRELLA_PLATE) : offset;
}

// --- LIA's umbrella, painted over its cut-out body in the pixels of an atlas frame. ----------

/** How much higher LIA's name plate and bubble rise over the umbrella it holds, in scene pixels. */
export const LIA_UMBRELLA_RISE = 20;
/** LIA's umbrella: the teal of the one its face opens in the chat. */
const LIA_CANOPY = '#2c7482';

/** How LIA holds its umbrella in one view: its near arm raised, the hand, the canopy over its head. */
export interface LiaUmbrella {
  /** How far the near arm turns about its shoulder to raise the hand. */
  readonly angle: number;
  /** Where the hand that holds the shaft is, in frame pixels. */
  readonly hand: readonly [x: number, y: number];
  /** The canopy: the middle of its rim, its half-width and how high it rises over the rim. */
  readonly centre: number;
  readonly rim: number;
  readonly half: number;
  readonly rise: number;
}

/** Where the near arm's hand points, raised: out to the side, a little over the shoulder. */
const RAISED_LEFT = (198 * Math.PI) / 180;
const RAISED_RIGHT = (-18 * Math.PI) / 180;
/** How far along the arm, from its shoulder, its fist closes on the shaft. */
const HAND_SHARE = 0.72;
/** How far the canopy leans toward the side it is held from, as a share of the way to the shaft. */
const CANOPY_LEAN = 0.28;

/**
 * How LIA holds its umbrella in a view: its near arm raised out to the side so that the shaft
 * rises beside its head, never before its visor, and the canopy over the head, wider than it.
 */
export function liaUmbrella(view: number, width: number): LiaUmbrella {
  const arm = (LIA_CUTOUTS[view] ?? LIA_CUTOUTS[1]).arms[1];
  const [px, py] = arm.pivot;
  let tip = arm.polygon[0],
    reach = 0;
  for (const point of arm.polygon) {
    const length = Math.hypot(point[0] - px, point[1] - py);
    if (length > reach) {
      reach = length;
      tip = point;
    }
  }
  const hanging = Math.atan2(tip[1] - py, tip[0] - px);
  const target = tip[0] < px ? RAISED_LEFT : RAISED_RIGHT;
  let angle = target - hanging;
  while (angle > Math.PI) angle -= Math.PI * 2;
  while (angle <= -Math.PI) angle += Math.PI * 2;
  // The fist is inside the arm's outline, short of its far edge: the shaft goes through it.
  const grip = reach * HAND_SHARE;
  const hand: readonly [number, number] = [
    px + Math.cos(target) * grip,
    py + Math.sin(target) * grip,
  ];
  return {
    angle,
    hand,
    // Held by its side, the canopy leans that way: over the head, its shaft a third of the way in.
    centre: width / 2 + (hand[0] - width / 2) * CANOPY_LEAN,
    rim: 8,
    half: width * 0.54,
    rise: 112,
  };
}

/** The shaft, from below the hand up under the canopy, and its crook: drawn behind the head. */
export function paintLiaShaft(c: CanvasRenderingContext2D, umbrella: LiaUmbrella): void {
  const [x, y] = umbrella.hand;
  c.save();
  c.strokeStyle = WOOD;
  c.lineCap = 'round';
  c.lineWidth = 11;
  c.beginPath();
  c.moveTo(x, y + 26);
  c.lineTo(x, umbrella.rim + 8);
  c.stroke();
  // The crook, hooked down and up again, turned away from the body.
  const away = x < umbrella.centre ? -1 : 1;
  c.beginPath();
  if (away > 0) c.arc(x + 16, y + 26, 16, Math.PI, 0, true);
  else c.arc(x - 16, y + 26, 16, 0, Math.PI, false);
  c.stroke();
  c.restore();
}

/**
 * The canopy over LIA's head: six panels from its tip to its rim, rounded at the shoulders,
 * scalloped between their ribs, lit from the left, and the ferrule on top.
 */
export function paintLiaCanopy(c: CanvasRenderingContext2D, umbrella: LiaUmbrella): void {
  const { centre: cx, rim, half, rise } = umbrella;
  const apex = rim - rise,
    panels = 6;
  const at = (i: number) => cx - half + ((2 * half) / panels) * i;
  c.save();
  c.lineJoin = 'round';
  for (let i = 0; i < panels; i++) {
    const left = at(i),
      right = at(i + 1);
    c.beginPath();
    c.moveTo(cx, apex);
    c.quadraticCurveTo(left, apex, left, rim);
    c.quadraticCurveTo((left + right) / 2, rim + 18, right, rim);
    c.quadraticCurveTo(right, apex, cx, apex);
    c.closePath();
    const light = 14 - Math.round((28 * i) / (panels - 1)) + (i % 2 ? -8 : 0);
    c.fillStyle = shade(LIA_CANOPY, light);
    c.fill();
    c.strokeStyle = shade(LIA_CANOPY, -42);
    c.lineWidth = 3;
    c.stroke();
  }
  c.strokeStyle = FERRULE;
  c.lineWidth = 9;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(cx, apex);
  c.lineTo(cx, apex - 26);
  c.stroke();
  c.restore();
}
