/**
 * The language quarter's square furniture (ADR-396), painted once on the renderer's cached
 * sprites: the market's stalls, the tourist office's kiosk, the fountain, the gate over the main
 * street and the bandstand in its garden. The houses are `quarter-houses.ts`. A sign is written
 * in the quarter's language, given by the renderer.
 */
import { project } from '../geometry';
import type { Point, Tone, WorldProp } from '../types';
import { BANDSTAND_FLOOR, CHESS, chessCentre, chessPoint } from '../language-quarter';
import {
  BULB_DROP,
  festoonBulbs,
  paintBulb,
  paintFestoon,
  type Bulb,
  type Festoon,
  type Hook,
} from './festoon';
import { shade, type Painter } from './painter';

const CREAM = '#f1e3c7';
const OAK = '#8a5b43';
const ENAMEL = '#31566a';
const LAMP_IRON = '#26332f';

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

/** Text on a vertical face that looks toward +y, skewed into the isometric plane. */
function lettering(
  p: Painter,
  at: { x: number; y: number; z: number },
  text: string | undefined,
  width: number,
  color: string,
  size = 12
) {
  if (!text) return;
  const point = project({ x: at.x, y: at.y }, at.z);
  const c = p.ctx;
  c.save();
  c.translate(point.x, point.y);
  c.transform(1, 0.5, 0, 1, 0, 0);
  c.font = `600 ${size}px system-ui, sans-serif`;
  c.textAlign = 'center';
  c.fillStyle = color;
  c.fillText(text, 0, 0, width * 32);
  c.restore();
}

/** Text on a vertical face that looks toward +x, skewed into the isometric plane. */
function sideLettering(
  p: Painter,
  at: { x: number; y: number; z: number },
  text: string | undefined,
  width: number,
  color: string,
  size = 12
) {
  if (!text) return;
  const point = project({ x: at.x, y: at.y }, at.z);
  const c = p.ctx;
  c.save();
  c.translate(point.x, point.y);
  c.transform(1, -0.5, 0, 1, 0, 0);
  c.font = `600 ${size}px system-ui, sans-serif`;
  c.textAlign = 'center';
  c.fillStyle = color;
  c.fillText(text, 0, 0, width * 32);
  c.restore();
}

/** A disc on a vertical face that looks toward +y: a clock, a plate, a lantern seen front on. */
function wallDisc(
  p: Painter,
  at: { x: number; y: number; z: number },
  radius: number,
  fill: string
) {
  const point = project({ x: at.x, y: at.y }, at.z);
  const c = p.ctx;
  c.save();
  c.translate(point.x, point.y);
  c.transform(1, 0.5, 0, 1, 0, 0);
  c.fillStyle = fill;
  c.beginPath();
  c.arc(0, 0, radius, 0, Math.PI * 2);
  c.fill();
  c.restore();
}

/** A round thing lying on a horizontal surface: a melon, an orange, a bunch of flowers. */
function flatDisc(
  p: Painter,
  at: { x: number; y: number; z: number },
  radius: number,
  fill: string
) {
  const point = project({ x: at.x, y: at.y }, at.z);
  const c = p.ctx;
  c.save();
  c.fillStyle = fill;
  c.beginPath();
  c.ellipse(point.x, point.y, radius, radius / 2, 0, 0, Math.PI * 2);
  c.fill();
  c.restore();
}

/** A point of a prop's own frame, on its sprite. */
function place(at: Hook): Point {
  return project({ x: at.x, y: at.y }, at.z);
}

/** Whether a prop's strings of lights burn: unless its owner switched them off. */
function lit(p: Painter): boolean {
  return p.decor.light !== false;
}

/** Points on a ring around (cx, cy), `sides` of them, `z` high. */
function ring(cx: number, cy: number, radius: number, z: number, sides: number, turn = 0) {
  return Array.from({ length: sides }, (_, i) => {
    const angle = (i / sides) * Math.PI * 2 + turn;
    return project({ x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius }, z);
  });
}

/** Whether a side of a ring, its outward normal at `angle`, faces the camera. */
function seen(angle: number): boolean {
  return Math.cos(angle) + Math.sin(angle) > -0.05;
}

// --- The market. ------------------------------------------------------------------------------

/** The market's own stall wears Spain's red and gold over its produce. */
const MARKET_CANVAS = ['#c8462b', '#e9b23c'] as const;
const MARKET_WARES = ['#c8462b', '#e9b23c', '#6b9a3a', '#e07a2e', '#7a3b6b', '#d8c34a'] as const;

/** The other stalls, by their tone: citrus and melons under red, cut flowers under green. */
const CANVAS: Readonly<Partial<Record<Tone, readonly [string, string]>>> = {
  clay: ['#b8372f', '#f3ead6'],
  sage: ['#3f7a52', '#f3ead6'],
};
const WARES: Readonly<Partial<Record<Tone, readonly string[]>>> = {
  clay: ['#f0a030', '#f4c542', '#e8742c', '#9cc24a', '#f0a030'],
  sage: ['#e7708f', '#f2d45c', '#9b7fd1', '#f4f0ff', '#d8344a'],
};

/**
 * A market stall: a trestle of crates under a striped canvas on four poles, its name on the
 * canvas's valance, lanterns hung under it for the evening.
 */
export function paintMarketStall(p: Painter, o: WorldProp, label?: string) {
  const w = o.width,
    d = o.depth,
    h = o.height;
  const canvas = CANVAS[o.tone] ?? MARKET_CANVAS;
  const wares = WARES[o.tone] ?? MARKET_WARES;
  for (const [x, y] of [
    [0.1, 0.15],
    [w - 0.2, 0.15],
  ])
    p.box(x, y, 0, 0.1, 0.1, h - 0.15, OAK);
  p.box(0.2, 0.3, 0, w - 0.4, d - 0.75, 0.74, '#9a7350');
  p.box(0.15, 0.25, 0.74, w - 0.3, d - 0.65, 0.05, '#b58a62');
  const crates = Math.max(3, Math.floor((w - 0.5) / 0.7));
  for (let i = 0; i < crates; i++) {
    const x = 0.28 + i * ((w - 0.56) / crates);
    p.box(x, 0.38, 0.79, (w - 0.7) / crates, d - 0.95, 0.14, '#c9a27a');
    [
      [0.16, 0.22],
      [0.36, 0.5],
      [0.18, 0.75],
    ].forEach(([dx, dy], j) =>
      flatDisc(p, { x: x + dx, y: 0.38 + dy, z: 0.97 }, 4.5, wares[(i * 3 + j) % wares.length])
    );
  }
  for (const [x, y] of [
    [0.1, d - 0.25],
    [w - 0.2, d - 0.25],
  ])
    p.box(x, y, 0, 0.1, 0.1, h - 0.4, OAK);
  const stripes = Math.max(6, Math.round(w / 0.35));
  for (let i = 0; i < stripes; i++) {
    const x0 = 0.05 + (i * (w - 0.1)) / stripes,
      x1 = 0.05 + ((i + 1) * (w - 0.1)) / stripes;
    p.polygon(
      [
        project({ x: x0, y: 0.1 }, h),
        project({ x: x1, y: 0.1 }, h),
        project({ x: x1, y: d - 0.1 }, h - 0.35),
        project({ x: x0, y: d - 0.1 }, h - 0.35),
      ],
      shade(canvas[i % 2], 6)
    );
  }
  p.box(0.05, d - 0.12, h - 0.62, w - 0.1, 0.02, 0.27, canvas[0]);
  lettering(p, { x: w / 2, y: d - 0.09, z: h - 0.53 }, label, w - 0.5, '#fff6e2', 10);
  for (const x of [0.6, w - 0.6]) wallDisc(p, { x, y: d - 0.3, z: h - 0.8 }, 3.2, '#f6d47c');
}

// --- The tourist office. ----------------------------------------------------------------------

/** The tourist office's dome: its rim's radius and height, and its apex's height. */
function kioskDome(o: Pick<WorldProp, 'width' | 'depth' | 'height'>) {
  // The rim stands proud of the walls, as `paintKiosk` draws it.
  const radius = Math.min(o.width, o.depth) / 2 - 0.08 + 0.14;
  return { radius, rim: o.height - 0.85, apex: o.height - 0.12 };
}

/**
 * The strings of lights on the tourist office's dome: one down each rib the camera sees, from the
 * finial to the rim, lying on the rib, so that none hangs before the « i » under the rim.
 */
export function kioskFestoons(o: Pick<WorldProp, 'width' | 'depth' | 'height'>): Festoon[] {
  const cx = o.width / 2,
    cy = o.depth / 2,
    dome = kioskDome(o);
  const apex: Hook = { x: cx, y: cy, z: dome.apex };
  const festoons: Festoon[] = [];
  for (let i = 0; i < 8; i++) {
    const angle = (i / 8) * Math.PI * 2 + Math.PI / 8;
    if (!seen(angle)) continue;
    const corner: Hook = {
      x: cx + Math.cos(angle) * dome.radius,
      y: cy + Math.sin(angle) * dome.radius,
      z: dome.rim,
    };
    festoons.push({ hooks: [corner, apex], sag: 0, spacing: 0.45 });
  }
  return festoons;
}

/** The tourist office: an octagonal kiosk under a dome, maps on its sides, an « i » above. */
export function paintKiosk(p: Painter, o: WorldProp, label?: string) {
  const w = o.width,
    d = o.depth,
    h = o.height;
  const cx = w / 2,
    cy = d / 2,
    r = Math.min(w, d) / 2 - 0.08;
  const base = ring(cx, cy, r, 0, 8, Math.PI / 8),
    rim = ring(cx, cy, r, h - 0.85, 8, Math.PI / 8);
  for (let i = 0; i < 8; i++) {
    const next = (i + 1) % 8;
    p.polygon([base[i], base[next], rim[next], rim[i]], i % 2 ? '#2f5d8c' : '#3d6f9f');
  }
  p.polygon(ring(cx, cy, r + 0.14, h - 0.85, 8, Math.PI / 8), ENAMEL);
  const apex = project({ x: cx, y: cy }, h - 0.12);
  const dome = ring(cx, cy, r + 0.14, h - 0.85, 8, Math.PI / 8);
  for (let i = 0; i < 8; i++)
    p.polygon([dome[i], dome[(i + 1) % 8], apex], i % 2 ? '#2a4f66' : '#355f78');
  p.box(cx - 0.03, cy - 0.03, h - 0.14, 0.06, 0.06, 0.14, '#d7ac62');
  for (const festoon of kioskFestoons(o)) paintFestoon(p.ctx, place, festoon, lit(p));
  p.panel(cx - 0.5, d - 0.25, 0.85, 1.0, 0.75, '#f6f1e6');
  for (const dz of [1.0, 1.15, 1.3]) p.panel(cx - 0.4, d - 0.24, dz, 0.8, 0.04, '#6b9a3a');
  wallDisc(p, { x: cx, y: d - 0.26, z: h - 1.12 }, 7, '#f6f1e6');
  lettering(p, { x: cx, y: d - 0.24, z: h - 1.19 }, 'i', 0.4, ENAMEL, 10);
  lettering(p, { x: cx, y: d - 0.24, z: 0.5 }, label, w - 0.2, CREAM, 9);
}

// --- The fountain. ----------------------------------------------------------------------------

/** The square's fountain: a round basin, its column and its upper bowl. The water moves at run time. */
export function paintPiazzaFountain(p: Painter, o: WorldProp) {
  const cx = o.width / 2,
    cy = o.depth / 2,
    r = Math.min(o.width, o.depth) / 2;
  const sides = 20;
  const outer = ring(cx, cy, r - 0.02, 0, sides),
    lip = ring(cx, cy, r - 0.02, 0.48, sides);
  for (let i = 0; i < sides; i++) {
    const next = (i + 1) % sides;
    if (!seen(((i + 0.5) / sides) * Math.PI * 2)) continue;
    p.polygon([outer[i], outer[next], lip[next], lip[i]], i % 2 ? '#c9cbbd' : '#bfc2b3');
  }
  p.polygon(lip, '#d8d9cc');
  p.polygon(ring(cx, cy, r - 0.22, 0.48, sides), '#4f8f96');
  p.polygon(ring(cx, cy, r - 0.36, 0.48, sides), '#5aa0a6');
  p.box(cx - 0.2, cy - 0.2, 0.48, 0.4, 0.4, 0.8, '#c9cbbd');
  const bowl = ring(cx, cy, 0.7, 1.28, 14);
  const under = ring(cx, cy, 0.42, 1.12, 14);
  for (let i = 0; i < 14; i++) {
    if (!seen(((i + 0.5) / 14) * Math.PI * 2)) continue;
    p.polygon([under[i], under[(i + 1) % 14], bowl[(i + 1) % 14], bowl[i]], '#c4c6b8');
  }
  p.polygon(bowl, '#d8d9cc');
  p.polygon(ring(cx, cy, 0.56, 1.29, 14), '#5aa0a6');
  p.box(cx - 0.08, cy - 0.08, 1.29, 0.16, 0.16, 0.42, '#c9cbbd');
  flatDisc(p, { x: cx, y: cy, z: 1.74 }, 5, '#d8d9cc');
}

// --- The gate. --------------------------------------------------------------------------------

/** Where the gate's two lanterns burn, in the gate's own measures: on the pillars' caps. */
export function gateLanterns(o: Pick<WorldProp, 'width' | 'depth' | 'height'>): Vec3[] {
  return [0.4, o.depth - 0.4].map(y => ({ x: o.width / 2, y, z: o.height - 1.25 }));
}

const GATE_STONE = '#e3d8c2';
const PENNANTS = ['#c8462b', '#e9b23c', '#3f7a52', '#2f63a6', '#b84a8c', '#f2e6c9'] as const;

/** One stone pillar of the gate: its plinth, its dressed shaft, its capital and its lantern. */
function gatePillar(p: Painter, o: WorldProp, y: number) {
  const w = o.width,
    top = o.height - 1.55;
  p.box(-0.06, y - 0.06, 0, w + 0.12, 0.92, 0.42, shade(GATE_STONE, -18));
  p.box(0, y, 0.42, w, 0.8, top - 0.42, GATE_STONE);
  for (let z = 0.75; z < top - 0.2; z += 0.42)
    p.panel(w + 0.004, y, z, 0.8, 0.03, shade(GATE_STONE, -22), true);
  p.box(-0.08, y - 0.08, top, w + 0.16, 0.96, 0.2, shade(GATE_STONE, 8));
  p.box(w / 2 - 0.05, y + 0.35, top + 0.2, 0.1, 0.1, 0.2, LAMP_IRON);
  p.box(w / 2 - 0.16, y + 0.24, top + 0.4, 0.32, 0.32, 0.42, '#f6d47c');
  p.box(w / 2 - 0.2, y + 0.2, top + 0.82, 0.4, 0.4, 0.06, LAMP_IRON);
  p.polygon(
    [
      project({ x: w / 2 - 0.2, y: y + 0.6 }, top + 0.88),
      project({ x: w / 2 + 0.2, y: y + 0.6 }, top + 0.88),
      project({ x: w / 2, y: y + 0.4 }, top + 1.12),
    ],
    LAMP_IRON
  );
  // A box of flowers at the pillar's foot, on the town's side.
  p.box(w + 0.02, y + 0.06, 0.42, 0.24, 0.68, 0.22, '#7b4a2c');
  for (let i = 0; i < 6; i++)
    p.box(w + 0.06, y + 0.1 + i * 0.1, 0.64, 0.12, 0.08, 0.1, PENNANTS[i % 4]);
}

/** A curve across the street in the gate's plane, in the gate's frame: from `from` to `to`. */
function curve(o: Pick<WorldProp, 'width'>, from: number, to: number, z: number, rise: number) {
  return (t: number): Hook => ({
    x: o.width / 2,
    y: from + (to - from) * t,
    z: z + rise * Math.sin(Math.PI * t),
  });
}

/** The same curve on the sprite. */
function arc(o: WorldProp, from: number, to: number, z: number, rise: number) {
  const along = curve(o, from, to, z, rise);
  return (t: number) => place(along(t));
}

/** How many pennants hang from the gate's line. */
const GATE_PENNANTS = 16;

/** The gate's pennant line, sagging between the pillars' caps, in the gate's frame. */
function pennantLine(o: Pick<WorldProp, 'width' | 'depth' | 'height'>) {
  return curve(o, 0.8, o.depth - 0.8, o.height - 1.75 - 0.75, -0.55);
}

/** The bulbs on the gate's pennant line, one between each two pennants, in the gate's frame. */
export function gateBulbs(o: Pick<WorldProp, 'width' | 'depth' | 'height'>): Bulb[] {
  const line = pennantLine(o);
  return Array.from({ length: GATE_PENNANTS - 1 }, (_, i) => {
    const at = line((i + 1) / GATE_PENNANTS);
    return { ...at, z: at.z - BULB_DROP, hue: i % 4 };
  });
}

/**
 * The quarter's gate over the grand-rue's mouth: two dressed stone pillars with their lanterns,
 * a wrought-iron arch between them bearing the quarter's name on an enamel plate, a string of
 * pennants in every colour, and flowers at the pillars' feet. A person walks under it.
 */
export function paintLanguageSign(p: Painter, o: WorldProp, label?: string) {
  const w = o.width,
    d = o.depth,
    h = o.height,
    spring = h - 1.75;
  gatePillar(p, o, 0);
  const c = p.ctx;
  // The arch: two iron bands and the scrolls between them.
  const outer = arc(o, 0.8, d - 0.8, spring, 1.2),
    inner = arc(o, 0.8, d - 0.8, spring - 0.22, 1.1);
  c.save();
  c.strokeStyle = LAMP_IRON;
  c.lineWidth = 2.2;
  for (const band of [outer, inner]) {
    c.beginPath();
    for (let i = 0; i <= 40; i++) {
      const at = band(i / 40);
      if (i) c.lineTo(at.x, at.y);
      else c.moveTo(at.x, at.y);
    }
    c.stroke();
  }
  c.lineWidth = 1;
  for (let i = 1; i < 12; i++) {
    const a = outer(i / 12),
      b = inner(i / 12);
    c.beginPath();
    c.arc((a.x + b.x) / 2, (a.y + b.y) / 2, 2.4, 0, Math.PI * 2);
    c.stroke();
  }
  // The pennants, on a line that sags between the pillars, and a bulb between each two of them.
  const along = pennantLine(o),
    line = (t: number) => place(along(t));
  c.strokeStyle = '#5a4a3a';
  c.lineWidth = 0.7;
  c.beginPath();
  for (let i = 0; i <= 30; i++) {
    const at = line(i / 30);
    if (i) c.lineTo(at.x, at.y);
    else c.moveTo(at.x, at.y);
  }
  c.stroke();
  for (let i = 0; i < GATE_PENNANTS; i++) {
    const a = line((i + 0.15) / GATE_PENNANTS),
      b = line((i + 0.85) / GATE_PENNANTS);
    c.fillStyle = PENNANTS[i % PENNANTS.length];
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.lineTo(b.x, b.y);
    c.lineTo((a.x + b.x) / 2, (a.y + b.y) / 2 + 9);
    c.closePath();
    c.fill();
  }
  for (const bulb of gateBulbs(o)) paintBulb(c, place(bulb), bulb.hue, lit(p));
  c.restore();
  // The name plate at the top of the arch, its border gilt.
  const plate = Math.min(4.2, d - 3.2);
  p.panel(
    w / 2 + 0.01,
    d / 2 - plate / 2 - 0.06,
    spring + 0.84,
    plate + 0.12,
    0.62,
    '#d9bd7c',
    true
  );
  p.panel(w / 2 + 0.02, d / 2 - plate / 2, spring + 0.9, plate, 0.5, ENAMEL, true);
  sideLettering(
    p,
    { x: w / 2 + 0.03, y: d / 2, z: spring + 1.07 },
    label,
    plate - 0.4,
    '#f4e7c4',
    12
  );
  gatePillar(p, o, d - 0.8);
}

// --- The bandstand. ---------------------------------------------------------------------------

/**
 * The bandstand in the green at the quarter's entrance: an octagonal stage on a stone base, eight
 * slender iron columns and their lace frieze, a railing between them, a roof of red sheet metal
 * under a finial. On its floor, a stone chess table and its two stools, where the town's chess
 * player sits (`quarter-folk.ts`): the only concert ever given there. A string of lights hangs
 * round its eaves (`bandstandFestoon`), lit at night (`atmosphere.ts`).
 */
export function paintBandstand(p: Painter, o: WorldProp) {
  const cx = o.width / 2,
    cy = o.depth / 2,
    r = bandstandRadius(o),
    h = o.height;
  const deck = BANDSTAND_FLOOR,
    eaves = bandstandEaves(o),
    turn = Math.PI / 8;
  const foot = ring(cx, cy, r, 0, 8, turn),
    top = ring(cx, cy, r, deck, 8, turn);
  for (let i = 0; i < 8; i++) {
    if (!seen(((i + 0.5) / 8) * Math.PI * 2 + turn)) continue;
    p.polygon(
      [foot[i], foot[(i + 1) % 8], top[(i + 1) % 8], top[i]],
      i % 2 ? '#c9bfae' : '#bdb3a1'
    );
  }
  p.polygon(top, '#a77a52');
  const posts = Array.from({ length: 8 }, (_, i) => {
    const angle = (i / 8) * Math.PI * 2 + turn;
    return { x: cx + Math.cos(angle) * (r - 0.12), y: cy + Math.sin(angle) * (r - 0.12), angle };
  });
  const far = posts.filter(post => !seen(post.angle));
  const near = posts.filter(post => seen(post.angle));
  for (const post of far)
    p.box(post.x - 0.04, post.y - 0.04, deck, 0.08, 0.08, eaves - deck, '#f1ece0');
  // The chess set stands between the far columns and the near railing, which crosses before it.
  chessSet(p, chessCentre({ x: cx, y: cy }), deck);
  const rail = ring(cx, cy, r - 0.12, deck + 0.42, 8, turn),
    railFoot = ring(cx, cy, r - 0.12, deck + 0.06, 8, turn);
  const c = p.ctx;
  c.save();
  c.strokeStyle = '#f1ece0';
  c.lineWidth = 1.1;
  for (let i = 0; i < 8; i++) {
    if (!seen(((i + 0.5) / 8) * Math.PI * 2 + turn)) continue;
    const a = rail[i],
      b = rail[(i + 1) % 8];
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.lineTo(b.x, b.y);
    c.stroke();
    for (let t = 0.1; t < 1; t += 0.12) {
      const x = a.x + (b.x - a.x) * t,
        y0 = a.y + (b.y - a.y) * t,
        y1 = railFoot[i].y + (railFoot[(i + 1) % 8].y - railFoot[i].y) * t;
      c.beginPath();
      c.moveTo(x, y0);
      c.lineTo(x, y1);
      c.stroke();
    }
  }
  c.restore();
  for (const post of near)
    p.box(post.x - 0.04, post.y - 0.04, deck, 0.08, 0.08, eaves - deck, '#f1ece0');
  const frieze = ring(cx, cy, r + 0.05, eaves, 8, turn),
    lace = ring(cx, cy, r + 0.05, eaves - 0.2, 8, turn);
  for (let i = 0; i < 8; i++) {
    if (!seen(((i + 0.5) / 8) * Math.PI * 2 + turn)) continue;
    p.polygon([lace[i], lace[(i + 1) % 8], frieze[(i + 1) % 8], frieze[i]], '#efe9dc');
  }
  // A low roof turns every facet to the camera: they tile its outline, drawn in any order.
  const eave = ring(cx, cy, r + 0.32, eaves - 0.04, 8, turn);
  const apex = project({ x: cx, y: cy }, h - 0.16);
  for (let i = 0; i < 8; i++) {
    const angle = ((i + 0.5) / 8) * Math.PI * 2 + turn;
    const light = Math.round(-14 * Math.cos(angle) - 4 * Math.sin(angle) + 6);
    p.polygon([eave[i], eave[(i + 1) % 8], apex], shade('#a8322b', light));
  }
  p.box(cx - 0.035, cy - 0.035, h - 0.18, 0.07, 0.07, 0.18, '#d7ac62');
  paintFestoon(c, place, bandstandFestoon(o), lit(p));
}

/** How high the bandstand's eaves stand: a metre under its finial. */
export function bandstandEaves(o: Pick<WorldProp, 'height'>): number {
  return o.height - 1.05;
}

/** The radius of the bandstand's stage, to the outside of its railing. */
export function bandstandRadius(o: Pick<WorldProp, 'width' | 'depth'>): number {
  return Math.min(o.width, o.depth) / 2 - 0.12;
}

/**
 * How squarely a side must face the camera to carry a swag: a side seen edge on would hang its
 * bulbs in a column down the roof's outline.
 */
const SWAG_FACING = 0.5;

/**
 * The string of lights round the bandstand's eaves, in the prop's frame: a swag under each side of
 * the roof turned to the camera, hooked at its corners. The sides behind stay behind the roof.
 */
export function bandstandFestoon(o: Pick<WorldProp, 'width' | 'depth' | 'height'>): Festoon {
  const cx = o.width / 2,
    cy = o.depth / 2,
    radius = bandstandRadius(o) + 0.32,
    z = bandstandEaves(o) - 0.08,
    turn = Math.PI / 8;
  const facing = (i: number) => {
    const normal = ((i + 0.5) / 8) * Math.PI * 2 + turn;
    return Math.cos(normal) + Math.sin(normal) > SWAG_FACING;
  };
  // The first side seen after one that is not: the sides the camera sees run on from it.
  const first = Array.from({ length: 8 }, (_, i) => i).find(i => facing(i) && !facing(i + 7));
  const corner = (i: number): Hook => {
    const angle = (i / 8) * Math.PI * 2 + turn;
    return { x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius, z };
  };
  const hooks: Hook[] = [];
  if (first !== undefined) {
    hooks.push(corner(first));
    for (let i = first; facing(i) && hooks.length <= 8; i++) hooks.push(corner(i + 1));
  }
  return { hooks, sag: 0.24, spacing: 0.55 };
}

/** The bulbs round the bandstand's eaves, in the prop's frame. */
export function bandstandBulbs(o: Pick<WorldProp, 'width' | 'depth' | 'height'>): Bulb[] {
  return festoonBulbs(bandstandFestoon(o));
}

// --- The street lamps. ------------------------------------------------------------------------

/**
 * A cast-iron street lamp of the quarter: a plinth, a slender post with its collar, a glazed
 * lantern under a little pointed roof. Its light is a night fixture (`atmosphere.ts`).
 */
export function paintStreetLamp(p: Painter, o: WorldProp) {
  const cx = o.width / 2,
    cy = o.depth / 2,
    h = o.height;
  p.box(cx - 0.17, cy - 0.17, 0, 0.34, 0.34, 0.28, LAMP_IRON);
  p.box(cx - 0.11, cy - 0.11, 0.28, 0.22, 0.22, 0.16, LAMP_IRON);
  p.box(cx - 0.045, cy - 0.045, 0.44, 0.09, 0.09, h - 1.18, LAMP_IRON);
  p.box(cx - 0.09, cy - 0.09, h - 0.78, 0.18, 0.18, 0.07, LAMP_IRON);
  p.box(cx - 0.15, cy - 0.15, h - 0.71, 0.3, 0.3, 0.42, '#f6d47c');
  for (const [x, y] of [
    [cx - 0.15, cy + 0.13],
    [cx + 0.13, cy - 0.15],
    [cx + 0.13, cy + 0.13],
  ])
    p.box(x, y, h - 0.71, 0.02, 0.02, 0.42, LAMP_IRON);
  p.box(cx - 0.19, cy - 0.19, h - 0.3, 0.38, 0.38, 0.05, LAMP_IRON);
  const apex = project({ x: cx, y: cy }, h - 0.02);
  const eave = (x: number, y: number) => project({ x: cx + x, y: cy + y }, h - 0.25);
  p.polygon([eave(-0.19, 0.19), eave(0.19, 0.19), apex], shade(LAMP_IRON, 10));
  p.polygon([eave(0.19, 0.19), eave(0.19, -0.19), apex], shade(LAMP_IRON, -8));
}

// --- The square at play. ----------------------------------------------------------------------

const WATER = 'rgba(214,240,236,.62)';
const SPRAY = '#eef8f2';

/**
 * The square's fountain at play, painted every frame over its baked stone: a jet above the upper
 * bowl, the water spilling from the bowl's rim into the basin, droplets riding the arcs and
 * rings on the basin. Reduced motion holds one still instant. No texture is made for it.
 */
export function paintPiazzaWater(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number,
  reduced: boolean
): void {
  const cx = prop.x + prop.width / 2,
    cy = prop.y + prop.depth / 2;
  const at = (dx: number, dy: number, z: number) => project({ x: cx + dx, y: cy + dy }, z);
  const phase = reduced ? 0.35 : time;
  c.save();
  c.lineCap = 'round';
  const base = at(0, 0, 1.75),
    top = at(0, 0, 2.5 + (reduced ? 0 : Math.sin(time * 3.1) * 0.05));
  c.strokeStyle = WATER;
  c.lineWidth = 2.2;
  c.beginPath();
  c.moveTo(base.x, base.y);
  c.lineTo(top.x, top.y);
  c.stroke();
  for (let i = 0; i < 10; i++) {
    const angle = (i / 10) * Math.PI * 2;
    const a = at(Math.cos(angle) * 0.68, Math.sin(angle) * 0.68, 1.27),
      b = at(Math.cos(angle) * 0.98, Math.sin(angle) * 0.98, 1.12),
      end = at(Math.cos(angle) * 1.2, Math.sin(angle) * 1.2, 0.5);
    c.strokeStyle = WATER;
    c.lineWidth = 1.4;
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.quadraticCurveTo(b.x, b.y, end.x, end.y);
    c.stroke();
    const t = (phase * 0.9 + i * 0.173) % 1;
    const x = (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * b.x + t * t * end.x,
      y = (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * b.y + t * t * end.y;
    c.fillStyle = SPRAY;
    c.beginPath();
    c.arc(x, y, 1.3, 0, Math.PI * 2);
    c.fill();
  }
  // Rings spreading on the basin where the water lands.
  for (let ring = 0; ring < 2; ring++) {
    const grow = (phase * 0.45 + ring * 0.5) % 1;
    const centre = at(0, 0, 0.49);
    c.strokeStyle = `rgba(234,248,244,${(0.5 * (1 - grow)).toFixed(3)})`;
    c.lineWidth = 1;
    c.beginPath();
    c.ellipse(
      centre.x,
      centre.y,
      (1.25 + grow * 0.6) * 45,
      (1.25 + grow * 0.6) * 22.5,
      0,
      0,
      Math.PI * 2
    );
    c.stroke();
  }
  c.restore();
}

/**
 * Where the square's pigeons peck, from the fountain's south-west corner, and their own clock:
 * between the fountain and the bench west of it, at the feet of the resident who feeds them
 * (`quarter-folk.ts`), never on the bench and never behind the basin's rim.
 */
const PIGEONS: readonly (readonly [number, number, number])[] = [
  [-1.15, -3.55, 0],
  [-0.8, -2.95, 1.7],
  [-1.05, -2.35, 3.1],
];

/**
 * Three pigeons by the fountain: they peck, look up, shuffle a little and now and then hop.
 * Drawn every frame by day (`object-motion.ts` decides when they are out), no texture.
 */
export function paintPigeons(c: CanvasRenderingContext2D, prop: WorldProp, time: number): void {
  for (const [dx, dy, offset] of PIGEONS) {
    const t = time + offset;
    const hop = Math.abs(Math.sin(t * 0.7)) > 0.985 ? 0.14 : 0;
    const peck = Math.sin(t * 2.4) > 0.55;
    const at = project(
      { x: prop.x + dx + Math.sin(t * 0.21) * 0.12, y: prop.y + prop.depth + dy },
      hop
    );
    c.save();
    c.fillStyle = 'rgba(30,36,40,.18)';
    c.beginPath();
    c.ellipse(at.x, at.y + (hop ? 4.5 : 0.5), 4.2, 1.6, 0, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = '#8d939c';
    c.beginPath();
    c.ellipse(at.x, at.y - 3, 4.4, 2.7, -0.15, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = '#6c727b';
    c.beginPath();
    c.ellipse(at.x + 1, at.y - 3.3, 2.8, 1.7, -0.15, 0, Math.PI * 2);
    c.fill();
    const head = peck ? { x: at.x - 4.4, y: at.y - 1.4 } : { x: at.x - 3.8, y: at.y - 5.6 };
    c.fillStyle = '#7b8189';
    c.beginPath();
    c.arc(head.x, head.y, 1.8, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = '#5a7a6a';
    c.fillRect(head.x - 0.4, head.y + 1, 1.6, 0.9);
    c.fillStyle = '#d9a441';
    c.fillRect(head.x - 2.6, head.y - 0.2, 1, 0.6);
    c.restore();
  }
}

// --- The plaza's welcome. ----------------------------------------------------------------------

/** The blocks of the plaza's sculpture: where each sits on the plinth, its letter, its colour. */
const BLOCKS: readonly (readonly [number, number, number, string, string])[] = [
  [0.12, 0.14, 0, 'Ä', '#3f7a52'],
  [0.86, 0.1, 0, 'Ñ', '#e9b23c'],
  [0.14, 0.84, 0, 'A', '#c8462b'],
  [0.84, 0.86, 0, 'È', '#2f63a6'],
  [0.5, 0.5, 0.64, 'Ç', '#b84a8c'],
  [0.52, 0.48, 1.28, '文', '#f2e6c9'],
];

/**
 * The quarter's welcome on the plaza: alphabet blocks stacked on a stone plinth, a letter of
 * each of the six languages on their faces, the topmost written in Chinese. Drawn back to front.
 */
export function paintAlphabetBlocks(p: Painter, o: WorldProp) {
  const plinth = 0.5,
    size = Math.min(o.width, o.depth) * 0.38;
  p.box(0, 0, 0, o.width, o.depth, plinth, '#cfc4ae');
  p.box(0.06, 0.06, plinth, o.width - 0.12, o.depth - 0.12, 0.05, '#e3d8c2');
  const ordered = [...BLOCKS].sort((a, b) => a[2] - b[2] || a[0] + a[1] - (b[0] + b[1]));
  for (const [fx, fy, lift, letter, color] of ordered) {
    const x = fx * (o.width - size),
      y = fy * (o.depth - size),
      z = plinth + 0.05 + lift * size;
    p.softBox(x, y, z, size, size, size, color, 0.05);
    const ink = letter === '文' ? '#8c2f39' : '#fff8ec';
    lettering(
      p,
      { x: x + size / 2, y: y + size + 0.01, z: z + size * 0.32 },
      letter,
      size,
      ink,
      15
    );
    sideLettering(
      p,
      { x: x + size + 0.01, y: y + size / 2, z: z + size * 0.32 },
      letter,
      size,
      ink,
      15
    );
  }
}

// --- The chess table. --------------------------------------------------------------------------

const STONE = '#cbc1ae';
/** The game in progress: file, rank (0 on the north side), a white piece, its height. */
const PIECES: readonly (readonly [number, number, boolean, number])[] = [
  [0, 0, false, 0.1],
  [4, 0, false, 0.17],
  [1, 1, false, 0.07],
  [2, 1, false, 0.07],
  [6, 1, false, 0.07],
  [5, 2, false, 0.12],
  [3, 3, false, 0.07],
  [2, 4, true, 0.12],
  [4, 4, true, 0.07],
  [3, 5, true, 0.15],
  [6, 5, true, 0.07],
  [2, 6, true, 0.07],
  [7, 7, true, 0.1],
  [4, 7, true, 0.17],
];

/**
 * A stone chess table and its two stools on the bandstand's floor at `z`, turned square to the
 * camera (`CHESS`): a pedestal table with a board inlaid in its top, a game in progress. The
 * resident who plays sits on the stool up the stage, facing the camera across his board
 * (`quarter-folk.ts`); the other, nearest the camera, waits for a partner. Drawn back to front:
 * his stool, the table and its pieces, the empty stool.
 */
function chessSet(p: Painter, centre: Point, z: number) {
  chessStool(p, chessPoint(centre, 0, -CHESS.stool), z);
  chessTable(p, centre, z);
  chessStool(p, chessPoint(centre, 0, CHESS.stool), z);
}

/** A stone stool of the chess set, at a point of its floor. */
function chessStool(p: Painter, at: Point, z: number) {
  p.softBox(at.x - 0.2, at.y - 0.2, z, 0.4, 0.4, 0.44, shade(STONE, -8), 0.06);
  p.box(at.x - 0.24, at.y - 0.24, z + 0.44, 0.48, 0.48, 0.06, STONE);
}

/**
 * What of the bandstand stands before its chess player: the table and the empty stool. The
 * bandstand is the prop he sits in, which never hides him; this is the one part of it that
 * does, his knees under the table (the renderer cuts him with it, `renderer.ts`).
 */
export function paintBandstandSeatFront(p: Painter, o: WorldProp) {
  const centre = chessCentre({ x: o.width / 2, y: o.depth / 2 });
  chessTable(p, centre, BANDSTAND_FLOOR);
  chessStool(p, chessPoint(centre, 0, CHESS.stool), BANDSTAND_FLOOR);
}

/** The chess set's pedestal table, its turned top, its board and the game on it, at `z`. */
function chessTable(p: Painter, centre: Point, z: number) {
  p.box(centre.x - 0.14, centre.y - 0.14, z, 0.28, 0.28, 0.7, shade(STONE, -14));
  const top = z + 0.7,
    slab = 0.08,
    level = top + slab;
  const at = (across: number, toward: number, height: number) =>
    project(chessPoint(centre, across, toward), height);
  const h = CHESS.half;
  // The edge toward the camera is all that shows of the slab below its top.
  p.polygon([at(-h, h, top), at(h, h, top), at(h, h, level), at(-h, h, level)], shade(STONE, -16));
  p.polygon([at(-h, -h, level), at(h, -h, level), at(h, h, level), at(-h, h, level)], STONE);
  const b = CHESS.board,
    cell = (2 * b) / 8;
  for (let rank = 0; rank < 8; rank++)
    for (let file = 0; file < 8; file++) {
      const across = -b + file * cell,
        toward = -b + rank * cell;
      p.polygon(
        [
          at(across, toward, level),
          at(across + cell, toward, level),
          at(across + cell, toward + cell, level),
          at(across, toward + cell, level),
        ],
        (rank + file) % 2 ? '#5b4a3a' : '#efe4cc'
      );
    }
  // The pieces, the far rank first: his black before him, the white across the board.
  for (const [file, rank, white, height] of PIECES) {
    const spot = chessPoint(centre, -b + (file + 0.5) * cell, -b + (rank + 0.5) * cell);
    const side = cell * 0.45;
    p.box(
      spot.x - side / 2,
      spot.y - side / 2,
      level,
      side,
      side,
      height,
      white ? '#f6efdf' : '#2f2a26'
    );
  }
}
