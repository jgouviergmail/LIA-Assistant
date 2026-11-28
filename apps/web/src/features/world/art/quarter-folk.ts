/**
 * The language quarter's characters drawn (`quarter-folk.ts`): a person of the avatar vocabulary
 * with what it wears or carries added to the same mesh, so an apron, a guitar or a map is lit,
 * sorted and turned with its body and baked into the same bounded sprite; and the dog walker's
 * dog, drawn every frame in a few strokes like the square's pigeons, without a texture.
 */
import { project } from '../geometry';
import type { AvatarAppearance } from '../avatar-catalogue';
import type { PersonInteraction } from '../decor-presentation';
import type { PoseSlot } from '../pose-slots';
import type { FolkDog, FolkKit } from '../quarter-folk';
import type { Point } from '../types';
import { actorPoint } from './actor-direction';
import type { MeshBuilder } from './actor-mesh';
import { shade, type Sprite } from './painter';
import { personMesh } from './person';
import { meshUmbrella, type UmbrellaHold } from './umbrella';

/** What a sprite of a character depends on, and nothing else. */
export interface FolkFigure {
  readonly appearance: AvatarAppearance;
  readonly kit: FolkKit;
  readonly heading: number;
  readonly phase: number;
  readonly pose: PoseSlot | null | undefined;
  readonly gesture: PersonInteraction | undefined;
  /** The umbrella it holds up in the rain, out under the sky; null when it needs none. */
  readonly umbrella: { readonly hold: UmbrellaHold; readonly colour: string } | null;
}
/**
 * Adds a kit to a person's mesh: `bob` lifts it with the body, a seat puts it on the knees;
 * `umbrella`, the hand an umbrella takes, which the kit leaves to it.
 */
type Kit = (
  mesh: MeshBuilder,
  bob: number,
  seated: boolean,
  gesture: PersonInteraction | undefined,
  umbrella: 'right' | 'left' | undefined
) => void;

const APRON = '#f2ece0';
const WOOD = '#7a4a2a';
/** A bib on the chest and, standing, a skirt hanging over the legs. */
const apron: Kit = (mesh, bob, seated) => {
  mesh.front(0.27, 0.772, 0.6 + bob, 0.48, 0.42, APRON);
  mesh.front(0.27, 0.772, 0.98 + bob, 0.48, 0.03, shade(APRON, -32));
  if (!seated) mesh.box(0.27, 0.82, 0.24 + bob, 0.48, 0.02, 0.36, APRON);
};
/** Where what is held stands, before the body: its near edge, a hand's breadth off the chest. */
const HELD_NEAR = 0.9;
const ROSEWOOD = '#4a2e1c';
/**
 * A guitar before the body, its soundboard toward whoever the musician faces: the lower bout on
 * his right hip, the upper toward the neck, and the neck out past his left side to its headstock,
 * so that it reads as a guitar at a glance and never as a box on his belly.
 */
const guitar: Kit = (mesh, bob) => {
  const y = HELD_NEAR,
    deep = 0.16,
    board = y + deep;
  mesh.box(0, y, 0.52 + bob, 0.42, deep, 0.56, '#d9a35a');
  mesh.box(0.42, y, 0.6 + bob, 0.26, deep, 0.4, '#d9a35a');
  mesh.front(0.27, board, 0.74 + bob, 0.13, 0.13, '#2a1a10');
  mesh.front(0.06, board, 0.74 + bob, 0.12, 0.05, ROSEWOOD);
  mesh.front(0.12, board, 0.8 + bob, 0.3, 0.012, '#efe2c4');
  mesh.box(0.68, y + 0.04, 0.78 + bob, 0.7, 0.08, 0.09, '#7a4f2c');
  mesh.front(0.7, y + 0.12, 0.8 + bob, 0.66, 0.05, ROSEWOOD);
  mesh.box(1.38, y + 0.03, 0.74 + bob, 0.17, 0.1, 0.17, '#3a2418');
  for (const peg of [0.77, 0.86]) mesh.front(1.42, y + 0.13, peg + bob, 0.09, 0.03, '#e8d9b0');
};
/**
 * The painter's brush, raised to the canvas or hanging, and the palette in the other hand, unless
 * that hand holds his umbrella.
 */
const brush: Kit = (mesh, bob, _seated, gesture, umbrella) => {
  const painting = gesture?.kind === 'paint';
  if (painting) {
    const lift = gesture.phase * 0.1;
    mesh.box(0.06, 0.84, 1.06 + lift + bob, 0.05, 0.2, 0.04, WOOD);
    mesh.box(0.06, 1.03, 1.06 + lift + bob, 0.05, 0.05, 0.04, '#c8462b');
  } else mesh.box(0.08, 0.36, 0.38 + bob, 0.04, 0.04, 0.22, WOOD);
  if (umbrella === 'left') return;
  const y = painting ? 0.6 : 0.36,
    z = (painting ? 0.8 : 0.62) + bob;
  mesh.box(0.78, y, z, 0.3, 0.22, 0.025, '#c79a62');
  for (const [dx, dy, colour] of [
    [0.04, 0.03, '#c8462b'],
    [0.12, 0.12, '#2f63a6'],
    [0.2, 0.04, '#e9b23c'],
  ] as const)
    mesh.box(0.78 + dx, y + dy, z + 0.025, 0.05, 0.05, 0.015, colour);
};
/**
 * What is printed on what is held open flat, as x, y, width, depth from its sheet's corner: a
 * box laid a hair over the sheet, so that the camera, looking down on it, reads it.
 */
type Print = readonly (readonly [number, number, number, number, string])[];
/** A street map: two parks, a lake, two roads crossing. */
const MAP_PRINT: Print = [
  [0.1, 0.06, 0.36, 0.17, '#9fca8f'],
  [0.82, 0.33, 0.26, 0.13, '#9fca8f'],
  [0.64, 0.06, 0.3, 0.18, '#9ccbe0'],
  [0.04, 0.27, 1.12, 0.04, '#d0784a'],
  [0.54, 0.02, 0.04, 0.46, '#d0784a'],
];
/** The map's sheet, unfolded wider than its reader, before the chest at arms' length. */
const SHEET = { x: -0.1, y: HELD_NEAR, z: 1.04, width: 1.2, depth: 0.5 } as const;
/** Lays print on a sheet's top; turned end to end, its marks swap corners. */
function print(
  mesh: MeshBuilder,
  sheet: { x: number; y: number; width: number; depth: number },
  z: number,
  marks: Print,
  turned = false
): void {
  for (const [x, y, width, depth, colour] of marks)
    mesh.box(
      sheet.x + (turned ? sheet.width - x - width : x),
      sheet.y + (turned ? sheet.depth - y - depth : y),
      z,
      width,
      depth,
      0.004,
      colour
    );
}
/**
 * A street map held open before the chest, read from above, its folds showing. The wrong way up
 * (phase 1) it is turned end to end: the lake where the park was, which the tourist finds
 * puzzling.
 */
const map: Kit = (mesh, bob, _seated, gesture) => {
  if (gesture?.kind !== 'hold') return;
  const z = SHEET.z + bob;
  mesh.box(SHEET.x, SHEET.y, z, SHEET.width, SHEET.depth, 0.02, '#f3ead3');
  print(
    mesh,
    SHEET,
    z + 0.02,
    [0.4, 0.8].map(fold => [fold * SHEET.width, 0, 0.012, SHEET.depth, '#d9ccad'] as const)
  );
  print(mesh, SHEET, z + 0.024, MAP_PRINT, gesture.phase === 1);
};
/** A page's lines of print, as on `MAP_PRINT`. */
const PAGE_LINES: Print = [0.06, 0.12, 0.18, 0.24, 0.3].map(
  row => [0.05, row, 0.26, 0.018, '#a39a8a'] as const
);
/** A book held open before the chest, its two pages up to the reader and to the camera. */
const book: Kit = (mesh, bob, _seated, gesture) => {
  if (gesture?.kind !== 'hold') return;
  const cover = { x: 0.08, y: HELD_NEAR, width: 0.84, depth: 0.4 },
    z = 1.0 + bob;
  mesh.box(cover.x, cover.y, z, cover.width, cover.depth, 0.03, '#2f5d62');
  for (const side of [0, 1]) {
    const page = {
      x: cover.x + 0.03 + side * (cover.width / 2 - 0.02),
      y: cover.y + 0.025,
      width: cover.width / 2 - 0.04,
      depth: cover.depth - 0.05,
    };
    mesh.box(page.x, page.y, z + 0.03, page.width, page.depth, 0.025, '#fbf6ea');
    print(mesh, page, z + 0.055, PAGE_LINES);
  }
};
/**
 * A laptop open on the knees, or held open on the forearms before the chest: its keyboard up,
 * its silver lid standing at the far end, its back toward whoever faces its user.
 */
const laptop: Kit = (mesh, bob, seated) => {
  const base = { x: 0.08, y: seated ? 0.6 : HELD_NEAR, width: 0.84, depth: 0.4 },
    z = (seated ? 0.66 : 0.94) + bob;
  mesh.box(base.x, base.y, z, base.width, base.depth, 0.035, '#aeb4bd');
  print(mesh, base, z + 0.035, [[0.07, 0.05, 0.7, 0.2, '#3d424a']]);
  const lid = base.y + base.depth - 0.035;
  mesh.box(base.x, lid, z + 0.035, base.width, 0.035, 0.28, '#cfd4db');
  mesh.front(base.x + base.width / 2 - 0.05, lid + 0.035, z + 0.15, 0.1, 0.09, '#8b929c');
};
/**
 * Two shopping bags, a leek out of one and a loaf out of the other: one in each hand, or both in
 * the left one while the right holds an umbrella.
 */
const bags: Kit = (mesh, bob, _seated, _gesture, umbrella) => {
  const [x, y] = umbrella === 'right' ? [0.86, 0.06] : [-0.07, 0.29];
  mesh.box(x, y, 0.14 + bob, 0.22, 0.3, 0.36, '#c9a46c');
  mesh.box(x + 0.05, y + 0.07, 0.5 + bob, 0.05, 0.05, 0.22, '#5e9a4a');
  mesh.box(0.86, 0.29 + (umbrella === 'right' ? 0.08 : 0), 0.14 + bob, 0.22, 0.3, 0.34, '#dccaa6');
  mesh.box(0.93, 0.34 + (umbrella === 'right' ? 0.08 : 0), 0.48 + bob, 0.06, 0.06, 0.3, '#d9a35a');
};
const KITS: Readonly<Record<FolkKit, Kit>> = {
  none: () => undefined,
  // The leash runs to the dog, which moves every frame: it is drawn with the dog.
  leash: () => undefined,
  apron,
  guitar,
  brush,
  map,
  book,
  laptop,
  bags,
};

/** Adds what a character wears or carries to its mesh: `bob` lifts it with the body. */
export function paintKit(
  mesh: MeshBuilder,
  kit: FolkKit,
  bob: number,
  seated: boolean,
  gesture: PersonInteraction | undefined,
  umbrella?: 'right' | 'left'
): void {
  KITS[kit](mesh, bob, seated, gesture, umbrella);
}

/**
 * A character as a sprite: its person, what it wears or carries, and in the rain its umbrella,
 * in one mesh.
 */
export function paintFolk(figure: FolkFigure, ratio: number): Sprite {
  const umbrella = figure.umbrella,
    hand = umbrella && umbrella.hold !== 'hat' ? umbrella.hold : undefined;
  const { mesh, bob } = personMesh(
    figure.phase,
    'violet',
    figure.heading,
    figure.pose,
    figure.appearance,
    figure.gesture,
    hand
  );
  paintKit(mesh, figure.kit, bob, figure.pose?.kind === 'sit', figure.gesture, hand);
  if (umbrella)
    meshUmbrella(mesh, umbrella.hold, hand === 'left' ? 0.84 : 0.02, bob, umbrella.colour);
  // Cut to what it covers: the quarter's people are many, and nothing is read back to trim them.
  return mesh.sprite(ratio, true);
}

/** Where the dog walker's right hand holds the leash, at her side: a point and its height. */
export function leashHand(position: Point, heading: number): { at: Point; z: number } {
  const hand = actorPoint({ x: 0.05, y: 0.24 }, heading);
  return { at: { x: position.x - 0.5 + hand.x, y: position.y - 0.5 + hand.y }, z: 0.6 };
}

const COAT = '#a0714c';
const DARK_COAT = '#6b4a32';
const CREAM = '#efe6d8';

/**
 * The dog, in profile toward the way it goes on screen: legs at a trot as it walks, the tail
 * wagging when it stops, a lead to its walker's hand. A few strokes a frame, no texture; a still
 * scene (reduced motion) neither trots nor wags.
 */
export function paintDog(
  c: CanvasRenderingContext2D,
  dog: FolkDog,
  hand: { at: Point; z: number } | null,
  still = false
): void {
  const at = project(dog.position);
  const angle = (dog.heading * Math.PI) / 4;
  const screen = Math.cos(angle) - Math.sin(angle);
  const flip = screen >= 0 ? 1 : -1;
  if (hand) {
    const held = project(hand.at, hand.z);
    c.strokeStyle = '#2b2f36';
    c.lineWidth = 0.9;
    c.beginPath();
    c.moveTo(held.x, held.y);
    c.quadraticCurveTo(
      (held.x + at.x) / 2,
      Math.max(held.y, at.y - 8) + 4,
      at.x + flip * 9,
      at.y - 9
    );
    c.stroke();
  }
  c.save();
  c.translate(at.x, at.y);
  c.scale(flip, 1);
  c.fillStyle = 'rgba(24,47,44,.2)';
  c.beginPath();
  c.ellipse(1, 1, 10, 3.2, 0, 0, Math.PI * 2);
  c.fill();
  const trot = dog.walking && !still ? Math.sin(dog.phase * 1.6) * 2.2 : 0;
  c.fillStyle = DARK_COAT;
  for (const [x, swing] of [
    [-6, trot],
    [-3, -trot],
    [4, -trot],
    [7, trot],
  ] as const)
    c.fillRect(x + swing * 0.5, -5, 2, 5.5);
  c.fillStyle = COAT;
  c.beginPath();
  c.ellipse(0, -7.5, 9.5, 4.6, 0, 0, Math.PI * 2);
  c.fill();
  c.fillStyle = CREAM;
  c.beginPath();
  c.ellipse(6.2, -6.2, 3.2, 3, 0, 0, Math.PI * 2);
  c.fill();
  c.fillStyle = COAT;
  c.beginPath();
  c.arc(10.2, -11.5, 3.9, 0, Math.PI * 2);
  c.fill();
  c.fillStyle = CREAM;
  c.beginPath();
  c.ellipse(13.6, -10.4, 2.5, 1.9, 0, 0, Math.PI * 2);
  c.fill();
  c.fillStyle = '#2b2422';
  c.fillRect(15.2, -11.2, 1.5, 1.4);
  c.fillRect(10.6, -13, 1.2, 1.2);
  c.fillStyle = DARK_COAT;
  c.beginPath();
  c.moveTo(7.6, -14.2);
  c.lineTo(9.8, -15.6);
  c.lineTo(9.4, -10.6);
  c.closePath();
  c.fill();
  const wag = dog.walking || still ? 0 : Math.sin(dog.phase * 2.4) * 2.2;
  c.strokeStyle = COAT;
  c.lineWidth = 2;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(-8.5, -9);
  c.quadraticCurveTo(-11, -12, -12 + wag * 0.4, -15 + wag);
  c.stroke();
  c.restore();
}
