/**
 * The drawing frame of a language-quarter house (ADR-396): what every recipe of
 * `quarter-houses.ts` paints with.
 *
 * A house turns its facade south (+y), toward the camera. It is drawn in a frame of its own,
 * measured in the recipe's design units (`HOUSE_SCALE` tiles each): `u` along the facade from the
 * camera's left to its right, `v` into the house (negative in front of the facade), `z` up. Flat
 * details live on the facade plane (`onFacade`), solids are boxes of the house's frame (`block`),
 * and a roof is a set of faces drawn only where the camera sees them, lit as the Painter lights a
 * box.
 */
import { project } from '../geometry';
import { HOUSE_SCALE } from '../language-quarter';
import type { Point, WorldProp } from '../types';
import { shade, type Painter } from './painter';
import {
  BARGEBOARD,
  FASCIA,
  MANSARD_LIP,
  PARAPET_FRONT,
  measuresOf,
  overhangFoot,
  type Measures,
} from './quarter-roofs';

export type Vec = readonly [number, number, number];
export type Ctx = CanvasRenderingContext2D;

/** One house seen from its street, measured in its own design units (`HOUSE_SCALE`). */
export interface Frame extends Measures {
  readonly p: Painter;
  readonly o: WorldProp;
}

/** Pixels per tile along a facade and up a wall, as the projection draws them. */
const TILE = 32;
/** Pixels per design unit. */
const UNIT = TILE * HOUSE_SCALE;

export function frameOf(p: Painter, o: WorldProp): Frame {
  return { p, o, ...measuresOf(o) };
}

/** Where a point of the house's frame lands on the sprite. */
export function at(f: Frame, u: number, v: number, z: number): Point {
  const s = HOUSE_SCALE;
  return project({ x: u * s, y: f.o.depth - v * s }, z * s);
}

export function quad(f: Frame, points: readonly Vec[], color: string): void {
  f.p.polygon(
    points.map(([u, v, z]) => at(f, u, v, z)),
    color
  );
}

/** A solid of the house's frame: a sill, a pilaster, a balcony slab, a chimney stack. */
export function block(f: Frame, [u, v, z]: Vec, [length, depth, height]: Vec, color: string): void {
  const s = HOUSE_SCALE;
  f.p.box(u * s, f.o.depth - (v + depth) * s, z * s, length * s, depth * s, height * s, color);
}

/** A colour as it reads on the facade, lit as the Painter lights a box's south face. */
export function lit(color: string): string {
  return shade(color, -9);
}

/** A colour as it reads on a plane square to the facade (a blade, an awning's cheek): east. */
export function litSide(color: string): string {
  return shade(color, -32);
}

/**
 * Draw on the house's east end wall, the one the camera sees: local units are design units, `x`
 * runs from the street front into the house, `y` up. A neighbour may stand against it; what it
 * hides, it hides.
 */
export function onSide(f: Frame, draw: (c: Ctx) => void): void {
  const origin = at(f, f.length, 0, 0);
  const c = f.p.ctx;
  c.save();
  c.translate(origin.x, origin.y);
  c.transform(UNIT, -UNIT / 2, 0, -UNIT, 0, 0);
  draw(c);
  c.restore();
}

/**
 * Draw on a plane square to the facade at `u`, in design units: `x` runs out from the wall, `y`
 * up. Its two sides read alike, so only emblems that read both ways belong on it.
 */
export function onBlade(f: Frame, u: number, draw: (c: Ctx) => void): void {
  const origin = at(f, u, 0, 0);
  const c = f.p.ctx;
  c.save();
  c.translate(origin.x, origin.y);
  c.transform(-UNIT, UNIT / 2, 0, -UNIT, 0, 0);
  draw(c);
  c.restore();
}

/** The light a face receives from its outward normal in the world, as the Painter's boxes. */
function lightOf([x, y, z]: Vec): number {
  return Math.round(-32 * x - 9 * y + 13 * z);
}

/**
 * A face with its outward normal in the house's frame, drawn only when the camera sees it: the
 * view runs along (1, 1, 1), so a face whose world normal leans away from it is a back face.
 */
export function face(f: Frame, points: readonly Vec[], [nu, nv, nz]: Vec, color: string): void {
  const length = Math.hypot(nu, nv, nz) || 1;
  const world: Vec = [nu / length, -nv / length, nz / length];
  if (world[0] + world[1] + world[2] <= 0.001) return;
  quad(f, points, shade(color, lightOf(world)));
}

/**
 * Draw on a plane parallel to the facade, `v` deep: local units are design units, `x` runs along
 * `u` and `y` runs UP the wall, so `fillRect(u, z, w, h)` covers what it reads.
 */
export function onFacade(f: Frame, v: number, draw: (c: Ctx) => void): void {
  const origin = at(f, 0, v, 0);
  const c = f.p.ctx;
  c.save();
  c.translate(origin.x, origin.y);
  c.transform(UNIT, UNIT / 2, 0, -UNIT, 0, 0);
  draw(c);
  c.restore();
}

export function rect(
  c: Ctx,
  [u, z]: readonly [number, number],
  [w, h]: readonly [number, number],
  color: string
): void {
  c.fillStyle = lit(color);
  c.fillRect(u, z, w, h);
}

/** A rectangle, or one closed by a round arch, traced on the facade plane. */
export function opening(c: Ctx, u: number, z: number, w: number, h: number, arch = false): void {
  c.beginPath();
  c.moveTo(u, z);
  if (arch) {
    const r = w / 2,
      spring = z + h - r;
    c.lineTo(u, spring);
    for (let i = 1; i <= 12; i++) {
      const t = Math.PI - (Math.PI * i) / 12;
      c.lineTo(u + r + r * Math.cos(t), spring + r * Math.sin(t));
    }
  } else {
    c.lineTo(u, z + h);
    c.lineTo(u + w, z + h);
  }
  c.lineTo(u + w, z);
  c.closePath();
}

export const GLASS = '#8fb0ba';

export interface Glazing {
  frame: string;
  glass?: string;
  /** Panes across and up; one pane when absent. */
  panes?: readonly [number, number];
  arch?: boolean;
  /** On the house's end wall (`onSide`), lit as that face is. */
  side?: boolean;
}

/** A window or a glazed door: its frame, its glass with a soft reflection, its glazing bars. */
export function glazed(
  c: Ctx,
  [u, z]: readonly [number, number],
  [w, h]: readonly [number, number],
  g: Glazing,
  inside?: (c: Ctx) => void
): void {
  const edge = 0.05,
    paint = g.side ? litSide : lit;
  c.fillStyle = paint(g.frame);
  opening(c, u - edge, z - edge, w + edge * 2, h + edge * 2, g.arch);
  c.fill();
  c.save();
  opening(c, u, z, w, h, g.arch);
  c.clip();
  c.fillStyle = paint(g.glass ?? GLASS);
  c.fillRect(u, z, w, h);
  inside?.(c);
  // The sky caught in the glass: one soft diagonal band, the same on every window.
  c.fillStyle = 'rgba(255,255,255,0.16)';
  c.beginPath();
  c.moveTo(u, z + h * 0.35);
  c.lineTo(u + w * 0.55, z + h);
  c.lineTo(u + w * 0.85, z + h);
  c.lineTo(u, z + h * 0.05);
  c.closePath();
  c.fill();
  c.restore();
  const [across, up] = g.panes ?? [1, 1];
  c.fillStyle = paint(g.frame);
  for (let i = 1; i < across; i++) c.fillRect(u + (w * i) / across - 0.02, z, 0.04, h);
  for (let j = 1; j < up; j++) c.fillRect(u, z + (h * j) / up - 0.02, w, 0.04);
}

/** Louvred shutters either side of a window, opened flat against the wall. */
export function shutters(
  c: Ctx,
  [u, z]: readonly [number, number],
  [w, h]: readonly [number, number],
  color: string
): void {
  const leaf = w * 0.5;
  for (const x of [u - leaf - 0.04, u + w + 0.04]) {
    rect(c, [x, z], [leaf, h], color);
    c.fillStyle = lit(shade(color, -22));
    for (let y = z + 0.08; y < z + h - 0.04; y += 0.1) c.fillRect(x + 0.04, y, leaf - 0.08, 0.025);
  }
}

export interface Lettering {
  family: string;
  weight?: string;
  size: number;
  color: string;
}

/**
 * Text on the facade plane, centred on (`u`, `z`), shrunk to the width it is given: a long name
 * takes a smaller size before it is squeezed, so a sign never runs off its board.
 */
export function letters(
  c: Ctx,
  text: string | undefined,
  [u, z]: readonly [number, number],
  width: number,
  style: Lettering
): void {
  if (!text) return;
  c.save();
  c.translate(u, z);
  c.scale(1 / TILE, -1 / TILE);
  let size = style.size;
  const font = () => `${style.weight ?? '600'} ${size}px ${style.family}`;
  c.font = font();
  while (size > 6 && c.measureText(text).width > width * TILE) {
    size -= 0.5;
    c.font = font();
  }
  c.textAlign = 'center';
  c.textBaseline = 'middle';
  c.fillStyle = lit(style.color);
  c.fillText(text, 0, 0, width * TILE);
  c.restore();
}

/** A disc on the facade plane: a clock face, a lantern seen front on, a plate. */
export function disc(
  c: Ctx,
  [u, z]: readonly [number, number],
  radius: number,
  color: string
): void {
  c.fillStyle = lit(color);
  c.beginPath();
  c.ellipse(u, z, radius, radius, 0, 0, Math.PI * 2);
  c.fill();
}

// --- Roofs: every face drawn back to front, the hidden ones left out. -------------------------

export interface Roof {
  /** Where the roof meets the walls, and its highest line. */
  eave: number;
  ridge: number;
  color: string;
  /** How far the roof reaches past the walls. */
  over?: number;
  /** The colour of a gable's wall, when the gable shows. */
  gable?: string;
}

/** Courses of tiles across a slope, from its low edge to its high one. */
function courses(f: Frame, low: readonly [Vec, Vec], high: readonly [Vec, Vec], color: string) {
  const c = f.p.ctx;
  c.save();
  c.strokeStyle = color;
  c.lineWidth = 0.6;
  c.globalAlpha = 0.5;
  const rows = 7;
  for (let i = 1; i < rows; i++) {
    const t = i / rows;
    const a = at(f, ...mix(low[0], high[0], t)),
      b = at(f, ...mix(low[1], high[1], t));
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.lineTo(b.x, b.y);
    c.stroke();
  }
  c.restore();
}

function mix(a: Vec, b: Vec, t: number): [number, number, number] {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}

/** A pitched roof whose ridge runs along the facade: its long slope faces the street. */
export function gableRoof(f: Frame, r: Roof): void {
  const L = f.length,
    D = f.depth,
    over = r.over ?? 0.25,
    m = D / 2,
    rise = r.ridge - r.eave,
    e = overhangFoot(r.eave, rise, m, over);
  const back: Vec[] = [
    [-over, D + over, e],
    [L + over, D + over, e],
    [L + over, m, r.ridge],
    [-over, m, r.ridge],
  ];
  face(f, back, [0, rise, m], r.color);
  for (const [u, n] of [
    [0, -1],
    [L, 1],
  ] as const)
    face(
      f,
      [
        [u, 0, r.eave],
        [u, D, r.eave],
        [u, m, r.ridge],
      ],
      [n, 0, 0],
      r.gable ?? r.color
    );
  const front: Vec[] = [
    [-over, -over, e],
    [L + over, -over, e],
    [L + over, m, r.ridge],
    [-over, m, r.ridge],
  ];
  face(f, front, [0, -rise, m], r.color);
  courses(f, [front[0], front[1]], [front[3], front[2]], shade(r.color, -30));
  // The fascia board under the eave, its shadow on the wall below.
  quad(
    f,
    [
      [-over, -over, e],
      [L + over, -over, e],
      [L + over, -over, e - FASCIA],
      [-over, -over, e - FASCIA],
    ],
    shade(r.color, -38)
  );
}

/**
 * A pitched roof whose ridge runs into the house: the facade carries the gable, and what the
 * gable shows (`onGable`, drawn on the facade plane) is clipped to it before the slopes cover
 * its rakes.
 */
export function frontGableRoof(f: Frame, r: Roof, onGable?: (c: Ctx) => void): void {
  const L = f.length,
    D = f.depth,
    over = r.over ?? 0.25,
    m = L / 2,
    rise = r.ridge - r.eave,
    e = overhangFoot(r.eave, rise, m, over);
  face(
    f,
    [
      [0, 0, r.eave],
      [L, 0, r.eave],
      [m, 0, r.ridge],
    ],
    [0, -1, 0],
    r.gable ?? r.color
  );
  if (onGable)
    onFacade(f, -0.005, c => {
      c.beginPath();
      c.moveTo(0, r.eave);
      c.lineTo(L, r.eave);
      c.lineTo(m, r.ridge);
      c.closePath();
      c.clip();
      onGable(c);
    });
  for (const [side, n] of [
    [-over, -1],
    [L + over, 1],
  ] as const) {
    const slope: Vec[] = [
      [side, -over, e],
      [side, D + over, e],
      [m, D + over, r.ridge],
      [m, -over, r.ridge],
    ];
    face(f, slope, [n * rise, 0, m], r.color);
    courses(f, [slope[0], slope[1]], [slope[3], slope[2]], shade(r.color, -30));
  }
  // The bargeboards along the gable's two rakes.
  for (const side of [-over, L + over])
    quad(
      f,
      [
        [side, -over, e],
        [m, -over, r.ridge],
        [m, -over, r.ridge - BARGEBOARD],
        [side, -over, e - BARGEBOARD],
      ],
      shade(r.color, -40)
    );
}

/** A hipped roof: four slopes, its ridge shorter than the house. */
export function hipRoof(f: Frame, r: Roof): void {
  const L = f.length,
    D = f.depth,
    over = r.over ?? 0.3,
    m = D / 2,
    a = Math.min(m, L / 2),
    rise = r.ridge - r.eave,
    e = overhangFoot(r.eave, rise, m, over);
  const corners: Vec[] = [
    [-over, -over, e],
    [L + over, -over, e],
    [L + over, D + over, e],
    [-over, D + over, e],
  ];
  const ridge: Vec[] = [
    [a, m, r.ridge],
    [L - a, m, r.ridge],
  ];
  face(f, [corners[3], corners[2], ridge[1], ridge[0]], [0, rise, m], r.color);
  face(f, [corners[0], ridge[0], corners[3]], [-rise, 0, a], r.color);
  face(f, [corners[1], corners[2], ridge[1]], [rise, 0, a], r.color);
  const front: Vec[] = [corners[0], corners[1], ridge[1], ridge[0]];
  face(f, front, [0, -rise, m], r.color);
  courses(f, [front[0], front[1]], [front[3], front[2]], shade(r.color, -30));
}

/**
 * A flat roof behind a parapet, its cornice standing proud of the facade. What stands on the
 * roof (`onRoof`: a chimney, a skylight) is drawn before the front parapet hides its foot.
 */
export function flatRoof(f: Frame, r: Roof & { cornice: string }, onRoof?: () => void): void {
  const L = f.length,
    D = f.depth;
  quad(
    f,
    [
      [0, 0, r.eave],
      [L, 0, r.eave],
      [L, D, r.eave],
      [0, D, r.eave],
    ],
    r.color
  );
  block(f, [0, D - 0.16, r.eave], [L, 0.16, r.ridge - r.eave], r.cornice);
  block(f, [L - 0.16, 0.12, r.eave], [0.16, D - 0.28, r.ridge - r.eave], r.cornice);
  onRoof?.();
  cornice(f, r.eave, r.ridge - r.eave, r.cornice);
}

/** A cornice's lip: how far it stands proud of the facade, how deep it is, how far past each end. */
const CORNICE = { proud: 0.12, depth: 0.12, wider: 0.08 } as const;

/**
 * A cornice along the street front, its lip standing proud of the facade under the eave, and the
 * parapet over it hiding the foot of what stands behind: a flat roof, or slates.
 */
export function cornice(f: Frame, eave: number, height: number, color: string): void {
  const L = f.length;
  block(
    f,
    [-CORNICE.wider, -CORNICE.proud, eave - CORNICE.depth],
    [L + 2 * CORNICE.wider, 0.28, CORNICE.depth],
    shade(color, -12)
  );
  block(f, [0, -PARAPET_FRONT, eave], [L, 0.16, height], color);
}

/**
 * A mansard: steep lower slopes on the street and the visible end, broken at `brk` into a low
 * top. Dormers stand on the street slope (`onSlope`), drawn before the top hides their backs.
 */
export function mansardRoof(
  f: Frame,
  r: Roof & { brk: number },
  onSlope?: (slope: (z: number) => number) => void
): void {
  const L = f.length,
    D = f.depth,
    inset = 0.5,
    lip = -MANSARD_LIP;
  const slope = (z: number) => lip + ((z - r.eave) / (r.brk - r.eave)) * (inset - lip);
  face(
    f,
    [
      [L, lip, r.eave],
      [L, D, r.eave],
      [L - inset, D - inset, r.brk],
      [L - inset, inset, r.brk],
    ],
    [r.brk - r.eave, 0, inset],
    r.color
  );
  const street: Vec[] = [
    [0, lip, r.eave],
    [L, lip, r.eave],
    [L - inset, inset, r.brk],
    [0, inset, r.brk],
  ];
  face(f, street, [0, -(r.brk - r.eave), inset], r.color);
  courses(f, [street[0], street[1]], [street[3], street[2]], shade(r.color, -26));
  onSlope?.(slope);
  // The low top, from the break up to the ridge and down again, closed at its visible end.
  const top = shade(r.color, 8),
    rise = r.ridge - r.brk,
    run = D / 2 - inset;
  face(
    f,
    [
      [0, D / 2, r.ridge],
      [L - inset, D / 2, r.ridge],
      [L - inset, D - inset, r.brk],
      [0, D - inset, r.brk],
    ],
    [0, rise, run],
    top
  );
  face(
    f,
    [
      [L - inset, inset, r.brk],
      [L - inset, D - inset, r.brk],
      [L - inset, D / 2, r.ridge],
    ],
    [1, 0, 0],
    top
  );
  face(
    f,
    [
      [0, inset, r.brk],
      [L - inset, inset, r.brk],
      [L - inset, D / 2, r.ridge],
      [0, D / 2, r.ridge],
    ],
    [0, -rise, run],
    top
  );
  // The zinc roll along the break, catching the light.
  quad(
    f,
    [
      [0, inset, r.brk],
      [L - inset, inset, r.brk],
      [L - inset, inset, r.brk + 0.05],
      [0, inset, r.brk + 0.05],
    ],
    shade(r.color, 34)
  );
}

/** A chimney stack and its pots, standing on the roof. */
export function chimney(f: Frame, [u, v, z]: Vec, height: number, color: string): void {
  block(f, [u, v, z], [0.42, 0.36, height], color);
  block(f, [u - 0.03, v - 0.03, z + height], [0.48, 0.42, 0.07], shade(color, 18));
  for (const du of [0.07, 0.24])
    block(f, [u + du, v + 0.11, z + height + 0.07], [0.12, 0.12, 0.17], '#b8643c');
}
