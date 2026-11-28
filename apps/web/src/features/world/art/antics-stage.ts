/**
 * The little theatre answers too: something lives in the property trunk, and a spotlight
 * will follow whoever asks for it. Pure functions of a response's phase; no timer, no
 * state, and nothing here is a light source the scene counts on.
 */
import type { CosmeticFrame } from '../cosmetic-effects';
import { project } from '../geometry';
import type { Point, WorldProp } from '../types';

const TAU = Math.PI * 2;
const clamp = (p: number) => Math.max(0, Math.min(1, p));
const span = (p: number, from: number, to: number) => clamp((p - from) / (to - from));
const ease = (p: number) => p * p * (3 - 2 * p);
const over = (prop: WorldProp, x: number, y: number, z = 0): Point =>
  project({ x: prop.x + x, y: prop.y + y }, z);

/**
 * The jack-in-the-box: how far out of the trunk it is (0 to 1, with the overshoot of a
 * real spring) and how far it leans, in pixels.
 */
export function jackAt(phase: number): { out: number; lean: number } {
  const rise = span(phase, 0.07, 0.26),
    back = span(phase, 0.86, 1);
  // A spring let go: it overshoots, rings, and settles.
  const sprung = rise >= 1 ? 1 : 1 - Math.exp(-6 * rise) * Math.cos(rise * 16);
  const out = Math.max(0, sprung * (1 - ease(back)));
  return { out, lean: Math.sin(phase * 34) * 5 * (1 - phase) * out };
}
export function paintJack(
  c: CanvasRenderingContext2D,
  trunk: WorldProp,
  frame: CosmeticFrame
): void {
  const jack = jackAt(frame.phase);
  if (jack.out <= 0.01) return;
  const base = over(trunk, trunk.width / 2 - 0.05, trunk.depth / 2 + 0.05, 0.58);
  const head = { x: base.x + jack.lean, y: base.y - 30 * jack.out };
  c.save();
  // The spring: a zigzag that stretches with it.
  c.strokeStyle = '#9aa3a8';
  c.lineWidth = 1.3;
  c.lineJoin = 'round';
  c.beginPath();
  c.moveTo(base.x, base.y);
  const coils = 9;
  for (let coil = 1; coil <= coils; coil++) {
    const t = coil / coils;
    c.lineTo(
      base.x + (head.x - base.x) * t + (coil % 2 ? 4 : -4) * (coil < coils ? 1 : 0),
      base.y + (head.y + 6 - base.y) * t
    );
  }
  c.stroke();
  // A ruff, a white face, a red nose, and far too wide a smile.
  c.fillStyle = '#e8c74a';
  for (let frill = -2; frill <= 2; frill++) {
    c.beginPath();
    c.ellipse(head.x + frill * 2.6, head.y + 6.4, 2, 1.6, 0, 0, TAU);
    c.fill();
  }
  c.fillStyle = '#f7f3ea';
  c.beginPath();
  c.arc(head.x, head.y, 6.4, 0, TAU);
  c.fill();
  c.fillStyle = '#7a4fb5';
  c.beginPath();
  c.moveTo(head.x - 5.6, head.y - 3.6);
  c.lineTo(head.x + 1.2 + jack.lean * 0.5, head.y - 16);
  c.lineTo(head.x + 5.6, head.y - 3.6);
  c.fill();
  c.fillStyle = '#3f9d93';
  c.fillRect(head.x - 5.8, head.y - 4.8, 11.6, 1.8);
  c.fillStyle = '#f0c14b';
  c.beginPath();
  c.arc(head.x + 1.2 + jack.lean * 0.5, head.y - 16, 1.7, 0, TAU);
  c.fill();
  c.fillStyle = '#23262a';
  c.fillRect(head.x - 3, head.y - 1.8, 1.4, 1.8);
  c.fillRect(head.x + 1.6, head.y - 1.8, 1.4, 1.8);
  c.strokeStyle = '#c0392b';
  c.lineWidth = 1.1;
  c.beginPath();
  c.arc(head.x, head.y + 0.6, 3.8, 0.25, Math.PI - 0.25);
  c.stroke();
  c.fillStyle = '#d8362f';
  c.beginPath();
  c.arc(head.x, head.y + 0.6, 1.6, 0, TAU);
  c.fill();
  c.restore();
}

/** How far a spotlight will turn to follow somebody, in tiles from its stand. */
export const LIMELIGHT_REACH = 11;
/**
 * Where the spot falls: it swings from the stage it normally lights to whoever asked for
 * it, follows them while they stay within its reach, and fades at both ends.
 */
export function limelightAt(
  lamp: WorldProp,
  frame: CosmeticFrame,
  quarry: Point
): { at: Point; glow: number } {
  const stand = { x: lamp.x + lamp.width / 2, y: lamp.y + lamp.depth / 2 };
  const home = { x: stand.x, y: stand.y - 2.6 };
  const offset = { x: quarry.x - stand.x, y: quarry.y - stand.y };
  const far = Math.hypot(offset.x, offset.y);
  const reach = far > LIMELIGHT_REACH ? LIMELIGHT_REACH / far : 1;
  const target = { x: stand.x + offset.x * reach, y: stand.y + offset.y * reach };
  const swing = ease(span(frame.phase, 0, 0.12));
  return {
    at: {
      x: home.x + (target.x - home.x) * swing,
      y: home.y + (target.y - home.y) * swing,
    },
    glow: Math.min(span(frame.phase, 0, 0.06), 1 - span(frame.phase, 0.9, 1)),
  };
}
/** The pool of light on the floor, under whoever stands in it. */
export function paintLimelightPool(
  c: CanvasRenderingContext2D,
  lamp: WorldProp,
  frame: CosmeticFrame,
  quarry: Point,
  night: number
): void {
  const spot = limelightAt(lamp, frame, quarry);
  if (spot.glow <= 0) return;
  const at = project(spot.at);
  c.save();
  c.translate(at.x, at.y);
  c.scale(1, 0.5);
  const pool = c.createRadialGradient(0, 0, 0, 0, 0, 34);
  pool.addColorStop(0, `rgba(255,244,205,${(0.5 + night * 0.3).toFixed(2)})`);
  pool.addColorStop(0.7, `rgba(255,236,170,${(0.28 + night * 0.25).toFixed(2)})`);
  pool.addColorStop(1, 'rgba(255,236,170,0)');
  c.globalAlpha = spot.glow;
  c.fillStyle = pool;
  c.beginPath();
  c.arc(0, 0, 34, 0, TAU);
  c.fill();
  // By day the pool hardly shows on a pale floor: its rim says where it is.
  c.strokeStyle = 'rgba(255,250,225,.55)';
  c.lineWidth = 1.4;
  c.beginPath();
  c.arc(0, 0, 27, 0, TAU);
  c.stroke();
  c.restore();
}
/** The beam itself, from the lens down to its pool: drawn over the scene, as haze is. */
export function paintLimelightBeam(
  c: CanvasRenderingContext2D,
  lamp: WorldProp,
  frame: CosmeticFrame,
  quarry: Point,
  night: number
): void {
  const spot = limelightAt(lamp, frame, quarry);
  if (spot.glow <= 0) return;
  const lens = over(lamp, 0.25, 0.26, 1.74),
    at = project(spot.at);
  const beam = c.createLinearGradient(lens.x, lens.y, at.x, at.y);
  beam.addColorStop(0, `rgba(255,244,205,${(0.3 + night * 0.25).toFixed(2)})`);
  beam.addColorStop(1, 'rgba(255,244,205,0.03)');
  c.save();
  c.globalCompositeOperation = 'lighter';
  c.globalAlpha = spot.glow;
  c.fillStyle = beam;
  c.beginPath();
  c.moveTo(lens.x - 2.5, lens.y);
  c.lineTo(lens.x + 2.5, lens.y);
  c.lineTo(at.x + 27, at.y);
  c.lineTo(at.x - 27, at.y);
  c.closePath();
  c.fill();
  c.restore();
}
