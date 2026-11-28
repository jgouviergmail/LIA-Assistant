/**
 * The little theatre: a gilded proscenium, a stage with its footlights, red seats,
 * the wings. Everything here is furniture baked once into a sprite: no actor, no
 * words, no private state and no per-frame effect. What moves or glows is declared
 * elsewhere (the night fixtures, the scene's small lives).
 */
import type { WorldProp } from '../types';
import type { Painter } from './painter';
import { WOOD, DARK } from './palette';
import { oriented, ownMeasures, type Oriented } from './oriented';

const GOLD = '#c9a55a';
const GOLD_DEEP = '#9c7a3c';
const GOLD_LIGHT = '#e6cd8a';
const VELVET = '#a83c45';
const VELVET_DEEP = '#7f2c38';
const VELVET_DARK = '#5f2230';
const IRON = '#3b4447';
/** The painted evening of the backcloth, from the horizon up. */
const SKY = ['#f2c9a0', '#e6b3a6', '#b79fc0', '#7d84b6', '#4c5b98'] as const;

/** Where the footlights stand along the front of the stage, in stage units. */
export function footlights(stage: WorldProp): number[] {
  const { width } = ownMeasures(stage);
  const count = Math.max(2, Math.round(width));
  return Array.from({ length: count }, (_, i) => (i + 0.5) * (width / count));
}
/** The ghost light: the one bulb a theatre leaves burning on its empty stage. */
export const GHOST_LIGHT = { x: 6.4, y: 1.3, z: 1.32 } as const;

function paintGhostLight(q: Oriented, top: number): void {
  const { x, y } = GHOST_LIGHT;
  q.softBox(x - 0.12, y - 0.12, top, 0.24, 0.24, 0.05, '#2d3436', 0.03);
  q.box(x - 0.025, y - 0.025, top + 0.05, 0.05, 0.05, 1.15, IRON);
  q.box(x - 0.07, y - 0.07, top + 1.2, 0.14, 0.14, 0.2, '#fff1c0');
  q.box(x - 0.055, y - 0.055, top + 1.4, 0.11, 0.11, 0.04, IRON);
}
/** A bouquet somebody threw to the empty stage; nobody has dared to pick it up. */
function paintBouquet(q: Oriented, top: number): void {
  const z = top + 0.01;
  q.surface(3.02, 3.12, z, 0.34, 0.05, '#4f8a55');
  q.surface(3.06, 3.2, z, 0.3, 0.04, '#5c9a5f');
  q.surface(3.3, 3.04, z + 0.001, 0.16, 0.24, '#f3ead8');
  for (const [x, y, colour] of [
    [3.32, 3.02, '#d8455a'],
    [3.4, 3.1, '#f0c14b'],
    [3.3, 3.16, '#d8455a'],
    [3.4, 3.22, '#e77f9a'],
  ] as const)
    q.box(x, y, z, 0.07, 0.07, 0.05, colour);
}
function paintTrapdoor(q: Oriented, top: number): void {
  const z = top + 0.006,
    edge = '#5d4030';
  q.surface(1.1, 0.8, z, 0.9, 0.03, edge);
  q.surface(1.1, 1.67, z, 0.9, 0.03, edge);
  q.surface(1.1, 0.8, z, 0.03, 0.9, edge);
  q.surface(1.97, 0.8, z, 0.03, 0.9, edge);
  q.surface(1.5, 1.2, z + 0.001, 0.1, 0.1, GOLD);
}
export function paintTheatreStage(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  const top = o.height,
    front = q.depth;
  q.box(0, 0, 0, q.width, front, top, WOOD);
  for (let x = 0.5; x < q.width; x += 0.5)
    q.surface(x, 0.06, top + 0.005, 0.018, front - 0.12, '#74533c');
  // The apron: dark panelling under a gilt moulding, on both faces the hall sees.
  q.panel(0, front + 0.001, 0, q.width, top, '#5a3b2e');
  for (let x = 0; x < q.width; x += 1)
    q.panel(x + 0.08, front + 0.002, 0.05, 0.84, top - 0.13, '#6d4838');
  q.panel(0, front + 0.003, top - 0.05, q.width, 0.05, GOLD);
  q.panel(q.width + 0.001, 0, 0, front, top, '#4b3126', true);
  q.panel(q.width + 0.002, 0, top - 0.05, front, 0.05, GOLD_DEEP, true);
  // Rehearsal marks, left where the last cast stood.
  for (const x of [2, 5.5]) {
    q.surface(x, 2.1, top + 0.02, 0.6, 0.055, '#f3dfb7');
    q.surface(x + 0.27, 1.83, top + 0.02, 0.055, 0.6, '#f3dfb7');
  }
  paintTrapdoor(q, top);
  paintBouquet(q, top);
  paintGhostLight(q, top);
  // The prompter's hood, then the footlights: brass shells with their backs to the hall.
  q.softBox(q.width / 2 - 0.45, front - 0.52, top, 0.9, 0.36, 0.2, '#3d2a22', 0.06);
  for (const x of footlights(o)) {
    q.softBox(x - 0.12, front - 0.2, top, 0.24, 0.13, 0.1, '#b8924e', 0.03);
    q.surface(x - 0.08, front - 0.2, top + 0.101, 0.16, 0.04, '#ffe9a8');
  }
}

/** The backcloth: a painted evening, two hills, and a cardboard moon on its string. */
function paintBackcloth(q: Oriented, head: number): void {
  const band = (head - 0.1) / SKY.length;
  SKY.forEach((colour, i) => q.panel(0.2, 0.1, 0.1 + i * band, q.width - 0.4, band + 0.01, colour));
  const y = 0.101;
  q.polygon(
    [
      q.at(0.2, y, 0.1),
      q.at(0.2, y, 0.72),
      q.at(1.5, y, 1.02),
      q.at(2.7, y, 0.78),
      q.at(3.7, y, 0.1),
    ],
    '#6f9a6c'
  );
  q.polygon(
    [
      q.at(2.9, y, 0.1),
      q.at(2.9, y, 0.5),
      q.at(4.7, y, 0.92),
      q.at(6.3, y, 0.66),
      q.at(q.width - 0.2, y, 0.86),
      q.at(q.width - 0.2, y, 0.1),
    ],
    '#588a62'
  );
  q.onFront(4.9, 0.102, 1.95, c => {
    // The string shows, and the moon hangs a little crooked: it is a prop.
    c.strokeStyle = '#3d3f5c';
    c.lineWidth = 0.6;
    c.beginPath();
    c.moveTo(1, -8);
    c.lineTo(3, -(head - 1.95) * 32);
    c.stroke();
    c.fillStyle = '#f5ecc8';
    c.beginPath();
    c.arc(0, 0, 9, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = '#e3d6a4';
    c.beginPath();
    c.arc(3, -2, 2.2, 0, Math.PI * 2);
    c.arc(-3, 3, 1.5, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = '#fdf6d8';
    for (const [sx, sy] of [
      [-112, -6],
      [-84, 8],
      [-52, -14],
      [-30, 6],
      [30, -10],
      [46, 10],
    ])
      c.fillRect(sx, sy, 2, 2);
  });
}
/** Velvet gathered to one side: it falls full from the top and is tied in at the waist. */
function paintDrape(q: Oriented, from: number, towards: 1 | -1, head: number): void {
  const tiers: [low: number, high: number, width: number][] = [
    [0.05, 1.0, 0.75],
    [1.12, 1.7, 1.15],
    [1.7, head, 1.55],
  ];
  for (const [low, high, width] of tiers) {
    const folds = Math.round(width / 0.26),
      each = width / folds;
    for (let fold = 0; fold < folds; fold++) {
      const x = towards === 1 ? from + fold * each : from - (fold + 1) * each;
      q.box(
        x,
        0.14 + (fold % 2) * 0.06,
        low,
        each + 0.01,
        0.22,
        high - low,
        fold % 2 ? VELVET : VELVET_DEEP
      );
    }
  }
  // The tie-back cord at the waist, and its tassel.
  const x = towards === 1 ? from : from - 0.77;
  q.box(x, 0.135, 1.0, 0.77, 0.27, 0.12, VELVET_DARK);
  q.panel(x, 0.406, 1.03, 0.77, 0.05, GOLD);
  q.box(towards === 1 ? from + 0.66 : from - 0.74, 0.34, 0.74, 0.07, 0.07, 0.28, GOLD);
}
/** Comedy and tragedy, side by side on their gilt cartouche. */
function paintMasks(q: Oriented, x: number, z: number): void {
  q.onFront(x, 0.502, z, c => {
    c.fillStyle = GOLD_LIGHT;
    c.beginPath();
    c.ellipse(0, 0, 15, 9, 0, 0, Math.PI * 2);
    c.fill();
    c.strokeStyle = GOLD_DEEP;
    c.lineWidth = 1;
    c.stroke();
    for (const [dx, face, smile] of [
      [-6, '#f6efdd', true],
      [6, '#3a2a30', false],
    ] as const) {
      c.fillStyle = face;
      c.beginPath();
      c.ellipse(dx, 0, 4.4, 5.6, 0, 0, Math.PI * 2);
      c.fill();
      c.fillStyle = smile ? '#3a2a30' : '#f6efdd';
      c.fillRect(dx - 2.6, -2.2, 1.6, 1.2);
      c.fillRect(dx + 1, -2.2, 1.6, 1.2);
      c.strokeStyle = smile ? '#3a2a30' : '#f6efdd';
      c.lineWidth = 0.9;
      c.beginPath();
      // One mouth turns up, the other down.
      if (smile) c.arc(dx, 0.6, 2.4, 0.15 * Math.PI, 0.85 * Math.PI);
      else c.arc(dx, 4.4, 2.4, 1.15 * Math.PI, 1.85 * Math.PI);
      c.stroke();
    }
  });
}
/** The pelmet: a deep red band, its swags, a gold fringe and the two masks. */
function paintPelmet(q: Oriented, o: WorldProp, head: number): void {
  q.box(0.2, 0.1, head, q.width - 0.4, 0.4, o.height - head, VELVET_DEEP);
  const swags = Math.round((q.width - 0.4) / 0.95),
    each = (q.width - 0.4) / swags;
  for (let swag = 0; swag < swags; swag++) {
    const x = 0.2 + swag * each;
    q.polygon(
      [
        q.at(x, 0.501, head + 0.02),
        q.at(x + each * 0.2, 0.501, head - 0.14),
        q.at(x + each * 0.5, 0.501, head - 0.2),
        q.at(x + each * 0.8, 0.501, head - 0.14),
        q.at(x + each, 0.501, head + 0.02),
      ],
      swag % 2 ? VELVET : VELVET_DARK
    );
    q.panel(x + each - 0.03, 0.502, head - 0.17, 0.06, 0.19, GOLD);
  }
  q.panel(0.2, 0.502, head, q.width - 0.4, 0.045, GOLD);
  paintMasks(q, q.width / 2, head + (o.height - head) / 2 + 0.02);
}
export function paintTheatreCurtain(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  const head = o.height - 0.5;
  // Back to front, left to right: what stands nearer the hall is painted later.
  q.box(0, 0.05, 0, 0.2, 0.45, o.height, GOLD);
  q.box(0, 0.05, 0, 0.2, 0.45, 0.14, GOLD_DEEP);
  q.box(0.2, 0, 0, q.width - 0.4, 0.1, o.height, '#3c2b33');
  paintBackcloth(q, head);
  paintDrape(q, 0.2, 1, head);
  paintDrape(q, q.width - 0.2, -1, head);
  paintPelmet(q, o, head);
  q.box(q.width - 0.2, 0.05, 0, 0.2, 0.45, o.height, GOLD);
  q.box(q.width - 0.2, 0.05, 0, 0.2, 0.45, 0.14, GOLD_DEEP);
  q.box(0, 0.05, o.height, q.width, 0.45, 0.07, GOLD_LIGHT);
}

/** A row of folding seats, their backs to the hall's entrance: red velvet, numbered in brass. */
export function paintTheatreSeats(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  const seats = Math.max(1, Math.round(q.width));
  q.box(0.04, 0.2, 0, q.width - 0.08, 0.5, 0.06, '#2b2f33');
  for (let seat = 0; seat < seats; seat++)
    q.softBox(seat + 0.12, 0.12, 0.34, 0.76, 0.5, 0.12, VELVET_DEEP, 0.04);
  for (let post = 0; post <= seats; post++)
    q.softBox(
      Math.min(q.width - 0.1, Math.max(0, post - 0.05)),
      0.1,
      0.06,
      0.1,
      0.62,
      0.5,
      '#6b4630',
      0.02
    );
  for (let seat = 0; seat < seats; seat++) {
    q.softBox(seat + 0.1, 0.66, 0.2, 0.8, 0.16, 0.85, VELVET, 0.06);
    q.panel(seat + 0.42, 0.821, 0.78, 0.16, 0.09, GOLD_LIGHT);
  }
}

/** The carpet of the centre aisle: red, edged in gold, worn a little paler down the middle. */
export function paintTheatreCarpet(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  q.surface(0, 0, 0.012, q.width, q.depth, VELVET_DEEP);
  q.surface(q.width * 0.3, 0, 0.013, q.width * 0.4, q.depth, '#8c3340');
  q.surface(0.08, 0, 0.014, 0.07, q.depth, GOLD);
  q.surface(q.width - 0.15, 0, 0.014, 0.07, q.depth, GOLD);
}

/** What hangs in the wings, from the stage door to the far post: colour and length. */
const COSTUMES: readonly [colour: string, length: number][] = [
  ['#b0413e', 1.15],
  ['#e0b84c', 0.8],
  ['#3f6fb3', 1.2],
  ['#f0ece2', 0.95],
  ['#5c8a5a', 1.05],
  ['#7b4a8c', 1.25],
];
export function paintCostumeRack(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  const rail = 1.62;
  for (const x of [0.05, q.width - 0.13]) {
    q.box(x - 0.03, 0.1, 0, 0.14, 0.4, 0.05, IRON);
    q.box(x, 0.27, 0.05, 0.06, 0.06, rail, IRON);
  }
  const each = (q.width - 0.4) / COSTUMES.length;
  COSTUMES.forEach(([colour, length], i) => {
    const x = 0.2 + i * each;
    q.softBox(x, 0.14, rail - length - 0.1, each - 0.04, 0.32, length, colour, 0.04);
    q.box(x + each / 2 - 0.04, 0.27, rail - 0.1, 0.04, 0.04, 0.1, '#aab2b5');
  });
  q.box(0.05, 0.28, rail, q.width - 0.1, 0.04, 0.04, '#aab2b5');
  // A top hat nobody has claimed, on the far post.
  q.box(q.width - 0.22, 0.2, rail + 0.05, 0.24, 0.2, 0.04, '#1f1f24');
  q.box(q.width - 0.17, 0.23, rail + 0.09, 0.14, 0.14, 0.17, '#1f1f24');
  q.panel(q.width - 0.17, 0.371, rail + 0.1, 0.14, 0.04, VELVET);
}

/** The property trunk, open: a crown, a skull with a clown's nose, and a rubber chicken. */
export function paintPropTrunk(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  const rim = 0.55;
  q.softBox(0, 0, 0, q.width, q.depth, rim, '#6b4a33', 0.04);
  q.box(0, 0, rim, q.width, 0.07, 0.52, '#7a563c');
  q.surface(0.06, 0.1, rim + 0.001, q.width - 0.12, q.depth - 0.16, '#3a2a20');
  for (const x of [0.16, q.width - 0.22]) q.panel(x, q.depth + 0.001, 0, 0.06, rim, GOLD);
  q.panel(q.width / 2 - 0.07, q.depth + 0.002, rim - 0.2, 0.14, 0.14, GOLD_DEEP);
  // The crown.
  q.box(0.12, 0.22, rim, 0.3, 0.3, 0.13, '#e2be55');
  for (const x of [0.12, 0.24, 0.36]) q.box(x, 0.34, rim + 0.13, 0.06, 0.06, 0.08, '#e2be55');
  q.panel(0.24, 0.521, rim + 0.04, 0.06, 0.06, '#c0392b');
  // Poor Yorick, who has been in a comedy since.
  q.softBox(0.56, 0.28, rim, 0.26, 0.28, 0.26, '#efe6d2', 0.08);
  q.panel(0.6, 0.561, rim + 0.13, 0.06, 0.07, '#2b2b2b');
  q.panel(0.72, 0.561, rim + 0.13, 0.06, 0.07, '#2b2b2b');
  q.panel(0.66, 0.562, rim + 0.07, 0.07, 0.07, '#d8362f');
  // The rubber chicken, over the front edge.
  q.softBox(q.width - 0.34, q.depth - 0.14, 0.26, 0.14, 0.2, 0.36, '#f2d24b', 0.05);
  q.box(q.width - 0.31, q.depth - 0.02, 0.6, 0.07, 0.07, 0.06, '#d8362f');
  q.panel(q.width - 0.3, q.depth + 0.061, 0.5, 0.06, 0.04, '#e58a2b');
}

/** A spotlight on its stand, turned towards the stage. */
export function paintSpotlight(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  for (const [x, y] of [
    [0.04, 0.2],
    [0.36, 0.2],
    [0.2, 0.38],
  ])
    q.box(x, y, 0, 0.1, 0.08, 0.05, IRON);
  q.box(0.22, 0.22, 0.05, 0.06, 0.06, 1.55, IRON);
  q.softBox(0.1, 0.08, 1.58, 0.3, 0.36, 0.3, '#23282b', 0.05);
  // Its lens looks at the stage, away from the hall: only the warm rim shows.
  q.surface(0.14, 0.08, 1.881, 0.22, 0.04, '#ffe9a8');
  q.panel(0.13, 0.441, 1.62, 0.24, 0.22, '#2f363a');
  q.box(0.06, 0.2, 1.66, 0.04, 0.12, 0.14, DARK);
}

/** Two brass posts and the red rope between them. */
export function paintStanchion(p: Painter, o: WorldProp): void {
  const q = oriented(p, o);
  const posts = [0.06, q.width - 0.2];
  for (const x of posts) {
    q.softBox(x - 0.04, 0.06, 0, 0.22, 0.22, 0.05, GOLD_DEEP, 0.03);
    q.box(x + 0.04, 0.14, 0.05, 0.06, 0.06, 0.82, GOLD);
    q.softBox(x + 0.015, 0.115, 0.87, 0.11, 0.11, 0.1, GOLD_LIGHT, 0.04);
  }
  // The rope sags between its hooks.
  const c = q.ctx,
    from = q.at(posts[0] + 0.07, 0.17, 0.8),
    to = q.at(posts[1] + 0.07, 0.17, 0.8),
    low = q.at(q.width / 2, 0.17, 0.52);
  c.save();
  c.strokeStyle = VELVET_DEEP;
  c.lineWidth = 3.2;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(from.x, from.y);
  c.quadraticCurveTo(low.x, low.y, to.x, to.y);
  c.stroke();
  c.strokeStyle = VELVET;
  c.lineWidth = 1.2;
  c.stroke();
  c.restore();
}

export function paintTheatreSign(p: Painter, o: WorldProp, publicLabel?: string): void {
  const q = oriented(p, o);
  q.box(0.68, 0.15, 0, 0.14, 0.16, 0.65, DARK);
  q.box(0, 0, 0.6, q.width, 0.22, 1.2, '#73434a');
  q.panel(0.15, 0.24, 0.77, 1.2, 0.85, '#ead8ac');
  q.panel(0.23, 0.25, 0.85, 0.25, 0.68, '#9e474d');
  q.panel(1.02, 0.25, 0.85, 0.25, 0.68, '#9e474d');
  q.panel(0.23, 0.25, 1.45, 1.04, 0.13, '#9e474d');
  q.panel(0.23, 0.25, 0.82, 1.04, 0.06, WOOD);
  if (publicLabel)
    q.onLettering(q.width / 2, 0.26, 1.67, c => {
      c.font = '600 9px system-ui, sans-serif';
      c.textAlign = 'center';
      c.fillStyle = '#f4e8cf';
      c.fillText(publicLabel, 0, 0, (q.width - 0.12) * 32);
    });
}
