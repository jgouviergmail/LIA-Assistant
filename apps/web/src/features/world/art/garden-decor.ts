/** Garden furnishings and wild planting; every detail is baked once into a bounded sprite. */
import { project } from '../geometry';
import type { Point, Tone, WorldProp } from '../types';
import { paintBulb, spanBulbs, spanPoint, type Bulb, type Hook } from './festoon';
import { Model, paintModel } from './model';
import { Painter, shade } from './painter';
import { propStyleVariant } from './prop-style';
import { leafNoise, paintCrown, tones, type Clump } from './tree-canopy';

const at = (x: number, y: number, z = 0): Point => project({ x, y }, z);
const IRON = '#314b4e';
const TIMBER = '#7a5a3c';

/** Flowering heads by authored tone; a sage shrub is clipped box, with no bloom. */
const SHRUB_BLOOM: Record<Tone, string | null> = {
  sage: null,
  teal: '#86b9ea',
  clay: '#e2586c',
  violet: '#ab8ee3',
  amber: '#f3cf52',
  cream: '#fbf4e6',
};
export function paintShrub(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    base = at(o.width / 2, o.depth / 2),
    variant = propStyleVariant(o);
  const formal = o.tone === 'sage';
  const green = formal
    ? '#3f7448'
    : p.season === 'autumn'
      ? '#8a8a3e'
      : p.season === 'winter'
        ? '#5c7265'
        : '#4b8752';
  const clumps: Clump[] = formal
    ? [
        [0, -12, 14, 0.9],
        [0, -15, 11, 0.9],
      ]
    : [
        [-9, -8, 11, 0.86],
        [9, -9, 11, 0.86],
        [0, -18, 12, 0.88],
        [-2, -5, 11, 0.8],
        [7, -3, 9, 0.8],
      ];
  c.save();
  c.translate(base.x, base.y);
  c.scale(o.width / 0.8, o.width / 0.8);
  paintCrown(p, clumps, tones(green), variant * 7 + o.tone.length, 0.8);
  const bloom = SHRUB_BLOOM[o.tone];
  if (bloom && p.season !== 'winter' && p.season !== 'autumn') {
    clumps.forEach(([x, y, r], i) => {
      for (let head = 0; head < 2; head++) {
        const angle = leafNoise(head, i + variant * 3) * Math.PI * 2;
        const hx = x + Math.cos(angle) * r * 0.5,
          hy = y + Math.sin(angle) * r * 0.42 - 1;
        // A head is a small dome of florets, lit like the foliage around it.
        for (let floret = 0; floret < 6; floret++) {
          const turn = (floret / 6) * Math.PI * 2;
          c.fillStyle = shade(bloom, floret < 3 ? 14 : -12);
          c.beginPath();
          c.ellipse(
            hx + Math.cos(turn) * 2,
            hy + Math.sin(turn) * 1.4,
            1.5,
            1.3,
            0,
            0,
            Math.PI * 2
          );
          c.fill();
        }
        c.fillStyle = shade(bloom, 26);
        c.beginPath();
        c.ellipse(hx - 0.5, hy - 0.6, 1.4, 1.1, 0, 0, Math.PI * 2);
        c.fill();
      }
    });
  }
  c.restore();
}

/** Fern fronds arch outwards and carry paired leaflets. */
function paintFern(c: CanvasRenderingContext2D, greens: readonly string[]): void {
  for (let frond = 0; frond < 7; frond++) {
    const lean = (frond - 3) / 3,
      length = 17 + leafNoise(frond, 4) * 6;
    const tip = { x: lean * length * 0.95, y: -length * (1 - Math.abs(lean) * 0.45) };
    c.strokeStyle = greens[2];
    c.lineWidth = 0.9;
    c.beginPath();
    c.moveTo(0, 0);
    c.quadraticCurveTo(lean * 4, -length * 0.8, tip.x, tip.y);
    c.stroke();
    for (let leaflet = 1; leaflet <= 6; leaflet++) {
      const t = leaflet / 7;
      const x = lean * 4 * 2 * t * (1 - t) + tip.x * t * t,
        y = -length * 0.8 * 2 * t * (1 - t) + tip.y * t * t;
      c.fillStyle = greens[leaflet % 2];
      for (const side of [-1, 1]) {
        c.beginPath();
        c.ellipse(x + side * 2.2, y + 0.6, 2.4 * (1 - t * 0.5), 0.9, side * 0.5, 0, Math.PI * 2);
        c.fill();
      }
    }
  }
}
function paintBlades(
  c: CanvasRenderingContext2D,
  greens: readonly string[],
  count: number,
  reach: number,
  seed: number
): void {
  for (let blade = 0; blade < count; blade++) {
    const lean = (leafNoise(blade, seed) - 0.5) * 2,
      length = reach + leafNoise(blade, 8) * reach * 0.7;
    c.strokeStyle = greens[blade % 3];
    c.lineWidth = 1.5;
    c.beginPath();
    c.moveTo(lean * 2.5, 0);
    c.quadraticCurveTo(lean * 4, -length * 0.7, lean * 11, -length * (1 - Math.abs(lean) * 0.35));
    c.stroke();
  }
}
/** Slim tan plumes follow their stalks; feathered, never a white hand. */
function paintPlumes(c: CanvasRenderingContext2D): void {
  for (let plume = 0; plume < 5; plume++) {
    const lean = (plume - 2) * 0.3 + (leafNoise(plume, 6) - 0.5) * 0.12,
      x = lean * 17,
      y = -34 + Math.abs(lean) * 10 + leafNoise(plume, 12) * 4;
    c.strokeStyle = '#8f8a5c';
    c.lineWidth = 0.7;
    c.beginPath();
    c.moveTo(lean * 3, -4);
    c.quadraticCurveTo(lean * 6, -22, x, y + 8);
    c.stroke();
    for (let tuft = 0; tuft < 6; tuft++) {
      c.fillStyle = tuft % 2 ? '#d9c995' : '#e9dcb0';
      c.beginPath();
      c.ellipse(
        x - lean * tuft * 0.5 + (tuft % 2 ? 0.7 : -0.7),
        y + tuft * 1.8,
        0.9 + Math.min(tuft * 0.16, 0.48),
        1.5,
        lean * 0.6,
        0,
        Math.PI * 2
      );
      c.fill();
    }
  }
}
function paintWildBlooms(c: CanvasRenderingContext2D, variant: number): void {
  const petals = ['#f4d95c', '#f3f1e6', '#e88db1', '#8fb7e8'];
  for (let flower = 0; flower < 5; flower++) {
    c.fillStyle = petals[(flower + variant) % petals.length];
    c.beginPath();
    c.ellipse(
      (leafNoise(flower, 31) - 0.5) * 20,
      -7 - leafNoise(flower, 37) * 9,
      1.7,
      1.5,
      0,
      0,
      Math.PI * 2
    );
    c.fill();
  }
}
/** Ornamental grass, a fern or a wild tuft: three silhouettes of one low family. */
export function paintTallGrass(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    base = at(o.width / 2, o.depth / 2),
    variant = propStyleVariant(o);
  const dry = p.season === 'autumn' || p.season === 'winter';
  const greens = dry ? ['#a79a52', '#c2b267', '#8c8246'] : ['#5e9248', '#86b057', '#3f7645'];
  c.save();
  c.translate(base.x, base.y);
  c.lineCap = 'round';
  if (variant === 1 && !dry) paintFern(c, greens);
  else if (variant === 0) {
    paintBlades(c, greens, 20, 18, 2);
    paintPlumes(c);
  } else {
    paintBlades(c, greens, 13, 10, 2 + variant);
    if (!dry) paintWildBlooms(c, variant);
  }
  c.restore();
}

/** A weathered boulder: three faceted planes under one light, with a little moss. */
export function paintBoulder(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    base = at(o.width / 2, o.depth / 2),
    variant = propStyleVariant(o);
  const rx = (o.width + o.depth) * 15.5,
    ry = rx * 0.42,
    rise = o.height * 30;
  const flip = variant === 1 ? -1 : 1;
  const stone = ['#b3ae9f', '#a9a79b', '#b9b09a'][variant];
  const point = (x: number, y: number) => ({ x: base.x + x * rx * flip, y: base.y + y });
  const crest = point(-0.08, -rise * 1.08),
    left = point(-0.98, -rise * 0.1),
    shoulder = point(-0.66, -rise * 0.82),
    brow = point(0.56, -rise * 0.92),
    right = point(0.98, -rise * 0.14);
  const foot = [point(0.78, ry * 0.58), point(0.02, ry), point(-0.74, ry * 0.56)];
  const ridge = point(0.1, -rise * 0.28);
  p.polygon([left, shoulder, crest, ridge, foot[1], foot[2]], shade(stone, flip > 0 ? 4 : -22));
  p.polygon([crest, brow, right, foot[0], foot[1], ridge], shade(stone, flip > 0 ? -26 : 2));
  p.polygon([shoulder, crest, brow, ridge], shade(stone, 24));
  c.strokeStyle = shade(stone, -44);
  c.globalAlpha = 0.35;
  c.lineWidth = 0.7;
  c.beginPath();
  c.moveTo(ridge.x, ridge.y);
  c.lineTo(foot[1].x, foot[1].y);
  c.stroke();
  c.globalAlpha = 1;
  if (p.season !== 'winter') {
    c.fillStyle = '#7f9a5a';
    for (let patch = 0; patch < 4; patch++) {
      const t = leafNoise(patch, variant + 3);
      c.beginPath();
      c.ellipse(
        shoulder.x + (crest.x - shoulder.x) * t + flip * 2,
        shoulder.y + (crest.y - shoulder.y) * t + 2.5 + patch,
        3 - patch * 0.4,
        1.3,
        0,
        0,
        Math.PI * 2
      );
      c.fill();
    }
  }
}

export function paintSteppingStone(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    variant = propStyleVariant(o);
  const outline = (lift: number) =>
    Array.from({ length: 9 }, (_, i) => {
      const angle = (i / 9) * Math.PI * 2,
        radius = 0.42 + leafNoise(i, variant + o.width) * 0.09;
      return at(
        o.width / 2 + Math.cos(angle) * o.width * radius,
        o.depth / 2 + Math.sin(angle) * o.depth * radius,
        lift
      );
    });
  const trace = (points: Point[]) => {
    const last = points[points.length - 1];
    c.beginPath();
    c.moveTo((last.x + points[0].x) / 2, (last.y + points[0].y) / 2);
    points.forEach((point, i) => {
      const next = points[(i + 1) % points.length];
      c.quadraticCurveTo(point.x, point.y, (point.x + next.x) / 2, (point.y + next.y) / 2);
    });
    c.closePath();
  };
  trace(outline(0).map(point => ({ x: point.x + 0.6, y: point.y + 1.8 })));
  c.fillStyle = 'rgba(44,62,46,.5)';
  c.fill();
  const top = outline(0.04);
  trace(top);
  const centre = at(o.width / 2, o.depth / 2);
  const light = c.createLinearGradient(centre.x - 16, centre.y - 6, centre.x + 16, centre.y + 6);
  light.addColorStop(0, '#d8d1bc');
  light.addColorStop(1, '#b4ad98');
  c.fillStyle = light;
  c.fill();
  c.fillStyle = 'rgba(120,114,96,.5)';
  for (let fleck = 0; fleck < 5; fleck++) {
    const spot = at(
      o.width * (0.3 + leafNoise(fleck, variant) * 0.4),
      o.depth * (0.3 + leafNoise(fleck, variant + 5) * 0.4),
      0.04
    );
    c.fillRect(spot.x, spot.y, 1.3, 0.7);
  }
  c.fillStyle = '#86a062';
  const moss = top[(variant * 2 + 4) % top.length];
  c.beginPath();
  c.ellipse(moss.x, moss.y, 3.4, 1.4, 0, 0, Math.PI * 2);
  c.fill();
}

/** A short boardwalk on posts; its water end carries the small lantern. */
export function paintPier(p: Painter, o: WorldProp): void {
  const m = new Model(),
    w = o.width,
    d = o.depth;
  for (const x of [0.05, w / 2 - 0.06, w - 0.17])
    for (const y of [0, d - 0.12]) m.box(x, y, -0.02, 0.12, 0.12, 0.3, '#5f4833');
  m.box(0, 0.04, 0.12, w, d - 0.08, 0.06, '#a57c50');
  for (let x = 0; x < w - 0.01; x += 0.3)
    m.surface(
      x + 0.015,
      0.04,
      0.181,
      0.27,
      d - 0.08,
      Math.round(x / 0.3) % 2 ? '#c69a66' : '#b98c5a'
    );
  m.box(0.02, d - 0.14, 0.18, 0.1, 0.1, 0.78, '#4a3a2c');
  m.box(-0.03, d - 0.19, 0.96, 0.2, 0.2, 0.2, p.decor.light === false ? '#7d968f' : '#ffe6a4');
  m.box(-0.06, d - 0.22, 1.16, 0.26, 0.26, 0.05, IRON);
  m.softBox(w - 0.62, 0.14, 0.18, 0.24, 0.24, 0.24, '#7f9197');
  paintModel(p, m.parts);
  const c = p.ctx;
  // A mooring rope loops round the landward post.
  const post = at(w - 0.11, d - 0.06, 0.3);
  c.strokeStyle = '#d8c9a2';
  c.lineWidth = 1.2;
  c.beginPath();
  c.ellipse(post.x, post.y, 4.2, 2, 0, 0, Math.PI * 2);
  c.stroke();
}

export function paintRowboat(p: Painter, o: WorldProp): void {
  const w = o.width,
    d = o.depth;
  const paint = ['#3f8f8a', '#c8614d', '#3d5f8c'][propStyleVariant(o)];
  const rim = [
    { x: 0.05, y: 0.12 },
    { x: w * 0.7, y: 0.04 },
    { x: w, y: d / 2 },
    { x: w * 0.7, y: d - 0.04 },
    { x: 0.05, y: d - 0.12 },
  ];
  const lifted = (z: number, inset = 0) =>
    rim.map(point =>
      at(point.x + (w / 2 - point.x) * inset, point.y + (d / 2 - point.y) * inset, z)
    );
  const top = lifted(0.26),
    keel = lifted(0.02, 0.22);
  // Only the two near strakes and the stern board face the viewer.
  p.polygon([top[4], top[3], keel[3], keel[4]], shade(paint, -6));
  p.polygon([top[3], top[2], keel[2], keel[3]], shade(paint, -30));
  p.polygon([top[0], top[4], keel[4], keel[0]], shade(paint, 10));
  p.polygon(top, '#e9dcbd');
  p.polygon(lifted(0.25, 0.14), '#5b4130');
  p.polygon(lifted(0.12, 0.3), '#7a5a3f');
  for (const x of [w * 0.28, w * 0.56]) {
    p.polygon(
      [
        at(x, 0.14, 0.2),
        at(x + 0.16, 0.14, 0.2),
        at(x + 0.16, d - 0.14, 0.2),
        at(x, d - 0.14, 0.2),
      ],
      '#cfa56d'
    );
  }
  const c = p.ctx,
    grip = at(w * 0.42, d - 0.08, 0.3),
    blade = at(w * 0.95, d + 0.34, 0.06);
  c.strokeStyle = '#d6b27c';
  c.lineWidth = 1.6;
  c.lineCap = 'round';
  c.beginPath();
  c.moveTo(grip.x, grip.y);
  c.lineTo(blade.x, blade.y);
  c.stroke();
}

/** A scarecrow nobody is afraid of: straw hat, stitched smile and a patched shirt. */
export function paintScarecrow(p: Painter): void {
  const m = new Model();
  const shirt = '#c4513f',
    burlap = '#d9bf8f',
    straw = '#e3c56b';
  m.box(0.26, 0.27, 0, 0.08, 0.08, 1.5, TIMBER);
  m.box(-0.24, 0.28, 1.2, 1.08, 0.06, 0.07, TIMBER);
  m.box(0.15, 0.23, 0.44, 0.3, 0.16, 0.42, '#5b7391');
  m.softBox(0.11, 0.2, 0.84, 0.38, 0.22, 0.5, shirt);
  m.box(-0.19, 0.23, 1.16, 0.32, 0.15, 0.17, shirt);
  m.box(0.47, 0.23, 1.16, 0.32, 0.15, 0.17, shirt);
  m.box(-0.27, 0.25, 1.17, 0.09, 0.11, 0.13, straw);
  m.box(0.78, 0.25, 1.17, 0.09, 0.11, 0.13, straw);
  m.softBox(0.17, 0.19, 1.37, 0.27, 0.25, 0.27, burlap);
  m.box(0.05, 0.08, 1.63, 0.5, 0.48, 0.04, '#c79f4f');
  m.softBox(0.19, 0.2, 1.67, 0.23, 0.23, 0.15, '#b98f42');
  m.box(0.185, 0.195, 1.69, 0.24, 0.24, 0.035, '#8f4a3a');
  paintModel(p, m.parts);
  // The face, the patch and the straw belong to the front plane only.
  p.panel(0.22, 0.442, 1.52, 0.04, 0.045, '#3a2d24');
  p.panel(0.35, 0.442, 1.52, 0.04, 0.045, '#3a2d24');
  p.panel(0.285, 0.442, 1.47, 0.035, 0.03, '#d2764a');
  p.panel(0.21, 0.422, 0.98, 0.1, 0.1, '#e0b455');
  const c = p.ctx;
  c.strokeStyle = '#3a2d24';
  c.lineWidth = 0.8;
  c.beginPath();
  const smile = [at(0.215, 0.443, 1.45), at(0.305, 0.443, 1.41), at(0.395, 0.443, 1.45)];
  c.moveTo(smile[0].x, smile[0].y);
  c.quadraticCurveTo(smile[1].x, smile[1].y, smile[2].x, smile[2].y);
  c.stroke();
  c.strokeStyle = straw;
  c.lineWidth = 0.9;
  c.lineCap = 'round';
  for (const [x, z, spread] of [
    [-0.28, 1.2, -1],
    [0.88, 1.2, 1],
    [0.3, 0.44, 0],
  ] as const) {
    const root = at(x, 0.31, z);
    for (let stalk = -2; stalk <= 2; stalk++) {
      c.beginPath();
      c.moveTo(root.x, root.y);
      c.lineTo(root.x + spread * 5 + stalk * 1.6, root.y + (spread ? stalk * 0.6 : 6) + 2);
      c.stroke();
    }
  }
}

export function paintBeehive(p: Painter): void {
  const m = new Model();
  for (const x of [0.12, 0.58])
    for (const y of [0.12, 0.58]) m.box(x, y, 0, 0.1, 0.1, 0.16, TIMBER);
  m.softBox(0.08, 0.08, 0.16, 0.64, 0.64, 0.3, '#f1ead6');
  m.softBox(0.08, 0.08, 0.46, 0.64, 0.64, 0.3, '#e7d9bb');
  m.softBox(0.08, 0.08, 0.76, 0.64, 0.64, 0.22, '#f1ead6');
  m.box(0.03, 0.03, 0.98, 0.74, 0.74, 0.06, '#8a6a4a');
  m.softBox(0.1, 0.1, 1.04, 0.6, 0.6, 0.06, '#a07d57');
  m.box(0.25, 0.72, 0.15, 0.3, 0.1, 0.025, '#b89466');
  paintModel(p, m.parts);
  p.panel(0.29, 0.721, 0.19, 0.22, 0.045, '#3b2f26');
  p.panel(0.33, 0.721, 0.58, 0.14, 0.03, '#b98f42');
}

export function paintBirdbath(p: Painter): void {
  const m = new Model(),
    stone = '#c9c3b1';
  m.softBox(0.28, 0.28, 0, 0.44, 0.44, 0.1, shade(stone, -14));
  m.box(0.42, 0.42, 0.1, 0.16, 0.16, 0.6, stone);
  m.softBox(0.36, 0.36, 0.64, 0.28, 0.28, 0.08, shade(stone, -8));
  m.softBox(0.12, 0.12, 0.72, 0.76, 0.76, 0.12, shade(stone, 6));
  paintModel(p, m.parts);
  p.surface(0.2, 0.2, 0.845, 0.6, 0.6, '#8fc7cf');
  p.surface(0.26, 0.26, 0.846, 0.3, 0.08, '#d6f1ee');
}

/** A low path light: it marks the near edge of a walk without rising above the flowers. */
export function paintPathLight(p: Painter): void {
  const glass = p.decor.light === false ? '#75938d' : '#ffe6a4';
  p.softBox(0.07, 0.07, 0, 0.2, 0.2, 0.05, '#79847b', 0.02);
  p.box(0.12, 0.12, 0.05, 0.1, 0.1, 0.42, IRON);
  p.box(0.09, 0.09, 0.47, 0.16, 0.16, 0.15, glass);
  p.box(0.07, 0.07, 0.62, 0.2, 0.2, 0.04, IRON);
  p.box(0.13, 0.13, 0.66, 0.08, 0.08, 0.03, '#b99b61');
}

/** How far the terrace's festoon sags at its middle, between its two posts. */
const GARLAND_SAG = 0.5;

/** The terrace festoon's two hooks, on its posts' caps, in the prop's frame. */
function garlandHooks(o: WorldProp): readonly [Hook, Hook] {
  return [
    { x: 0.05, y: o.depth / 2, z: o.height - 0.18 },
    { x: o.width - 0.05, y: o.depth / 2, z: o.height - 0.18 },
  ];
}

/** Prop-local bulb positions of a festoon, shared by its artwork and by the night glow. */
export function garlandBulbs(o: WorldProp): Bulb[] {
  const [a, b] = garlandHooks(o);
  return spanBulbs(a, b, GARLAND_SAG, Math.max(4, Math.round(o.width / 0.62)));
}
export function paintGarland(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    y = o.depth / 2 - 0.05;
  for (const x of [0, o.width - 0.1]) {
    p.softBox(x - 0.05, y - 0.05, 0, 0.2, 0.2, 0.06, '#79847b', 0.02);
    p.box(x, y, 0.06, 0.1, 0.1, o.height - 0.12, IRON);
    p.box(x - 0.02, y - 0.02, o.height - 0.06, 0.14, 0.14, 0.05, '#b99b61');
  }
  const [a, b] = garlandHooks(o);
  c.strokeStyle = '#2a3a3d';
  c.lineWidth = 0.8;
  c.beginPath();
  for (let step = 0; step <= 24; step++) {
    const wire = spanPoint(a, b, GARLAND_SAG, step / 24);
    const point = at(wire.x, wire.y, wire.z);
    if (step) c.lineTo(point.x, point.y);
    else c.moveTo(point.x, point.y);
  }
  c.stroke();
  const lit = p.decor.light !== false;
  for (const bulb of garlandBulbs(o)) paintBulb(c, at(bulb.x, bulb.y, bulb.z), bulb.hue, lit);
}

export function paintWheelbarrow(p: Painter): void {
  const m = new Model(),
    tray = '#4f8a6b';
  m.box(0.86, 0.36, 0, 0.26, 0.1, 0.3, '#3a3f44');
  m.box(0.14, 0.2, 0, 0.06, 0.06, 0.3, TIMBER);
  m.box(0.14, 0.56, 0, 0.06, 0.06, 0.3, TIMBER);
  m.softBox(0.18, 0.16, 0.3, 0.74, 0.5, 0.22, tray);
  m.box(-0.22, 0.2, 0.36, 0.42, 0.05, 0.04, TIMBER);
  m.box(-0.22, 0.57, 0.36, 0.42, 0.05, 0.04, TIMBER);
  paintModel(p, m.parts);
  p.surface(0.23, 0.21, 0.525, 0.64, 0.4, '#5d4a37');
  if (p.season === 'autumn') {
    // The harvest: three pumpkins ride home.
    for (const [x, y, size] of [
      [0.27, 0.25, 0.22],
      [0.52, 0.3, 0.26],
      [0.36, 0.42, 0.18],
    ]) {
      p.softBox(x, y, 0.52, size, size, size * 0.72, '#e2853a', 0.05);
      p.box(
        x + size / 2 - 0.02,
        y + size / 2 - 0.02,
        0.52 + size * 0.72,
        0.04,
        0.04,
        0.05,
        '#5d7b3c'
      );
    }
    return;
  }
  if (p.season === 'winter') return;
  const c = p.ctx;
  c.fillStyle = '#6ea150';
  for (let sprout = 0; sprout < 7; sprout++) {
    const spot = at(0.3 + (sprout % 4) * 0.15, 0.28 + (sprout % 3) * 0.12, 0.53);
    c.beginPath();
    c.ellipse(spot.x, spot.y - 2, 2.4, 1.2, sprout % 2 ? 0.6 : -0.6, 0, Math.PI * 2);
    c.fill();
  }
}

/** A garden gnome with opinions; it is never where it was last seen. */
export function paintGnome(p: Painter): void {
  const m = new Model();
  m.box(0.08, 0.2, 0, 0.1, 0.14, 0.06, '#4b3527');
  m.box(0.22, 0.2, 0, 0.1, 0.14, 0.06, '#4b3527');
  m.softBox(0.07, 0.1, 0.06, 0.26, 0.2, 0.22, '#3f6fb3', 0.03);
  m.softBox(0.1, 0.11, 0.28, 0.2, 0.18, 0.14, '#f0c9a6', 0.03);
  paintModel(p, m.parts);
  p.panel(0.11, 0.301, 0.14, 0.18, 0.17, '#f6f3ea');
  p.panel(0.1, 0.302, 0.12, 0.2, 0.03, '#3a2d24');
  p.panel(0.185, 0.303, 0.115, 0.03, 0.04, '#e3c15a');
  p.panel(0.14, 0.292, 0.345, 0.025, 0.025, '#2f3a44');
  p.panel(0.235, 0.292, 0.345, 0.025, 0.025, '#2f3a44');
  p.panel(0.18, 0.293, 0.31, 0.04, 0.035, '#e39a86');
  const apex = at(0.2, 0.2, 0.82);
  const brim = [
    at(0.06, 0.07, 0.41),
    at(0.34, 0.07, 0.41),
    at(0.34, 0.33, 0.41),
    at(0.06, 0.33, 0.41),
  ];
  p.polygon([brim[0], brim[1], apex], '#b93a36');
  p.polygon([brim[1], brim[2], apex], '#8f2a2c');
  p.polygon([brim[3], brim[2], apex], '#cf4a41');
  p.polygon([brim[0], brim[3], apex], '#e0574a');
}

export function paintLog(p: Painter, o: WorldProp): void {
  const m = new Model(),
    bark = '#7b5e45';
  m.softBox(0, 0.06, 0, o.width, o.depth - 0.12, 0.34, bark, 0.09);
  paintModel(p, m.parts);
  const c = p.ctx,
    end = at(o.width + 0.001, o.depth / 2, 0.17);
  c.save();
  c.translate(end.x, end.y);
  // The cut end lies in the plane facing the lower right.
  c.transform(-32, 16, 0, -32, 0, 0);
  for (const [radius, tint] of [
    [0.15, '#d9b98a'],
    [0.1, '#c9a674'],
    [0.045, '#b08c5c'],
  ] as const) {
    c.fillStyle = tint;
    c.beginPath();
    c.ellipse(0, 0, Math.min(radius, o.depth / 2 - 0.08), radius, 0, 0, Math.PI * 2);
    c.fill();
  }
  c.restore();
  if (p.season === 'winter') return;
  c.fillStyle = '#86a062';
  for (let patch = 0; patch < 5; patch++) {
    const spot = at(o.width * (0.12 + patch * 0.17), o.depth * 0.42, 0.345);
    c.beginPath();
    c.ellipse(spot.x, spot.y, 5 - (patch % 2) * 1.6, 1.8, -0.46, 0, Math.PI * 2);
    c.fill();
  }
}

/** A small troop of toadstools: enough to be noticed, never a carpet. */
export function paintMushrooms(p: Painter, o: WorldProp): void {
  const c = p.ctx,
    variant = propStyleVariant(o);
  const cap = ['#c8483c', '#b9814c', '#d9a441'][variant];
  const troop = p.season === 'autumn' ? 5 : 3;
  for (let i = 0; i < troop; i++) {
    const spot = at(0.18 + leafNoise(i, variant + 2) * 0.6, 0.18 + leafNoise(i, variant + 9) * 0.6);
    const size = 2.6 + leafNoise(i, 21) * 2.2;
    c.fillStyle = '#efe6d2';
    c.fillRect(spot.x - size * 0.22, spot.y - size * 1.2, size * 0.44, size * 1.2);
    c.fillStyle = cap;
    c.beginPath();
    c.ellipse(spot.x, spot.y - size * 1.2, size, size * 0.66, 0, Math.PI, 0);
    c.fill();
    c.fillStyle = shade(cap, -26);
    c.fillRect(spot.x - size, spot.y - size * 1.2, size * 2, 0.7);
    if (variant === 0) {
      c.fillStyle = '#fbf4e6';
      for (const dot of [-0.45, 0.1, 0.5])
        c.fillRect(spot.x + dot * size, spot.y - size * (1.42 + Math.abs(dot) * 0.2), 1, 1);
    }
  }
}

/** Only the stick is baked; the four vanes turn with the breeze, drawn live. */
export function paintPinwheelStick(p: Painter): void {
  p.box(0.13, 0.13, 0, 0.045, 0.045, 1.08, '#e2d6bc');
  p.box(0.12, 0.12, 1.06, 0.065, 0.065, 0.05, '#f0c95a');
}
