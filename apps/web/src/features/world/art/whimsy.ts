/**
 * The scene's small jokes: a lawn flamingo dressed for the season, a mole that
 * ignores its own prohibition sign, a rubber duck among the real ones, a snail
 * racing across the walk, a sock on the festoon, a tumbleweed on the empty stage
 * and, some nights, a shooting star.
 *
 * Every one is decoration: a baked sprite, or a pure function of the scene clock
 * drawn over its host. None of them is a timer, a state or an authority, and each
 * stands still under reduced motion.
 */
import type { Atmosphere } from '../atmosphere';
import type { CosmeticFrame } from '../cosmetic-effects';
import { FISHING_IMPACT } from '../decor-presentation';
import { project } from '../geometry';
import type { Camera, Point, WorldProp } from '../types';
import { moleAnswer, paintCrumbs, paintMoleHead, sideOf } from './antics-garden';
import { garlandBulbs } from './garden-decor';
import { nightStrength } from './lighting';
import type { Painter } from './painter';
import { windAt } from './wind';
import { orientedOffset, ownMeasures } from './oriented';

const here = (x: number, y: number, z = 0): Point => project({ x, y }, z);
const over = (prop: WorldProp, x: number, y: number, z = 0): Point =>
  project({ x: prop.x + x, y: prop.y + y }, z);
/** Where a repeating event stands in its cycle, in seconds; never negative, never NaN. */
function cycle(time: number, every: number): number {
  return Number.isFinite(time) ? ((time % every) + every) % every : 0;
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
  c.ellipse(x, y, rx, ry, turn, 0, Math.PI * 2);
  c.fill();
}

// ── Sprites ────────────────────────────────────────────────────────────────

const FLAMINGO = '#f08aa6';
/** What the flamingo wears, season by season: it has opinions about the weather. */
function dressFlamingo(p: Painter, head: Point, neck: Point): void {
  const c = p.ctx;
  if (p.season === 'summer') {
    c.fillStyle = '#1d2226';
    c.fillRect(head.x - 4.6, head.y - 2.2, 4, 2.6);
    c.fillRect(head.x + 0.2, head.y - 2.2, 4, 2.6);
    c.fillRect(head.x - 0.8, head.y - 1.8, 1.2, 0.8);
  } else if (p.season === 'winter') {
    c.strokeStyle = '#c0392b';
    c.lineWidth = 2.6;
    c.lineCap = 'round';
    c.beginPath();
    c.moveTo(neck.x - 2.5, neck.y);
    c.lineTo(neck.x + 2.5, neck.y + 0.6);
    c.moveTo(neck.x + 1.5, neck.y + 0.6);
    c.lineTo(neck.x + 3.4, neck.y + 7);
    c.stroke();
  } else if (p.season === 'autumn') blob(c, head.x - 1, head.y - 5.2, 3.2, 1.6, '#c9772f', -0.5);
  else if (p.season === 'spring') {
    blob(c, head.x, head.y - 5, 2, 2, '#fbe9f0');
    blob(c, head.x, head.y - 5, 0.8, 0.8, '#f0c14b');
  }
}
/** A plastic lawn flamingo on its wire leg. */
export function paintFlamingo(p: Painter): void {
  const c = p.ctx,
    foot = here(0.25, 0.15),
    body = here(0.25, 0.15, 0.66),
    neck = here(0.25, 0.15, 0.98),
    head = { x: body.x + 7.5, y: body.y - 20 };
  c.save();
  c.strokeStyle = '#8b8f93';
  c.lineWidth = 1;
  c.beginPath();
  c.moveTo(foot.x, foot.y);
  c.lineTo(body.x - 1, body.y + 4);
  c.stroke();
  blob(c, body.x, body.y, 8.5, 5.4, FLAMINGO, -0.25);
  blob(c, body.x - 5.5, body.y + 0.6, 5, 2.6, '#e2718f', -0.5);
  c.strokeStyle = FLAMINGO;
  c.lineWidth = 2.6;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(body.x + 5.5, body.y - 2.5);
  c.bezierCurveTo(body.x + 13, body.y - 6, body.x - 1, body.y - 13, head.x - 1, head.y + 1);
  c.stroke();
  blob(c, head.x, head.y, 3.4, 3, FLAMINGO);
  c.fillStyle = '#f6efe2';
  c.beginPath();
  c.moveTo(head.x + 2.2, head.y - 1.2);
  c.lineTo(head.x + 6.4, head.y + 1.4);
  c.lineTo(head.x + 2.4, head.y + 1.8);
  c.fill();
  c.fillStyle = '#23262a';
  c.beginPath();
  c.moveTo(head.x + 4.6, head.y + 0.3);
  c.lineTo(head.x + 6.4, head.y + 1.4);
  c.lineTo(head.x + 4.2, head.y + 1.7);
  c.fill();
  if (p.season !== 'summer') blob(c, head.x + 0.6, head.y - 0.8, 0.7, 0.7, '#23262a');
  dressFlamingo(p, head, neck);
  c.restore();
}

/** Fresh earth, pushed up overnight. */
export function paintMolehill(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    centre = here(o.width / 2, o.depth / 2);
  c.save();
  c.fillStyle = '#6f4e37';
  c.beginPath();
  c.moveTo(centre.x - 10, centre.y + 1);
  c.quadraticCurveTo(centre.x - 4, centre.y - 11, centre.x, centre.y - 10.5);
  c.quadraticCurveTo(centre.x + 5, centre.y - 11, centre.x + 10, centre.y + 1);
  c.quadraticCurveTo(centre.x, centre.y + 5, centre.x - 10, centre.y + 1);
  c.fill();
  blob(c, centre.x - 2.5, centre.y - 5.5, 4.5, 2.6, '#86614a', -0.3);
  blob(c, centre.x, centre.y - 9.2, 3.6, 1.5, '#3b2a1f');
  for (const [x, y] of [
    [-12, 3],
    [11, 4],
    [7, 6],
    [-7, 5.5],
  ])
    blob(c, centre.x + x, centre.y + y, 1.3, 0.9, '#7a573f');
  c.restore();
}

/** « No moles »: a round sign, a red bar, and under it the mole it forbids. */
export function paintNoMoleSign(p: Painter): void {
  p.box(0.17, 0.08, 0, 0.06, 0.06, 0.62, '#7a5a3c');
  const c = p.ctx,
    disc = here(0.2, 0.145, 0.8);
  c.save();
  c.translate(disc.x, disc.y);
  c.transform(1, 0.5, 0, 1, 0, 0);
  blob(c, 0, 0, 8.5, 8.5, '#f7f3ea');
  blob(c, 0, 1.6, 4.2, 3.2, '#4a3628');
  blob(c, 3.4, 0.6, 1.6, 1.2, '#e79aa6');
  c.strokeStyle = '#cf3a32';
  c.lineWidth = 2;
  c.beginPath();
  c.arc(0, 0, 7.6, 0, Math.PI * 2);
  c.moveTo(-5.4, -5.4);
  c.lineTo(5.4, 5.4);
  c.stroke();
  c.restore();
}

// ── Small lives ────────────────────────────────────────────────────────────

export const TUMBLEWEED_EVERY = 52;
const TUMBLEWEED_CROSSING = 9;
/** The tumbleweed crosses the empty stage, bouncing; null while it is in the wings. */
export function tumbleweedAt(time: number): { along: number; hop: number; turn: number } | null {
  const phase = cycle(time, TUMBLEWEED_EVERY);
  if (phase > TUMBLEWEED_CROSSING) return null;
  const along = phase / TUMBLEWEED_CROSSING;
  return {
    along,
    hop: Math.abs(Math.sin(along * Math.PI * 5)) * 0.14,
    turn: along * Math.PI * 7,
  };
}
export function paintTumbleweed(
  c: CanvasRenderingContext2D,
  stage: WorldProp,
  time: number,
  reduced: boolean
): void {
  const roll = reduced ? null : tumbleweedAt(time);
  if (!roll) return;
  // Across the stage in its own frame, whichever way the stage faces its hall.
  const { width, depth } = ownMeasures(stage);
  const at = orientedOffset(stage, 0.4 + roll.along * (width - 0.8), depth * 0.66);
  const ground = over(stage, at.x, at.y, stage.height + 0.01),
    ball = over(stage, at.x, at.y, stage.height + 0.2 + roll.hop);
  c.save();
  blob(c, ground.x, ground.y, 6.5, 2.4, 'rgba(40,25,15,.2)');
  c.translate(ball.x, ball.y);
  c.rotate(roll.turn);
  c.strokeStyle = '#a58a55';
  c.lineWidth = 0.9;
  for (let twig = 0; twig < 7; twig++) {
    c.beginPath();
    c.ellipse(0, 0, 6.2, 2.2 + (twig % 3), (twig * Math.PI) / 7, 0, Math.PI * 2);
    c.stroke();
  }
  c.restore();
}

/** The rubber duck drifts in the north-east lobe of the pond, as a share of its bed. */
export function rubberDuckAt(time: number): { x: number; y: number; bob: number } {
  const t = Number.isFinite(time) ? time : 0;
  return {
    x: 0.66 + Math.cos(t * 0.05) * 0.055,
    y: 0.235 + Math.sin(t * 0.065) * 0.035,
    bob: Math.sin(t * 2.1) * 0.012,
  };
}
/**
 * How hard a cast rocks the rubber duck, 0 to 1: nothing until the float lands, a swell
 * as the ripples reach it, then calm. `phase` is that of the fishing under way, if any.
 */
export function duckRocked(phase: number | undefined): number {
  if (phase === undefined || phase <= FISHING_IMPACT) return 0;
  const swell = (phase - FISHING_IMPACT) / 0.3;
  return swell >= 1 ? 0 : Math.sin(swell * Math.PI);
}
export function paintRubberDuck(
  c: CanvasRenderingContext2D,
  pond: WorldProp,
  time: number,
  reduced: boolean,
  fishing?: number
): void {
  const duck = rubberDuckAt(reduced ? 0 : time);
  const rocked = reduced ? 0 : duckRocked(fishing);
  const p = over(pond, duck.x * pond.width, duck.y * pond.depth, 0.06 + duck.bob);
  c.save();
  c.strokeStyle = 'rgba(255,255,255,.35)';
  c.lineWidth = 0.7;
  c.beginPath();
  c.ellipse(p.x, p.y + 1.2, 7 + rocked * 3, 2.6 + rocked * 1.2, 0, 0, Math.PI * 2);
  c.stroke();
  if (rocked) {
    // It rides the ripples of the cast, and takes them personally.
    c.translate(p.x, p.y - Math.abs(Math.sin(time * 9)) * 3 * rocked);
    c.rotate(Math.sin(time * 11) * 0.3 * rocked);
    c.translate(-p.x, -p.y);
  }
  blob(c, p.x, p.y - 1.5, 5, 3.3, '#f6cf3e');
  blob(c, p.x + 3.2, p.y - 5.2, 2.7, 2.6, '#f9d94f');
  blob(c, p.x + 6, p.y - 4.7, 1.7, 0.9, '#e8772b');
  blob(c, p.x + 3.9, p.y - 5.9, 0.6, 0.6, '#1f2226');
  c.restore();
}

export const MOLE_EVERY = 37;
const MOLE_VISIT = 7;
/** The mole comes up for a look around; null while it is underground. */
export function moleAt(time: number): { up: number; look: number } | null {
  const phase = cycle(time, MOLE_EVERY);
  if (phase > MOLE_VISIT) return null;
  return {
    up: Math.max(0, Math.min(1, phase / 0.6, (MOLE_VISIT - phase) / 0.5)),
    look: Math.sin(phase * 2.2),
  };
}
/** The lip of a molehill's crater, in scene pixels. */
function craterOf(hill: WorldProp): Point {
  const crest = over(hill, hill.width / 2, hill.depth / 2);
  return { x: crest.x, y: crest.y - 9.5 };
}
/** The mole on its own rounds: it comes up for a look, whoever is there. */
export function paintMole(c: CanvasRenderingContext2D, hill: WorldProp, time: number): void {
  const mole = moleAt(time);
  if (!mole) return;
  const phase = cycle(time, MOLE_EVERY);
  const mouth = craterOf(hill);
  paintCrumbs(c, mouth, phase / 0.9, hill.x);
  paintMoleHead(c, mouth, { up: mole.up, look: mole.look, time });
}
/**
 * The mole called out by a poke. It never comes up where it was asked: the response is
 * given to another hill, and from there it blows a long raspberry at whoever disturbed it.
 */
export function paintMoleAnswer(
  c: CanvasRenderingContext2D,
  hill: WorldProp,
  frame: CosmeticFrame,
  time: number
): void {
  const mouth = craterOf(hill);
  paintCrumbs(c, mouth, frame.phase / 0.2, hill.x + 3);
  paintMoleHead(c, mouth, moleAnswer(frame.phase, sideOf(frame), time));
}

export const SNAIL_SECONDS = 150;
const SNAIL_TILES = 2.7;
/** How far across the walk the snail is, 0 to 1; it starts again once it has made it. */
export function snailAt(time: number): number {
  return cycle(time, SNAIL_SECONDS) / SNAIL_SECONDS;
}
/**
 * Its rival, in the next lane. It leads for most of the race, then stops a hand's breadth
 * from the line to look at the view, and loses every time.
 */
export function rivalSnailAt(time: number): number {
  const along = snailAt(time);
  return Math.min(0.9, along * 1.22);
}
/** The finishing line: a chequered pennant on a stalk, at the far side of the walk. */
function paintFinish(c: CanvasRenderingContext2D, post: WorldProp): void {
  const foot = over(post, -0.25 - SNAIL_TILES - 0.12, 1.02, 0.02);
  c.strokeStyle = '#7a5a3c';
  c.lineWidth = 0.9;
  c.beginPath();
  c.moveTo(foot.x, foot.y);
  c.lineTo(foot.x, foot.y - 11);
  c.stroke();
  for (let row = 0; row < 2; row++)
    for (let square = 0; square < 3; square++) {
      c.fillStyle = (row + square) % 2 ? '#f7f3ea' : '#23262a';
      c.fillRect(foot.x + square * 2, foot.y - 11 + row * 2, 2, 2);
    }
}
function paintRacer(
  c: CanvasRenderingContext2D,
  post: WorldProp,
  along: number,
  lane: number,
  shell: string,
  time: number
): void {
  const p = over(post, -0.25 - along * SNAIL_TILES, 0.85 + lane, 0.02);
  const start = over(post, -0.25 - Math.max(0, along - 0.16) * SNAIL_TILES, 0.85 + lane, 0.02);
  // Its eye stalks feel the air ahead as it goes.
  const feel = Math.sin(time * 1.7 + lane * 9) * 0.5;
  c.save();
  c.strokeStyle = 'rgba(255,255,255,.28)';
  c.lineWidth = 1;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(start.x, start.y);
  c.lineTo(p.x + 2, p.y + 1);
  c.stroke();
  // Drawn half as large again: a snail one cannot find wins no race.
  c.translate(p.x, p.y);
  c.scale(1.6, 1.6);
  c.translate(-p.x, -p.y);
  blob(c, p.x - 1.5, p.y, 4.2, 1.4, '#d8c79a', 0.46);
  blob(c, p.x + 1, p.y - 2.2, 2.9, 2.7, shell);
  c.strokeStyle = '#6f4526';
  c.lineWidth = 0.6;
  c.beginPath();
  c.arc(p.x + 1, p.y - 2.2, 1.5, 0.5, 5);
  c.stroke();
  // Its racing number.
  c.fillStyle = '#f7f3ea';
  c.fillRect(p.x + 0.1, p.y - 3.2, 1.8, 1.8);
  c.strokeStyle = '#d8c79a';
  c.lineWidth = 0.6;
  c.beginPath();
  c.moveTo(p.x - 4.6, p.y - 1.6);
  c.lineTo(p.x - 5.6 - feel, p.y - 4);
  c.moveTo(p.x - 3.8, p.y - 1.9);
  c.lineTo(p.x - 4 + feel, p.y - 4.4);
  c.stroke();
  c.restore();
}
/** The race across the walk: two snails, one pennant, and a result known in advance. */
export function paintSnail(c: CanvasRenderingContext2D, post: WorldProp, time: number): void {
  c.save();
  paintFinish(c, post);
  c.restore();
  paintRacer(c, post, rivalSnailAt(time), 0.22, '#7d8f5a', time);
  paintRacer(c, post, snailAt(time), 0, '#a8703f', time);
}

/** One sock on the festoon: somebody mistook it for a washing line. */
export function paintSock(
  c: CanvasRenderingContext2D,
  garland: WorldProp,
  time: number,
  reduced: boolean
): void {
  const bulbs = garlandBulbs(garland);
  const a = bulbs[3],
    b = bulbs[4];
  if (!a || !b) return;
  const peg = over(garland, (a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2 - 0.02);
  const sway = reduced ? 0 : windAt(garland.x, garland.y, time) * 0.2;
  c.save();
  c.translate(peg.x, peg.y);
  c.rotate(sway);
  c.fillStyle = '#b8894f';
  c.fillRect(-0.9, -1.4, 1.8, 3.2);
  c.fillStyle = '#f1ede4';
  c.fillRect(-2.4, 1.4, 4.8, 8.4);
  blob(c, 1.6, 10.2, 4.2, 2.5, '#f1ede4');
  c.fillStyle = '#c0392b';
  c.fillRect(-2.4, 2.6, 4.8, 1.3);
  c.fillRect(-2.4, 5, 4.8, 1.3);
  blob(c, 4.2, 10.4, 1.5, 1.7, '#c0392b');
  c.restore();
}

export const SHOOTING_STAR_EVERY = 67;
const SHOOTING_STAR_SECONDS = 1.1;
/** A shooting star as shares of the sky, or null: one brief streak, somewhere new each time. */
export function shootingStarAt(time: number): { x: number; y: number; life: number } | null {
  if (!Number.isFinite(time) || time < 0) return null;
  const which = Math.floor(time / SHOOTING_STAR_EVERY),
    phase = time - which * SHOOTING_STAR_EVERY;
  if (phase > SHOOTING_STAR_SECONDS) return null;
  const life = phase / SHOOTING_STAR_SECONDS;
  return {
    x: 0.14 + ((which * 0.618034) % 1) * 0.62 + life * 0.13,
    y: 0.04 + ((which * 0.381966) % 1) * 0.16 + life * 0.06,
    life,
  };
}
/** Painted with the sky, behind the plateau: only by night, never under reduced motion. */
export function paintShootingStar(
  c: CanvasRenderingContext2D,
  camera: Camera,
  phase: Atmosphere['phase'],
  time: number,
  reduced: boolean
): void {
  const strength = nightStrength(phase);
  const star = reduced || strength < 0.3 ? null : shootingStarAt(time);
  if (!star) return;
  const x = star.x * camera.width,
    y = star.y * camera.height;
  const tail = c.createLinearGradient(x - 52, y - 24, x, y);
  tail.addColorStop(0, 'rgba(255,255,255,0)');
  tail.addColorStop(1, 'rgba(255,248,224,.95)');
  c.save();
  c.globalAlpha = Math.sin(star.life * Math.PI) * Math.min(1, strength * 1.5);
  c.strokeStyle = tail;
  c.lineWidth = 1.4;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(x - 52, y - 24);
  c.lineTo(x, y);
  c.stroke();
  blob(c, x, y, 1.6, 1.6, '#fff8e0');
  c.restore();
}
