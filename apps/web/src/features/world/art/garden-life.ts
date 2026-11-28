/**
 * Small lives of the garden. Every position is a pure function of the scene clock, drawn
 * beside its own host object: no timer, no retained state, no collision, no network.
 */
import type { Atmosphere } from '../atmosphere';
import { project } from '../geometry';
import type { Season } from '../season';
import type { Camera, Point, Quality, WorldDefinition, WorldProp } from '../types';
import { nightStrength } from './lighting';
import { windAt } from './wind';

const TAU = Math.PI * 2;
const ease = (t: number) => t * t * (3 - 2 * t);
const cycle = (time: number, period: number) => ((time % period) + period) % period;
const hash = (index: number, seed: number) => {
  const value = Math.sin(index * 127.1 + seed * 311.7) * 43758.5453;
  return value - Math.floor(value);
};
/** Day creatures rest at night and in the rain; an unknown clock is an ordinary day. */
function daytime(atmosphere: Atmosphere | undefined): boolean {
  return !atmosphere || (nightStrength(atmosphere.phase) < 0.25 && atmosphere.weather !== 'rain');
}

/** The family's round of the pond: a long glide, then a pause to dabble. Pond-local tiles. */
export function duckAt(
  time: number,
  follower: number
): { x: number; y: number; heading: number; moving: boolean; dabble: number } {
  const lap = 96,
    stops = 4,
    leg = lap / stops;
  const local = cycle(time, lap);
  const index = Math.floor(local / leg),
    within = local - index * leg;
  // Two thirds of each leg travel, one third rests: nothing glides for ever.
  const travel = Math.min(1, within / (leg * 0.66));
  // Ducklings keep their place in the line, also while the family rests.
  const progress = (index + ease(travel)) / stops - follower * 0.026;
  const angle = progress * TAU + 0.6;
  // The round stays on open water, clear of the boardwalk's tip.
  const x = 4.5 + Math.cos(angle) * 2.4,
    y = 3.7 + Math.sin(angle) * 1.5;
  const resting = within - leg * 0.66;
  return {
    x,
    y,
    // Tangent of the round, as a screen-space bearing.
    heading: Math.atan2(
      (-Math.sin(angle) * 2.4 + Math.cos(angle) * 1.5) * 16,
      (-Math.sin(angle) * 2.4 - Math.cos(angle) * 1.5) * 32
    ),
    moving: travel < 1,
    dabble:
      resting > 1.5 && resting < 4.5 && !follower ? Math.sin(((resting - 1.5) / 3) * Math.PI) : 0,
  };
}
function paintDuck(
  c: CanvasRenderingContext2D,
  at: Point,
  heading: number,
  size: number,
  duckling: boolean,
  dabble: number,
  asleep: boolean
): void {
  const facing = Math.cos(heading) >= 0 ? 1 : -1;
  c.save();
  c.translate(at.x, at.y);
  c.scale(facing * size, size);
  // Upended to feed: the tail points at the sky and the head is under water.
  c.rotate(dabble * 1.15);
  c.fillStyle = duckling ? '#e9c84f' : '#f4f1e6';
  c.beginPath();
  c.ellipse(0, -2.2, 5.2, 3, 0, 0, TAU);
  c.fill();
  c.fillStyle = duckling ? '#d2ae3c' : '#d9d5c5';
  c.beginPath();
  c.moveTo(-4.4, -3.2);
  c.lineTo(-7.2, -5.2);
  c.lineTo(-4.6, -1.2);
  c.closePath();
  c.fill();
  c.beginPath();
  c.ellipse(-0.6, -2.4, 3, 1.6, -0.2, 0, TAU);
  c.fill();
  if (asleep) {
    // Head tucked into the back feathers.
    c.fillStyle = duckling ? '#e9c84f' : '#f4f1e6';
    c.beginPath();
    c.ellipse(-1.4, -4.4, 2.2, 1.7, 0, 0, TAU);
    c.fill();
  } else {
    c.fillStyle = duckling ? '#e9c84f' : '#f4f1e6';
    c.fillRect(2.6, -6.6, 1.9, 4);
    c.beginPath();
    c.ellipse(3.9, -7, 2.3, 2, 0, 0, TAU);
    c.fill();
    c.fillStyle = '#e8963a';
    c.beginPath();
    c.moveTo(5.6, -7.4);
    c.lineTo(8.4, -6.6);
    c.lineTo(5.6, -6);
    c.closePath();
    c.fill();
    c.fillStyle = '#26323c';
    c.fillRect(4.2, -7.8, 0.9, 0.9);
  }
  c.restore();
}
export function paintPondFamily(
  c: CanvasRenderingContext2D,
  pond: WorldProp,
  time: number,
  reduced: boolean,
  atmosphere: Atmosphere | undefined,
  season: Season
): void {
  if (season === 'winter') return;
  const asleep = !daytime(atmosphere);
  const clock = reduced || asleep ? 7 : time;
  c.save();
  // Followers first: the mother is nearer the head of the line and paints over them.
  for (let follower = 3; follower >= 0; follower--) {
    const duck = duckAt(clock, follower);
    const at = project({ x: pond.x + duck.x, y: pond.y + duck.y }, 0.06);
    const moving = duck.moving && !reduced && !asleep;
    if (moving) {
      c.strokeStyle = 'rgba(214,240,232,.5)';
      c.lineWidth = 0.8;
      for (const side of [-1, 1]) {
        c.beginPath();
        c.moveTo(at.x, at.y);
        c.lineTo(
          at.x - Math.cos(duck.heading) * 9 + Math.sin(duck.heading) * side * 3.4,
          at.y - Math.sin(duck.heading) * 9 - Math.cos(duck.heading) * side * 1.7
        );
        c.stroke();
      }
    }
    const bob = reduced ? 0 : Math.sin(time * 2.3 + follower) * 0.5;
    paintDuck(
      c,
      { x: at.x, y: at.y + bob },
      duck.heading,
      follower ? 0.58 : 1,
      follower > 0,
      reduced ? 0 : duck.dabble,
      asleep
    );
  }
  c.restore();
}

/** One frog's minute: it sits, swells its throat, leaps, vanishes, and climbs back. */
export function frogAt(time: number): {
  state: 'sitting' | 'leaping' | 'under' | 'climbing';
  phase: number;
  croak: number;
} {
  const local = cycle(time, 54);
  if (local < 40) {
    const call = cycle(local, 13);
    return { state: 'sitting', phase: 0, croak: call < 1.6 ? Math.sin((call / 1.6) * Math.PI) : 0 };
  }
  if (local < 40.7) return { state: 'leaping', phase: (local - 40) / 0.7, croak: 0 };
  if (local < 51) return { state: 'under', phase: (local - 40.7) / 10.3, croak: 0 };
  return { state: 'climbing', phase: (local - 51) / 3, croak: 0 };
}
/** A frog startled off its leaf: it leaps at once, stays under, and climbs back. */
export function frogStartled(phase: number): ReturnType<typeof frogAt> {
  if (phase < 0.2) return { state: 'leaping', phase: phase / 0.2, croak: 0 };
  if (phase < 0.78) return { state: 'under', phase: (phase - 0.2) / 0.58, croak: 0 };
  return { state: 'climbing', phase: (phase - 0.78) / 0.22, croak: 0 };
}
export function paintFrog(
  c: CanvasRenderingContext2D,
  lily: WorldProp,
  time: number,
  reduced: boolean,
  atmosphere: Atmosphere | undefined,
  season: Season,
  startled?: number
): void {
  if (season === 'winter' || season === 'autumn') return;
  const frog = reduced ? frogAt(0) : startled === undefined ? frogAt(time) : frogStartled(startled);
  const seat = project({ x: lily.x + lily.width * 0.5, y: lily.y + lily.depth * 0.45 }, 0.16);
  const splash = project({
    x: lily.x + lily.width * 0.5 + 0.9,
    y: lily.y + lily.depth * 0.45 + 0.5,
  });
  c.save();
  if (frog.state === 'under') {
    if (frog.phase < 0.16) {
      const ring = frog.phase / 0.16;
      c.strokeStyle = `rgba(214,240,232,${(0.6 * (1 - ring)).toFixed(2)})`;
      c.lineWidth = 0.9;
      c.beginPath();
      c.ellipse(splash.x, splash.y, 3 + ring * 11, 1.4 + ring * 5, 0, 0, TAU);
      c.stroke();
    }
    c.restore();
    return;
  }
  let at = seat,
    stretch = 0;
  if (frog.state === 'leaping') {
    at = {
      x: seat.x + (splash.x - seat.x) * frog.phase,
      y: seat.y + (splash.y - seat.y) * frog.phase - Math.sin(frog.phase * Math.PI) * 13,
    };
    stretch = Math.sin(frog.phase * Math.PI);
  } else if (frog.state === 'climbing') c.globalAlpha = Math.min(1, frog.phase * 2);
  c.translate(at.x, at.y);
  const green = !atmosphere || nightStrength(atmosphere.phase) < 0.4 ? '#5d9a3f' : '#3f6f3c';
  c.fillStyle = green;
  c.beginPath();
  c.ellipse(0, -1.6, 3.4 + stretch * 1.4, 2.3 - stretch * 0.5, -stretch * 0.5, 0, TAU);
  c.fill();
  // Folded hind legs, then the two watchful eyes.
  c.beginPath();
  c.ellipse(-2.6 - stretch * 2, -0.4, 1.9, 1.1, 0.4, 0, TAU);
  c.ellipse(2.4, -0.3, 1.5, 1, -0.4, 0, TAU);
  c.fill();
  if (frog.croak > 0) {
    c.fillStyle = '#dfe9b4';
    c.beginPath();
    c.ellipse(2.6, -0.9, 1.2 + frog.croak * 1.5, 1 + frog.croak * 1.2, 0, 0, TAU);
    c.fill();
  }
  c.fillStyle = '#eef3c9';
  c.fillRect(0.9, -4.3, 1.3, 1.3);
  c.fillRect(2.7, -4, 1.3, 1.3);
  c.fillStyle = '#1f2a22';
  c.fillRect(1.4, -4, 0.7, 0.8);
  c.fillRect(3.2, -3.7, 0.7, 0.8);
  c.restore();
}

/** A dragonfly holds its station, then darts to another and holds again. */
export function dragonflyAt(time: number, index: number): { x: number; y: number; z: number } {
  const local = cycle(time + index * 9.5, 22);
  const stations = [
    { x: 0.4, y: 0.3, z: 1.25 },
    { x: 1.5, y: -0.3, z: 0.8 },
    { x: 0.9, y: 1.1, z: 1.05 },
  ];
  const leg = Math.floor(local / (22 / 3)),
    within = local - (leg * 22) / 3;
  const from = stations[leg % 3],
    to = stations[(leg + 1) % 3];
  // Six still seconds, then a dart of barely a second.
  const t = ease(Math.max(0, Math.min(1, (within - 6.2) / 1.1)));
  const hover = t === 0 || t === 1 ? 1 : 0;
  return {
    x: from.x + (to.x - from.x) * t + Math.sin(time * 6.1 + index) * 0.03 * hover,
    y: from.y + (to.y - from.y) * t + Math.cos(time * 5.3 + index) * 0.03 * hover,
    z: from.z + (to.z - from.z) * t + Math.sin(time * 3.7 + index) * 0.04,
  };
}
export function paintDragonfly(
  c: CanvasRenderingContext2D,
  reeds: WorldProp,
  time: number,
  index: number
): void {
  const fly = dragonflyAt(time, index);
  const at = project({ x: reeds.x + fly.x, y: reeds.y + fly.y }, fly.z);
  c.save();
  c.translate(at.x, at.y);
  c.strokeStyle = index % 2 ? '#3d8fb5' : '#c2563a';
  c.lineWidth = 1.2;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(-4, 0.6);
  c.lineTo(3, -0.4);
  c.stroke();
  // Two pairs of wings blur into a pale, beating fan.
  const beat = 0.5 + Math.abs(Math.sin(time * 38 + index)) * 0.5;
  c.fillStyle = `rgba(226,244,248,${(0.35 + beat * 0.3).toFixed(2)})`;
  for (const side of [-1, 1]) {
    c.beginPath();
    c.ellipse(0.6, side * 2.6 * beat, 1.4, 3.2, side * 0.25, 0, TAU);
    c.ellipse(-0.9, side * 2.2 * beat, 1.1, 2.6, -side * 0.2, 0, TAU);
    c.fill();
  }
  c.restore();
}

/** Bees leave the landing board, work a circuit of the flowers nearby and come home. */
export function beeAt(time: number, index: number): { x: number; y: number; z: number } {
  const local = cycle(time * 0.42 + index * 2.1, TAU * 3);
  const reach = 1 + (index % 3) * 0.55;
  const sweep = local + index * 2.4;
  const out = (1 - Math.cos(local / 3)) / 2;
  return {
    x: 0.4 + Math.cos(sweep) * reach * out,
    y: 0.9 + Math.sin(sweep * 1.3) * reach * out * 0.8,
    z: 0.3 + out * 0.5 + Math.sin(time * 9 + index) * 0.04,
  };
}
export function paintBees(
  c: CanvasRenderingContext2D,
  hive: WorldProp,
  time: number,
  count: number
): void {
  c.save();
  for (let index = 0; index < count; index++) {
    const bee = beeAt(time + hive.x, index);
    const at = project({ x: hive.x + bee.x, y: hive.y + bee.y }, bee.z);
    c.fillStyle = '#2f2a24';
    c.fillRect(at.x - 1.3, at.y - 0.7, 2.6, 1.4);
    c.fillStyle = '#f0c23c';
    c.fillRect(at.x - 0.4, at.y - 0.7, 0.9, 1.4);
    c.fillStyle = 'rgba(240,248,250,.6)';
    c.fillRect(at.x - 0.9, at.y - 1.9, 1.8, 1.1);
  }
  c.restore();
}

/** Moths circle a lit lantern, drawn in and thrown out by the light. */
export function paintMoths(
  c: CanvasRenderingContext2D,
  lamp: WorldProp,
  time: number,
  strength: number
): void {
  if (strength <= 0) return;
  c.save();
  c.globalAlpha = Math.min(1, strength * 1.6);
  for (let index = 0; index < 3; index++) {
    const turn = time * (1.5 + index * 0.4) + index * 2.1;
    const radius = 0.26 + Math.sin(time * 0.9 + index * 1.7) * 0.12;
    const at = project(
      {
        x: lamp.x + 0.21 + Math.cos(turn) * radius,
        y: lamp.y + 0.21 + Math.sin(turn) * radius,
      },
      1.92 + Math.sin(turn * 1.7 + index) * 0.18
    );
    const flutter = 0.9 + Math.abs(Math.sin(time * 21 + index)) * 0.9;
    c.fillStyle = '#f4ecd2';
    c.beginPath();
    c.ellipse(at.x - flutter * 0.6, at.y, flutter, 1, -0.4, 0, TAU);
    c.ellipse(at.x + flutter * 0.6, at.y, flutter, 1, 0.4, 0, TAU);
    c.fill();
  }
  c.restore();
}

/** Four coloured vanes turn with the breeze; in still air they only tremble. */
/** Whole turns a flicked pinwheel adds: it ends exactly where the breeze would have it. */
const FLICK_TURNS = 7;
/** A flicked pinwheel races, then runs down: the angle it adds, and how blurred it is. */
export function pinwheelFlick(phase: number): { angle: number; blur: number } {
  const run = 1 - (1 - phase) ** 3;
  return { angle: FLICK_TURNS * TAU * run, blur: (1 - phase) ** 2 * Math.min(1, phase * 12) };
}
export function paintPinwheel(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number,
  reduced: boolean,
  flicked?: number
): void {
  const hub = project({ x: prop.x + 0.15, y: prop.y + 0.15 }, 1.08);
  const push = reduced ? 0 : 0.6 + Math.abs(windAt(prop.x, prop.y, time)) * 5;
  const flick = reduced || flicked === undefined ? null : pinwheelFlick(flicked);
  const angle = reduced ? 0.4 : time * push + (flick?.angle ?? 0);
  c.save();
  c.translate(hub.x, hub.y);
  // The wheel faces the lower left, like every front panel of the scene.
  c.transform(1, 0.5, 0, 1, 0, 0);
  if (flick && flick.blur > 0.02) {
    // Too fast to see its vanes: a wheel of mixed colour.
    c.globalAlpha = flick.blur * 0.55;
    c.fillStyle = '#f0b860';
    c.beginPath();
    c.ellipse(0, 0, 9, 9, 0, 0, TAU);
    c.fill();
    c.globalAlpha = 1;
  }
  ['#e4572e', '#f6cf47', '#3f9d93', '#8e6fd0'].forEach((colour, vane) => {
    const a = angle + (vane * TAU) / 4;
    c.fillStyle = colour;
    c.beginPath();
    c.moveTo(0, 0);
    c.lineTo(Math.cos(a) * 9, Math.sin(a) * 9);
    c.lineTo(Math.cos(a + 0.9) * 5.5, Math.sin(a + 0.9) * 5.5);
    c.closePath();
    c.fill();
  });
  c.fillStyle = '#f7f1dc';
  c.beginPath();
  c.ellipse(0, 0, 1.6, 1.6, 0, 0, TAU);
  c.fill();
  c.restore();
}

/** A squirrel's errand on one trunk: down, a pause at the foot, up, and a long absence. */
export function squirrelAt(time: number): { height: number; visible: boolean; headDown: boolean } {
  const local = cycle(time, 47);
  if (local < 3) return { height: 1 - ease(local / 3), visible: true, headDown: true };
  if (local < 9) return { height: 0, visible: true, headDown: false };
  if (local < 12) return { height: ease((local - 9) / 3), visible: true, headDown: false };
  return { height: 1, visible: false, headDown: false };
}
/** Its tree was shaken: the squirrel comes down to say what it thinks of that. */
function paintScolding(c: CanvasRenderingContext2D, time: number): void {
  c.strokeStyle = 'rgba(35,26,20,.7)';
  c.lineWidth = 0.7;
  for (const reach of [4.5, 7]) {
    c.beginPath();
    c.arc(3.6, -5.8, reach + Math.sin(time * 26) * 0.6, -0.7, 0.5);
    c.stroke();
  }
}
export function paintSquirrel(
  c: CanvasRenderingContext2D,
  tree: WorldProp,
  time: number,
  trunk: number,
  scolding = false
): void {
  const squirrel = scolding ? { height: 0, visible: true, headDown: false } : squirrelAt(time);
  if (!squirrel.visible) return;
  const base = project({ x: tree.x + tree.width / 2, y: tree.y + tree.depth / 2 });
  const nibble = squirrel.height === 0 ? Math.sin(time * (scolding ? 34 : 14)) * 0.5 : 0;
  c.save();
  c.translate(base.x - 4, base.y - 5 - squirrel.height * trunk + nibble);
  if (scolding) paintScolding(c, time);
  if (squirrel.headDown) c.scale(1, -1);
  c.fillStyle = '#b06a3a';
  // A plume of a tail, then the body and the head.
  c.beginPath();
  c.ellipse(-3.4, -4.6, 2.6, 4.6, -0.5, 0, TAU);
  c.fill();
  c.fillStyle = '#c47d49';
  c.beginPath();
  c.ellipse(0, -1.8, 2.8, 3.6, 0.15, 0, TAU);
  c.ellipse(1.4, -5.8, 2, 1.8, 0, 0, TAU);
  c.fill();
  c.fillStyle = '#f0dcc0';
  c.beginPath();
  c.ellipse(1, -1.4, 1.2, 2.2, 0.15, 0, TAU);
  c.fill();
  c.fillStyle = '#231a14';
  c.fillRect(2, -6.4, 0.9, 0.9);
  c.restore();
}

/** Where fireflies drift after dusk: banks, groves and the meadow, in world tiles. */
const FIREFLY_GLADES: readonly (readonly [x: number, y: number, radius: number])[] = [
  [27, 70, 5],
  [9, 79, 5],
  [4, 62, 4],
  [50, 67, 4],
  [86, 25, 6],
  [82, 68, 6],
  [0, 30, 4],
  [40, 3, 5],
  [72, 12, 5],
];
/** A slow glowing drift with long dark intervals: tiles above the turf and a 0..1 glow. */
export function fireflyAt(
  time: number,
  glade: number,
  index: number
): { x: number; y: number; z: number; glow: number } {
  const [gx, gy, radius] = FIREFLY_GLADES[glade % FIREFLY_GLADES.length];
  const seed = glade * 17 + index;
  const pace = 0.11 + hash(index, seed) * 0.08;
  const a = time * pace + hash(index, seed + 1) * TAU,
    b = time * pace * 0.7 + hash(index, seed + 2) * TAU;
  const blink = cycle(time + hash(index, seed + 3) * 9, 5.5 + hash(index, seed + 4) * 3);
  return {
    x: gx + Math.cos(a) * radius * (0.35 + hash(index, seed + 5) * 0.65),
    y: gy + Math.sin(b) * radius * (0.35 + hash(index, seed + 6) * 0.65),
    z: 0.5 + hash(index, seed + 7) * 1.1 + Math.sin(time * 0.8 + index) * 0.15,
    glow: blink < 1.8 ? Math.sin((blink / 1.8) * Math.PI) : 0,
  };
}
/** Fireflies come out after dusk in fair weather, and never in winter. */
function firefliesOut(atmosphere: Atmosphere, reduced: boolean, season: Season): boolean {
  if (reduced || season === 'winter') return false;
  if (atmosphere.weather === 'rain' || atmosphere.weather === 'snow') return false;
  return nightStrength(atmosphere.phase) >= 0.25;
}
function paintGlow(c: CanvasRenderingContext2D, at: Point, glow: number): void {
  const radius = 5.5;
  const halo = c.createRadialGradient(at.x, at.y, 0, at.x, at.y, radius);
  halo.addColorStop(0, `rgba(238,255,170,${(0.95 * glow).toFixed(3)})`);
  halo.addColorStop(0.3, `rgba(206,240,120,${(0.4 * glow).toFixed(3)})`);
  halo.addColorStop(1, 'rgba(180,230,100,0)');
  c.fillStyle = halo;
  c.beginPath();
  c.ellipse(at.x, at.y, radius, radius, 0, 0, TAU);
  c.fill();
}
/** Painted in scene pixels over the whole frame: a glow has no depth to sort. */
export function paintFireflies(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  atmosphere: Atmosphere,
  time: number,
  quality: Quality,
  reduced: boolean,
  season: Season
): void {
  if (!firefliesOut(atmosphere, reduced, season)) return;
  const each = { low: 2, balanced: 4, high: 6 }[quality];
  const halfW = camera.width / (2 * camera.zoom) + 20,
    halfH = camera.height / (2 * camera.zoom) + 20;
  const seen = (at: Point) =>
    Math.abs(at.x - camera.center.x) <= halfW && Math.abs(at.y - camera.center.y) <= halfH;
  const inside = (fly: Point) =>
    fly.x >= 0 && fly.y >= 0 && fly.x < world.width && fly.y < world.height;
  c.save();
  c.globalCompositeOperation = 'screen';
  for (let glade = 0; glade < FIREFLY_GLADES.length; glade++)
    for (let index = 0; index < each; index++) {
      const fly = fireflyAt(time, glade, index);
      if (fly.glow <= 0.02 || !inside(fly)) continue;
      const at = project(fly, fly.z);
      if (seen(at)) paintGlow(c, at, fly.glow);
    }
  c.restore();
}

/** A moored boat answers the water: a slight rock and rise, in sprite pixels and radians. */
export function boatRock(time: number, x: number): { lift: number; tilt: number } {
  return { lift: Math.sin(time * 1.1 + x) * 0.9, tilt: Math.sin(time * 0.8 + x * 0.7) * 0.022 };
}
