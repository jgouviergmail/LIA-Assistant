import { afterEach, describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import layout from '../../../../public/world/bip/v2/layout.json';
import { LIA_CUTOUTS, cutPieces, liaGait, piecesBytes, type Bearing } from '../art/lia-cutout';
import { LiaAtlas } from '../art/lia-atlas';
import { LIA_SINK, liaStance } from '../art/lia-stance';
import { WORLD } from '../definition';
import { compilePoseSlots } from '../pose-slots';
import { createSimulation } from '../simulation';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

type XY = readonly [number, number];
function inside([x, y]: XY, polygon: readonly XY[]): boolean {
  let within = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i],
      [xj, yj] = polygon[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) within = !within;
  }
  return within;
}
const STANDING: Bearing = { stride: null, seated: 0, lying: 0, time: 0, still: false };

describe("the cut of LIA's four views", () => {
  it('has one cutout per atlas view, drawn inside its frame', () => {
    expect(LIA_CUTOUTS).toHaveLength(layout.frames.length);
    LIA_CUTOUTS.forEach((cutout, view) => {
      const frame = layout.frames[view];
      for (const limb of [...cutout.legs, ...cutout.arms]) {
        expect(limb.polygon.length).toBeGreaterThanOrEqual(6);
        for (const [x, y] of limb.polygon) {
          expect(x, `view ${view}`).toBeGreaterThanOrEqual(0);
          expect(x, `view ${view}`).toBeLessThanOrEqual(frame.width);
          expect(y, `view ${view}`).toBeGreaterThanOrEqual(0);
          expect(y, `view ${view}`).toBeLessThanOrEqual(frame.height);
        }
      }
      expect(Math.hypot(...cutout.ahead)).toBeCloseTo(1, 2);
    });
  });

  it('gives every pixel to one limb at most: outlines share edges, they never overlap', () => {
    LIA_CUTOUTS.forEach((cutout, view) => {
      const limbs = [...cutout.legs, ...cutout.arms];
      const frame = layout.frames[view];
      let shared = 0;
      for (let y = 1.5; y < frame.height; y += 3)
        for (let x = 1.5; x < frame.width; x += 3)
          if (limbs.filter(limb => inside([x, y], limb.polygon)).length > 1) shared++;
      expect(shared, `view ${view}`).toBe(0);
    });
  });

  it('walks each view towards the screen direction its picture faces', () => {
    // Facing 0 walks down the screen to the right, 1 to the left; 2 and 3 walk away.
    expect(LIA_CUTOUTS.map(cutout => cutout.ahead.map(Math.sign))).toEqual([
      [1, 1],
      [-1, 1],
      [-1, -1],
      [1, -1],
    ]);
  });

  it('cuts five pieces from a view, and none where no canvas can be had', () => {
    const image = document.createElement('canvas');
    expect(cutPieces(image, layout.frames[0], LIA_CUTOUTS[0])).toBeNull();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => canvasContext({}));
    const pieces = cutPieces(image, layout.frames[0], LIA_CUTOUTS[0]);
    if (!pieces) throw new Error('No pieces were cut');
    expect([pieces.body.x, pieces.body.y]).toEqual([0, 0]);
    expect(pieces.body.canvas.width).toBe(layout.frames[0].width);
    for (const piece of [...pieces.legs, ...pieces.arms]) {
      // A limb is a small part of the picture, kept where it was in the frame.
      expect(piece.canvas.width).toBeLessThan(layout.frames[0].width / 2);
      expect(piece.x).toBeGreaterThan(0);
      expect(piece.y).toBeGreaterThan(layout.frames[0].height / 2);
    }
    expect(piecesBytes(pieces)).toBeGreaterThan(layout.frames[0].width * 4);
  });
});

describe("LIA's gait", () => {
  it('stands exactly as painted when nothing may move', () => {
    for (let view = 0; view < 4; view++) {
      const gait = liaGait(view, { ...STANDING, still: true });
      for (const value of [...gait.legs.flatMap(leg => [leg.x, leg.y, leg.lift]), ...gait.arms])
        expect(value).toBeCloseTo(0, 9);
      expect(gait.rise).toBe(0);
      expect(gait.roll).toBe(0);
    }
  });

  it('steps one foot forward and up while the other pushes back on the ground', () => {
    for (let view = 0; view < 4; view++) {
      const [ax, ay] = LIA_CUTOUTS[view].ahead;
      // A quarter of the way through the stride: the first leg is fully forward.
      const gait = liaGait(view, { ...STANDING, stride: 2, still: true });
      const [forward, back] = gait.legs;
      // Along the floor: a foot's place without its lift.
      const along = (leg: { x: number; y: number; lift: number }) =>
        leg.x * ax + (leg.y + leg.lift) * ay;
      expect(along(forward)).toBeGreaterThan(8);
      expect(along(back)).toBeLessThan(-8);
      // The foot behind stays on the floor; the one in front is lifted off it.
      expect(back.lift).toBe(0);
      expect(back.x * ay - back.y * ax).toBeCloseTo(0, 5);
      expect(forward.lift).toBeGreaterThan(5);
      // Each arm swings against the leg of its side, and the body rises on the step.
      expect(Math.sign(gait.arms[0])).toBe(-Math.sign(gait.arms[1]));
      expect(gait.rise).toBeGreaterThan(0);
      const other = liaGait(view, { ...STANDING, stride: 6, still: true });
      expect(along(other.legs[1])).toBeCloseTo(along(forward), 5);
      expect(other.arms[0]).toBeCloseTo(-gait.arms[0], 5);
    }
  });

  it('comes back to the same pose every stride, whatever the frame rate', () => {
    const at = (stride: number) => liaGait(0, { ...STANDING, stride, still: true });
    expect(at(1.3)).toEqual(at(1.3));
    expect(at(9.3).legs[0].x).toBeCloseTo(at(1.3).legs[0].x, 5);
    expect(at(9.3).arms[1]).toBeCloseTo(at(1.3).arms[1], 5);
    // Half a stride on, the two legs have exchanged their places.
    expect(at(5.3).legs[1].x).toBeCloseTo(at(1.3).legs[0].x, 5);
    expect(at(5.3).legs[1].y).toBeCloseTo(at(1.3).legs[0].y, 5);
  });

  it('folds the legs under the body when seated, and lets a foot dangle', () => {
    const seated = liaGait(1, { ...STANDING, stride: 2, seated: 1, still: true });
    for (const leg of seated.legs) expect(leg.y).toBeLessThan(-25);
    // Seated, a stride no longer moves the legs or lifts the body.
    expect(seated.legs[0]).toEqual(seated.legs[1]);
    expect(seated.rise).toBe(0);
    const first = liaGait(1, { ...STANDING, seated: 1, time: 0.9 }),
      later = liaGait(1, { ...STANDING, seated: 1, time: 1.8 });
    expect(first.legs[0].x).not.toBeCloseTo(later.legs[0].x, 3);
    expect(first.legs[0].x - first.legs[1].x).not.toBeCloseTo(0, 3);
  });
});

describe('LIA settles into a pose', () => {
  function atlas() {
    const image = new Image();
    Object.defineProperties(image, {
      naturalWidth: { value: layout.width },
      naturalHeight: { value: layout.height },
    });
    vi.stubGlobal('Image', function () {
      return image;
    });
    // jsdom draws no path: the face only needs the constructor to exist.
    vi.stubGlobal(
      'Path2D',
      class {
        constructor(_path?: string) {}
      }
    );
    const made = new LiaAtlas();
    image.onload?.(new Event('load'));
    return made;
  }
  /** Where a draw put the body: the first translation of the frame. */
  function drawn(
    made: LiaAtlas,
    ...args: Parameters<LiaAtlas['draw']> extends [unknown, ...infer R] ? R : never
  ) {
    const translate = vi.fn<(x: number, y: number) => void>();
    expect(made.draw(canvasContext({ translate }), ...args)).toBe(true);
    const [x, y] = translate.mock.calls[0];
    return { x, y };
  }

  it('eases from where it stood to its seat, with a hop, and is there after a moment', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => canvasContext({}));
    const made = atlas();
    const sim = createSimulation(WORLD, 1);
    const seat = compilePoseSlots(WORLD).find(slot => slot.kind === 'sit' && slot.facing === 1);
    if (!seat) throw new Error('No front-facing seat is authored');
    const actor = { ...sim.bip, pose: null, walking: false };
    const stood = { x: 400, y: 300 },
      seatAt = { x: 430, y: 290 };
    // Standing, the picture is set down onto its floor point.
    const up = { x: stood.x, y: stood.y + LIA_SINK };
    expect(drawn(made, stood, actor, 10, false)).toEqual(up);
    const seated = { ...actor, pose: seat };
    const stance = liaStance(seat, seat.facing);
    const rest = { x: seatAt.x + stance.x, y: seatAt.y + stance.y };
    // The instant the pose changes, the body is still where it stood.
    expect(drawn(made, seatAt, seated, 10.001, false).x).toBeCloseTo(up.x, 0);
    const midway = drawn(made, seatAt, seated, 10.21, false);
    expect(midway.x).toBeGreaterThan(up.x);
    expect(midway.x).toBeLessThan(rest.x);
    // Half-way it is off the straight line between the two: it hops.
    expect(midway.y).toBeLessThan((up.y + rest.y) / 2 - 3);
    const after = drawn(made, seatAt, seated, 10.6, false);
    expect(after.x).toBeCloseTo(rest.x, 5);
    expect(after.y).toBeCloseTo(rest.y, 5);
    made.destroy();
  });

  it('takes its pose at once under reduced motion, and when it was moved far away', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => canvasContext({}));
    const sim = createSimulation(WORLD, 1);
    const seat = compilePoseSlots(WORLD).find(slot => slot.kind === 'sit' && slot.facing === 1);
    if (!seat) throw new Error('No front-facing seat is authored');
    const stance = liaStance(seat, seat.facing);
    const actor = { ...sim.bip, pose: null, walking: false };
    const still = atlas();
    still.draw(canvasContext({}), { x: 400, y: 300 }, actor, 10, true);
    expect(drawn(still, { x: 430, y: 290 }, { ...actor, pose: seat }, 10.001, true)).toEqual({
      x: 430 + stance.x,
      y: 290 + stance.y,
    });
    still.destroy();
    const moved = atlas();
    moved.draw(canvasContext({}), { x: 400, y: 300 }, actor, 10, false);
    const far = drawn(moved, { x: 900, y: 700 }, { ...actor, pose: seat }, 10.001, false);
    expect(far.x).toBeCloseTo(900 + stance.x, 5);
    expect(far.y).toBeCloseTo(700 + stance.y, 5);
    moved.destroy();
  });
});
