import { afterEach, describe, expect, it, vi } from 'vitest';
import { volumeGraphics } from '../../__tests__/volume-graphics';
import { restChannelValues } from '../../rig/channels';
import { CROWN_ART } from '../crown-fit';
import { createCrownGpu } from '../crown-gpu';
import { CROWN_WRAP_SEGMENTS } from '../crown-wrap';
import { volumePose, volumeProfile } from '../volume-geometry';

/** Decode is the controlled browser boundary; the GPU owners stay real. */
class CrownImage {
  static instances: CrownImage[] = [];
  static size: [number, number] = [512, 128];
  src = '';
  naturalWidth = CrownImage.size[0];
  naturalHeight = CrownImage.size[1];
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor() {
    CrownImage.instances.push(this);
  }
}

const FREEZING = { ...restChannelValues(), weatherFreezing: 1, lightWarm: 0.2, lightCool: 0.1 };
const POSE = volumePose(FREEZING, 'spirit');

/**
 * Every value one uniform was given, in order. Read by the IDENTITY of the
 * location the program asked for: the driver hands out `{}` locations, which
 * `toHaveBeenCalledWith` would match by deep equality against any other uniform.
 */
function uniformValues(gl: ReturnType<typeof volumeGraphics>, name: string): unknown[] {
  const asked = gl.getUniformLocation.mock.calls.findIndex(([, uniform]) => uniform === name);
  if (asked < 0) throw new Error(`The program never asked for ${name}`);
  const location = gl.getUniformLocation.mock.results[asked].value;
  return gl.uniform1f.mock.calls
    .filter(([target]) => target === location)
    .map(([, value]) => value);
}

function crownHost() {
  vi.stubGlobal('Image', CrownImage);
  const gl = volumeGraphics();
  const redraw = vi.fn<() => void>();
  const crown = createCrownGpu(
    document.createElement('canvas'),
    gl,
    volumeProfile('spirit', 'male').crown,
    redraw
  );
  return { gl, redraw, crown };
}

afterEach(() => {
  CrownImage.instances = [];
  CrownImage.size = [512, 128];
  vi.unstubAllGlobals();
});

describe('the native frost crown goes around the head in the body canvas', () => {
  it('waits for its drawing, then draws the rear against the body and the front over it', () => {
    const { gl, redraw, crown } = crownHost();
    expect(crown.draw(FREEZING, POSE)).toBe(false);
    expect(CrownImage.instances).toHaveLength(1);
    expect(CrownImage.instances[0].src).toBe(CROWN_ART.url);
    expect(gl.drawElements).not.toHaveBeenCalled();
    CrownImage.instances[0].onload?.();
    expect(redraw).toHaveBeenCalledOnce();
    expect(crown.draw(FREEZING, POSE)).toBe(true);
    // Neither half writes depth; the rear is tested against the body's, the front
    // is not; the shared state is handed back as the body left it.
    expect(gl.depthMask.mock.calls).toEqual([[false], [true]]);
    expect(gl.depthFunc.mock.calls).toEqual([[gl.LEQUAL], [gl.ALWAYS], [gl.LEQUAL]]);
    const half = (CROWN_WRAP_SEGMENTS / 2) * 6;
    expect(gl.drawElements.mock.calls).toEqual([
      [gl.TRIANGLES, half, gl.UNSIGNED_SHORT, 0],
      [gl.TRIANGLES, half, gl.UNSIGNED_SHORT, half * 2],
    ]);
    // The drawing's crystals keep their edges far below its pixel size: its levels
    // are made from premultiplied texels (no transparent colour bleeds into an
    // outline), and the shader is told to read the straight colour back.
    expect(gl.generateMipmap).toHaveBeenCalledOnce();
    expect(gl.texParameteri).toHaveBeenCalledWith(
      gl.TEXTURE_2D,
      gl.TEXTURE_MIN_FILTER,
      gl.LINEAR_MIPMAP_LINEAR
    );
    expect(gl.pixelStorei.mock.calls).toEqual([
      [gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true],
      [gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false],
    ]);
    const order = (mock: { mock: { invocationCallOrder: number[] } }) =>
      mock.mock.invocationCallOrder;
    expect(order(gl.pixelStorei)[0]).toBeLessThan(order(gl.texImage2D)[0]);
    expect(order(gl.pixelStorei)[1]).toBeGreaterThan(order(gl.texImage2D)[0]);
    expect(order(gl.pixelStorei)[1]).toBeLessThan(order(gl.generateMipmap)[0]);
    // Both halves read the straight colour back.
    expect(uniformValues(gl, 'u_premultiplied')).toEqual([1, 1]);
    // One allocation: the next frames draw the same buffers.
    const allocations = gl.bufferData.mock.calls.length;
    crown.draw({ ...FREEZING, weatherFreezing: 0.4 }, POSE);
    expect(gl.bufferData).toHaveBeenCalledTimes(allocations);
    crown.dispose();
    expect(gl.deleteTexture).toHaveBeenCalledTimes(gl.createTexture.mock.calls.length);
    expect(gl.deleteBuffer).toHaveBeenCalledTimes(gl.createBuffer.mock.calls.length);
    expect(gl.deleteProgram).toHaveBeenCalledTimes(gl.createProgram.mock.calls.length);
  });

  it('fades with the freezing weight and releases everything when the frost leaves', () => {
    const { gl, crown } = crownHost();
    crown.draw(FREEZING, POSE);
    CrownImage.instances[0].onload?.();
    gl.uniform1f.mockClear();
    crown.draw({ ...FREEZING, weatherFreezing: 0.4 }, POSE);
    // The rear half and the front half, each at the weight of the frost.
    expect(uniformValues(gl, 'u_opacity')).toEqual([0.4, 0.4]);
    // Below the announcement nothing is drawn and the material is given back.
    expect(crown.draw({ ...FREEZING, weatherFreezing: 0.01 }, POSE)).toBe(false);
    expect(gl.deleteTexture).toHaveBeenCalledTimes(gl.createTexture.mock.calls.length);
    // A new frost allocates again, and waits for its drawing again.
    expect(crown.draw(FREEZING, POSE)).toBe(false);
    expect(CrownImage.instances).toHaveLength(2);
    CrownImage.instances[1].onload?.();
    expect(crown.draw(FREEZING, POSE)).toBe(true);
    crown.dispose();
    crown.dispose();
    expect(gl.deleteTexture).toHaveBeenCalledTimes(gl.createTexture.mock.calls.length);
  });

  it('keeps one level for a drawing WebGL 1 cannot mipmap', () => {
    CrownImage.size = [500, 128];
    const { gl, crown } = crownHost();
    crown.draw(FREEZING, POSE);
    CrownImage.instances[0].onload?.();
    expect(crown.draw(FREEZING, POSE)).toBe(true);
    expect(gl.generateMipmap).not.toHaveBeenCalled();
    expect(gl.pixelStorei).not.toHaveBeenCalled();
    expect(gl.texParameteri).toHaveBeenCalledWith(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    expect(uniformValues(gl, 'u_premultiplied')).toEqual([0, 0]);
    expect(gl.texParameteri).not.toHaveBeenCalledWith(
      gl.TEXTURE_2D,
      gl.TEXTURE_MIN_FILTER,
      gl.LINEAR_MIPMAP_LINEAR
    );
    crown.dispose();
  });

  it('latches a drawing that fails to load: nothing drawn, nothing kept, stale loads ignored', () => {
    const { gl, redraw, crown } = crownHost();
    crown.draw(FREEZING, POSE);
    const image = CrownImage.instances[0];
    image.onerror?.();
    expect(gl.deleteTexture).toHaveBeenCalledTimes(gl.createTexture.mock.calls.length);
    expect(crown.draw(FREEZING, POSE)).toBe(false);
    expect(CrownImage.instances).toHaveLength(1);
    image.onload?.();
    expect(redraw).not.toHaveBeenCalled();
    expect(gl.drawElements).not.toHaveBeenCalled();
  });

  it('latches a GPU that refuses the allocation', () => {
    const { gl, crown } = crownHost();
    gl.createProgram.mockReturnValue(null);
    expect(crown.draw(FREEZING, POSE)).toBe(false);
    expect(crown.draw(FREEZING, POSE)).toBe(false);
    expect(gl.createProgram).toHaveBeenCalledOnce();
    expect(CrownImage.instances).toHaveLength(0);
  });

  it('draws nothing after its owner let it go', () => {
    const { gl, crown } = crownHost();
    crown.dispose();
    expect(crown.draw(FREEZING, POSE)).toBe(false);
    expect(gl.createProgram).not.toHaveBeenCalled();
  });
});
