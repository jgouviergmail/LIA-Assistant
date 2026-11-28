import { afterEach, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import type { Sprite } from '../art/painter';
import { SpriteLayoutCache } from '../art/sprite-layout-cache';
import type { WorldProp } from '../types';

const sign: WorldProp = {
  id: 'quarter-sign',
  kind: 'languageSign',
  x: 1,
  y: 1,
  width: 1,
  depth: 1,
  height: 1,
  tone: 'sage',
  blocking: false,
};
const dayPaint = { ratio: 1.5, season: 'neutral', label: 'Library' } as const;

function recording() {
  const dimensions: number[][] = [];
  const sources = new Map<HTMLCanvasElement, { ink: number; readable: boolean }>();
  const lostContexts = new Set<HTMLCanvasElement>();
  let canCopy = true;
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (
    this: HTMLCanvasElement
  ) {
    const source = sources.get(this);
    if (!source && !canCopy) return null;
    return canvasContext({
      isContextLost: () => lostContexts.has(this),
      getImageData: (_x, _y, width, height) => {
        dimensions.push([width, height]);
        if (!source?.readable || lostContexts.has(this))
          throw new DOMException('Pixel read refused', 'SecurityError');
        const data = new Uint8ClampedArray(width * height * 4);
        if (width > 1) data[(width + source.ink) * 4 + 3] = 255;
        return { data, width, height, colorSpace: 'srgb' };
      },
    });
  });
  function paint(ink = 8, width = 48, readable = true): Sprite {
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = 16;
    sources.set(canvas, { ink, readable });
    return { canvas, anchorX: 24, anchorY: 12, width, height: 16 };
  }
  return {
    dimensions,
    paint,
    loseContext: (sprite: Sprite) => lostContexts.add(sprite.canvas),
    refuseCopy: () => {
      canCopy = false;
    },
  };
}

afterEach(() => vi.restoreAllMocks());

it.each([
  ['translated sign', { ...dayPaint, label: '图书馆' }, sign, 48],
  ['season', { ...dayPaint, season: 'winter' }, sign, 48],
  ['density', { ...dayPaint, ratio: 2 }, sign, 48],
  ['different authored object', dayPaint, { ...sign, id: 'next-sign' }, 48],
  ['different source dimensions', dayPaint, sign, 52],
] as const)('remeasures the painting for a %s', (_case, inputs, prop, width) => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint } = recording();
  const first = cache.trim(sign, dayPaint, paint());
  const second = cache.trim(prop, inputs, paint(18, width));
  expect(dimensions).toEqual([
    [48, 16],
    [width, 16],
  ]);
  expect(second.anchorX).toBe(first.anchorX - 10);
});

it('keeps the usable surface when readback fails and measures again after recovery', () => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint } = recording();
  cache.trim(sign, dayPaint, paint());
  const unreadable = paint(18, 48, false);
  expect(cache.trim(sign, dayPaint, unreadable)).toBe(unreadable);
  expect(unreadable.cover).toBeUndefined();
  expect(unreadable.canvas.width).toBe(48);
  expect(cache.bytes).toBe(0);
  const recovered = cache.trim(sign, dayPaint, paint(18));
  expect(recovered.canvas.width).toBe(5);
  expect(dimensions).toEqual([
    [48, 16],
    [1, 1],
    [48, 16],
    [48, 16],
  ]);
});

it('keeps the entire source if the crop destination cannot be created', () => {
  const cache = new SpriteLayoutCache();
  const { paint, refuseCopy } = recording();
  cache.trim(sign, dayPaint, paint());
  refuseCopy();
  const source = paint();
  expect(cache.trim(sign, dayPaint, source)).toBe(source);
  expect(source.canvas.width).toBe(48);
  expect(source.cover).toBeUndefined();
  expect(cache.bytes).toBe(0);
});

it('reuses measured geometry in daylight even when first discovered under a tint', () => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint } = recording();
  for (const light of ['tinted', 'daylight', 'tinted', 'daylight'] as const) {
    const sprite = cache.trim(sign, dayPaint, paint(), light);
    expect(sprite.canvas.width).toBe(5);
    expect(sprite.anchorX).toBe(18);
  }
  expect(dimensions).toEqual([
    [48, 16],
    [1, 1],
  ]);
});

it('remeasures an incompatible daylight frame before using its coverage', () => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint } = recording();
  cache.trim(sign, dayPaint, paint(), 'daylight');
  const wider = cache.trim(sign, dayPaint, paint(12, 52), 'daylight');
  expect(wider.anchorX).toBe(14);
  expect(dimensions).toEqual([
    [48, 16],
    [52, 16],
  ]);
});

it('keeps the daylight readback for thin garland strokes', () => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint } = recording();
  const garland: WorldProp = { ...sign, kind: 'garland' };
  cache.trim(garland, dayPaint, paint(), 'daylight');
  cache.trim(garland, dayPaint, paint(), 'daylight');
  expect(dimensions).toEqual([
    [48, 16],
    [1, 1],
  ]);
});

it('does not keep daytime coverage from a replay after context loss', () => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint, loseContext } = recording();
  cache.trim(sign, dayPaint, paint(), 'daylight');
  const lost = paint();
  loseContext(lost);

  expect(cache.trim(sign, dayPaint, lost, 'daylight')).toBe(lost);
  expect(lost.cover).toBeUndefined();
  expect(cache.bytes).toBe(0);
  expect(dimensions).toEqual([
    [48, 16],
    [48, 16],
  ]);
});

it('keeps recently used layouts when the entry budget is full', () => {
  const cache = new SpriteLayoutCache(2048, 2);
  const { dimensions, paint } = recording();
  const second = { ...sign, id: 'second' };
  const third = { ...sign, id: 'third' };
  for (const prop of [sign, second, sign, third, sign, second]) cache.trim(prop, dayPaint, paint());
  expect(dimensions).toEqual([
    [48, 16],
    [48, 16],
    [1, 1],
    [48, 16],
    [1, 1],
    [48, 16],
  ]);
  cache.clear();
  cache.clear();
  expect(cache.bytes).toBe(0);
});

it('releases obsolete layouts and still reuses unaffected paintings', () => {
  const cache = new SpriteLayoutCache();
  const { dimensions, paint } = recording();
  const neighbour = { ...sign, id: 'neighbour' };
  cache.trim(sign, dayPaint, paint());
  cache.trim(neighbour, dayPaint, paint());
  const before = cache.bytes;
  cache.invalidate(prop => prop.id === sign.id);
  expect(cache.bytes).toBeGreaterThan(0);
  expect(cache.bytes).toBeLessThan(before);
  dimensions.length = 0;

  cache.trim(neighbour, dayPaint, paint());
  const updated = cache.trim(sign, dayPaint, paint(18));
  expect(dimensions).toEqual([
    [1, 1],
    [48, 16],
  ]);
  expect(updated.anchorX).toBe(8);
});

it('respects the byte budget and still crops a layout too large to retain', () => {
  const cache = new SpriteLayoutCache(180, 10);
  const { dimensions, paint } = recording();
  const largeLabel = { ...dayPaint, label: '高'.repeat(100) };
  for (const inputs of [dayPaint, largeLabel, largeLabel]) {
    const sprite = cache.trim(sign, inputs, paint());
    expect(sprite.canvas.width).toBe(5);
    expect(cache.bytes).toBeLessThanOrEqual(180);
  }
  expect(cache.bytes).toBe(0);
  expect(dimensions).toEqual([
    [48, 16],
    [48, 16],
    [48, 16],
  ]);
});
