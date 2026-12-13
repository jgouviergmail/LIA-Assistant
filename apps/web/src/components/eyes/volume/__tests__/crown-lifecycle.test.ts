import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { volumeGraphics } from '../../__tests__/volume-graphics';
import { restChannelValues } from '../../rig/channels';
import { CROWN_ART } from '../crown-fit';
import { bindBodyVolume, paintBodyVolume } from '../volume-binding';
import * as fringe from '../volume-fringe';
import * as masks from '../volume-mask';

/** Decode is the controlled browser boundary; every material owner stays real. */
class MaterialImage {
  static instances: MaterialImage[] = [];
  src = '';
  complete = false;
  naturalWidth = 512;
  naturalHeight = 128;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor() {
    MaterialImage.instances.push(this);
  }

  load(): void {
    this.complete = true;
    this.onload?.();
  }
}

const FREEZING = { ...restChannelValues(), weatherFreezing: 1 };

/** The live body of a head, its body texture decoded, with `values` as the rig's frame. */
function bodyHost(values = FREEZING, character: 'spirit' | 'bip' = 'spirit') {
  const root = document.createElement('span');
  const canvas = document.createElement('canvas');
  root.dataset.rigVisible = 'true';
  canvas.width = canvas.height = 192;
  root.append(canvas);
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
  // Raster readback is independent of the real body/crown GPU ownership exercised here.
  const alpha = new Uint8Array(192 * 192);
  for (let y = 10; y < 182; y++) for (let x = 28; x < 164; x++) alpha[y * 192 + x] = 255;
  vi.spyOn(masks, 'readVolumeMask').mockReturnValue({ width: 192, height: 192, alpha });
  vi.spyOn(fringe, 'volumeFringeMask').mockReturnValue(document.createElement('canvas'));
  const gl = volumeGraphics();
  paintBodyVolume(root, values);
  const dispose = bindBodyVolume(canvas, root, character, 'female', gl);
  MaterialImage.instances[0].load();
  return { root, canvas, gl, dispose };
}

function expectReleased(gl: ReturnType<typeof volumeGraphics>): void {
  expect(gl.deleteTexture.mock.calls.filter(([texture]) => texture !== null)).toHaveLength(
    gl.createTexture.mock.results.filter(result => result.value !== null).length
  );
  expect(gl.deleteBuffer).toHaveBeenCalledTimes(gl.createBuffer.mock.calls.length);
  expect(gl.deleteProgram).toHaveBeenCalledTimes(gl.createProgram.mock.calls.length);
}

beforeEach(() => {
  vi.stubGlobal('Image', MaterialImage);
});

afterEach(() => {
  MaterialImage.instances = [];
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('a freezing avatar goes live only with its crown', () => {
  it('keeps the coherent fallback until the crown is drawn, then hands the crown over', () => {
    const { root, gl, dispose } = bodyHost();
    // The body is ready, the crown's drawing is not: the whole avatar waits.
    expect(MaterialImage.instances).toHaveLength(2);
    expect(MaterialImage.instances[1].src).toBe(CROWN_ART.url);
    expect(root.dataset.volumeReady).toBe('false');
    expect(root.dataset.volumeCrownReady).toBe('false');
    MaterialImage.instances[1].load();
    expect(root.dataset.volumeReady).toBe('true');
    expect(root.dataset.volumeCrownReady).toBe('true');
    // A stationary frame draws nothing again; a fading frost redraws.
    const draws = gl.drawElements.mock.calls.length;
    expect(paintBodyVolume(root, FREEZING)).toBe(true);
    expect(gl.drawElements).toHaveBeenCalledTimes(draws);
    expect(paintBodyVolume(root, { ...FREEZING, weatherFreezing: 0.5 })).toBe(true);
    expect(gl.drawElements.mock.calls.length).toBeGreaterThan(draws);
    dispose();
    expectReleased(gl);
  });

  it('asks nothing of the crown on a mild day, and lets it go when the frost leaves', () => {
    const { root, gl, dispose } = bodyHost(restChannelValues());
    expect(MaterialImage.instances).toHaveLength(1);
    expect(root.dataset.volumeReady).toBe('true');
    expect(root.dataset.volumeCrownReady).toBe('false');
    expect(paintBodyVolume(root, FREEZING)).toBe(false);
    MaterialImage.instances[1].load();
    expect(root.dataset.volumeCrownReady).toBe('true');
    const textures = gl.createTexture.mock.calls.length;
    expect(paintBodyVolume(root, restChannelValues())).toBe(true);
    expect(root.dataset.volumeCrownReady).toBe('false');
    // The crown's texture is given back; the body's is kept.
    expect(gl.deleteTexture).toHaveBeenCalledOnce();
    expect(gl.createTexture).toHaveBeenCalledTimes(textures);
    dispose();
    expectReleased(gl);
  });

  it('falls back whole when the context is lost, and draws a fresh crown when it returns', () => {
    const { root, canvas, gl, dispose } = bodyHost();
    MaterialImage.instances[1].load();
    expect(root.dataset.volumeCrownReady).toBe('true');
    const lost = new Event('webglcontextlost', { cancelable: true });
    canvas.dispatchEvent(lost);
    expect(lost.defaultPrevented).toBe(true);
    expect(root.dataset.volumeReady).toBe('false');
    expect(root.dataset.volumeCrownReady).toBe('false');
    expectReleased(gl);
    canvas.dispatchEvent(new Event('webglcontextrestored'));
    expect(MaterialImage.instances).toHaveLength(3);
    expect(root.dataset.volumeReady).toBe('false');
    MaterialImage.instances[2].load();
    expect(root.dataset.volumeReady).toBe('true');
    expect(root.dataset.volumeCrownReady).toBe('true');
    dispose();
    expectReleased(gl);
  });

  it('never hides its fallback while the avatar still waits for another garment', () => {
    // BIP's closed scarf is two drawings, the crown a third: the crown decoded
    // first is drawn, but the avatar stays whole on its fallback until the scarf
    // is drawn too — and the crown's fallback stays with it, or no crown shows.
    const { root, gl, dispose } = bodyHost({ ...FREEZING, weatherCold: 0.65 }, 'bip');
    expect(MaterialImage.instances.map(image => image.src)).toEqual([
      expect.stringContaining('bip'),
      '/avatars/scarf/v1/front.webp',
      '/avatars/scarf/v1/front.webp',
      CROWN_ART.url,
    ]);
    MaterialImage.instances[3].load();
    expect(root.dataset.volumeReady).toBe('false');
    expect(root.dataset.volumeCrownReady).toBe('false');
    MaterialImage.instances[1].load();
    MaterialImage.instances[2].load();
    expect(root.dataset.volumeReady).toBe('true');
    expect(root.dataset.volumeScarfReady).toBe('true');
    expect(root.dataset.volumeCrownReady).toBe('true');
    dispose();
    expectReleased(gl);
  });

  it('keeps the fallback while a failed crown drawing cannot be shown', () => {
    const { root, gl, dispose } = bodyHost();
    MaterialImage.instances[1].onerror?.();
    expect(paintBodyVolume(root, { ...FREEZING, weatherFreezing: 0.9 })).toBe(false);
    expect(root.dataset.volumeReady).toBe('false');
    expect(root.dataset.volumeCrownReady).toBe('false');
    // The warmth returns the live body at once.
    expect(paintBodyVolume(root, restChannelValues())).toBe(true);
    dispose();
    expectReleased(gl);
  });
});
