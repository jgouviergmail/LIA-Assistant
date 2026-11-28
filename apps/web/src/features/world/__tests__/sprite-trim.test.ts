import { afterEach, describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import type { Sprite } from '../art/painter';
import { paintsInside, trimSprite } from '../art/sprite-trim';

afterEach(() => vi.restoreAllMocks());

type Box = [left: number, top: number, right: number, bottom: number];

/**
 * A frame of the given size whose listed boxes are painted. jsdom rasterizes
 * nothing: the frame answers its pixels, every other canvas records what is drawn.
 */
function frame(width: number, height: number, painted: Box[]) {
  const data = new Uint8ClampedArray(width * height * 4);
  for (const [left, top, right, bottom] of painted)
    for (let y = top; y <= bottom; y++)
      for (let x = left; x <= right; x++) data[(y * width + x) * 4 + 3] = 255;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const copied = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (
    this: HTMLCanvasElement
  ) {
    return this === canvas
      ? canvasContext({ getImageData: () => ({ data, width, height, colorSpace: 'srgb' }) })
      : canvasContext({ drawImage: copied });
  });
  return { canvas, copied };
}

/** A sprite allocated at 1.5 canvas pixels per scene pixel, as the renderer paints its props. */
function allocated(canvas: HTMLCanvasElement): Sprite {
  return {
    canvas,
    anchorX: 100,
    anchorY: 120,
    width: canvas.width / 1.5,
    height: canvas.height / 1.5,
  };
}

describe('a kept sprite holds what it paints', () => {
  it('crops to the painted box and its margin, and frees the frame', () => {
    const { canvas, copied } = frame(300, 240, [[120, 90, 179, 149]]);
    const trimmed = trimSprite(allocated(canvas));
    expect(trimmed.canvas).not.toBe(canvas);
    expect([trimmed.canvas.width, trimmed.canvas.height]).toEqual([64, 64]);
    expect(copied).toHaveBeenCalledWith(canvas, -118, -88);
    expect([canvas.width, canvas.height]).toEqual([0, 0]);
  });

  it('draws every pixel where the full frame drew it', () => {
    const { canvas } = frame(300, 240, [
      [120, 90, 130, 100],
      [170, 140, 179, 149],
    ]);
    const before = allocated(canvas);
    const trimmed = trimSprite(before);
    // Same scale on both axes: a scene pixel still spans 1.5 canvas pixels.
    expect(trimmed.canvas.width / trimmed.width).toBeCloseTo(1.5);
    expect(trimmed.canvas.height / trimmed.height).toBeCloseTo(1.5);
    // A canvas pixel of the crop sits at the scene offset it had in the frame.
    for (const [x, y] of [
      [0, 0],
      [17, 40],
      [63, 63],
    ]) {
      expect(x / 1.5 - trimmed.anchorX).toBeCloseTo((118 + x) / 1.5 - before.anchorX);
      expect(y / 1.5 - trimmed.anchorY).toBeCloseTo((88 + y) / 1.5 - before.anchorY);
    }
  });

  it('stops its margin at the edge of the frame', () => {
    const { canvas, copied } = frame(300, 240, [[0, 0, 40, 30]]);
    const trimmed = trimSprite(allocated(canvas));
    expect(copied).toHaveBeenCalledWith(canvas, -0, -0);
    expect([trimmed.canvas.width, trimmed.canvas.height]).toEqual([43, 33]);
    expect([trimmed.anchorX, trimmed.anchorY]).toEqual([100, 120]);
  });

  it.each<[string, Box[]]>([
    ['nothing is painted', []],
    ['the frame is already tight', [[4, 4, 295, 235]]],
  ])('returns the sprite as it came when %s', (_case, painted) => {
    const { canvas, copied } = frame(300, 240, painted);
    const sprite = allocated(canvas);
    expect(trimSprite(sprite)).toBe(sprite);
    expect(copied).not.toHaveBeenCalled();
    expect([canvas.width, canvas.height]).toEqual([300, 240]);
  });

  it('returns the sprite as it came when its surface cannot be read back', () => {
    const canvas = document.createElement('canvas');
    canvas.width = 300;
    canvas.height = 240;
    // The recording fixture refuses every readback, as a tainted surface would.
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(canvasContext({}));
    const sprite = allocated(canvas);
    expect(trimSprite(sprite)).toBe(sprite);
    expect(canvas.width).toBe(300);
  });

  it('returns the sprite as it came when the readback is not the frame', () => {
    const canvas = document.createElement('canvas');
    canvas.width = 300;
    canvas.height = 240;
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      canvasContext({
        getImageData: () => ({
          data: new Uint8ClampedArray(4).fill(255),
          width: 1,
          height: 1,
          colorSpace: 'srgb',
        }),
      })
    );
    const sprite = allocated(canvas);
    expect(trimSprite(sprite)).toBe(sprite);
  });
});

describe('what a kept sprite paints, column by column', () => {
  it('records the first and last painted rows of every column it keeps', () => {
    const { canvas } = frame(300, 240, [
      [120, 90, 130, 100],
      [170, 140, 179, 149],
    ]);
    const trimmed = trimSprite(allocated(canvas));
    const cover = trimmed.cover;
    if (!cover) throw new Error('a trimmed sprite knows what it paints');
    expect(cover.top).toHaveLength(trimmed.canvas.width);
    // The crop starts at (118, 88): column 2 is frame column 120, row 2 frame row 90.
    expect([cover.top[2], cover.bottom[2]]).toEqual([2, 12]);
    expect([cover.top[60], cover.bottom[60]]).toEqual([52, 61]);
    // A column between the two boxes paints nothing.
    expect([cover.top[30], cover.bottom[30]]).toEqual([-1, -1]);
  });

  it('keeps the cover of a sprite it does not crop', () => {
    const { canvas } = frame(300, 240, [[4, 4, 295, 235]]);
    const sprite = allocated(canvas);
    const kept = trimSprite(sprite);
    expect(kept).toBe(sprite);
    expect([kept.cover?.top[4], kept.cover?.bottom[4], kept.cover?.top[3]]).toEqual([4, 235, -1]);
  });

  it('tells whether a sprite paints anything inside a rectangle of the scene', () => {
    const { canvas } = frame(300, 240, [[120, 90, 179, 149]]);
    const trimmed = trimSprite(allocated(canvas));
    // Drawn at the scene origin: its first canvas pixel is at minus its anchor, 1.5 to a pixel.
    const at = { x: 0, y: 0 };
    const pixel = (x: number, y: number) => ({
      x: x / 1.5 - 100,
      y: y / 1.5 - 120,
    });
    const inside = pixel(150, 120);
    expect(paintsInside(trimmed, at, { ...inside, width: 2, height: 2 })).toBe(true);
    const above = pixel(150, 40);
    expect(paintsInside(trimmed, at, { ...above, width: 10, height: 20 })).toBe(false);
    const beside = pixel(200, 120);
    expect(paintsInside(trimmed, at, { ...beside, width: 10, height: 10 })).toBe(false);
    // Unknown art always counts as reaching: a sprite with no cover hides what it may.
    expect(paintsInside(allocated(canvas), at, { ...above, width: 10, height: 20 })).toBe(true);
  });
});
