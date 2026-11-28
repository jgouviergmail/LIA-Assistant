/**
 * LIA's body, cut out of its four painted views so that it can move.
 *
 * The atlas holds one still picture per direction. Sliding a still across the floor
 * is a glide, not a walk, so each view is cut once into five pieces (two legs, two
 * arms, the head and trunk) that a small gait then moves: feet that step and lift,
 * arms that swing against them, a body that rises on each step, legs that fold when
 * LIA sits. The pictures are untouched: at rest the pieces rebuild the still exactly.
 *
 * Everything here is in the pixels of one atlas frame; the atlas scales the lot.
 */

type XY = readonly [x: number, y: number];
export interface Limb {
  /** Where the limb is hinged to the body. */
  pivot: XY;
  /** For a leg: where its sole meets the floor. */
  sole?: XY;
  /** Its outline in the still. Outlines share their edges and never overlap. */
  polygon: readonly XY[];
}
export interface Cutout {
  /** The far leg, then the near one: painted in that order. */
  legs: readonly [Limb, Limb];
  /** The arm behind the trunk, then the one in front of it. Each swings against the leg of its index. */
  arms: readonly [Limb, Limb];
  /** The trunk as an ellipse (centre, radii): what an arm's outline takes of it stays with the body. */
  trunk: readonly [cx: number, cy: number, rx: number, ry: number];
  /** The screen direction this view walks towards, as a unit vector. */
  ahead: XY;
}

const DOWN_RIGHT: XY = [0.894, 0.447];
const DOWN_LEFT: XY = [-0.894, 0.447];
const UP_LEFT: XY = [-0.894, -0.447];
const UP_RIGHT: XY = [0.894, -0.447];

/** One cutout per atlas view, in the order of the atlas frames. */
export const LIA_CUTOUTS: readonly Cutout[] = [
  {
    ahead: DOWN_RIGHT,
    trunk: [204, 322, 78, 53],
    legs: [
      {
        pivot: [250, 366],
        sole: [255, 436],
        polygon: [
          [190, 373],
          [263, 350],
          [274, 348],
          [304, 392],
          [312, 416],
          [302, 444],
          [210, 444],
          [199, 430],
          [198, 395],
        ],
      },
      {
        pivot: [150, 372],
        sole: [148, 458],
        polygon: [
          [137, 362],
          [190, 373],
          [198, 395],
          [199, 467],
          [96, 467],
          [86, 440],
          [93, 425],
          [100, 410],
          [110, 388],
        ],
      },
    ],
    arms: [
      {
        pivot: [298, 290],
        polygon: [
          [280, 270],
          [300, 266],
          [318, 284],
          [354, 316],
          [360, 346],
          [338, 368],
          [300, 362],
          [282, 340],
        ],
      },
      {
        pivot: [108, 312],
        polygon: [
          [74, 290],
          [138, 292],
          [140, 333],
          [137, 362],
          [110, 388],
          [104, 402],
          [56, 406],
          [40, 382],
          [44, 330],
          [60, 308],
        ],
      },
    ],
  },
  {
    ahead: DOWN_LEFT,
    trunk: [174, 326, 78, 52],
    legs: [
      {
        pivot: [130, 362],
        sole: [128, 434],
        polygon: [
          [104, 348],
          [120, 362],
          [187, 375],
          [182, 400],
          [180, 425],
          [170, 440],
          [170, 444],
          [74, 444],
          [66, 412],
          [78, 380],
        ],
      },
      {
        pivot: [230, 376],
        sole: [228, 460],
        polygon: [
          [187, 375],
          [240, 365],
          [250, 352],
          [262, 392],
          [272, 410],
          [284, 440],
          [280, 468],
          [174, 468],
          [170, 440],
          [180, 425],
          [182, 400],
        ],
      },
    ],
    arms: [
      {
        pivot: [84, 290],
        polygon: [
          [64, 268],
          [98, 266],
          [100, 345],
          [74, 370],
          [30, 368],
          [14, 340],
          [22, 304],
          [46, 284],
        ],
      },
      {
        pivot: [272, 318],
        polygon: [
          [244, 300],
          [292, 296],
          [306, 310],
          [334, 358],
          [338, 392],
          [316, 416],
          [272, 410],
          [262, 392],
          [250, 352],
          [246, 344],
        ],
      },
    ],
  },
  {
    ahead: UP_LEFT,
    trunk: [210, 322, 82, 53],
    legs: [
      {
        pivot: [250, 366],
        sole: [254, 441],
        polygon: [
          [213, 373],
          [273, 355],
          [282, 352],
          [304, 400],
          [312, 420],
          [304, 450],
          [204, 450],
          [200, 430],
          [200, 390],
        ],
      },
      {
        pivot: [150, 370],
        sole: [146, 460],
        polygon: [
          [137, 360],
          [213, 373],
          [200, 390],
          [200, 430],
          [204, 468],
          [88, 468],
          [84, 424],
          [100, 398],
          [126, 362],
        ],
      },
    ],
    arms: [
      {
        pivot: [300, 290],
        polygon: [
          [284, 266],
          [308, 260],
          [326, 284],
          [356, 322],
          [360, 346],
          [338, 368],
          [300, 362],
          [288, 340],
        ],
      },
      {
        pivot: [110, 312],
        polygon: [
          [80, 290],
          [136, 288],
          [142, 322],
          [133, 340],
          [126, 362],
          [100, 398],
          [84, 408],
          [38, 406],
          [22, 374],
          [30, 340],
          [58, 312],
        ],
      },
    ],
  },
  {
    ahead: UP_RIGHT,
    trunk: [177, 324, 78, 55],
    legs: [
      {
        pivot: [132, 364],
        sole: [132, 441],
        polygon: [
          [102, 345],
          [120, 363],
          [190, 378],
          [188, 395],
          [186, 428],
          [180, 450],
          [82, 450],
          [76, 414],
          [86, 372],
        ],
      },
      {
        pivot: [240, 372],
        sole: [240, 462],
        polygon: [
          [190, 378],
          [253, 365],
          [262, 372],
          [288, 400],
          [302, 436],
          [296, 471],
          [184, 471],
          [180, 450],
          [186, 428],
          [188, 395],
        ],
      },
    ],
    arms: [
      {
        pivot: [88, 290],
        polygon: [
          [66, 264],
          [100, 262],
          [104, 300],
          [102, 345],
          [78, 370],
          [36, 368],
          [22, 340],
          [30, 304],
          [50, 284],
        ],
      },
      {
        pivot: [282, 312],
        polygon: [
          [252, 294],
          [300, 286],
          [318, 302],
          [354, 348],
          [364, 384],
          [340, 412],
          [300, 408],
          [280, 392],
          [262, 360],
          [252, 336],
        ],
      },
    ],
  },
];

// ── The pieces ─────────────────────────────────────────────────────────────

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}
/** One piece of the picture, and where its top-left corner sits in the frame. */
export interface Piece {
  canvas: HTMLCanvasElement;
  x: number;
  y: number;
}
export interface Pieces {
  body: Piece;
  legs: [Piece, Piece];
  arms: [Piece, Piece];
}
/** A limb is cut a hair wide, so that no seam shows where it meets the body at rest. */
const WIDE = 1;

function outline(c: CanvasRenderingContext2D, polygon: readonly XY[]): void {
  c.beginPath();
  polygon.forEach(([x, y], index) => (index ? c.lineTo(x, y) : c.moveTo(x, y)));
  c.closePath();
}
function surface(width: number, height: number) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.ceil(width));
  canvas.height = Math.max(1, Math.ceil(height));
  const c = canvas.getContext('2d');
  return c ? { canvas, c } : null;
}
function cutLimb(image: CanvasImageSource, frame: Rect, limb: Limb): Piece | null {
  const xs = limb.polygon.map(point => point[0]),
    ys = limb.polygon.map(point => point[1]);
  const x = Math.max(0, Math.floor(Math.min(...xs) - WIDE)),
    y = Math.max(0, Math.floor(Math.min(...ys) - WIDE));
  const right = Math.min(frame.width, Math.max(...xs) + WIDE),
    bottom = Math.min(frame.height, Math.max(...ys) + WIDE);
  const made = surface(right - x, bottom - y);
  if (!made) return null;
  const { canvas, c } = made;
  c.translate(-x, -y);
  outline(c, limb.polygon);
  c.lineJoin = 'round';
  c.lineWidth = WIDE * 2;
  c.fill();
  c.stroke();
  // Keep the picture only where the widened outline was drawn.
  c.globalCompositeOperation = 'source-in';
  c.drawImage(image, frame.x, frame.y, frame.width, frame.height, 0, 0, frame.width, frame.height);
  return { canvas, x, y };
}
function cutBody(image: CanvasImageSource, frame: Rect, cutout: Cutout): Piece | null {
  const made = surface(frame.width, frame.height);
  if (!made) return null;
  const { canvas, c } = made;
  const still = () =>
    c.drawImage(
      image,
      frame.x,
      frame.y,
      frame.width,
      frame.height,
      0,
      0,
      frame.width,
      frame.height
    );
  still();
  const [cx, cy, rx, ry] = cutout.trunk;
  c.globalCompositeOperation = 'destination-out';
  for (const limb of [...cutout.legs, ...cutout.arms]) {
    outline(c, limb.polygon);
    c.fill();
  }
  // Where an arm's outline crosses the trunk, the trunk keeps its pixels: the arm
  // then turns about a shoulder that stays on the body, and leaves no hole in it.
  c.globalCompositeOperation = 'source-over';
  for (const arm of cutout.arms) {
    c.save();
    outline(c, arm.polygon);
    c.clip();
    c.beginPath();
    c.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
    c.clip();
    still();
    c.restore();
  }
  return { canvas, x: 0, y: 0 };
}
/** Cut one view into its pieces; null where a canvas cannot be had, and the still is drawn whole. */
export function cutPieces(image: CanvasImageSource, frame: Rect, cutout: Cutout): Pieces | null {
  const body = cutBody(image, frame, cutout);
  const limbs = [...cutout.legs, ...cutout.arms].map(limb => cutLimb(image, frame, limb));
  if (!body || limbs.some(piece => !piece)) {
    for (const piece of [body, ...limbs]) if (piece) piece.canvas.width = piece.canvas.height = 0;
    return null;
  }
  const [far, near, behind, front] = limbs as Piece[];
  return { body, legs: [far, near], arms: [behind, front] };
}
export function piecesBytes(pieces: Pieces): number {
  return [pieces.body, ...pieces.legs, ...pieces.arms].reduce(
    (sum, piece) => sum + piece.canvas.width * piece.canvas.height * 4,
    0
  );
}
export function freePieces(pieces: Pieces): void {
  for (const piece of [pieces.body, ...pieces.legs, ...pieces.arms])
    piece.canvas.width = piece.canvas.height = 0;
}

// ── The gait ───────────────────────────────────────────────────────────────

export interface Step {
  x: number;
  y: number;
  /** How far the foot is above the floor; `y` already includes it. */
  lift: number;
}
/** How the body holds itself at an instant, in frame pixels and radians. */
export interface Gait {
  /** Where each foot is, away from its place in the still, and how far off the floor. */
  legs: [Step, Step];
  /** How far each arm has turned about its shoulder. */
  arms: [number, number];
  /** How high the head and trunk have risen. */
  rise: number;
  /** How far the head and trunk lean to the side. */
  roll: number;
}
/** What the body is doing: how far along its stride, how seated, how asleep. */
export interface Bearing {
  /** The actor's walking phase, or null when it stands still. */
  stride: number | null;
  /** 0 standing, 1 seated: the legs fold up under the body. */
  seated: number;
  /** 0 up, 1 lying down: everything lets go. */
  lying: number;
  /** Scene time, for what moves on its own: a breath, a swinging foot. */
  time: number;
  /** Under reduced motion the body holds its pose and nothing sways. */
  still: boolean;
}

/** A step, in frame pixels: how far a foot travels, how high it lifts. */
const STEP = 17;
export const LIFT = 14;
/** The swing of an arm against its leg, and the body's rise and lean on each step. */
const SWING = 0.27;
const RISE = 5;
const LEAN = 0.022;
/** Seated, the feet come up under the body and a little forward; they dangle. */
const FOLD = 38;
const REACH = 9;
const DANGLE = 5;

/**
 * The pose of the limbs for one view at one instant. Pure: the same inputs give the
 * same pose, so a stride is the same on every screen and under every frame rate.
 */
export function liaGait(view: number, bearing: Bearing): Gait {
  const [ax, ay] = (LIA_CUTOUTS[view] ?? LIA_CUTOUTS[1]).ahead;
  const turn = ax > 0 ? -1 : 1;
  const up = 1 - Math.max(bearing.seated, bearing.lying);
  const beat = bearing.stride === null ? 0 : Math.sin((bearing.stride * Math.PI) / 4) * up;
  const idle = bearing.still ? 0 : Math.sin(bearing.time * 1.4);
  const leg = (side: 1 | -1, index: number) => {
    const along = beat * side;
    const dangle = bearing.still
      ? 0
      : Math.sin(bearing.time * 1.7 + index * Math.PI) * DANGLE * bearing.seated;
    const reach = along * STEP + bearing.seated * REACH + dangle;
    const lift = Math.max(0, along) ** 2 * LIFT + bearing.seated * FOLD + bearing.lying * 8;
    return { x: ax * reach, y: ay * reach - lift, lift };
  };
  const arm = (side: 1 | -1) =>
    turn * (-beat * side * SWING + bearing.seated * 0.1 + bearing.lying * 0.12) +
    idle * 0.035 * up * side;
  return {
    legs: [leg(1, 0), leg(-1, 1)],
    arms: [arm(1), arm(-1)],
    rise: beat * beat * RISE + idle * 1.5 * up,
    roll: beat * LEAN,
  };
}
