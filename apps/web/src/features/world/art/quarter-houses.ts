/**
 * The language quarter's houses (ADR-396), painted once on the renderer's cached sprites through
 * the house's own frame (`quarter-facade.ts`).
 *
 * A house is drawn in the culture its venue's look borrows: an ochre Italian house with green
 * shutters under terracotta, a half-timbered German one, a Victorian English shopfront under a
 * parapet and its slates, a whitewashed Spanish house with its tiles, its iron balcony and its
 * roof terrace, a Parisian stone front under a zinc mansard, a Chinese shophouse under glazed tiles
 * and flared eaves. The civic street keeps one house each: the station and its clock tower, the
 * post office, the clinic, the agency, the coworking loft. The venue chooses what its window shows
 * and the sign it hangs; the sign board carries its name, given by the renderer in the quarter's
 * language.
 */
import type { VenueId } from '@/types/language';
import { project } from '../geometry';
import { venueOfProp } from '../language-quarter';
import type { StorefrontLook, WorldProp } from '../types';
import { paintFestoon } from './festoon';
import { shade, type Painter } from './painter';
import {
  block,
  chimney,
  cornice,
  disc,
  face,
  flatRoof,
  frameOf,
  frontGableRoof,
  gableRoof,
  glazed,
  hipRoof,
  letters,
  lit,
  litSide,
  mansardRoof,
  onBlade,
  onFacade,
  onSide,
  quad,
  rect,
  shutters,
  type Ctx,
  type Frame,
  type Roof,
  type Vec,
} from './quarter-facade';
import {
  FLARE,
  FRENCH_STOREYS,
  frenchFloors,
  houseFestoon,
  overhangFoot,
  roofLine,
} from './quarter-roofs';

const IRON = '#2a2b2d';
const STONE = '#ddd3bf';
const GOLD = '#e2bf62';
const SLATE = '#5a6672';
const SERIF = 'Georgia, "Times New Roman", serif';
const SANS = 'system-ui, "Segoe UI", sans-serif';

type Pair = readonly [number, number];
type Recipe = (f: Frame, venue: VenueId, label?: string) => void;

/** The left edges of `count` bays of `width`, spread evenly along a facade of `length`. */
function bays(length: number, count: number, width: number, margin = 0.4): number[] {
  const step = (length - margin * 2) / count;
  return Array.from({ length: count }, (_, i) => margin + step * i + (step - width) / 2);
}

// --- What every street front shares. ----------------------------------------------------------

/** A box of flowers under a window, standing proud of the wall. */
function flowerBox(f: Frame, u: number, z: number, width: number, bloom = '#d8344a'): void {
  block(f, [u - 0.03, -0.2, z - 0.17], [width + 0.06, 0.2, 0.15], '#7b4a2c');
  onFacade(f, -0.205, c => {
    for (let x = u + 0.04; x < u + width; x += 0.1) disc(c, [x, z], 0.06, '#3f7a3a');
    for (let x = u + 0.08; x < u + width - 0.02; x += 0.15) disc(c, [x, z + 0.05], 0.045, bloom);
  });
}

/** A stone sill under a window. */
function sill(f: Frame, u: number, z: number, width: number, color = STONE): void {
  block(f, [u - 0.06, -0.1, z - 0.08], [width + 0.12, 0.12, 0.07], color);
}

/** Windows on the end wall the camera sees, one pair a floor, set back from the street. */
function sideWindows(f: Frame, floors: readonly number[], frame: string, size: Pair = [0.5, 0.72]) {
  const D = f.depth,
    along = D > 3 ? [D * 0.3, D * 0.68] : [D * 0.5];
  onSide(f, c => {
    for (const z of floors)
      for (const v of along)
        glazed(c, [v - size[0] / 2, z], size, { frame, panes: [2, 2], side: true });
  });
}

/** A striped canvas awning over the shop, its stripes running down to a scalloped valance. */
function awning(
  f: Frame,
  [from, to]: Pair,
  top: number,
  colors: readonly [string, string],
  reach = 0.58
): void {
  const drop = 0.42,
    low = top - drop,
    count = Math.max(3, Math.round((to - from) / 0.28)),
    width = (to - from) / count;
  for (let i = 0; i < count; i++) {
    const a = from + i * width,
      b = a + width,
      color = colors[i % 2];
    face(
      f,
      [
        [a, 0, top],
        [b, 0, top],
        [b, -reach, low],
        [a, -reach, low],
      ],
      [0, -drop, reach],
      color
    );
    quad(
      f,
      [
        [a, -reach, low],
        [b, -reach, low],
        [b, -reach, low - 0.12],
        [(a + b) / 2, -reach, low - 0.2],
        [a, -reach, low - 0.12],
      ],
      lit(shade(color, -6))
    );
  }
  quad(
    f,
    [
      [to, 0, top],
      [to, -reach, low],
      [to, -reach, low - 0.12],
    ],
    litSide(shade(colors[0], -20))
  );
}

/** A wall lantern on its bracket beside a door. */
function lantern(f: Frame, u: number, z: number): void {
  block(f, [u - 0.03, -0.26, z + 0.3], [0.06, 0.26, 0.04], IRON);
  block(f, [u - 0.09, -0.34, z], [0.18, 0.18, 0.3], IRON);
  onFacade(f, -0.345, c => rect(c, [u - 0.055, z + 0.05], [0.11, 0.19], '#f6d47c'));
}

/** A sign hung square to the wall from an iron bracket; `emblem` is drawn on its face. */
function bladeSign(
  f: Frame,
  u: number,
  z: number,
  [reach, height]: Pair,
  color: string,
  emblem?: (c: Ctx) => void
): void {
  block(f, [u - 0.03, -reach - 0.2, z + height + 0.02], [0.06, reach + 0.2, 0.05], IRON);
  onBlade(f, u, c => {
    c.fillStyle = litSide(shade(color, -30));
    c.fillRect(0.14, z - 0.02, reach + 0.04, height + 0.04);
    c.fillStyle = litSide(color);
    c.fillRect(0.16, z, reach, height);
    emblem?.(c);
  });
}

/** A wrought-iron railing on a plane in front of the facade. */
function railing(f: Frame, v: number, [from, to]: Pair, z: number, height = 0.42): void {
  onFacade(f, v, c => {
    c.fillStyle = lit(IRON);
    c.fillRect(from, z + height - 0.04, to - from, 0.04);
    c.fillRect(from, z + 0.04, to - from, 0.03);
    for (let x = from; x <= to + 0.001; x += 0.09) c.fillRect(x - 0.012, z, 0.024, height);
    c.lineWidth = 0.02;
    c.strokeStyle = lit(IRON);
    for (let x = from + 0.045; x < to; x += 0.18) {
      c.beginPath();
      c.ellipse(x, z + height * 0.55, 0.035, 0.07, 0, 0, Math.PI * 2);
      c.stroke();
    }
  });
}

/** A balcony: a stone slab on the wall and its iron railing. */
function balcony(f: Frame, [from, to]: Pair, z: number, reach = 0.36): void {
  block(f, [from - 0.08, -reach, z - 0.08], [to - from + 0.16, reach, 0.08], STONE);
  railing(f, -reach + 0.02, [from - 0.05, to + 0.05], z);
}

/** Brick courses: thin mortar joints across a stretch of wall. */
function brickwork(c: Ctx, [from, to]: Pair, [low, high]: Pair, brick: string): void {
  c.fillStyle = lit(shade(brick, -26));
  for (let y = low + 0.12, row = 0; y < high; y += 0.12, row++) {
    c.fillRect(from, y, to - from, 0.012);
    for (let x = from + (row % 2 ? 0.12 : 0); x < to; x += 0.24)
      c.fillRect(x, y - 0.12, 0.012, 0.12);
  }
}

/** A chalkboard on its easel by a door, the day's menu chalked on it. */
function chalkboard(f: Frame, u: number): void {
  block(f, [u, -0.5, 0], [0.04, 0.16, 0.86], '#6b4a30');
  block(f, [u + 0.42, -0.5, 0], [0.04, 0.16, 0.86], '#6b4a30');
  onFacade(f, -0.52, c => {
    rect(c, [u, 0.3], [0.46, 0.56], '#6b4a30');
    rect(c, [u + 0.04, 0.34], [0.38, 0.48], '#2c3330');
    for (const z of [0.72, 0.62, 0.52, 0.42])
      rect(c, [u + 0.08, z], [0.24 + (z % 0.2), 0.025], '#e9e6d6');
  });
}

/** Lettering of a sign board: one size for every board of the quarter, one family per culture. */
function boardLetters(family: string, color: string, weight = '700') {
  return { family, weight, size: 10, color };
}

// --- What each venue shows behind its glass. ---------------------------------------------------

type Display = (c: Ctx, at: Pair, size: Pair) => void;

function shelves(c: Ctx, [u, z]: Pair, [w, h]: Pair, rows: readonly number[]): void {
  for (const row of rows) rect(c, [u, z + h * row - 0.03], [w, 0.035], '#5d4330');
}

function rounds(
  c: Ctx,
  [u, z]: Pair,
  w: number,
  [step, rx, ry]: Vec,
  colors: readonly string[]
): void {
  for (let x = u + step / 2, i = 0; x < u + w - rx; x += step, i++) {
    c.fillStyle = lit(colors[i % colors.length]);
    c.beginPath();
    c.ellipse(x, z + ry, rx, ry, 0, 0, Math.PI * 2);
    c.fill();
  }
}

const loaves: Display = (c, [u, z], [w, h]) => {
  shelves(c, [u, z], [w, h], [0.22, 0.6]);
  for (const row of [0.22, 0.6])
    rounds(c, [u, z + h * row], w, [0.2, 0.085, 0.06], ['#c4843e', '#d9a15a', '#b5743a']);
};

const cups: Display = (c, [u, z], [w, h]) => {
  shelves(c, [u, z], [w, h], [0.3]);
  for (let x = u + 0.12; x < u + w - 0.1; x += 0.18)
    rect(c, [x, z + h * 0.3], [0.08, 0.08], '#f4efe4');
  rect(c, [u + w - 0.42, z + h * 0.3], [0.04, 0.22], '#c9c3b6');
  rounds(c, [u + w - 0.62, z + h * 0.3 + 0.22], 0.4, [0.4, 0.17, 0.07], ['#8a4b2b']);
};

const wine: Display = (c, [u, z], [w, h]) => {
  for (let x = u + 0.08; x < u + w - 0.05; x += 0.13) {
    rect(c, [x, z + h * 0.52], [0.065, 0.24], '#2c4a2e');
    rect(c, [x + 0.018, z + h * 0.52 + 0.24], [0.03, 0.08], '#2c4a2e');
  }
  // The café curtain: red and white checks across the lower half.
  for (let x = u, i = 0; x < u + w; x += 0.1, i++)
    for (let y = z, j = 0; y < z + h * 0.45; y += 0.1, j++)
      rect(c, [x, y], [0.1, 0.1], (i + j) % 2 ? '#f3ede2' : '#b8372f');
};

const hams: Display = (c, [u, z], [w, h]) => {
  rect(c, [u, z + h - 0.1], [w, 0.03], '#5d4330');
  for (let x = u + 0.15; x < u + w - 0.1; x += 0.24) {
    c.fillStyle = lit('#8a3b22');
    c.beginPath();
    c.moveTo(x - 0.04, z + h - 0.12);
    c.quadraticCurveTo(x + 0.13, z + h - 0.4, x, z + h - 0.6);
    c.quadraticCurveTo(x - 0.13, z + h - 0.4, x - 0.04, z + h - 0.12);
    c.fill();
  }
  rounds(c, [u, z + 0.12], w, [0.22, 0.08, 0.05], ['#6b7a2e', '#e9dfc8']);
};

const etched: Display = (c, [u, z], [w, h]) => {
  c.fillStyle = 'rgba(244,239,226,0.42)';
  c.fillRect(u, z, w, h * 0.55);
  rect(c, [u + w * 0.15, z + h * 0.3], [w * 0.7, 0.025], GOLD);
};

const books: Display = (c, [u, z], [w, h]) => {
  const spines = ['#8c2f39', '#2f5d8c', '#d9a441', '#3e6b45', '#6b4c8a', '#c9643b', '#e5dccb'];
  for (const row of [0.08, 0.42, 0.74]) {
    rect(c, [u, z + h * row - 0.03], [w, 0.03], '#5d4330');
    for (let x = u + 0.03, i = 0; x < u + w - 0.04; x += 0.065, i++)
      rect(c, [x, z + h * row], [0.05, 0.16 + (i % 3) * 0.025], spines[i % spines.length]);
  }
};

const dress: Display = (c, [u, z], [w, h]) => {
  for (const [x, color] of [
    [u + w * 0.3, '#c58aa0'],
    [u + w * 0.72, '#24324e'],
  ] as const) {
    c.fillStyle = lit(color);
    c.beginPath();
    c.moveTo(x - 0.08, z + h * 0.72);
    c.lineTo(x + 0.08, z + h * 0.72);
    c.lineTo(x + 0.17, z + h * 0.18);
    c.lineTo(x - 0.17, z + h * 0.18);
    c.closePath();
    c.fill();
    disc(c, [x, z + h * 0.82], 0.06, '#e8d3c0');
  }
};

const tea: Display = (c, [u, z], [w, h]) => {
  c.fillStyle = lit('#c99a3a');
  for (let x = u; x < u + w; x += 0.16) c.fillRect(x, z, 0.02, h);
  for (let y = z; y < z + h; y += 0.16) c.fillRect(u, y, w, 0.02);
  rounds(c, [u + w / 2 - 0.15, z + 0.2], 0.3, [0.3, 0.13, 0.1], ['#3b7a63']);
};

const bowls: Display = (c, [u, z], [w, h]) => {
  shelves(c, [u, z], [w, h], [0.25]);
  rounds(c, [u, z + h * 0.25], w, [0.22, 0.09, 0.05], ['#f4efe2', '#d8c8a8']);
  c.strokeStyle = 'rgba(255,255,255,0.55)';
  c.lineWidth = 0.025;
  for (let x = u + 0.2; x < u + w - 0.1; x += 0.3) {
    c.beginPath();
    c.moveTo(x, z + h * 0.42);
    c.bezierCurveTo(x - 0.08, z + h * 0.55, x + 0.08, z + h * 0.68, x, z + h * 0.82);
    c.stroke();
  }
};

const jars: Display = (c, [u, z], [w, h]) => {
  shelves(c, [u, z], [w, h], [0.15, 0.55]);
  for (const row of [0.15, 0.55])
    for (let x = u + 0.08, i = 0; x < u + w - 0.1; x += 0.17, i++)
      rect(c, [x, z + h * row], [0.1, 0.15], i % 2 ? '#f2f4f3' : '#cfe3d7');
};

const curtains: Display = (c, [u, z], [w, h]) => {
  c.fillStyle = 'rgba(246,212,124,0.35)';
  c.fillRect(u, z, w, h);
  rect(c, [u, z], [w * 0.22, h], '#a8322b');
  rect(c, [u + w * 0.78, z], [w * 0.22, h], '#a8322b');
};

const boards: Display = (c, [u, z], [w, h]) => {
  rect(c, [u + w * 0.12, z + h * 0.5], [w * 0.76, h * 0.3], '#1f2b29');
  for (let y = z + h * 0.55; y < z + h * 0.78; y += 0.08)
    rect(c, [u + w * 0.17, y], [w * 0.66, 0.03], '#e0c46c');
};

const parcels: Display = (c, [u, z], [w, h]) => {
  shelves(c, [u, z], [w, h], [0.2, 0.58]);
  for (const row of [0.2, 0.58])
    for (let x = u + 0.06, i = 0; x < u + w - 0.15; x += 0.22, i++)
      rect(c, [x, z + h * row], [0.16, 0.13 + (i % 3) * 0.02], '#c9a27a');
};

const blinds: Display = (c, [u, z], [w, h]) => {
  for (let y = z + h * 0.45; y < z + h; y += 0.06) rect(c, [u, y], [w, 0.035], '#eef2f1');
};

const posters: Display = (c, [u, z], [w, h]) => {
  for (let x = u + 0.08; x < u + w - 0.3; x += 0.36)
    for (const row of [0.2, 0.58]) {
      rect(c, [x, z + h * row], [0.28, 0.3], '#f6f1e6');
      c.fillStyle = lit('#b5532e');
      c.beginPath();
      c.moveTo(x + 0.05, z + h * row + 0.14);
      c.lineTo(x + 0.14, z + h * row + 0.25);
      c.lineTo(x + 0.23, z + h * row + 0.14);
      c.fill();
    }
};

const desks: Display = (c, [u, z], [w, h]) => {
  rect(c, [u, z + h * 0.28], [w, 0.04], '#c9ced2');
  for (let x = u + 0.15; x < u + w - 0.3; x += 0.55)
    rect(c, [x, z + h * 0.32], [0.3, 0.2], '#3b6e8f');
  rounds(c, [u + w - 0.35, z + h * 0.32 + 0.16], 0.3, [0.3, 0.12, 0.16], ['#4f8a4a']);
};

const DISPLAYS: Readonly<Partial<Record<VenueId, Display>>> = {
  bakery: loaves,
  cafe: cups,
  trattoria: wine,
  tapas: hams,
  pub: etched,
  bookshop: books,
  boutique: dress,
  teahouse: tea,
  noodles: bowls,
  pharmacy: jars,
  hotel: curtains,
  station: boards,
  post_office: parcels,
  clinic: blinds,
  agency: posters,
  coworking: desks,
};

function shopWindow(
  c: Ctx,
  venue: VenueId,
  [at, size]: readonly [Pair, Pair],
  frame: string,
  panes: Pair = [2, 1]
): void {
  glazed(c, at, size, { frame, panes }, inner => DISPLAYS[venue]?.(inner, at, size));
}

// --- Emblems on hanging signs. ----------------------------------------------------------------

function cupEmblem(z: number): (c: Ctx) => void {
  return c => {
    c.fillStyle = litSide('#f3ead6');
    c.fillRect(0.3, z + 0.1, 0.24, 0.2);
    c.fillRect(0.26, z + 0.08, 0.32, 0.03);
  };
}

function pretzelEmblem(z: number): (c: Ctx) => void {
  return c => {
    c.strokeStyle = litSide('#c98a3c');
    c.lineWidth = 0.07;
    c.beginPath();
    c.ellipse(0.36, z + 0.24, 0.17, 0.15, 0, 0, Math.PI * 2);
    c.moveTo(0.22, z + 0.15);
    c.lineTo(0.5, z + 0.33);
    c.moveTo(0.5, z + 0.15);
    c.lineTo(0.22, z + 0.33);
    c.stroke();
  };
}

function apothecaryEmblem(z: number): (c: Ctx) => void {
  return c => {
    c.fillStyle = litSide('#c8202c');
    c.fillRect(0.2, z + 0.04, 0.42, 0.42);
    c.strokeStyle = litSide('#ffffff');
    c.lineWidth = 0.06;
    c.beginPath();
    c.moveTo(0.27, z + 0.1);
    c.lineTo(0.41, z + 0.4);
    c.lineTo(0.55, z + 0.1);
    c.moveTo(0.32, z + 0.2);
    c.lineTo(0.5, z + 0.2);
    c.stroke();
  };
}

function crownEmblem(z: number): (c: Ctx) => void {
  return c => {
    c.fillStyle = litSide(GOLD);
    c.beginPath();
    c.moveTo(0.24, z + 0.18);
    c.lineTo(0.28, z + 0.38);
    c.lineTo(0.36, z + 0.28);
    c.lineTo(0.44, z + 0.42);
    c.lineTo(0.52, z + 0.28);
    c.lineTo(0.6, z + 0.38);
    c.lineTo(0.64, z + 0.18);
    c.closePath();
    c.fill();
  };
}

function crossEmblem(z: number, color: string): (c: Ctx) => void {
  return c => {
    c.fillStyle = litSide(color);
    c.fillRect(0.36, z + 0.08, 0.12, 0.36);
    c.fillRect(0.24, z + 0.2, 0.36, 0.12);
  };
}

// --- Italy: ochre walls, green shutters, a striped awning, terracotta on a low roof. -------------

const italianHouse: Recipe = (f, venue, label) => {
  const L = f.length,
    H = f.height,
    trattoria = venue === 'trattoria';
  const { eave: E, ridge, over } = roofLine('italian', f, venue);
  const wall = trattoria ? '#d4835a' : '#dea15c',
    green = '#2f5236';
  const door = L - 1.12,
    ups = bays(L, 2, 0.55);
  block(f, [0, 0, 0], [L, f.depth, E], wall);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.32], '#b7a285');
    rect(c, [0, 2.06], [L, 0.09], shade(wall, -24));
    if (trattoria) ivy(c, L);
    shopWindow(
      c,
      venue,
      [
        [0.4, 0.45],
        [door - 0.75, 1.1],
      ],
      green
    );
    glazed(c, [door, 0], [0.78, 1.56], { frame: green, glass: '#55736c', panes: [1, 3] });
    rect(c, [0.28, 1.66], [L - 0.56, 0.36], green);
    letters(c, label, [L / 2, 1.84], L - 0.9, boardLetters(SERIF, '#eccf7a', 'italic 700'));
    for (const u of ups) {
      shutters(c, [u, 2.36], [0.55, 0.74], '#3e6a44');
      glazed(c, [u, 2.36], [0.55, 0.74], { frame: '#efe6d2', panes: [2, 2] });
    }
  });
  sideWindows(f, [2.36], '#efe6d2');
  for (const u of ups) flowerBox(f, u, 2.36, 0.55, trattoria ? '#d8344a' : '#e7708f');
  gableRoof(f, {
    eave: E,
    ridge,
    color: trattoria ? '#ad5536' : '#c4683e',
    over,
    gable: wall,
  });
  chimney(f, [L * 0.2, f.depth / 2 - 0.2, ridge - 0.14], H - ridge - 0.12, shade(wall, -12));
  awning(f, [0.32, door - 0.22], 1.64, trattoria ? ['#9e2f2a', '#f1e7d4'] : ['#2f6b45', '#f1e7d4']);
  lantern(f, L - 0.2, 1.7);
  if (trattoria) return;
  bladeSign(f, 0.18, 2.4, [0.5, 0.42], green, cupEmblem(2.4));
  chalkboard(f, door - 0.62);
};

/** Ivy climbing the trattoria's corner. */
function ivy(c: Ctx, length: number): void {
  for (let i = 0; i < 46; i++) {
    const x = length - 0.12 - ((i * 37) % 23) / 60 - (i % 5) * 0.02,
      y = 0.3 + ((i * 53) % 97) / 33;
    disc(c, [x, y], 0.07 + (i % 3) * 0.015, i % 4 ? '#3f6e36' : '#55893f');
  }
}

// --- Germany: a half-timbered upper floor, geraniums, a guild sign; the bakery shows its gable. --

const germanHouse: Recipe = (f, venue, label) => {
  const L = f.length,
    bakery = venue === 'bakery';
  const line = roofLine('german', f, venue);
  const plaster = '#f2ebda',
    timber = '#5b3a23',
    G = 2.05,
    E = line.eave;
  const door = L - 1.05,
    ups = bays(L, 3, 0.5, 0.3);
  block(f, [0, 0, 0], [L, f.depth, E], plaster);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.36], '#c9b48d');
    shopWindow(
      c,
      venue,
      [
        [0.35, 0.5],
        [door - 0.7, 0.98],
      ],
      timber,
      [3, 2]
    );
    glazed(c, [door, 0], [0.75, 1.5], { frame: timber, glass: '#6d5340', panes: [1, 2] });
    rect(c, [0.3, 1.58], [L - 0.6, 0.36], '#4a2f1e');
    letters(c, label, [L / 2, 1.76], L - 0.8, boardLetters(SERIF, '#f3e3b8'));
    fachwerk(c, f, ups, [G, E], timber);
    for (const u of ups) glazed(c, [u, 2.36], [0.5, 0.66], { frame: '#f6f1e4', panes: [2, 2] });
  });
  sideWindows(f, [2.36], '#f6f1e4');
  block(f, [-0.04, -0.1, G - 0.06], [L + 0.08, 0.12, 0.12], timber);
  for (const u of ups) flowerBox(f, u, 2.36, 0.5);
  const roof = {
    eave: E,
    ridge: line.ridge,
    color: bakery ? '#8e3e2c' : '#7f3a2a',
    gable: plaster,
    over: line.over,
  };
  if (bakery) frontGableRoof(f, roof, c => gableTimber(c, f, [E, roof.ridge], timber));
  else gableRoof(f, roof);
  bladeSign(
    f,
    0.24,
    2.25,
    [0.6, 0.52],
    bakery ? '#efe2c2' : '#f4f2ee',
    bakery ? pretzelEmblem(2.25) : apothecaryEmblem(2.25)
  );
};

/** The upper floor's frame: posts at the corners and between windows, rails, braces. */
function fachwerk(
  c: Ctx,
  f: Frame,
  windows: readonly number[],
  [G, E]: Pair,
  timber: string
): void {
  const L = f.length;
  rect(c, [0, G], [L, 0.1], timber);
  rect(c, [0, 2.26], [L, 0.07], timber);
  rect(c, [0, 3.06], [L, 0.07], timber);
  rect(c, [0, E - 0.12], [L, 0.12], timber);
  const posts = [0.04, L - 0.14];
  for (let i = 1; i < windows.length; i++)
    posts.push((windows[i - 1] + 0.5 + windows[i]) / 2 - 0.05);
  for (const u of posts) rect(c, [u, G], [0.1, E - G], timber);
  c.strokeStyle = lit(timber);
  c.lineWidth = 0.07;
  c.beginPath();
  c.moveTo(0.1, G + 0.1);
  c.lineTo(windows[0] - 0.06, 2.26);
  c.moveTo(L - 0.1, G + 0.1);
  c.lineTo(windows[windows.length - 1] + 0.56, 2.26);
  c.moveTo(0.1, E - 0.12);
  c.lineTo(windows[0] - 0.06, 3.13);
  c.moveTo(L - 0.1, E - 0.12);
  c.lineTo(windows[windows.length - 1] + 0.56, 3.13);
  c.stroke();
}

/** The timbers of a gable: a collar, a king post, two braces, and the attic's small windows. */
function gableTimber(c: Ctx, f: Frame, [eave, ridge]: Pair, timber: string): void {
  const L = f.length,
    m = L / 2,
    collar = eave + (ridge - eave) * 0.45;
  rect(c, [0, collar], [L, 0.08], timber);
  rect(c, [m - 0.05, eave], [0.1, ridge - eave], timber);
  c.strokeStyle = lit(timber);
  c.lineWidth = 0.07;
  c.beginPath();
  c.moveTo(m - 0.05, eave + 0.05);
  c.lineTo(0.5, collar);
  c.moveTo(m + 0.05, eave + 0.05);
  c.lineTo(L - 0.5, collar);
  c.stroke();
  glazed(c, [m - 0.62, eave + 0.12], [0.4, 0.42], { frame: '#f6f1e4', panes: [2, 2] });
  glazed(c, [m + 0.22, eave + 0.12], [0.4, 0.42], { frame: '#f6f1e4', panes: [2, 2] });
}

// --- England: a painted shopfront and its fascia, sash windows, slates behind a parapet. --------

const englishHouse: Recipe = (f, venue, label) => {
  const L = f.length,
    H = f.height,
    pub = venue === 'pub';
  const front = pub ? '#5c1f24' : '#1e4a3c',
    upper = pub ? '#9a4b35' : '#e9e1cf',
    G = 2.15;
  const { eave: E, ridge, over, parapet } = roofLine('english', f, venue);
  const door = pub ? L / 2 - 0.38 : L - 1.05,
    ups = bays(L, pub ? 2 : 3, 0.5);
  block(f, [0, 0, 0], [L, f.depth, E], upper);
  block(f, [0, -0.08, 0], [L, 0.08, G], front);
  onFacade(f, -0.085, c => {
    rect(c, [0, 0], [L, 0.38], shade(front, -18));
    for (const u of [0.06, L - 0.24]) rect(c, [u, 0], [0.18, G - 0.36], shade(front, 14));
    rect(c, [0, G - 0.4], [L, 0.36], '#151515');
    letters(c, label, [L / 2, G - 0.22], L - 0.6, boardLetters(SERIF, GOLD));
    if (pub)
      for (const [a, b] of [
        [0.36, door - 0.12],
        [door + 0.88, L - 0.36],
      ] as const)
        shopWindow(
          c,
          venue,
          [
            [a, 0.45],
            [b - a, 1.2],
          ],
          '#e8dfc8',
          [3, 2]
        );
    glazed(c, [door, 0], [0.76, 1.64], { frame: '#e8dfc8', glass: '#36463f', panes: [1, 3] });
  });
  onFacade(f, -0.005, c => {
    if (pub) brickwork(c, [0, L], [G, E], upper);
    for (const u of ups) {
      rect(c, [u - 0.06, 3.28], [0.62, 0.1], STONE);
      glazed(c, [u, 2.42], [0.5, 0.82], { frame: '#f4f1e8', panes: [2, 2] });
    }
  });
  sideWindows(f, [0.6, 2.42], '#f4f1e8', [0.5, 0.82]);
  for (const u of ups) sill(f, u, 2.42, 0.5);
  gableRoof(f, { eave: E, ridge, color: SLATE, over, gable: upper });
  for (const u of [0.25, L - 0.67])
    chimney(
      f,
      [u, f.depth / 2 - 0.18, ridge - 0.15],
      H - ridge - 0.09,
      pub ? '#8a4330' : '#b9ae9a'
    );
  cornice(f, E, parapet, '#e3dccd');
  if (pub) {
    bladeSign(f, L - 0.28, 2.3, [0.62, 0.58], '#7a1f24', crownEmblem(2.3));
    for (const u of [0.25, L - 0.6]) hangingBasket(f, u, 2.2);
  } else bayWindow(f, venue, door);
};

/** A hanging basket of flowers on its bracket. */
function hangingBasket(f: Frame, u: number, z: number): void {
  block(f, [u - 0.02, -0.4, z + 0.32], [0.04, 0.4, 0.03], IRON);
  onFacade(f, -0.4, c => {
    disc(c, [u, z + 0.12], 0.2, '#3f7a3a');
    for (const [du, dz, color] of [
      [-0.1, 0.18, '#e7708f'],
      [0.08, 0.2, '#f2d45c'],
      [0, 0.04, '#d8344a'],
      [-0.12, 0.02, '#f4f0ff'],
      [0.12, 0.06, '#9b7fd1'],
    ] as const)
      disc(c, [u + du, z + dz], 0.05, color);
  });
}

/** The bookshop's bow window: a glazed box standing proud of the shopfront. */
function bayWindow(f: Frame, venue: VenueId, door: number): void {
  const from = 0.32,
    to = door - 0.2,
    reach = 0.32;
  block(f, [from, -reach - 0.08, 0], [to - from, reach, 0.42], '#163327');
  block(f, [from, -reach - 0.08, 0.42], [to - from, reach, 1.22], '#e8dfc8');
  onFacade(f, -reach - 0.085, c =>
    shopWindow(
      c,
      venue,
      [
        [from + 0.06, 0.48],
        [to - from - 0.12, 1.1],
      ],
      '#e8dfc8',
      [4, 2]
    )
  );
  block(f, [from - 0.05, -reach - 0.13, 1.64], [to - from + 0.1, reach + 0.1, 0.08], '#163327');
}

// --- Spain: whitewash, an ochre plinth, tiles round the door, an iron balcony, a roof terrace. --

const spanishHouse: Recipe = (f, venue, label) => {
  const { eave: E, ridge } = roofLine('spanish', f, venue);
  const L = f.length,
    wall = '#f6f1e6',
    clay = '#c76b3e';
  const door = L - 1.0,
    win: readonly [Pair, Pair] = [
      [0.45, 0.62],
      [door - 0.95, 1.0],
    ];
  block(f, [0, 0, 0], [L, f.depth, E], wall);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.38], '#d6a645');
    azulejos(c, [door - 0.16, door + 0.9], 1.95);
    rect(c, [door, 0], [0.74, 1.62], '#6b3a22');
    c.fillStyle = lit('#3c200f');
    for (let y = 0.2; y < 1.5; y += 0.26)
      for (let x = door + 0.12; x < door + 0.7; x += 0.2) c.fillRect(x, y, 0.04, 0.04);
    shopWindow(c, venue, win, '#5b3a24');
    // The board stands clear under the balcony's slab, which the camera sees reaching over it.
    rect(c, [0.32, 1.66], [door - 0.6, 0.36], '#f3f6fa');
    c.strokeStyle = lit('#2f63a6');
    c.lineWidth = 0.04;
    c.strokeRect(0.34, 1.68, door - 0.64, 0.32);
    letters(c, label, [0.32 + (door - 0.6) / 2, 1.84], door - 0.8, boardLetters(SERIF, '#2f63a6'));
    for (const u of bays(L, 2, 0.5)) {
      shutters(c, [u, 2.3], [0.5, 0.86], '#3f7a52');
      glazed(c, [u, 2.3], [0.5, 0.86], { frame: '#f4efe4', panes: [2, 3] });
    }
    for (const u of [0.18, L / 2, L - 0.18]) wallPot(c, u, 2.95);
  });
  onFacade(f, -0.1, c => {
    c.fillStyle = lit(IRON);
    const [[u, z], [w, h]] = win;
    for (let x = u + 0.08; x < u + w; x += 0.14) c.fillRect(x, z - 0.04, 0.025, h + 0.08);
    c.fillRect(u - 0.04, z + h * 0.5, w + 0.08, 0.025);
  });
  sideWindows(f, [2.3], '#f4efe4', [0.5, 0.8]);
  sill(f, win[0][0], win[0][1], win[1][0]);
  balcony(f, [0.3, L - 0.3], 2.3, 0.22);
  flatRoof(f, { eave: E, ridge, color: '#d2bfa2', cornice: wall }, () => {
    for (const [u, v] of [
      [0.7, 1.4],
      [L - 1.0, 2.6],
    ] as const) {
      block(f, [u, v, E], [0.3, 0.3, 0.28], clay);
      block(f, [u + 0.04, v + 0.04, E + 0.28], [0.22, 0.22, 0.2], '#3f7a3a');
    }
  });
  block(f, [L - 0.18, 0.1, ridge], [0.2, f.depth - 0.26, 0.05], clay);
  block(f, [-0.02, -0.06, ridge], [L + 0.04, 0.2, 0.05], clay);
};

/** Blue and white tiles framing a door. */
function azulejos(c: Ctx, [from, to]: Pair, top: number): void {
  const size = 0.16;
  for (let x = from, i = 0; x < to - 0.01; x += size, i++)
    for (let y = 0.38, j = 0; y < top; y += size, j++) {
      rect(c, [x, y], [size - 0.015, size - 0.015], (i + j) % 2 ? '#2f63a6' : '#eef3f8');
      if ((i + j) % 2 === 0) disc(c, [x + size / 2, y + size / 2], 0.03, '#2f63a6');
    }
}

/** A blue pot hung on the whitewash, geraniums spilling from it. */
function wallPot(c: Ctx, u: number, z: number): void {
  rect(c, [u - 0.08, z - 0.12], [0.16, 0.14], '#2f63a6');
  disc(c, [u, z + 0.06], 0.1, '#3f7a3a');
  disc(c, [u - 0.05, z + 0.08], 0.04, '#d8344a');
  disc(c, [u + 0.05, z + 0.02], 0.04, '#d8344a');
}

// --- France: dressed stone, tall windows on iron balconies, a zinc mansard with its dormers. ----

const frenchHouse: Recipe = (f, venue, label) => {
  const L = f.length,
    H = f.height,
    hotel = venue === 'hotel';
  const line = roofLine('french', f, venue);
  const stone = '#ece1c9',
    G = FRENCH_STOREYS.ground,
    storey = FRENCH_STOREYS.storey,
    floors = frenchFloors(venue);
  const E = line.eave,
    ups = bays(L, hotel ? 3 : 2, 0.5);
  block(f, [0, 0, 0], [L, f.depth, E], stone);
  onFacade(f, -0.005, c => {
    for (let y = 0.34; y < G; y += 0.3) rect(c, [0, y], [L, 0.02], shade(stone, -20));
    for (let floor = 1; floor <= floors; floor++)
      rect(c, [0, G + storey * (floor - 1) - 0.04], [L, 0.08], shade(stone, -14));
    if (hotel) hotelFront(c, f);
    else boutiqueFront(c, f, venue, label);
    for (let floor = 0; floor < floors; floor++)
      for (const u of ups)
        glazed(c, [u, G + 0.18 + storey * floor], [0.5, 1.02], { frame: '#f4efe4', panes: [2, 3] });
  });
  sideWindows(
    f,
    Array.from({ length: floors }, (_, floor) => G + 0.25 + storey * floor),
    '#f4efe4',
    [0.45, 0.85]
  );
  for (let floor = 0; floor < floors; floor++) {
    const z = G + 0.18 + storey * floor;
    if (hotel && floor === 0) balcony(f, [0.3, L - 0.3], z);
    else for (const u of ups) balcony(f, [u - 0.04, u + 0.54], z, 0.16);
  }
  if (hotel) {
    marquise(f, [L / 2 - 0.65, L / 2 + 0.65], G - 0.05);
    hotelPlate(f, G + 0.18, label);
  } else awning(f, [0.3, L - 0.3], 1.6, ['#24324e', '#efe4cd']);
  const ridge = line.ridge,
    brk = E + Math.min(0.82, (ridge - E) * 0.85);
  mansardRoof(f, { eave: E, brk, ridge, color: '#6e7c88' }, slope => {
    for (const u of bays(L, hotel ? 2 : 1, 0.46)) dormer(f, u, E + 0.12, slope);
  });
  chimney(f, [L - 1.1, f.depth / 2 - 0.25, H - 0.38], 0.18, '#d9ccb2');
};

function hotelFront(c: Ctx, f: Frame): void {
  const L = f.length;
  glazed(c, [L / 2 - 0.42, 0], [0.84, 1.66], {
    frame: '#3d2b22',
    glass: '#5d6d68',
    panes: [2, 3],
    arch: true,
  });
  for (const u of [0.42, L - 1.12])
    glazed(c, [u, 0.45], [0.7, 1.22], { frame: '#f4efe4', panes: [2, 3], arch: true }, inner =>
      curtains(inner, [u, 0.45], [0.7, 1.22])
    );
}

/**
 * The hotel's name on an enamel plate fixed to its balcony's railing, `z` the balcony's floor: on
 * the wall, the balcony and the marquise would hide it from the street.
 */
function hotelPlate(f: Frame, z: number, label?: string): void {
  const L = f.length;
  onFacade(f, -0.37, c => {
    rect(c, [L / 2 - 1.05, z + 0.05], [2.1, 0.32], '#24324e');
    c.strokeStyle = lit(GOLD);
    c.lineWidth = 0.03;
    c.strokeRect(L / 2 - 1.02, z + 0.08, 2.04, 0.26);
    letters(c, label, [L / 2, z + 0.21], 1.9, boardLetters(SERIF, GOLD));
  });
}

function boutiqueFront(c: Ctx, f: Frame, venue: VenueId, label?: string): void {
  const L = f.length,
    navy = '#26324f';
  rect(c, [0.18, 0], [L - 0.36, 2.02], navy);
  rect(c, [0.18, 1.64], [L - 0.36, 0.36], '#1a2338');
  letters(c, label, [L / 2, 1.82], L - 0.8, boardLetters(SERIF, GOLD, '600'));
  const door = L / 2 - 0.36;
  for (const [a, b] of [
    [0.36, door - 0.14],
    [door + 0.86, L - 0.36],
  ] as const)
    shopWindow(
      c,
      venue,
      [
        [a, 0.32],
        [b - a, 1.12],
      ],
      '#c9a560',
      [1, 1]
    );
  glazed(c, [door, 0], [0.72, 1.52], { frame: '#c9a560', glass: '#3e4a64', panes: [1, 2] });
}

/** A glass-and-iron canopy over the hotel's door. */
function marquise(f: Frame, [from, to]: Pair, z: number): void {
  for (const u of [from + 0.06, to - 0.06])
    block(f, [u - 0.02, -0.66, z - 0.32], [0.04, 0.66, 0.04], IRON);
  face(
    f,
    [
      [from, 0, z],
      [to, 0, z],
      [to, -0.7, z - 0.2],
      [from, -0.7, z - 0.2],
    ],
    [0, -0.2, 0.7],
    '#a9c5cf'
  );
  quad(
    f,
    [
      [from, -0.7, z - 0.2],
      [to, -0.7, z - 0.2],
      [to, -0.7, z - 0.27],
      [from, -0.7, z - 0.27],
    ],
    lit(IRON)
  );
}

/** A dormer standing on a mansard's street slope: its window, its cheeks, its little roof. */
function dormer(f: Frame, u: number, z: number, slope: (z: number) => number): void {
  const w = 0.46,
    h = 0.58,
    v = slope(z) - 0.02;
  block(f, [u, v, z], [w, 0.36, h], '#e5d9c0');
  onFacade(f, v - 0.005, c =>
    glazed(c, [u + 0.08, z + 0.06], [w - 0.16, h - 0.16], { frame: '#f4efe4', panes: [2, 2] })
  );
  face(
    f,
    [
      [u - 0.04, v - 0.04, z + h],
      [u + w + 0.04, v - 0.04, z + h],
      [u + w / 2, v - 0.04, z + h + 0.24],
    ],
    [0, -1, 0],
    '#e5d9c0'
  );
  face(
    f,
    [
      [u + w + 0.06, v - 0.06, z + h - 0.02],
      [u + w + 0.06, v + 0.4, z + h - 0.02],
      [u + w / 2, v + 0.4, z + h + 0.26],
      [u + w / 2, v - 0.06, z + h + 0.26],
    ],
    [0.26, 0, w / 2],
    '#6e7c88'
  );
}

// --- China: lacquered posts, lattice windows, lanterns, glazed tiles and flared eaves. ---------

const chineseHouse: Recipe = (f, venue, label) => {
  const L = f.length,
    teahouse = venue === 'teahouse';
  const line = roofLine('chinese', f, venue);
  const lacquer = '#9e231c',
    wall = teahouse ? '#efe4cf' : '#ece3d4',
    G = 2.05,
    E = line.eave,
    tiles = teahouse ? '#2f6b55' : '#55606b';
  block(f, [0, 0, 0], [L, f.depth, E], wall);
  const door = L / 2 - 0.4;
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.3], '#7a6a5a');
    rect(c, [0.1, 0.3], [L - 0.2, G - 0.3], '#4a2418');
    for (const [a, b] of [
      [0.32, door - 0.16],
      [door + 0.96, L - 0.32],
    ] as const)
      shopWindow(
        c,
        venue,
        [
          [a, 0.5],
          [b - a, 0.98],
        ],
        '#c99a3a',
        [1, 1]
      );
    rect(c, [door, 0.3], [0.8, 1.4], lacquer);
    for (let y = 0.5; y < 1.6; y += 0.22)
      for (const x of [door + 0.2, door + 0.6]) disc(c, [x, y], 0.025, GOLD);
    for (const u of bays(L, 2, 0.6))
      glazed(c, [u, 2.62], [0.6, 0.56], { frame: lacquer, panes: [3, 2] });
    if (!teahouse) banners(c, L);
  });
  sideWindows(f, [2.62], lacquer, [0.5, 0.56]);
  for (const u of [0.04, L - 0.2]) block(f, [u, -0.12, 0], [0.16, 0.12, E - 0.05], lacquer);
  eaveCanopy(f, G + 0.18, tiles);
  // The name board hangs from the canopy's front edge, over the door: on the wall, the canopy
  // would hide it from the street.
  onFacade(f, -CANOPY_REACH - 0.02, c => {
    const top = G + 0.18 - CANOPY_FASCIA;
    rect(c, [door - 0.32, top - 0.36], [1.44, 0.36], '#1b1512');
    c.strokeStyle = lit(GOLD);
    c.lineWidth = 0.035;
    c.strokeRect(door - 0.28, top - 0.33, 1.36, 0.3);
    letters(c, label, [door + 0.4, top - 0.18], 1.26, boardLetters(SERIF, GOLD));
  });
  const roof = { eave: E, ridge: line.ridge, color: tiles, over: line.over };
  hipRoof(f, roof);
  flaredEaves(f, roof);
  ridgeCrest(f, roof, teahouse ? GOLD : '#b8372f');
  for (const u of [0.55, L - 0.55]) paperLantern(f, u, E - 0.62);
};

/** Cloth banners hung down the noodle bar's upper floor. */
function banners(c: Ctx, length: number): void {
  for (const [u, color] of [
    [0.12, '#b8372f'],
    [length - 0.42, '#d6a645'],
  ] as const) {
    rect(c, [u, 2.2], [0.3, 0.95], color);
    for (let y = 2.35; y < 3.05; y += 0.18) rect(c, [u + 0.09, y], [0.12, 0.08], '#f5ead0');
  }
}

/** A narrow tiled roof over the shopfront, its two ends kicked up. */
/** How far a Chinese house's canopy reaches over the street, and its fascia's depth. */
const CANOPY_REACH = 0.55;
const CANOPY_FASCIA = 0.07;

function eaveCanopy(f: Frame, z: number, tiles: string): void {
  const L = f.length;
  face(
    f,
    [
      [-0.05, 0, z + 0.3],
      [L + 0.05, 0, z + 0.3],
      [L + 0.05, -CANOPY_REACH, z],
      [-0.05, -CANOPY_REACH, z],
    ],
    [0, -0.3, CANOPY_REACH],
    tiles
  );
  quad(
    f,
    [
      [-0.05, -CANOPY_REACH, z],
      [L + 0.05, -CANOPY_REACH, z],
      [L + 0.05, -CANOPY_REACH, z - CANOPY_FASCIA],
      [-0.05, -CANOPY_REACH, z - CANOPY_FASCIA],
    ],
    lit(shade(tiles, -30))
  );
  for (const u of [-0.05, L + 0.05])
    quad(
      f,
      [
        [u, -CANOPY_REACH, z],
        [u + (u < 0 ? 0.3 : -0.3), -CANOPY_REACH, z],
        [u, -CANOPY_REACH - 0.07, z + 0.22],
      ],
      lit(shade(tiles, 10))
    );
}

/**
 * The swept lip of a Chinese roof: the eave flares out and up along the street and the visible
 * end, highest at the corners, where the tiles curl into horns.
 */
function flaredEaves(f: Frame, r: Roof & { over: number }): void {
  const L = f.length,
    D = f.depth,
    o = r.over,
    e = overhangFoot(r.eave, r.ridge - r.eave, D / 2, o),
    { reach, lift, horn } = FLARE;
  const end = L + o,
    out = reach;
  face(
    f,
    [
      [end, D + o, e],
      [end, -o, e],
      [end + out, -o - reach, e + horn],
      [end + out, D + o + reach * 0.4, e + lift],
    ],
    [lift, 0, reach],
    r.color
  );
  face(
    f,
    [
      [-o, -o, e],
      [L + o, -o, e],
      [L + o + reach, -o - reach, e + horn],
      [L / 2, -o - reach, e + lift],
      [-o - reach, -o - reach, e + horn],
    ],
    [0, -lift, reach],
    shade(r.color, 6)
  );
  quad(
    f,
    [
      [-o - reach, -o - reach, e + horn],
      [L / 2, -o - reach, e + lift],
      [L + o + reach, -o - reach, e + horn],
      [L + o + reach, -o - reach, e + horn - 0.06],
      [L / 2, -o - reach, e + lift - 0.06],
      [-o - reach, -o - reach, e + horn - 0.06],
    ],
    lit(shade(r.color, -34))
  );
}

/** The crest along a hipped ridge and its two curled ends. */
function ridgeCrest(f: Frame, r: Roof, color: string): void {
  const L = f.length,
    m = f.depth / 2,
    a = Math.min(m, L / 2);
  block(f, [a, m - 0.06, r.ridge - 0.04], [L - 2 * a, 0.12, 0.1], color);
  for (const [u, toward] of [
    [a, -1],
    [L - a, 1],
  ] as const)
    face(
      f,
      [
        [u, m, r.ridge + 0.06],
        [u + toward * 0.05, m, r.ridge + 0.06],
        [u + toward * 0.22, m, r.ridge + 0.34],
      ],
      [0, -1, 0],
      color
    );
}

/** A red paper lantern hung under the eave, its gold caps and its tassel. */
function paperLantern(f: Frame, u: number, z: number): void {
  block(f, [u - 0.01, -0.42, z + 0.3], [0.02, 0.02, 0.3], IRON);
  onFacade(f, -0.42, c => {
    c.fillStyle = lit('#d23a2a');
    c.beginPath();
    c.ellipse(u, z + 0.15, 0.17, 0.14, 0, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = 'rgba(255,214,140,0.35)';
    c.beginPath();
    c.ellipse(u - 0.04, z + 0.18, 0.07, 0.07, 0, 0, Math.PI * 2);
    c.fill();
    rect(c, [u - 0.07, z + 0.27], [0.14, 0.04], GOLD);
    rect(c, [u - 0.07, z - 0.01], [0.14, 0.04], GOLD);
    rect(c, [u - 0.012, z - 0.16], [0.024, 0.15], '#e8b34a');
  });
}

// --- The civic street: the station, the post office, the clinic, the agency, the loft. ---------

const station: Recipe = (f, venue, label) => {
  const L = f.length,
    H = f.height,
    stone = '#e4d8c0',
    brick = '#a9563c',
    line = roofLine('civic', f, venue),
    E = line.eave,
    m = L / 2;
  block(f, [0, 0, 0], [L, f.depth, E], stone);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.36], '#b8ab93');
    for (let y = 0.36, i = 0; y < E - 0.2; y += 0.28, i++)
      for (const u of [0, L - 0.26]) rect(c, [u + (i % 2 ? 0.06 : 0), y], [0.2, 0.22], brick);
    glazed(c, [m - 0.8, 0], [1.6, 2.55], { frame: '#3d4a4f', panes: [3, 4], arch: true }, inner =>
      DISPLAYS[venue]?.(inner, [m - 0.8, 0], [1.6, 2.55])
    );
    for (const u of [0.45, L - 1.15])
      glazed(c, [u, 0.6], [0.7, 1.95], { frame: '#3d4a4f', panes: [2, 4], arch: true });
    rect(c, [0.35, 2.82], [L - 0.7, 0.4], '#2e3c41');
    letters(c, label, [m, 3.02], L - 1.0, {
      family: SANS,
      weight: '700',
      size: 12,
      color: '#f1e3b6',
    });
  });
  onSide(f, c => {
    for (const v of [1.0, 2.6])
      glazed(c, [v, 0.6], [0.7, 1.95], { frame: '#3d4a4f', panes: [2, 4], arch: true, side: true });
  });
  block(f, [-0.06, -0.12, E - 0.16], [L + 0.12, 0.16, 0.16], '#cfc2a8');
  gableRoof(f, { eave: E, ridge: line.ridge, color: SLATE, over: line.over, gable: stone });
  clockTower(f, [m - 0.55, 0.3], [E + 0.15, H]);
};

/** The station's tower: a stone shaft above the roof, its clock, a slate pyramid and a finial. */
function clockTower(f: Frame, [u, v]: Pair, [base, top]: Pair): void {
  const w = 1.1,
    roofBase = top - 0.95;
  block(f, [u, v, base], [w, w, roofBase - base], '#e8dcc4');
  onFacade(f, v - 0.005, c => {
    disc(c, [u + w / 2, roofBase - 0.55], 0.4, '#3d4a4f');
    disc(c, [u + w / 2, roofBase - 0.55], 0.33, '#f6f1e4');
    c.strokeStyle = lit('#222222');
    c.lineWidth = 0.04;
    c.beginPath();
    c.moveTo(u + w / 2, roofBase - 0.55);
    c.lineTo(u + w / 2, roofBase - 0.3);
    c.moveTo(u + w / 2, roofBase - 0.55);
    c.lineTo(u + w / 2 + 0.18, roofBase - 0.62);
    c.stroke();
    rect(c, [u + 0.25, base + 0.25], [w - 0.5, 0.5], '#3d4a4f');
  });
  block(f, [u - 0.06, v - 0.06, roofBase - 0.1], [w + 0.12, w + 0.12, 0.1], '#cfc2a8');
  const apex: Vec = [u + w / 2, v + w / 2, top - 0.12];
  face(
    f,
    [[u - 0.06, v - 0.06, roofBase], [u + w + 0.06, v - 0.06, roofBase], apex],
    [0, -0.83, 0.6],
    SLATE
  );
  face(
    f,
    [[u + w + 0.06, v - 0.06, roofBase], [u + w + 0.06, v + w + 0.06, roofBase], apex],
    [0.83, 0, 0.6],
    SLATE
  );
  block(f, [apex[0] - 0.02, apex[1] - 0.02, apex[2] - 0.04], [0.04, 0.04, 0.16], GOLD);
}

const postOffice: Recipe = (f, venue, label) => {
  const L = f.length,
    H = f.height,
    stone = '#e9e0cc',
    line = roofLine('civic', f, venue),
    E = line.eave,
    m = L / 2;
  block(f, [0, 0, 0], [L, f.depth, E], stone);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.36], '#bdb29c');
    for (const u of [0.1, L - 0.3]) rect(c, [u, 0.36], [0.2, E - 0.5], shade(stone, -10));
    glazed(c, [m - 0.45, 0], [0.9, 1.9], {
      frame: '#2c4a63',
      glass: '#4f6670',
      panes: [2, 3],
      arch: true,
    });
    for (const u of [0.48, L - 1.18])
      shopWindow(
        c,
        venue,
        [
          [u, 0.55],
          [0.7, 1.2],
        ],
        '#2c4a63',
        [2, 2]
      );
    rect(c, [0.35, 2.02], [L - 0.7, 0.36], '#2c4a63');
    letters(c, label, [m, 2.2], L - 0.9, boardLetters(SANS, '#f2c230'));
    for (const u of bays(L, 3, 0.46)) {
      glazed(c, [u, 2.62], [0.46, 0.78], { frame: '#f4efe4', panes: [2, 2] });
      c.fillStyle = lit(shade(stone, -16));
      c.beginPath();
      c.moveTo(u - 0.06, 3.46);
      c.lineTo(u + 0.52, 3.46);
      c.lineTo(u + 0.23, 3.6);
      c.closePath();
      c.fill();
    }
  });
  sideWindows(f, [0.6, 2.62], '#f4efe4', [0.46, 0.78]);
  flatRoof(f, { eave: E, ridge: line.ridge, color: '#8a8d8c', cornice: '#ddd3bf' });
  face(
    f,
    [
      [m - 1, -0.06, E + 0.34],
      [m + 1, -0.06, E + 0.34],
      [m, -0.06, E + 0.92],
    ],
    [0, -1, 0],
    '#ddd3bf'
  );
  onFacade(f, -0.07, c => {
    disc(c, [m, E + 0.55], 0.17, '#f2c230');
    rect(c, [m - 0.1, E + 0.52], [0.2, 0.05], '#2b2b2b');
  });
  block(f, [L - 0.68, -0.42, 0], [0.34, 0.3, 0.92], '#f2c230');
  onFacade(f, -0.425, c => rect(c, [L - 0.62, 0.7], [0.22, 0.04], '#2b2b2b'));
  block(f, [0.36, -0.1, E + 0.34], [0.04, 0.04, H - E - 0.4], '#cfd4d6');
  onBlade(f, 0.38, c => {
    c.fillStyle = litSide('#2c4a63');
    c.fillRect(0.04, H - 0.5, 0.4, 0.24);
  });
};

const clinic: Recipe = (f, venue, label) => {
  const L = f.length,
    white = '#f2f4f3',
    teal = '#1f8f86',
    line = roofLine('civic', f, venue),
    E = line.eave;
  block(f, [0, 0, 0], [L, f.depth, E], white);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 0.3], '#9aa6a8');
    glazed(
      c,
      [0.35, 0.3],
      [L - 0.7, 1.55],
      { frame: '#cfd8da', glass: '#86a8b0', panes: [4, 1] },
      inner => DISPLAYS[venue]?.(inner, [0.35, 0.3], [L - 0.7, 1.55])
    );
    rect(c, [0, 2.15], [L, 0.06], teal);
    glazed(c, [0.3, 2.45], [L - 0.6, 0.78], { frame: '#cfd8da', glass: '#86a8b0', panes: [5, 1] });
    // The name board stands clear under the cornice's lip, which the camera sees reaching over it.
    rect(c, [0.3, 3.24], [L - 0.6, 0.31], teal);
    letters(c, label, [L / 2, 3.395], L - 0.8, boardLetters(SANS, '#ffffff'));
  });
  sideWindows(f, [2.45], '#cfd8da', [0.9, 0.78]);
  block(f, [0.2, -0.8, 1.98], [L - 0.4, 0.8, 0.1], '#d8dfe0');
  flatRoof(f, { eave: E, ridge: line.ridge, color: '#9aa1a3', cornice: '#e6eaea' }, () =>
    block(f, [L * 0.55, f.depth * 0.5, E], [0.8, 0.6, 0.45], '#b9c1c3')
  );
  bladeSign(f, L - 0.25, 2.4, [0.6, 0.52], '#ffffff', crossEmblem(2.4, teal));
};

const agency: Recipe = (f, venue, label) => {
  const L = f.length,
    render = '#e2d8c6',
    frame = '#3c4247',
    line = roofLine('civic', f, venue),
    E = line.eave;
  block(f, [0, 0, 0], [L, f.depth, E], render);
  onFacade(f, -0.005, c => {
    rect(c, [0, 0], [L, 2.1], frame);
    shopWindow(
      c,
      venue,
      [
        [0.3, 0.3],
        [L - 1.45, 1.42],
      ],
      '#5a6268',
      [2, 1]
    );
    glazed(c, [L - 1.0, 0.05], [0.72, 1.62], { frame: '#5a6268', glass: '#7f9aa3', panes: [1, 1] });
    glazed(c, [0.4, 2.45], [L - 0.8, 0.95], { frame: '#f4efe4', panes: [3, 2] });
  });
  sideWindows(f, [2.5], '#f4efe4');
  block(f, [0.25, -0.22, 1.8], [L - 0.5, 0.22, 0.38], '#f7f4ee');
  onFacade(f, -0.225, c =>
    letters(c, label, [L / 2, 1.99], L - 0.75, boardLetters(SANS, '#3c4247'))
  );
  balcony(f, [0.35, L - 0.35], 2.42, 0.3);
  flatRoof(f, { eave: E, ridge: line.ridge, color: '#8f9294', cornice: '#d6ccba' });
};

const coworking: Recipe = (f, venue, label) => {
  const L = f.length,
    brick = '#a3523a',
    steel = '#262a2e',
    line = roofLine('civic', f, venue),
    E = line.eave;
  block(f, [0, 0, 0], [L, f.depth, E], brick);
  onFacade(f, -0.005, c => {
    brickwork(c, [0, L], [0, E], brick);
    shopWindow(
      c,
      venue,
      [
        [0.3, 0.3],
        [L - 1.45, 1.6],
      ],
      steel,
      [4, 3]
    );
    glazed(c, [L - 1.0, 0], [0.75, 1.9], { frame: steel, glass: '#55707a', panes: [2, 4] });
    rect(c, [0.25, 2.04], [L - 0.5, 0.36], '#1b1d20');
    letters(c, label, [L / 2, 2.22], L - 0.7, boardLetters(SANS, '#7fe3d1', '800'));
    glazed(c, [0.3, 2.6], [L - 0.6, 1.15], { frame: steel, panes: [6, 3] });
  });
  onSide(f, c => {
    for (const [v, z] of [
      [0.5, 0.4],
      [0.5, 2.5],
    ] as const)
      glazed(c, [v, z], [f.depth - 1, 1.1], { frame: steel, panes: [6, 2], side: true });
  });
  sawtooth(f, E, line.ridge);
};

/** Two north lights on the loft's roof: glazed faces to the street, slopes running back. */
function sawtooth(f: Frame, eave: number, top: number): void {
  const L = f.length,
    D = f.depth,
    tooth = D / 2,
    rise = top - eave - 0.05;
  for (const v of [tooth, 0]) {
    face(
      f,
      [
        [0, v, eave + rise],
        [L, v, eave + rise],
        [L, v + tooth, eave],
        [0, v + tooth, eave],
      ],
      [0, rise, tooth],
      '#7a7f83'
    );
    face(
      f,
      [
        [L, v, eave],
        [L, v + tooth, eave],
        [L, v, eave + rise],
      ],
      [1, 0, 0],
      '#8a4733'
    );
    face(
      f,
      [
        [0, v, eave],
        [L, v, eave],
        [L, v, eave + rise],
        [0, v, eave + rise],
      ],
      [0, -1, 0],
      '#5f7f8a'
    );
    onFacade(f, v - 0.005, c => {
      c.fillStyle = lit('#262a2e');
      for (let x = 0.3; x < L; x += 0.5) c.fillRect(x, eave, 0.04, rise);
      c.fillRect(0, eave + rise - 0.06, L, 0.06);
    });
  }
}

const CIVIC: Readonly<Partial<Record<VenueId, Recipe>>> = {
  station,
  post_office: postOffice,
  clinic,
  agency,
  coworking,
};

const civicHouse: Recipe = (f, venue, label) => (CIVIC[venue] ?? clinic)(f, venue, label);

const HOUSES: Readonly<Record<StorefrontLook, Recipe>> = {
  civic: civicHouse,
  italian: italianHouse,
  german: germanHouse,
  english: englishHouse,
  spanish: spanishHouse,
  french: frenchHouse,
  chinese: chineseHouse,
};

/**
 * A house of the quarter, in the look its venue's culture lends it, and the string of lights hung
 * along its roof's street edge (`quarter-roofs.ts`), lit unless its owner switched them off.
 */
export function paintQuarterHouse(p: Painter, o: WorldProp, label?: string): void {
  const venue = venueOfProp(o);
  if (!venue) return;
  HOUSES[o.look ?? 'civic'](frameOf(p, o), venue, label);
  const festoon = houseFestoon(o);
  if (festoon)
    paintFestoon(
      p.ctx,
      at => project({ x: at.x, y: at.y }, at.z),
      festoon,
      p.decor.light !== false
    );
}
