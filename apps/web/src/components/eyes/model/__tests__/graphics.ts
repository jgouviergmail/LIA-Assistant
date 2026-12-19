import { vi } from 'vitest';
import type { ModelGraphics } from '../gpu';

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
    getProgramParameter: vi.fn(() => true),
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
    uniform4fv: vi.fn(),
    drawElements: vi.fn(),
    viewport: vi.fn(),
    enable: vi.fn(),
    disable: vi.fn(),
    blendFunc: vi.fn(),
    depthMask: vi.fn(),
    clearColor: vi.fn(),
    clear: vi.fn(),
    isContextLost: vi.fn(() => false),
    getExtension: vi.fn(() => ({ loseContext: vi.fn() })),
  } satisfies ModelGraphics;
}
export type FakeGraphics = ReturnType<typeof modelGraphics>;

/** How many pictures were drawn: each begins by clearing the canvas. */
export const picturesOf = (gl: FakeGraphics) => gl.clear.mock.calls.length;
