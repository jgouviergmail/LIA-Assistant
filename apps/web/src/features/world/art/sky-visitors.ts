/**
 * What crosses the air above the garden without asking: a saucer that takes an interest
 * in the plastic flamingo after dark, and a paper plane nobody admits to having thrown.
 * Both are pure functions of the scene clock (or of a response's phase), drawn over the
 * scene: no timer, no state, no collision, and never a light the scene relies on.
 */
import { SITE_OFFSET_X } from '../definition';
import { project } from '../geometry';
import type { Motion } from '../prop-antics';
import { STILL } from '../prop-antics';
import type { Point, WorldProp } from '../types';

const TAU = Math.PI * 2;
const clamp = (p: number) => Math.max(0, Math.min(1, p));
const span = (p: number, from: number, to: number) => clamp((p - from) / (to - from));
const ease = (p: number) => p * p * (3 - 2 * p);

// ── The saucer ─────────────────────────────────────────────────────────────

/** A visit lasts this long, whether it comes by itself or is called. */
export const SAUCER_SECONDS = 12;
/** By itself, the saucer comes back this often, on nights when it comes at all. */
export const SAUCER_EVERY = 233;
/** Where an uncalled visit stands, 0 to 1; null between two visits. */
export function saucerVisit(time: number): number | null {
  if (!Number.isFinite(time) || time < 0) return null;
  // The first visit waits a while: nobody is abducted on arrival.
  const local = (time + SAUCER_EVERY - 71) % SAUCER_EVERY;
  return local < SAUCER_SECONDS ? local / SAUCER_SECONDS : null;
}
export interface Saucer {
  /** Scene pixels from its hovering station above the flamingo. */
  x: number;
  y: number;
  tilt: number;
  /** 0 to 1: how bright the beam is. */
  beam: number;
  /** 0 to 1: how far up the beam the flamingo has been taken. */
  lift: number;
}
export function saucerAt(phase: number): Saucer {
  const arrive = ease(span(phase, 0, 0.16)),
    leave = span(phase, 0.86, 1);
  const hover = Math.sin(phase * 58) * 1.4;
  const lift = Math.min(ease(span(phase, 0.3, 0.48)), 1 - ease(span(phase, 0.62, 0.78)));
  return {
    x: (1 - arrive) * 190 - leave * leave * 260,
    y: -(1 - arrive) * 150 - leave * leave * 190 + hover,
    tilt: (1 - arrive) * -0.3 + leave * 0.5 + Math.sin(phase * 31) * 0.03,
    beam: Math.min(span(phase, 0.22, 0.27), 1 - span(phase, 0.8, 0.84)),
    lift,
  };
}
/** The flamingo in the beam: it goes up turning slowly, and comes down a little crooked. */
export function abductedMotion(phase: number): Motion {
  const saucer = saucerAt(phase);
  if (saucer.lift <= 0 && phase < 0.78) return STILL;
  return {
    ...STILL,
    y: -34 * saucer.lift,
    sx: Math.cos(saucer.lift * TAU),
    turn: phase > 0.6 ? Math.sin(phase * 40) * 0.1 * (1 - phase) * 3 : 0,
  };
}
const LIGHTS = ['#ff6b8b', '#ffd66b', '#7fe3c4', '#8fb8ff', '#ffffff'];
/** Where the saucer hovers: well above the flamingo's head. */
const station = (flamingo: WorldProp): Point =>
  project({ x: flamingo.x + flamingo.width / 2, y: flamingo.y + flamingo.depth / 2 }, 3.4);
export function paintSaucer(
  c: CanvasRenderingContext2D,
  flamingo: WorldProp,
  phase: number,
  time: number
): void {
  const saucer = saucerAt(phase),
    hover = station(flamingo);
  const at = { x: hover.x + saucer.x, y: hover.y + saucer.y };
  const ground = project({
    x: flamingo.x + flamingo.width / 2,
    y: flamingo.y + flamingo.depth / 2,
  });
  c.save();
  if (saucer.beam > 0) {
    const beam = c.createLinearGradient(0, at.y, 0, ground.y);
    beam.addColorStop(0, `rgba(190,255,225,${(0.5 * saucer.beam).toFixed(2)})`);
    beam.addColorStop(1, `rgba(190,255,225,${(0.1 * saucer.beam).toFixed(2)})`);
    c.globalCompositeOperation = 'lighter';
    c.fillStyle = beam;
    c.beginPath();
    c.moveTo(at.x - 7, at.y + 4);
    c.lineTo(at.x + 7, at.y + 4);
    c.lineTo(ground.x + 19, ground.y + 2);
    c.lineTo(ground.x - 19, ground.y + 2);
    c.closePath();
    c.fill();
    c.fillStyle = `rgba(190,255,225,${(0.3 * saucer.beam).toFixed(2)})`;
    c.beginPath();
    c.ellipse(ground.x, ground.y + 2, 19, 7, 0, 0, TAU);
    c.fill();
    c.globalCompositeOperation = 'source-over';
  }
  c.translate(at.x, at.y);
  c.rotate(saucer.tilt);
  // The dome, then the dish it sits on.
  const glass = c.createLinearGradient(0, -13, 0, -2);
  glass.addColorStop(0, '#d9fbff');
  glass.addColorStop(1, '#6fc1d6');
  c.fillStyle = glass;
  c.beginPath();
  c.ellipse(0, -3, 9.5, 9, 0, Math.PI, 0);
  c.fill();
  c.fillStyle = '#2d3a44';
  c.beginPath();
  c.ellipse(0, -6, 2.2, 2.8, 0, 0, TAU);
  c.fill();
  const hull = c.createLinearGradient(0, -5, 0, 7);
  hull.addColorStop(0, '#e3e9ee');
  hull.addColorStop(0.55, '#9aa7b2');
  hull.addColorStop(1, '#5d6a76');
  c.fillStyle = hull;
  c.beginPath();
  c.ellipse(0, 0, 23, 6.4, 0, 0, TAU);
  c.fill();
  c.fillStyle = '#46525e';
  c.beginPath();
  c.ellipse(0, 3.4, 11, 2.6, 0, 0, TAU);
  c.fill();
  // Running lights go round the rim.
  for (let light = 0; light < 7; light++) {
    const angle = (light / 7) * Math.PI - Math.PI,
      lit = (Math.floor(time * 9) + light) % LIGHTS.length;
    c.fillStyle = LIGHTS[lit];
    c.beginPath();
    c.arc(Math.cos(angle) * 19, 1.2 - Math.sin(angle) * 3.4, 1.25, 0, TAU);
    c.fill();
  }
  c.restore();
}

// ── The paper plane ────────────────────────────────────────────────────────

export const PLANE_EVERY = 83;
const PLANE_FLIGHT = 8;
const PLANE_REST = 16;
/** Thrown from the roof above the terrace; it comes down on the lawn, somewhere. */
const PLANE_FROM = [31, 47.6, 3.5] as const;
const PLANE_LANDINGS = [
  [27.5, 60.5],
  [40.5, 62.5],
  [20.5, 61.5],
  [33.5, 66.5],
] as const;
export interface PaperPlane {
  /** World tiles and height above the ground. */
  x: number;
  y: number;
  z: number;
  landed: boolean;
  /** 0 to 1: it fades away after a rest on the grass. */
  alpha: number;
}
function planePath(flight: number, p: number): { x: number; y: number; z: number } {
  const [lx, ly] = PLANE_LANDINGS[flight % PLANE_LANDINGS.length];
  const [fx, fy, fz] = PLANE_FROM;
  const along = ease(p);
  const x = fx + (lx - fx) * along,
    y = fy + (ly - fy) * along;
  // It sweeps to one side and back, and stalls twice before it gives up.
  const side = Math.sin(p * TAU) * 2.4 * (1 - p),
    length = Math.hypot(lx - fx, ly - fy) || 1;
  return {
    x: x + SITE_OFFSET_X - ((ly - fy) / length) * side,
    y: y + ((lx - fx) / length) * side,
    z: fz * (1 - p) ** 1.5 + Math.sin(p * Math.PI * 3) * 0.45 * (1 - p),
  };
}
/** The paper plane at this instant; null while nobody has thrown one. */
export function paperPlaneAt(time: number): PaperPlane | null {
  if (!Number.isFinite(time) || time < 0) return null;
  const flight = Math.floor(time / PLANE_EVERY),
    local = time - flight * PLANE_EVERY - 9;
  if (local < 0 || local > PLANE_FLIGHT + PLANE_REST) return null;
  const p = Math.min(1, local / PLANE_FLIGHT);
  return {
    ...planePath(flight, p),
    landed: p >= 1,
    alpha: 1 - span(local, PLANE_FLIGHT + PLANE_REST - 2.5, PLANE_FLIGHT + PLANE_REST),
  };
}
export function paintPaperPlane(c: CanvasRenderingContext2D, time: number): void {
  const plane = paperPlaneAt(time);
  if (!plane) return;
  const before = paperPlaneAt(time - 0.12) ?? plane;
  const at = project(plane, plane.z),
    was = project(before, before.z),
    shadow = project(plane);
  // Landed, it lies as it fell: nose down in the grass.
  const heading = plane.landed ? 0.5 : Math.atan2(at.y - was.y, at.x - was.x);
  c.save();
  c.globalAlpha = plane.alpha;
  c.fillStyle = 'rgba(24,47,44,.16)';
  c.beginPath();
  c.ellipse(shadow.x, shadow.y, 8, 3, 0, 0, TAU);
  c.fill();
  c.translate(at.x, at.y - (plane.landed ? 1.5 : 0));
  c.rotate(heading);
  // Larger than a real one would be from here: it is meant to be noticed.
  c.scale(1.7, 1.7);
  c.fillStyle = '#fbf8ee';
  c.beginPath();
  c.moveTo(7, 0);
  c.lineTo(-6, -4.2);
  c.lineTo(-3.4, 0);
  c.closePath();
  c.fill();
  c.fillStyle = '#d9d4c4';
  c.beginPath();
  c.moveTo(7, 0);
  c.lineTo(-6, 3.4);
  c.lineTo(-3.4, 0);
  c.closePath();
  c.fill();
  c.restore();
}
