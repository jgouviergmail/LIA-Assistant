/**
 * The garden's own turns, set off by a poke: the mole that answers back, the crow that
 * was never afraid of the scarecrow, the bees that hold a grudge for seven seconds, the
 * fish that jumps the boat, the gnome that plays dead. Each is a pure function of the
 * response's phase, drawn beside its own object. No timer, no state, no collision.
 */
import type { CosmeticFrame } from '../cosmetic-effects';
import { project } from '../geometry';
import type { Season } from '../season';
import { treeStature, treeStyleOf } from '../tree-catalogue';
import type { Point, WorldProp } from '../types';
import { burstNoise, sparkle } from './antic-bursts';
import { garlandBulbs } from './garden-decor';

const TAU = Math.PI * 2;
const ease = (p: number) => p * p * (3 - 2 * p);
const clamp = (p: number) => Math.max(0, Math.min(1, p));
/** 0 outside [from, to], a share of the way inside. */
const span = (p: number, from: number, to: number) => clamp((p - from) / (to - from));
const over = (prop: WorldProp, x: number, y: number, z = 0): Point =>
  project({ x: prop.x + x, y: prop.y + y }, z);
/** One swell between two instants, and exactly nothing outside them. */
const pulse = (p: number, from: number, to: number) =>
  p <= from || p >= to ? 0 : Math.sin(((p - from) / (to - from)) * Math.PI);
/** On which side of the object, on screen, the one who set it off stands: -1 left, 1 right. */
export function sideOf(frame: CosmeticFrame): 1 | -1 {
  const from = frame.origin ?? frame.point;
  return from.x - from.y >= frame.point.x - frame.point.y ? 1 : -1;
}
function blob(
  c: CanvasRenderingContext2D,
  x: number,
  y: number,
  rx: number,
  ry: number,
  fill: string,
  turn = 0
): void {
  c.fillStyle = fill;
  c.beginPath();
  c.ellipse(x, y, rx, ry, turn, 0, TAU);
  c.fill();
}
function ring(c: CanvasRenderingContext2D, at: Point, grow: number, alpha = 0.6): void {
  if (grow <= 0 || grow >= 1) return;
  c.strokeStyle = `rgba(214,240,232,${(alpha * (1 - grow)).toFixed(2)})`;
  c.lineWidth = 0.9;
  c.beginPath();
  c.ellipse(at.x, at.y, 3 + grow * 12, 1.4 + grow * 5.5, 0, 0, TAU);
  c.stroke();
}

// ── The mole ───────────────────────────────────────────────────────────────

const MOLE_SCALE = 1.25;
export interface MoleShow {
  /** 0 underground, 1 fully out. */
  up: number;
  /** -1 to 1: which way it looks. */
  look: number;
  /** 0 to 1: how far its tongue is out. */
  tongue?: number;
  /** It has helped itself in the vegetable patch. */
  carrot?: boolean;
  time: number;
}
/** The mole answers a poke: up, a look both ways, a long raspberry, and gone. */
export function moleAnswer(phase: number, toward: number, time: number): MoleShow {
  const up = Math.min(span(phase, 0, 0.09), 1 - span(phase, 0.88, 1));
  const sizing = phase < 0.3 ? Math.sin(span(phase, 0.1, 0.3) * TAU) : toward;
  return {
    up: ease(up),
    look: sizing,
    tongue: Math.min(span(phase, 0.32, 0.4), 1 - span(phase, 0.7, 0.78)),
    time,
  };
}
/**
 * The mole from the crown of its head down, as far as its hole lets it show. `mouth` is
 * the lip of the hole, in scene pixels.
 */
export function paintMoleHead(c: CanvasRenderingContext2D, mouth: Point, show: MoleShow): void {
  if (show.up <= 0) return;
  const x = mouth.x + show.look * 1.6,
    y = mouth.y + 8 - show.up * 11;
  c.save();
  // Drawn a quarter larger than life about its hole: a mole one cannot see answers nobody.
  c.translate(mouth.x, mouth.y);
  c.scale(MOLE_SCALE, MOLE_SCALE);
  c.translate(-mouth.x, -mouth.y);
  c.save();
  // Only what is above the lip shows.
  c.beginPath();
  c.rect(mouth.x - 14, mouth.y - 24, 28, 24.4);
  c.clip();
  blob(c, x, y, 5.6, 6.4, '#4a3628');
  blob(c, x - 1.2, y - 2.6, 3.2, 2.4, '#5d4636');
  const snout = { x: x + show.look * 1.7, y: y - 0.6 };
  c.strokeStyle = 'rgba(244,238,226,.75)';
  c.lineWidth = 0.5;
  for (const side of [-1, 1])
    for (const tilt of [-0.8, 0.6]) {
      c.beginPath();
      c.moveTo(snout.x + side * 1.6, snout.y);
      c.lineTo(snout.x + side * 5.2, snout.y + tilt * 1.6);
      c.stroke();
    }
  if (show.tongue) {
    const out = show.tongue * (4.2 + Math.sin(show.time * 46) * 0.7);
    c.fillStyle = '#e86a7c';
    c.beginPath();
    c.roundRect(snout.x - 1.3, snout.y + 0.6, 2.6, out, 1.3);
    c.fill();
    // A raspberry is not silent: it sprays.
    c.fillStyle = 'rgba(214,240,232,.8)';
    for (let drop = 0; drop < 3; drop++) {
      const fly = (((show.time * 2.6 + drop * 0.33) % 1) + 1) % 1;
      c.fillRect(
        snout.x + (drop - 1) * 3.4 * fly + show.look * 4 * fly,
        snout.y + 3 + fly * 5,
        0.9,
        0.9
      );
    }
  }
  if (show.carrot) {
    const chew = Math.sin(show.time * 13) * 0.5;
    c.fillStyle = '#e8862e';
    c.beginPath();
    c.moveTo(snout.x - 6.5, snout.y + 1.2 + chew);
    c.lineTo(snout.x + 3.5, snout.y + 0.2 + chew);
    c.lineTo(snout.x + 3.5, snout.y + 2.6 + chew);
    c.fill();
    c.strokeStyle = '#5a9a45';
    c.lineWidth = 0.9;
    for (const frond of [-0.9, 0, 0.9]) {
      c.beginPath();
      c.moveTo(snout.x + 3.5, snout.y + 1.4 + chew);
      c.lineTo(snout.x + 7, snout.y + 1.4 + chew + frond * 2.2);
      c.stroke();
    }
  }
  blob(c, snout.x, snout.y, 2.7, 1.9, '#e79aa6');
  blob(c, snout.x + show.look * 0.8, snout.y - 0.5, 0.9, 0.7, '#b9566a');
  // Tiny eyes: it blinks at the daylight rather than at you.
  const blink = (show.time * 0.9) % 1 > 0.93 ? 0.15 : 1;
  for (const side of [-1, 1])
    blob(c, x + side * 2.1 + show.look * 0.6, y - 3.6, 0.6, 0.6 * blink, '#f4eee2');
  c.restore();
  if (show.up > 0.7) {
    // Two paws on the rim: it is settled, and in no hurry.
    for (const side of [-1, 1]) blob(c, mouth.x + side * 6.2, mouth.y + 0.4, 1.8, 1.1, '#e79aa6');
  }
  c.restore();
}
/** Crumbs of earth thrown as the mole breaks the surface. */
export function paintCrumbs(
  c: CanvasRenderingContext2D,
  mouth: Point,
  rise: number,
  seed: number
): void {
  if (rise <= 0 || rise >= 1) return;
  c.fillStyle = '#6f4e37';
  for (let crumb = 0; crumb < 6; crumb++) {
    const side = (burstNoise(crumb, seed) - 0.5) * 2;
    c.fillRect(
      mouth.x + side * (4 + rise * 10),
      mouth.y - Math.sin(rise * Math.PI) * (5 + burstNoise(crumb, seed + 1) * 6) + rise * 2,
      1.3,
      1.3
    );
  }
}

// ── The crow on the scarecrow ──────────────────────────────────────────────

/** Where the crow is, and what it does: it lands on the hat, caws twice, and leaves. */
export function crowAt(phase: number): { x: number; y: number; flying: boolean; caw: number } {
  const arrive = span(phase, 0, 0.18),
    leave = span(phase, 0.84, 1);
  if (arrive < 1) {
    const t = 1 - ease(arrive);
    return { x: t * 70, y: -t * 34 - Math.sin(arrive * Math.PI) * 8, flying: true, caw: 0 };
  }
  if (leave > 0) {
    const t = ease(leave);
    return { x: -t * 80, y: -t * 46, flying: true, caw: 0 };
  }
  return {
    x: 0,
    y: 0,
    flying: false,
    caw: Math.max(pulse(phase, 0.3, 0.42), pulse(phase, 0.52, 0.64)),
  };
}
function paintCrow(
  c: CanvasRenderingContext2D,
  scarecrow: WorldProp,
  frame: CosmeticFrame,
  time: number
) {
  const perch = over(scarecrow, 0.3, 0.3, 1.87);
  const crow = crowAt(frame.phase);
  // It flies in from the right and off to the left; perched, it looks at whoever came.
  const facing = crow.flying ? -1 : sideOf(frame);
  c.save();
  c.translate(perch.x + crow.x, perch.y + crow.y);
  c.scale(facing, 1);
  if (crow.flying) {
    c.fillStyle = '#1d2226';
    c.beginPath();
    c.moveTo(-3.5, -4);
    c.lineTo(-0.5, -4 - Math.sin(time * 22) * 8);
    c.lineTo(3, -4);
    c.fill();
  }
  blob(c, 0, -3.4, 5, 3.3, '#1d2226', -0.2);
  c.fillStyle = '#1d2226';
  c.beginPath();
  c.moveTo(-4, -3);
  c.lineTo(-9, -1.4);
  c.lineTo(-4, -1.2);
  c.fill();
  const head = { x: 4 + crow.caw * 1.4, y: -6.4 - crow.caw * 0.8 };
  blob(c, head.x, head.y, 2.6, 2.4, '#262c31');
  c.fillStyle = '#8b8f93';
  c.beginPath();
  c.moveTo(head.x + 2, head.y - 1 - crow.caw * 1.3);
  c.lineTo(head.x + 6, head.y + 0.2);
  c.lineTo(head.x + 2, head.y + 0.8 + crow.caw * 1.6);
  c.fill();
  blob(c, head.x + 0.8, head.y - 0.7, 0.6, 0.6, '#f4eee2');
  if (crow.caw > 0.2) {
    c.strokeStyle = `rgba(29,34,38,${(crow.caw * 0.8).toFixed(2)})`;
    c.lineWidth = 0.8;
    for (const reach of [5, 8, 11]) {
      c.beginPath();
      c.arc(head.x + 5, head.y, reach * crow.caw, -0.6, 0.6);
      c.stroke();
    }
  }
  c.restore();
}

// ── Water: the birdbath and the boat ───────────────────────────────────────

function paintSplash(c: CanvasRenderingContext2D, bath: WorldProp, frame: CosmeticFrame): void {
  const water = over(bath, 0.5, 0.5, 0.85);
  c.save();
  ring(c, water, span(frame.phase, 0, 0.5), 0.9);
  ring(c, water, span(frame.phase, 0.14, 0.7), 0.7);
  c.fillStyle = '#d6f1ee';
  for (let drop = 0; drop < 9; drop++) {
    const angle = (drop / 9) * TAU,
      fly = span(frame.phase, 0, 0.75);
    const height = 12 + burstNoise(drop, 5) * 10;
    c.globalAlpha = Math.min(1, (1 - fly) * 3);
    c.beginPath();
    c.ellipse(
      water.x + Math.cos(angle) * 15 * fly,
      water.y + Math.sin(angle) * 6 * fly - Math.sin(fly * Math.PI) * height,
      1.2,
      1.6,
      0,
      0,
      TAU
    );
    c.fill();
  }
  c.restore();
}
/** The fish that jumps the boat: a share of its arc, or null while it is under. */
export function fishLeap(phase: number): { along: number; small: boolean } | null {
  if (phase > 0.1 && phase < 0.46) return { along: (phase - 0.1) / 0.36, small: false };
  if (phase > 0.52 && phase < 0.8) return { along: (phase - 0.52) / 0.28, small: true };
  return null;
}
function paintLeapingFish(
  c: CanvasRenderingContext2D,
  boat: WorldProp,
  frame: CosmeticFrame
): void {
  const from = over(boat, -0.55, boat.depth / 2 + 0.25, 0.04),
    to = over(boat, boat.width + 0.55, boat.depth / 2 - 0.15, 0.04);
  c.save();
  ring(c, from, span(frame.phase, 0.08, 0.36));
  ring(c, to, span(frame.phase, 0.44, 0.7));
  ring(c, to, span(frame.phase, 0.5, 0.76), 0.45);
  ring(c, from, span(frame.phase, 0.78, 0.98), 0.45);
  const leap = fishLeap(frame.phase);
  if (leap) {
    const [a, b] = leap.small ? [to, from] : [from, to];
    const height = leap.small ? 15 : 27,
      t = leap.along;
    const x = a.x + (b.x - a.x) * t,
      y = a.y + (b.y - a.y) * t - Math.sin(t * Math.PI) * height;
    const slope = Math.atan2(b.y - a.y - Math.cos(t * Math.PI) * Math.PI * height, b.x - a.x);
    c.translate(x, y);
    c.rotate(slope);
    c.scale(leap.small ? 1 : 1.45, leap.small ? 1 : 1.45);
    blob(c, 0, 0, 5.4, 2.3, '#9fb9c9');
    blob(c, 0.6, -0.6, 3.6, 1.1, '#d8e8ef');
    c.fillStyle = '#7f9bad';
    c.beginPath();
    c.moveTo(-4.6, 0);
    c.lineTo(-8.2, -2.6);
    c.lineTo(-8.2, 2.6);
    c.fill();
    blob(c, 3.4, -0.5, 0.6, 0.6, '#1f2a30');
  }
  c.restore();
}

// ── The gnome, the frog's leaf, the vegetable patch ────────────────────────

/** Stars turn above a gnome that has just met the lawn. */
function paintGnomeStars(
  c: CanvasRenderingContext2D,
  gnome: WorldProp,
  frame: CosmeticFrame,
  time: number
) {
  const foot = over(gnome, gnome.width / 2, gnome.depth / 2);
  const down = Math.min(span(frame.phase, 0.2, 0.26), 1 - span(frame.phase, 0.66, 0.72));
  c.save();
  if (frame.phase > 0.18 && frame.phase < 0.34) {
    const puff = span(frame.phase, 0.18, 0.34);
    c.fillStyle = `rgba(233,223,200,${(0.55 * (1 - puff)).toFixed(2)})`;
    for (const side of [-1, 0, 1])
      c.fillRect(
        foot.x + 20 + side * (5 + puff * 6),
        foot.y - 2 - puff * 5,
        3 + puff * 3,
        2 + puff * 2
      );
  }
  if (down > 0) {
    c.fillStyle = '#fff4c2';
    c.globalAlpha = down;
    for (let star = 0; star < 3; star++) {
      const angle = time * 4.5 + (star * TAU) / 3;
      sparkle(c, foot.x + 25 + Math.cos(angle) * 8, foot.y - 13 + Math.sin(angle) * 3, 2.6);
    }
  }
  c.restore();
}
/** The mole helps itself: it comes up between two rows with a carrot, and chews. */
function paintCarrotThief(
  c: CanvasRenderingContext2D,
  bed: WorldProp,
  frame: CosmeticFrame,
  time: number
) {
  const mouth = over(bed, Math.min(bed.width - 0.5, 1.25), Math.min(bed.depth - 0.4, 1.35), 0.22);
  const up = Math.min(span(frame.phase, 0.08, 0.18), 1 - span(frame.phase, 0.86, 0.97));
  c.save();
  if (up > 0) {
    c.fillStyle = '#4a3324';
    c.beginPath();
    c.ellipse(mouth.x, mouth.y, 7, 2.6, 0, 0, TAU);
    c.fill();
  }
  paintCrumbs(c, mouth, span(frame.phase, 0.06, 0.24), bed.x);
  paintMoleHead(c, mouth, {
    up: ease(up),
    look: Math.sin(span(frame.phase, 0.2, 0.86) * TAU * 1.5) * 0.8,
    carrot: frame.phase > 0.16,
    time,
  });
  c.restore();
}

// ── The tree that is shaken ────────────────────────────────────────────────

/** Paler than any crown they fall from: a leaf in the air catches the light. */
const FALLING: Record<Season, readonly string[]> = {
  neutral: ['#b7d77c', '#d3e79a', '#9cc765'],
  spring: ['#c3e08a', '#f4b0ce', '#fbe9f0'],
  summer: ['#b7d77c', '#d3e79a', '#9cc765'],
  autumn: ['#e2a257', '#e0703a', '#f0c653'],
  winter: ['#f4f7fa', '#e6eef3', '#ffffff'],
};
const LEAVES = 16;
/** What a shaken tree lets fall beside its trunk: an acorn, a cone, or a lump of snow. */
export function windfallAt(phase: number): { fall: number; bounce: number } | null {
  if (phase < 0.12) return null;
  const fall = span(phase, 0.12, 0.4);
  if (fall < 1) return { fall: fall * fall, bounce: 0 };
  const after = span(phase, 0.4, 0.72);
  return { fall: 1, bounce: Math.abs(Math.sin(after * Math.PI * 2)) * (1 - after) };
}
function paintWindfall(
  c: CanvasRenderingContext2D,
  tree: WorldProp,
  frame: CosmeticFrame,
  season: Season
): void {
  const style = treeStyleOf(tree),
    { tall, wide } = treeStature(style);
  const base = over(tree, tree.width / 2, tree.depth / 2);
  const colours = FALLING[season];
  c.save();
  for (let leaf = 0; leaf < LEAVES; leaf++) {
    const start = burstNoise(leaf, tree.x) * 0.3,
      fall = span(frame.phase, start, start + 0.62);
    if (fall <= 0 || fall >= 1) continue;
    // They leave the skirt of the crown and come down all round the trunk, wider than it.
    const x =
        base.x + (burstNoise(leaf, tree.y) - 0.5) * wide * 2.3 + Math.sin(fall * 8 + leaf) * 7,
      y = base.y - tall * 0.5 * (1 - fall) + 4 + burstNoise(leaf, 3) * 8;
    c.globalAlpha = Math.min(1, fall * 9, (1 - fall) * 5);
    c.fillStyle = colours[leaf % colours.length];
    c.beginPath();
    if (season === 'winter') c.ellipse(x, y, 3, 2.5, 0, 0, TAU);
    else c.ellipse(x, y, 3.3, 1.5, fall * 7 + leaf, 0, TAU);
    c.fill();
  }
  c.globalAlpha = 1;
  const fruit = windfallAt(frame.phase);
  if (fruit) {
    // It lands on the side its tormentor stands on.
    const x = base.x + sideOf(frame) * 15,
      y = base.y + 4 - (1 - fruit.fall) * tall * 0.6 - fruit.bounce * 9;
    c.globalAlpha = 1 - span(frame.phase, 0.9, 1);
    // Half as large again as life: it is the point of the joke.
    c.translate(x, y);
    c.scale(1.5, 1.5);
    c.translate(-x, -y);
    if (season === 'winter') blob(c, x, y, 3.6, 3, '#f4f7fa');
    else if (style.species === 'conifer' || style.species === 'pine') {
      blob(c, x, y, 2.3, 3.2, '#7a5a3c');
      blob(c, x - 0.5, y - 0.6, 1.2, 2, '#96724e');
    } else if (style.species === 'flowering') {
      blob(c, x, y, 3, 2.9, '#d84d38');
      blob(c, x - 0.9, y - 0.9, 1, 0.8, '#f08a72');
    } else {
      blob(c, x, y + 0.5, 2, 2.6, '#b8894f');
      blob(c, x, y - 1.4, 2.3, 1.3, '#6f4e37');
    }
  }
  c.restore();
}

// ── The festoon ────────────────────────────────────────────────────────────

/** How bright each bulb of a festoon is while its lights run: a chase, then two flashes. */
export function garlandChase(phase: number, bulb: number, count: number): number {
  if (phase > 0.84) return Math.max(0, Math.sin(span(phase, 0.84, 1) * TAU * 2));
  const head = (phase / 0.84) * 3 * count;
  const behind = (((head - bulb) % count) + count) % count;
  return Math.max(0, 1 - behind / 3.5);
}
function paintGarlandChase(
  c: CanvasRenderingContext2D,
  garland: WorldProp,
  frame: CosmeticFrame
): void {
  const bulbs = garlandBulbs(garland);
  const gate = Math.min(1, frame.phase * 12, (1 - frame.phase) * 12);
  c.save();
  c.globalCompositeOperation = 'lighter';
  bulbs.forEach((bulb, index) => {
    const bright = garlandChase(frame.phase, index, bulbs.length) * gate;
    if (bright <= 0.02) return;
    const at = over(garland, bulb.x, bulb.y, bulb.z);
    const colour = ['#ff6b8b', '#ffd66b', '#7fe3c4', '#8fb8ff', '#ff9d6b'][index % 5];
    const halo = c.createRadialGradient(at.x, at.y, 0, at.x, at.y, 13);
    halo.addColorStop(0, colour);
    halo.addColorStop(0.35, colour);
    halo.addColorStop(1, 'rgba(0,0,0,0)');
    c.globalAlpha = bright;
    c.fillStyle = halo;
    c.beginPath();
    c.arc(at.x, at.y, 13, 0, TAU);
    c.fill();
  });
  c.restore();
}

// ── The bees ───────────────────────────────────────────────────────────────

export const SWARM = 14;
/**
 * One bee of the angry cloud: how far it has left the hive (0 at home, 1 on its quarry)
 * and where it circles there, in scene pixels about the quarry's head.
 */
export function swarmBee(
  phase: number,
  time: number,
  index: number
): { out: number; x: number; y: number } {
  const out = ease(
    Math.min(span(phase, 0.04 + index * 0.012, 0.2 + index * 0.012), 1 - span(phase, 0.74, 0.96))
  );
  const turn = time * (5.5 + (index % 4) * 1.3) + index * 2.1,
    radius = 8 + (index % 3) * 4;
  return {
    out,
    x: Math.cos(turn) * radius,
    y: Math.sin(turn * 1.3) * radius * 0.45 + Math.sin(time * 17 + index) * 1.2,
  };
}
/** Painted above everybody: the cloud leaves its hive, harries its quarry and goes home. */
export function paintSwarm(
  c: CanvasRenderingContext2D,
  hive: WorldProp,
  frame: CosmeticFrame,
  quarry: Point,
  time: number,
  reduced: boolean
): void {
  const home = over(hive, 0.4, 0.78, 0.24),
    head = project(quarry, 1.75);
  c.save();
  for (let index = 0; index < SWARM; index++) {
    const bee = swarmBee(reduced ? 0.12 : frame.phase, reduced ? 0 : time, index);
    const x = home.x + (head.x + bee.x - home.x) * bee.out,
      y = home.y + (head.y + bee.y - home.y) * bee.out - Math.sin(bee.out * Math.PI) * 10;
    c.fillStyle = '#2f2a24';
    c.fillRect(x - 2.1, y - 1.2, 4.2, 2.4);
    c.fillStyle = '#f0c23c';
    c.fillRect(x - 0.7, y - 1.2, 1.4, 2.4);
    c.fillStyle = 'rgba(240,248,250,.7)';
    c.fillRect(x - 1.4, y - 2.9, 2.8, 1.7);
  }
  c.restore();
}

/** What each garden response paints beside its own object, over its sprite. */
const TURNS: Partial<
  Record<
    CosmeticFrame['action'],
    (
      c: CanvasRenderingContext2D,
      prop: WorldProp,
      frame: CosmeticFrame,
      time: number,
      season: Season
    ) => void
  >
> = {
  scarecrow: paintCrow,
  birdbath: (c, prop, frame) => paintSplash(c, prop, frame),
  boat: (c, prop, frame) => paintLeapingFish(c, prop, frame),
  gnome: paintGnomeStars,
  vegetable: paintCarrotThief,
  tree: (c, prop, frame, _time, season) => paintWindfall(c, prop, frame, season),
  garland: (c, prop, frame) => paintGarlandChase(c, prop, frame),
};
export function paintGardenTurn(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  frame: CosmeticFrame,
  time: number,
  season: Season
): void {
  TURNS[frame.action]?.(c, prop, frame, time, season);
}
