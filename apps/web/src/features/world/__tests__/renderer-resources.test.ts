import { afterEach, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { NEUTRAL_ATMOSPHERE } from '../atmosphere';
import * as plateau from '../art/plateau';
import * as props from '../art/props';
import * as people from '../art/quarter-folk';
import { WORLD } from '../definition';
import { createCamera } from '../geometry';
import { LANGUAGE_ZONE } from '../language-quarter';
import { WorldRenderer } from '../renderer';
import { createSimulation } from '../simulation';
import type { Quality } from '../types';

function fixture(
  quality: Quality = 'balanced',
  readPixels?: CanvasRenderingContext2D['getImageData']
) {
  // jsdom records allocations and draw calls. Browser oracles own raster parity.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    canvasContext({
      measureText: () => ({
        width: 30,
        actualBoundingBoxAscent: 0,
        actualBoundingBoxDescent: 0,
        actualBoundingBoxLeft: 0,
        actualBoundingBoxRight: 0,
        fontBoundingBoxAscent: 0,
        fontBoundingBoxDescent: 0,
        alphabeticBaseline: 0,
        emHeightAscent: 0,
        emHeightDescent: 0,
        hangingBaseline: 0,
        ideographicBaseline: 0,
      }),
      ...(readPixels ? { getImageData: readPixels } : {}),
    })
  );
  const position = { x: LANGUAGE_ZONE.x + 27, y: LANGUAGE_ZONE.y + 27 };
  const canvas = document.createElement('canvas');
  const sim = createSimulation(WORLD, 42);
  sim.player.position = position;
  const camera = createCamera({ width: 1280, height: 800 }, position);
  camera.zoom = 0.55;
  const renderer = new WorldRenderer(canvas, WORLD, quality, { player: 'You', bip: 'LIA' });
  return { canvas, camera, renderer, sim };
}

function recordPixelReads() {
  return vi.fn<CanvasRenderingContext2D['getImageData']>((_x, _y, width, height) => {
    const data = new Uint8ClampedArray(width * height * 4);
    // A non-empty footprint with enough empty space to crop.
    data[(Math.floor(height / 2) * width + Math.floor(width / 2)) * 4 + 3] = 255;
    return { data, width, height, colorSpace: 'srgb' };
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it('changes output resolution without repainting compatible world textures', () => {
  vi.stubGlobal('devicePixelRatio', 2);
  const { canvas, camera, renderer, sim } = fixture('low');
  const prop = vi.spyOn(props, 'paintProp');
  const avatar = vi.spyOn(props, 'paintActor');
  const folk = vi.spyOn(people, 'paintFolk');
  try {
    renderer.resize(camera.width, camera.height);
    renderer.render(camera, sim);
    expect(prop.mock.calls.length).toBeGreaterThan(0);
    expect(avatar.mock.calls.length).toBeGreaterThan(0);
    expect(folk.mock.calls.length).toBeGreaterThan(0);
    const keptBytes = renderer.textureBytes;
    for (const next of ['low', 'balanced', 'low', 'balanced'] as const) {
      for (const paint of [prop, avatar, folk]) paint.mockClear();
      renderer.setQuality(next);
      renderer.resize(camera.width, camera.height);
      renderer.render(camera, sim);
      expect(canvas.width).toBe(camera.width * (next === 'low' ? 1 : 1.25));
      expect([prop.mock.calls.length, avatar.mock.calls.length, folk.mock.calls.length]).toEqual([
        0, 0, 0,
      ]);
      expect(renderer.textureBytes).toBe(keptBytes);
    }
  } finally {
    renderer.destroy();
  }
  expect(renderer.textureBytes).toBe(0);
});

it('repaints the denser scenery while reusing fixed density avatars and inhabitants', () => {
  const { camera, renderer, sim } = fixture();
  const prop = vi.spyOn(props, 'paintProp');
  const avatar = vi.spyOn(props, 'paintActor');
  const folk = vi.spyOn(people, 'paintFolk');
  try {
    renderer.render(camera, sim);
    for (const next of ['high', 'balanced', 'high', 'low'] as const) {
      for (const paint of [prop, avatar, folk]) paint.mockClear();
      renderer.setQuality(next);
      renderer.render(camera, sim);
      expect(prop.mock.calls.some(([, ratio]) => ratio === (next === 'high' ? 2 : 1.5))).toBe(true);
      expect(avatar).not.toHaveBeenCalled();
      expect(folk).not.toHaveBeenCalled();
    }
  } finally {
    renderer.destroy();
  }
});

it('releases the previous lighting colours and keeps masks across two day and night cycles', () => {
  const { camera, renderer, sim } = fixture();
  const paint = vi.spyOn(props, 'paintProp');
  const strip = vi.spyOn(plateau, 'paintPlateauStrip');
  const phase = (value: typeof NEUTRAL_ATMOSPHERE.phase) =>
    renderer.setAtmosphere({ ...NEUTRAL_ATMOSPHERE, phase: value });
  try {
    phase('afternoon');
    renderer.render(camera, sim);
    const masks = paint.mock.results.flatMap((result, index) =>
      result.type === 'return' && paint.mock.calls[index][2] === false ? [result.value.canvas] : []
    );
    expect(masks.length).toBeGreaterThan(0);
    for (const next of ['night', 'dawn', 'morning', 'evening', 'night', 'afternoon'] as const) {
      const colours = paint.mock.results.flatMap((result, index) =>
        result.type === 'return' &&
        paint.mock.calls[index][2] === true &&
        paint.mock.calls[index][4] === 0 &&
        result.value.canvas.width > 0
          ? [result.value.canvas]
          : []
      );
      const strips = strip.mock.results.flatMap(result =>
        result.type === 'return' ? [result.value.canvas] : []
      );
      expect(colours.length).toBeGreaterThan(0);
      expect(strips).toHaveLength(2);
      paint.mockClear();
      strip.mockClear();
      phase(next);
      expect(colours.every(canvas => canvas.width === 0 && canvas.height === 0)).toBe(true);
      expect(strips.every(canvas => canvas.width === 0 && canvas.height === 0)).toBe(true);
      expect(masks.every(canvas => canvas.width > 0)).toBe(true);
      renderer.render(camera, sim);
    }
    paint.mockClear();
    strip.mockClear();
    phase('noon');
    renderer.render(camera, sim);
    expect(paint).not.toHaveBeenCalled();
    expect(strip).not.toHaveBeenCalled();
  } finally {
    renderer.destroy();
  }
  expect(renderer.textureBytes).toBe(0);
});

it('reads the full frame on discovery and a single pixel when relighting the same painting', () => {
  const read = recordPixelReads();
  const { camera, renderer, sim } = fixture('balanced', read);
  try {
    renderer.render(camera, sim);
    expect(read.mock.calls.some(([, , width, height]) => width * height > 1)).toBe(true);
    read.mockClear();
    renderer.setAtmosphere({ ...NEUTRAL_ATMOSPHERE, phase: 'night' });
    renderer.render(camera, sim);
    expect(read.mock.calls.length).toBeGreaterThan(0);
    expect(read.mock.calls.filter(([, , width, height]) => width * height > 1)).toHaveLength(0);
  } finally {
    renderer.destroy();
  }
});

it('reuses known daylight coverage without blocking on readback when returning to day', () => {
  const read = recordPixelReads();
  const { camera, renderer, sim } = fixture('balanced', read);
  try {
    renderer.render(camera, sim);
    expect(read.mock.calls.length).toBeGreaterThan(0);
    renderer.setAtmosphere({ ...NEUTRAL_ATMOSPHERE, phase: 'night' });
    renderer.render(camera, sim);
    read.mockClear();

    renderer.setAtmosphere({ ...NEUTRAL_ATMOSPHERE, phase: 'morning' });
    renderer.render(camera, sim);
    expect(read).not.toHaveBeenCalled();
  } finally {
    renderer.destroy();
  }
});
