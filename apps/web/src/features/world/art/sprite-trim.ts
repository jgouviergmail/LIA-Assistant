import type { Point, Rect } from '../types';
import type { Sprite, SpriteCover } from './painter';

/**
 * Transparent pixels kept around the painted box. Filtering a scaled sprite reads
 * the neighbours of its edge: with this margin it reads transparency there, as it
 * did on the full frame.
 */
const MARGIN = 2;
/** Below this share of saved pixels a copy is not worth making. */
const WORTHWHILE = 0.1;

interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/** The source frame and its measured coverage, without any retained image pixels. */
export interface SpriteLayout {
  readonly sourceWidth: number;
  readonly sourceHeight: number;
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
  readonly cover: SpriteCover;
}

/**
 * The smallest box holding every pixel that is not fully transparent, and the first and last
 * painted rows of every column, in one pass; null when nothing is painted.
 */
function paintedBox(
  data: Uint8ClampedArray,
  width: number,
  height: number
): { box: Box; cover: SpriteCover } | null {
  const box: Box = { left: width, top: height, right: -1, bottom: -1 };
  const top = new Int16Array(width).fill(-1),
    bottom = new Int16Array(width).fill(-1);
  for (let y = 0; y < height; y++) {
    const row = y * width * 4 + 3;
    for (let x = 0; x < width; x++) {
      if (!data[row + x * 4]) continue;
      if (x < box.left) box.left = x;
      if (x > box.right) box.right = x;
      if (y < box.top) box.top = y;
      box.bottom = y;
      if (top[x] < 0) top[x] = y;
      bottom[x] = y;
    }
  }
  return box.right < 0 ? null : { box, cover: { top, bottom } };
}

/** A cover seen from a crop of its sprite: the crop's columns, rows counted from its top. */
function cropCover(cover: SpriteCover, x: number, y: number, width: number): SpriteCover {
  const shift = (row: number) => (row < 0 ? -1 : row - y);
  return {
    top: cover.top.slice(x, x + width).map(shift),
    bottom: cover.bottom.slice(x, x + width).map(shift),
  };
}

/** Null when the requested pixels cannot be read back. */
function readPixels(
  canvas: HTMLCanvasElement,
  width: number,
  height: number
): Uint8ClampedArray | null {
  if (!width || !height) return null;
  try {
    const data = canvas.getContext('2d')?.getImageData(0, 0, width, height)?.data;
    return data?.length === width * height * 4 ? data : null;
  } catch {
    // Trimming is an economy, never a need: an unreadable surface draws the same untrimmed.
    return null;
  }
}

function measureLayout(source: HTMLCanvasElement): SpriteLayout | undefined {
  const { width, height } = source;
  const pixels = readPixels(source, width, height);
  const painted = pixels && paintedBox(pixels, width, height);
  if (!painted) return;
  const { box, cover } = painted;
  const x = Math.max(0, box.left - MARGIN),
    y = Math.max(0, box.top - MARGIN),
    w = Math.min(width, box.right + 1 + MARGIN) - x,
    h = Math.min(height, box.bottom + 1 + MARGIN) - y;
  if (w * h > width * height * (1 - WORTHWHILE))
    return { sourceWidth: width, sourceHeight: height, x: 0, y: 0, width, height, cover };
  return {
    sourceWidth: width,
    sourceHeight: height,
    x,
    y,
    width: w,
    height: h,
    cover: cropCover(cover, x, y, w),
  };
}

function reusableLayout(
  source: HTMLCanvasElement,
  layout: SpriteLayout | undefined,
  replay: 'readback' | 'known-paint'
): SpriteLayout | undefined {
  if (!layout || layout.sourceWidth !== source.width || layout.sourceHeight !== source.height)
    return;
  if (replay === 'known-paint') {
    const context = source.getContext('2d');
    return context && !context.isContextLost?.() ? layout : undefined;
  }
  // The read preserves the rasterization boundary of a fresh trim. Omitting it changed
  // antialiased pixels for some paints, even with an identical crop and coverage.
  return readPixels(source, 1, 1) ? layout : undefined;
}

function applyLayout(sprite: Sprite, layout: SpriteLayout): Sprite | undefined {
  const { canvas: source } = sprite;
  const { sourceWidth, sourceHeight, x, y, width, height, cover } = layout;
  if (width === sourceWidth && height === sourceHeight) {
    sprite.cover = cover;
    return sprite;
  }
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const target = canvas.getContext('2d');
  if (!target) {
    canvas.width = canvas.height = 0;
    return;
  }
  target.drawImage(source, -x, -y);
  // Canvas pixels per scene pixel, on each axis as the frame was allocated.
  const scaleX = sourceWidth / sprite.width,
    scaleY = sourceHeight / sprite.height;
  source.width = source.height = 0;
  return {
    canvas,
    anchorX: sprite.anchorX - x / scaleX,
    anchorY: sprite.anchorY - y / scaleY,
    width: width / scaleX,
    height: height / scaleY,
    cover,
  };
}

/** Crop transparent margins while keeping the anchors, scale and coverage used by picking. */
export function trimSprite(sprite: Sprite): Sprite {
  const layout = measureLayout(sprite.canvas);
  return (layout && applyLayout(sprite, layout)) ?? sprite;
}

/** Reuse geometry only when the caller knows that the raw painting keeps its alpha. */
export function trimSpriteWithLayout(
  sprite: Sprite,
  previous?: SpriteLayout,
  replay: 'readback' | 'known-paint' = 'readback'
): { sprite: Sprite; layout?: SpriteLayout } {
  const layout = reusableLayout(sprite.canvas, previous, replay) ?? measureLayout(sprite.canvas);
  const trimmed = layout && applyLayout(sprite, layout);
  return trimmed ? { sprite: trimmed, layout } : { sprite };
}

/**
 * Whether a sprite drawn at a point of the scene paints anything inside a rectangle of it. A
 * sprite whose pixels were never read may paint anywhere: it always counts as reaching.
 */
export function paintsInside(sprite: Sprite, at: Point, rect: Rect): boolean {
  const cover = sprite.cover;
  if (!cover) return true;
  const scaleX = sprite.canvas.width / sprite.width,
    scaleY = sprite.canvas.height / sprite.height;
  const originX = at.x - sprite.anchorX,
    originY = at.y - sprite.anchorY;
  const left = Math.max(0, Math.floor((rect.x - originX) * scaleX)),
    right = Math.min(cover.top.length - 1, Math.ceil((rect.x + rect.width - originX) * scaleX));
  const top = (rect.y - originY) * scaleY,
    bottom = (rect.y + rect.height - originY) * scaleY;
  for (let column = left; column <= right; column++) {
    const first = cover.top[column];
    if (first >= 0 && first <= bottom && cover.bottom[column] >= top) return true;
  }
  return false;
}
