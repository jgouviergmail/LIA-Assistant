import { vi } from 'vitest';
import type { ModelGraphics } from '../gpu';

const COMPLETION_STATUS = 0x91b1;
interface FakeExtensions {
  loseContext(): void;
  readonly COMPLETION_STATUS_KHR: typeof COMPLETION_STATUS;
}

/** A graphics context that remembers what it is asked; real pixels are judged in a browser. */
export function modelGraphics() {
  const named = <T extends string>(name: T) => ({ name });
  return {
    VERTEX_SHADER: 35633 as const,
    FRAGMENT_SHADER: 35632 as const,
    LINK_STATUS: 35714 as const,
    ARRAY_BUFFER: 34962 as const,
    ELEMENT_ARRAY_BUFFER: 34963 as const,
    STATIC_DRAW: 35044 as const,
    SHORT: 5122 as const,
    UNSIGNED_SHORT: 5123 as const,
    BYTE: 5120 as const,
    UNSIGNED_BYTE: 5121 as const,
    TRIANGLES: 4 as const,
    BLEND: 3042 as const,
    DEPTH_TEST: 2929 as const,
    CULL_FACE: 2884 as const,
    CW: 2304 as const,
    CCW: 2305 as const,
    ONE: 1 as const,
    ONE_MINUS_SRC_ALPHA: 771 as const,
    COLOR_BUFFER_BIT: 16384 as const,
    DEPTH_BUFFER_BIT: 256 as const,
    createShader: vi.fn<() => WebGLShader | null>(() => ({})),
    shaderSource: vi.fn<(shader: WebGLShader, source: string) => void>(),
    compileShader: vi.fn(),
    attachShader: vi.fn(),
    deleteShader: vi.fn(),
    createProgram: vi.fn<() => WebGLProgram | null>(() => ({})),
    linkProgram: vi.fn(),
    getProgramParameter: vi.fn<(program: WebGLProgram, what: number) => boolean>(() => true),
    deleteProgram: vi.fn(),
    createBuffer: vi.fn<() => WebGLBuffer | null>(() => ({})),
    bindBuffer: vi.fn(),
    bufferData: vi.fn(),
    deleteBuffer: vi.fn(),
    getAttribLocation: vi.fn(() => 0),
    getUniformLocation: vi.fn<(program: WebGLProgram, name: string) => WebGLUniformLocation | null>(
      (_program, name) => named(name)
    ),
    useProgram: vi.fn(),
    enableVertexAttribArray: vi.fn(),
    vertexAttribPointer: vi.fn(),
    uniform1f: vi.fn(),
    uniform2fv: vi.fn(),
    uniform3fv: vi.fn(),
    uniform4fv: vi.fn(),
    drawElements: vi.fn(),
    viewport: vi.fn(),
    enable: vi.fn(),
    disable: vi.fn(),
    frontFace: vi.fn(),
    blendFunc: vi.fn(),
    depthMask: vi.fn(),
    clearColor: vi.fn(),
    clear: vi.fn(),
    isContextLost: vi.fn(() => false),
    // the two a model asks for: one to let go of the card, one to make programs beside the page
    getExtension: vi.fn<(name: string) => FakeExtensions | null>(() => ({
      loseContext: vi.fn(),
      COMPLETION_STATUS_KHR: COMPLETION_STATUS,
    })),
  } satisfies ModelGraphics;
}
export type FakeGraphics = ReturnType<typeof modelGraphics>;

/**
 * A card that makes its programs beside the page and takes its time: each program is made
 * when `done` is called after it was asked for.
 */
export function slowCard(gl: FakeGraphics) {
  const made = new Set<WebGLProgram>();
  gl.getProgramParameter.mockImplementation(
    (program, what) => what !== COMPLETION_STATUS || made.has(program)
  );
  return {
    done() {
      for (const { value } of gl.createProgram.mock.results) if (value) made.add(value);
    },
  };
}

/** A card that refuses every program it is given. */
export function refusing(gl: FakeGraphics) {
  gl.getProgramParameter.mockImplementation((_program, what) => what !== gl.LINK_STATUS);
}

/** Lets the frames of the page go by until `done` says so, `most` of them at most. */
export async function frames(done: () => boolean, most = 200) {
  for (let i = 0; i < most && !done(); i += 1)
    await new Promise(resolve => requestAnimationFrame(resolve));
}

/** How many pictures were drawn: each begins by clearing the canvas. */
export const picturesOf = (gl: FakeGraphics) => gl.clear.mock.calls.length;
