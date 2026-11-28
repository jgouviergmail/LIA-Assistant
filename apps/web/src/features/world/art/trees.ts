import type { Season } from '../season';
import type { TreePresentation, TreeSpecies, WorldProp } from '../types';
import { project } from '../geometry';
import { treeStature, treeStyleOf } from '../tree-catalogue';
import { Painter, shade, type Sprite } from './painter';
import { leafNoise, paintCrown, type Clump, type Foliage } from './tree-canopy';
export { foliage } from './tree-canopy';

/** Tapered limb: root, tip, width at the root and a sideways bend of its middle. */
type Limb = readonly [
  x: number,
  y: number,
  tipX: number,
  tipY: number,
  width: number,
  bend?: number,
];
interface Anatomy {
  bark: string;
  /** Trunk width at the collar, height of the fork and its sideways lean, mature pixels. */
  trunk: readonly [width: number, height: number, lean: number];
  limbs: readonly Limb[];
  clumps: readonly Clump[];
}

const ANATOMY: Record<TreeSpecies, Anatomy> = {
  broadleaf: {
    bark: '#765b43',
    trunk: [15, 58, 2],
    limbs: [
      [1, -50, -38, -98, 9, -4],
      [3, -52, 40, -102, 9, 5],
      [2, -56, 4, -128, 8],
      [-3, -40, -50, -72, 6, -3],
      [5, -42, 52, -76, 6, 4],
    ],
    clumps: [
      [-10, -146, 24],
      [18, -142, 24],
      [-32, -132, 23],
      [40, -126, 23],
      [-52, -110, 23],
      [-24, -116, 28],
      [6, -122, 30],
      [34, -110, 28],
      [57, -102, 21],
      [-58, -88, 19],
      [-36, -92, 24],
      [-8, -96, 26],
      [22, -90, 26],
      [48, -84, 22],
      [63, -82, 13],
      [-44, -72, 14],
      [-14, -76, 16],
      [14, -74, 16],
      [40, -70, 14],
    ],
  },
  birch: {
    bark: '#e6e1cf',
    trunk: [8, 96, -3],
    limbs: [
      [-3, -90, -8, -158, 4.5, -2],
      [-2, -70, 22, -122, 3, 3],
      [-3, -84, -26, -120, 2.6, -3],
      [-1, -58, -24, -88, 2.4, -2],
      [0, -50, 22, -82, 2.4, 2],
    ],
    clumps: [
      [-6, -160, 14],
      [8, -150, 15],
      [-18, -146, 13],
      [-2, -138, 16],
      [18, -132, 14],
      [-26, -126, 13],
      [-8, -120, 15],
      [12, -114, 15],
      [29, -112, 10],
      [-31, -104, 11],
      [-16, -100, 14],
      [4, -96, 15],
      [22, -92, 13],
      [-24, -82, 11],
      [-4, -78, 12],
      [14, -74, 11],
      [-35, -88, 8],
      [34, -98, 8],
    ],
  },
  conifer: { bark: '#6a4d3a', trunk: [10, 30, 0], limbs: [], clumps: [] },
  flowering: {
    bark: '#75503f',
    trunk: [11, 36, -2],
    limbs: [
      [-2, -30, -40, -74, 7, -4],
      [1, -32, 42, -76, 7, 4],
      [-1, -34, 2, -96, 6],
      [-3, -24, -50, -52, 4, -2],
    ],
    clumps: [
      [-26, -106, 22],
      [0, -114, 22],
      [26, -106, 22],
      [-48, -88, 20],
      [-22, -94, 24],
      [6, -98, 26],
      [34, -90, 24],
      [54, -82, 16],
      [-56, -68, 14],
      [-36, -74, 20],
      [-8, -80, 24],
      [18, -76, 24],
      [42, -70, 18],
      [60, -66, 10],
      [-20, -60, 13],
      [10, -58, 14],
      [34, -56, 12],
    ],
  },
  willow: {
    bark: '#75684a',
    trunk: [17, 62, -4],
    limbs: [
      [-4, -56, -44, -112, 9, -6],
      [-1, -58, 40, -116, 9, 6],
      [-3, -60, -4, -136, 8],
      [-6, -48, -58, -92, 5, -4],
      [2, -50, 58, -96, 5, 4],
    ],
    clumps: [
      [-30, -134, 22],
      [0, -144, 20],
      [30, -136, 22],
      [-54, -116, 19],
      [56, -118, 19],
      [-16, -124, 24],
      [18, -122, 24],
      [-66, -98, 12],
      [68, -100, 12],
    ],
  },
  maple: {
    bark: '#6f5642',
    trunk: [12, 62, 1],
    limbs: [
      [0, -56, -32, -98, 7, -3],
      [2, -58, 34, -100, 7, 3],
      [1, -60, 2, -122, 6],
      [-2, -48, -42, -76, 4, -2],
      [4, -50, 44, -78, 4, 2],
    ],
    clumps: [
      [0, -138, 24],
      [-24, -130, 23],
      [24, -128, 23],
      [-44, -108, 22],
      [-18, -110, 28],
      [12, -108, 28],
      [42, -104, 22],
      [-50, -86, 17],
      [-26, -86, 22],
      [2, -84, 24],
      [28, -82, 22],
      [50, -80, 16],
      [-14, -66, 14],
      [14, -64, 14],
    ],
  },
  poplar: {
    bark: '#97917a',
    trunk: [9, 34, 0],
    limbs: [[0, -30, 0, -150, 5]],
    clumps: [
      [-3, -50, 19, 1.05],
      [4, -68, 23, 1.05],
      [-4, -88, 25, 1.05],
      [4, -108, 24, 1.05],
      [-3, -128, 22, 1.05],
      [3, -147, 20, 1.05],
      [-2, -165, 17, 1.05],
      [2, -181, 14, 1.05],
      [0, -195, 11, 1.1],
      [0, -207, 7, 1.3],
    ],
  },
  pine: {
    bark: '#9a6243',
    trunk: [12, 104, 5],
    limbs: [
      [5, -98, -46, -128, 6, -2],
      [6, -100, 52, -130, 6, 3],
      [5, -102, 4, -142, 5],
      [4, -90, -30, -116, 3.5],
      [7, -92, 36, -118, 3.5],
    ],
    clumps: [
      [-30, -146, 24, 0.66],
      [0, -152, 26, 0.66],
      [30, -148, 24, 0.66],
      [-56, -132, 21, 0.66],
      [-28, -134, 25, 0.68],
      [4, -138, 27, 0.68],
      [34, -134, 25, 0.68],
      [58, -130, 20, 0.66],
      [-44, -122, 16, 0.62],
      [-12, -124, 19, 0.62],
      [22, -122, 19, 0.62],
      [48, -120, 15, 0.62],
    ],
  },
};

type Palette = Readonly<Record<TreeSpecies, Foliage>>;
const leaf = (dark: string, mid: string, light: string, glint: string): Foliage => ({
  dark,
  mid,
  light,
  glint,
});
const SUMMER: Palette = {
  broadleaf: leaf('#2f5a36', '#4a8246', '#76ab58', '#a5cf73'),
  birch: leaf('#5d8a3f', '#86ad4f', '#b4d06a', '#d8e88f'),
  conifer: leaf('#1f4a40', '#2f6b55', '#4d8c6b', '#79b089'),
  flowering: leaf('#3c6b3a', '#5d9150', '#8ab868', '#b4d68a'),
  willow: leaf('#56803f', '#7da04f', '#a7c268', '#cfe08c'),
  maple: leaf('#2f6447', '#478a58', '#6fb26d', '#9fd389'),
  poplar: leaf('#2c5a3a', '#45804a', '#6da65c', '#9cc878'),
  pine: leaf('#24503c', '#3a7350', '#5b9665', '#86b783'),
};
const AUTUMN: Palette = {
  ...SUMMER,
  broadleaf: leaf('#8a5a22', '#c08a2e', '#e6b547', '#f6d77a'),
  birch: leaf('#b08a22', '#dcb637', '#f2d65c', '#fbeb99'),
  flowering: leaf('#9a4a2b', '#c96f3d', '#e9995a', '#f7c487'),
  willow: leaf('#8a8a35', '#b3ab48', '#d5cb68', '#ece593'),
  maple: leaf('#8f2f24', '#c8492f', '#ee7a3b', '#ffb45c'),
  poplar: leaf('#b38d1f', '#e0b930', '#f6da5e', '#fdf09c'),
};
const FROST: Palette = {
  ...SUMMER,
  conifer: leaf('#2b5550', '#45736b', '#6d978c', '#a9c8bf'),
  pine: leaf('#2f5a52', '#4b7a6c', '#75a08f', '#b0cdc2'),
};
const BLOSSOM = leaf('#c97b96', '#e9a6bb', '#f8cfd9', '#fff0f2');
const EVERGREEN: ReadonlySet<TreeSpecies> = new Set(['conifer', 'pine']);

function foliageOf(species: TreeSpecies, season: Season): Foliage {
  if (species === 'flowering' && (season === 'spring' || season === 'neutral')) return BLOSSOM;
  if (season === 'autumn') return AUTUMN[species];
  if (season === 'winter') return FROST[species];
  const summer = SUMMER[species];
  if (season !== 'spring') return summer;
  // A fresher green on the same structure: only colours differ from summer.
  return leaf(
    shade(summer.dark, 12),
    shade(summer.mid, 14),
    shade(summer.light, 14),
    shade(summer.glint, 12)
  );
}

function paintLimb(c: CanvasRenderingContext2D, limb: Limb, bark: string): void {
  const [x, y, tipX, tipY, width, bend = 0] = limb;
  const middleX = (x + tipX) / 2 + bend,
    middleY = (y + tipY) / 2;
  c.beginPath();
  c.moveTo(x - width / 2, y);
  c.quadraticCurveTo(middleX - width * 0.32, middleY, tipX - 0.7, tipY);
  c.lineTo(tipX + 0.7, tipY);
  c.quadraticCurveTo(middleX + width * 0.32, middleY, x + width / 2, y);
  c.closePath();
  const light = c.createLinearGradient(x - width / 2, 0, x + width / 2, 0);
  light.addColorStop(0, shade(bark, 20));
  light.addColorStop(0.45, bark);
  light.addColorStop(1, shade(bark, -28));
  c.fillStyle = light;
  c.fill();
}

function paintTrunk(c: CanvasRenderingContext2D, species: TreeSpecies, lean: number): void {
  const { bark, trunk } = ANATOMY[species];
  const [width, height] = trunk;
  const half = width / 2,
    top = width * (species === 'birch' || species === 'pine' ? 0.34 : 0.4);
  c.beginPath();
  // A filled root flare meets the turf; the space beneath it is never hollow.
  c.moveTo(-half - width * 0.5, 2.2);
  c.quadraticCurveTo(-half - 0.6, -3, -half + lean * 0.15, -height * 0.32);
  c.quadraticCurveTo(-top + lean * 0.7, -height * 0.72, -top + lean, -height);
  c.lineTo(top + lean, -height);
  c.quadraticCurveTo(top + lean * 0.7, -height * 0.72, half + lean * 0.15, -height * 0.32);
  c.quadraticCurveTo(half + 0.8, -3, half + width * 0.55, 2.8);
  c.quadraticCurveTo(0, 5.4, -half - width * 0.5, 2.2);
  c.closePath();
  const light = c.createLinearGradient(-half - 2, 0, half + 2, 0);
  light.addColorStop(0, shade(bark, 24));
  light.addColorStop(0.42, bark);
  light.addColorStop(1, shade(bark, -30));
  c.fillStyle = light;
  c.fill();
  c.lineCap = 'round';
  const marks = Math.round(height / 7);
  for (let i = 0; i < marks; i++) {
    const t = (i + 0.5) / marks,
      y = -height * t,
      reach = (half - (half - top) * t) * 0.72;
    const x = (leafNoise(i, width) - 0.5) * reach * 1.6 + lean * t;
    if (species === 'birch') {
      // Dark lenticels and the occasional knot on pale bark.
      c.strokeStyle = '#55534a';
      c.lineWidth = i % 4 === 0 ? 1.5 : 0.8;
      c.beginPath();
      c.moveTo(x - 2.1, y);
      c.quadraticCurveTo(x, y - 0.8, x + 1.6, y + 0.3);
      c.stroke();
    } else {
      c.strokeStyle = shade(bark, i % 3 === 0 ? 22 : -34);
      c.lineWidth = 0.7;
      c.beginPath();
      c.moveTo(x, y);
      c.quadraticCurveTo(x + 0.9, y - 2.6, x + 0.3, y - 5.4);
      c.stroke();
    }
  }
}

/** Fine terminal twigs keep each tree's structure after leaf fall. */
function paintTwigs(c: CanvasRenderingContext2D, limbs: readonly Limb[], bark: string): void {
  c.strokeStyle = shade(bark, -10);
  c.lineCap = 'round';
  limbs.forEach(([, , tipX, tipY], i) => {
    for (let twig = 0; twig < 5; twig++) {
      const fan = (twig - 2) * 0.42 + (leafNoise(twig, i) - 0.5) * 0.3;
      const length = 15 + leafNoise(twig + 9, i) * 13;
      const endX = tipX + Math.sin(fan) * length,
        endY = tipY - Math.cos(fan) * length;
      c.lineWidth = 0.9;
      c.beginPath();
      c.moveTo(tipX, tipY + 2);
      c.quadraticCurveTo(tipX + Math.sin(fan) * 4, tipY - 6, endX, endY);
      c.stroke();
      c.lineWidth = 0.55;
      for (const side of [-1, 1]) {
        c.beginPath();
        c.moveTo((tipX + endX) / 2, (tipY + endY) / 2);
        c.lineTo((tipX + endX) / 2 + side * 5, (tipY + endY) / 2 - 7);
        c.stroke();
      }
    }
  });
}

/** Drooping boughs in overlapping tiers; the shaded band under each one gives it depth. */
function paintConifer(p: Painter, foliage: Foliage, seed: number): void {
  const c = p.ctx;
  const tiers = 9;
  for (let tier = 0; tier < tiers; tier++) {
    const y = -26 - tier * 18.5,
      half = 52 - tier * 5.3 + (leafNoise(tier, seed) - 0.5) * 5;
    const apex = y - 30;
    for (const pass of [0, 1]) {
      const drop = pass ? 0 : 4.5;
      c.beginPath();
      c.moveTo(0, apex + drop);
      c.quadraticCurveTo(-half * 0.42, y - 12 + drop, -half, y + 5 + drop);
      const points = 7;
      for (let i = 1; i <= points; i++) {
        const x = -half + (2 * half * i) / points;
        const sag = (i % 2 ? 5 : 0) + leafNoise(i + tier * 7, seed) * 3;
        c.quadraticCurveTo(
          x - half / points,
          y + 1 + sag + drop,
          x,
          y + 5 - (i % 2 ? 0 : 3) + drop
        );
      }
      c.quadraticCurveTo(half * 0.42, y - 12 + drop, 0, apex + drop);
      c.closePath();
      if (pass) {
        const light = c.createLinearGradient(-half, apex, half, y + 6);
        light.addColorStop(0, shade(foliage.light, tier * 2));
        light.addColorStop(0.5, foliage.mid);
        light.addColorStop(1, foliage.dark);
        c.fillStyle = light;
      } else c.fillStyle = shade(foliage.dark, -14);
      c.fill();
    }
    for (let needle = 0; needle < 16; needle++) {
      const t = leafNoise(needle, seed + tier) * 2 - 1,
        depth = leafNoise(needle + 31, seed + tier);
      const x = t * half * (0.25 + depth * 0.7),
        ny = apex + 8 + depth * (y - apex - 4);
      c.fillStyle = t < -0.1 ? foliage.glint : t < 0.35 ? foliage.light : foliage.dark;
      c.beginPath();
      c.ellipse(x, ny, 2.4, 0.9, t < 0 ? 0.5 : -0.5, 0, Math.PI * 2);
      c.fill();
    }
  }
}

/** Fine hanging boughs fall from the dome and part in front of the trunk. */
function paintWillowCurtain(p: Painter, foliage: Foliage, seed: number): void {
  const c = p.ctx;
  c.lineCap = 'round';
  for (let i = 0; i < 46; i++) {
    const t = i / 45,
      x = -78 + t * 156 + (leafNoise(i, seed + 71) - 0.5) * 5;
    const startY = -128 + Math.abs(x) * 0.26;
    const parted = Math.abs(x) < 13 ? 26 : 0;
    const length = 62 + leafNoise(i, seed + 7) * 34 - parted - Math.abs(x) * 0.12;
    const sway = Math.sin(i * 1.7) * 3.2;
    const tone = [foliage.dark, foliage.mid, foliage.light, foliage.mid, foliage.glint][i % 5];
    c.strokeStyle = tone;
    c.lineWidth = 0.75;
    c.beginPath();
    c.moveTo(x, startY);
    c.bezierCurveTo(
      x + sway,
      startY + length * 0.3,
      x + sway - 1.5,
      startY + length * 0.7,
      x - 1.5,
      startY + length
    );
    c.stroke();
    c.fillStyle = tone;
    for (let j = 1; j <= 10; j++) {
      const along = j / 10;
      const leafX = x + Math.sin(along * Math.PI) * sway - along * 1.5;
      c.beginPath();
      c.ellipse(
        leafX + (j % 2 ? 1.2 : -1.2),
        startY + along * length,
        1.15,
        2.7,
        j % 2 ? -0.32 : 0.32,
        0,
        Math.PI * 2
      );
      c.fill();
    }
  }
}

/** Blossom sprays or summer fruit sit in the sunlit crown; never floating particles. */
function paintCrownAccents(
  p: Painter,
  clumps: readonly Clump[],
  season: Season,
  seed: number
): void {
  // A bare winter crown never gets here: autumn is the one season with leaves and no accent.
  if (season === 'autumn') return;
  const c = p.ctx;
  const blossom = season !== 'summer';
  clumps.forEach(([x, y, r], i) => {
    const count = blossom ? 7 : 2;
    for (let n = 0; n < count; n++) {
      const angle = leafNoise(n * 2, seed + i + 23) * Math.PI * 2;
      const reach = Math.sqrt(leafNoise(n * 2 + 1, seed + i + 67)) * 0.86;
      const at = { x: x + Math.cos(angle) * r * reach, y: y + Math.sin(angle) * r * reach };
      if (!blossom) {
        // A pair of cherries on one stalk.
        c.fillStyle = n % 2 ? '#c5343f' : '#e0524f';
        for (const side of [-1, 1]) {
          c.beginPath();
          c.ellipse(at.x + side, at.y, 1.1, 1.1, 0, 0, Math.PI * 2);
          c.fill();
        }
        continue;
      }
      c.fillStyle = n % 3 ? '#fde4ea' : '#ffffff';
      for (let petal = 0; petal < 5; petal++) {
        const turn = (petal / 5) * Math.PI * 2;
        c.beginPath();
        c.ellipse(
          at.x + Math.cos(turn) * 1.5,
          at.y + Math.sin(turn) * 1.5,
          1.25,
          0.9,
          turn,
          0,
          Math.PI * 2
        );
        c.fill();
      }
      c.fillStyle = '#e8a53c';
      c.beginPath();
      c.ellipse(at.x, at.y, 0.7, 0.7, 0, 0, Math.PI * 2);
      c.fill();
    }
  });
}

/** A variant leans the other way and reshuffles its masses; the species stays recognisable. */
function varied(clumps: readonly Clump[], variant: number): Clump[] {
  if (!variant) return [...clumps];
  return clumps.map(([x, y, r, squash], i) => [
    -x + (leafNoise(i, 5) - 0.5) * 6,
    y + (leafNoise(i, 9) - 0.5) * 6,
    r * (0.94 + leafNoise(i, 13) * 0.12),
    squash,
  ]);
}

export function paintTree(p: Painter, prop: WorldProp): void {
  const tree = treeStyleOf(prop);
  const { species, variant } = tree;
  const anatomy = ANATOMY[species];
  const c = p.ctx;
  const base = project({ x: prop.width / 2, y: prop.depth / 2 });
  const { scale } = treeStature(tree);
  const mirror = variant ? -1 : 1;
  const limbs = anatomy.limbs.map(
    ([x, y, tipX, tipY, width, bend = 0]) =>
      [x * mirror, y, tipX * mirror, tipY, width, bend * mirror] as const
  );
  const clumps = varied(anatomy.clumps, variant);
  const foliage = foliageOf(species, p.season);
  const bare = p.season === 'winter' && !EVERGREEN.has(species);
  c.save();
  // Trunk collision and the shared allocation are untouched by the crown's size.
  c.translate(base.x, base.y);
  c.scale(scale, scale);
  paintTrunk(c, species, anatomy.trunk[2] * mirror);
  for (const limb of limbs) paintLimb(c, limb, anatomy.bark);
  if (species === 'conifer') paintConifer(p, foliage, variant * 20 + 3);
  else if (bare) paintTwigs(c, limbs, anatomy.bark);
  else {
    paintCrown(p, clumps, foliage, variant * 20 + species.length);
    if (species === 'willow') paintWillowCurtain(p, foliage, variant);
    if (species === 'flowering') paintCrownAccents(p, clumps, p.season, variant);
  }
  c.restore();
}

/** Ground shade cast towards the lower right, with a few sunlit gaps; never part of the mask. */
export function paintTreeShade(tree: TreePresentation, ratio: number, season: Season): Sprite {
  const { wide, tall } = treeStature(tree);
  const narrow = tree.species === 'poplar' || tree.species === 'conifer';
  const reach = wide * (narrow ? 1.5 : 1.12) + tall * 0.1,
    depth = wide * (narrow ? 0.5 : 0.56);
  const offsetX = reach * 0.46,
    offsetY = depth * 0.2;
  const width = Math.ceil(reach * 2 + offsetX + 16),
    height = Math.ceil(depth * 2 + offsetY + 16);
  const anchorX = Math.ceil(reach - offsetX + 8),
    anchorY = Math.ceil(depth - offsetY + 8);
  const canvas = document.createElement('canvas');
  canvas.width = Math.ceil(width * ratio);
  canvas.height = Math.ceil(height * ratio);
  const c = canvas.getContext('2d');
  if (!c) throw new Error('Canvas unavailable');
  c.scale(ratio, ratio);
  c.translate(anchorX, anchorY);
  const bare = season === 'winter' && !EVERGREEN.has(tree.species);
  const strength = bare ? 0.11 : 0.3;
  c.save();
  c.translate(offsetX, offsetY);
  c.scale(reach, depth);
  // Several stops approximate a smooth step: the edge of the shade is never a line.
  const pool = c.createRadialGradient(0, 0, 0, 0, 0, 1);
  for (const [stop, amount] of [
    [0, 1],
    [0.35, 0.94],
    [0.55, 0.74],
    [0.72, 0.44],
    [0.86, 0.17],
    [0.95, 0.04],
    [1, 0],
  ])
    pool.addColorStop(stop, `rgba(16,44,36,${(strength * amount).toFixed(3)})`);
  c.fillStyle = pool;
  c.beginPath();
  c.ellipse(0, 0, 1, 1, 0, 0, Math.PI * 2);
  c.fill();
  c.restore();
  if (!bare) {
    c.globalCompositeOperation = 'destination-out';
    for (let i = 0; i < 9; i++) {
      const angle = leafNoise(i, wide) * Math.PI * 2,
        radius = 0.35 + leafNoise(i + 17, wide) * 0.45;
      const gap = c.createRadialGradient(0, 0, 0, 0, 0, 1);
      gap.addColorStop(0, 'rgba(0,0,0,.34)');
      gap.addColorStop(1, 'rgba(0,0,0,0)');
      c.save();
      c.translate(
        offsetX + Math.cos(angle) * reach * radius,
        offsetY + Math.sin(angle) * depth * radius
      );
      c.scale(7 + leafNoise(i + 3, wide) * 6, 3.4 + leafNoise(i + 5, wide) * 2.4);
      c.fillStyle = gap;
      c.beginPath();
      c.ellipse(0, 0, 1, 1, 0, 0, Math.PI * 2);
      c.fill();
      c.restore();
    }
    c.globalCompositeOperation = 'source-over';
  }
  // Contact: the collar sits in its own darker footing.
  const footing = c.createRadialGradient(0, 0, 0, 0, 0, 1);
  footing.addColorStop(0, 'rgba(16,40,32,.34)');
  footing.addColorStop(0.6, 'rgba(16,40,32,.16)');
  footing.addColorStop(1, 'rgba(16,40,32,0)');
  c.save();
  c.translate(2, 2);
  c.scale(Math.max(14, wide * 0.3), Math.max(6, wide * 0.13));
  c.fillStyle = footing;
  c.beginPath();
  c.ellipse(0, 0, 1, 1, 0, 0, Math.PI * 2);
  c.fill();
  c.restore();
  return { canvas, width, height, anchorX, anchorY };
}
