/**
 * The graphics side of a 3D companion: two small programs, one mesh of bones, one of props.
 * It owns what it uploads and draws one picture when it is asked to; it never asks for a
 * frame. A refusal of the graphics card is an answer (`null`), not an exception: the caller
 * keeps the still picture.
 */
import type { NativeContextRelease } from '../volume/context-lifetime';
import type { FaceUniforms } from './bip-face';
import {
  BODY_STRIDE,
  PROP_STRIDE,
  type BodyHeader,
  type Geometry,
  type PropsHeader,
} from './geometry-file';
import type { Matrix } from './matrix';
import { paintTables } from './prop-paints';
import type { DrawList, PropDraw } from './scene/draws';
import { BODY_FRAGMENT, bodyVertex } from './shaders/body';
import { PROPS_FRAGMENT, propsVertex } from './shaders/props';

/** The part of a graphics context a model draws with. */
export type ModelGraphics = Pick<
  WebGLRenderingContext,
  | 'VERTEX_SHADER'
  | 'FRAGMENT_SHADER'
  | 'LINK_STATUS'
  | 'ARRAY_BUFFER'
  | 'ELEMENT_ARRAY_BUFFER'
  | 'STATIC_DRAW'
  | 'SHORT'
  | 'UNSIGNED_SHORT'
  | 'BYTE'
  | 'UNSIGNED_BYTE'
  | 'TRIANGLES'
  | 'BLEND'
  | 'DEPTH_TEST'
  | 'CULL_FACE'
  | 'ONE'
  | 'ONE_MINUS_SRC_ALPHA'
  | 'COLOR_BUFFER_BIT'
  | 'DEPTH_BUFFER_BIT'
  | 'createShader'
  | 'shaderSource'
  | 'compileShader'
  | 'attachShader'
  | 'deleteShader'
  | 'linkProgram'
  | 'getProgramParameter'
  | 'deleteProgram'
  | 'bindBuffer'
  | 'bufferData'
  | 'deleteBuffer'
  | 'getAttribLocation'
  | 'getUniformLocation'
  | 'useProgram'
  | 'enableVertexAttribArray'
  | 'vertexAttribPointer'
  | 'uniform1f'
  | 'uniform2fv'
  | 'uniform4fv'
  | 'drawElements'
  | 'viewport'
  | 'enable'
  | 'disable'
  | 'blendFunc'
  | 'depthMask'
  | 'clearColor'
  | 'clear'
  | 'isContextLost'
> &
  NativeContextRelease & {
    /** A context lost meanwhile refuses these, whatever the newer DOM types say. */
    createProgram(): WebGLProgram | null;
    createBuffer(): WebGLBuffer | null;
  };

export interface Picture {
  /** Side lengths of the drawing buffer, in pixels. */
  readonly width: number;
  readonly height: number;
  /** The framing the shaders read (`viewOf`). */
  readonly view: Float32Array;
  /** One pixel, in model units. */
  readonly pixel: number;
  readonly bones: Readonly<Matrix>;
  readonly face: FaceUniforms;
  /** Warmth and coolness of the hour. */
  readonly daylight: Float32Array;
  readonly props: DrawList;
}

export interface ModelGpu {
  /** The props arrive later, if they ever do: the body is drawn without them until then. */
  addProps(props: Geometry<PropsHeader>): boolean;
  draw(picture: Picture): void;
  dispose(): void;
}

type Attribute = readonly [
  name: string,
  size: number,
  type: 'SHORT' | 'UNSIGNED_SHORT' | 'BYTE' | 'UNSIGNED_BYTE',
  normalized: boolean,
  offset: number,
];
const VERTEX: readonly Attribute[] = [
  ['aPosition', 3, 'SHORT', true, 0],
  ['aBoneMaterial', 2, 'UNSIGNED_BYTE', false, 6],
  ['aNormal', 3, 'BYTE', true, 8],
  ['aSky', 1, 'UNSIGNED_BYTE', true, 11],
];
const PROP_VERTEX: readonly Attribute[] = [
  ...VERTEX,
  ['aCoordinates', 2, 'UNSIGNED_SHORT', true, 12],
];

function buildProgram(gl: ModelGraphics, vertex: string, fragment: string) {
  const program = gl.createProgram();
  if (!program) return null;
  const shaders = [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ] as const;
  for (const [type, source] of shaders) {
    const shader = gl.createShader(type);
    if (!shader) continue;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (gl.getProgramParameter(program, gl.LINK_STATUS)) return program;
  gl.deleteProgram(program);
  return null;
}

/** One program and the one mesh it draws, with its uniforms found once. */
function createPass<Name extends string>(
  gl: ModelGraphics,
  sources: { vertex: string; fragment: string },
  geometry: { vertices: Uint8Array<ArrayBuffer>; triangles: Uint8Array<ArrayBuffer> },
  layout: { attributes: readonly Attribute[]; stride: number },
  uniforms: readonly Name[]
) {
  const program = buildProgram(gl, sources.vertex, sources.fragment);
  if (!program) return null;
  const vertices = gl.createBuffer(),
    triangles = gl.createBuffer();
  const release = () => {
    gl.deleteBuffer(vertices);
    gl.deleteBuffer(triangles);
    gl.deleteProgram(program);
  };
  if (!vertices || !triangles) {
    release();
    return null;
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
  gl.bufferData(gl.ARRAY_BUFFER, geometry.vertices, gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, triangles);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, geometry.triangles, gl.STATIC_DRAW);
  const attributes = layout.attributes.map(
    attribute => [gl.getAttribLocation(program, attribute[0]), attribute] as const
  );
  const at = new Map(uniforms.map(name => [name, gl.getUniformLocation(program, name)]));
  return {
    uniform: (name: Name) => at.get(name) ?? null,
    use() {
      gl.useProgram(program);
      gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, triangles);
      for (const [location, [, size, type, normalized, offset]] of attributes) {
        if (location < 0) continue;
        gl.enableVertexAttribArray(location);
        gl.vertexAttribPointer(location, size, gl[type], normalized, layout.stride, offset);
      }
    },
    dispose: release,
  };
}

const BODY_UNIFORMS = [
  'uBones',
  'uScale',
  'uView',
  'uPixel',
  'uDaylight',
  'uEyes',
  'uSockets',
  'uBrows',
  'uBrowShift',
  'uLook',
  'uGlint',
  'uStretch',
  'uMouth',
  'uStroke',
] as const;
const PROP_UNIFORMS = [
  'uPlace',
  'uScale',
  'uCoordinates',
  'uColours',
  'uTurned',
  'uView',
  'uPixel',
  'uDaylight',
  'uTint',
  'uBeat',
] as const;

const INDEX_BYTES = 2;

function createBodyPass(gl: ModelGraphics, body: Geometry<BodyHeader>) {
  const pass = createPass(
    gl,
    { vertex: bodyVertex(body.header.bones.length), fragment: BODY_FRAGMENT },
    body,
    { attributes: VERTEX, stride: BODY_STRIDE },
    BODY_UNIFORMS
  );
  if (!pass) return null;
  return {
    dispose: pass.dispose,
    draw({ bones, face, view, pixel, daylight }: Picture) {
      pass.use();
      gl.uniform1f(pass.uniform('uScale'), body.header.scale);
      gl.uniform4fv(pass.uniform('uView'), view);
      gl.uniform1f(pass.uniform('uPixel'), pixel);
      gl.uniform2fv(pass.uniform('uDaylight'), daylight);
      gl.uniform4fv(pass.uniform('uBones'), bones);
      gl.uniform4fv(pass.uniform('uEyes'), face.eyes);
      gl.uniform4fv(pass.uniform('uSockets'), face.sockets);
      gl.uniform4fv(pass.uniform('uBrows'), face.brows);
      gl.uniform2fv(pass.uniform('uBrowShift'), face.browShift);
      gl.uniform4fv(pass.uniform('uLook'), face.look);
      gl.uniform2fv(pass.uniform('uGlint'), face.glint);
      gl.uniform2fv(pass.uniform('uStretch'), face.stretch);
      gl.uniform4fv(pass.uniform('uMouth'), face.mouth);
      gl.uniform2fv(pass.uniform('uStroke'), face.stroke);
      gl.drawElements(gl.TRIANGLES, body.header.indices, gl.UNSIGNED_SHORT, 0);
    },
  };
}

function createPropsPass(gl: ModelGraphics, props: Geometry<PropsHeader>) {
  const { header } = props;
  const pass = createPass(
    gl,
    { vertex: propsVertex(header.materials.length), fragment: PROPS_FRAGMENT },
    props,
    { attributes: PROP_VERTEX, stride: PROP_STRIDE },
    PROP_UNIFORMS
  );
  if (!pass) return null;
  const { colours, turned } = paintTables(header.materials);
  const one = (draw: PropDraw) => {
    const range = header.parts[draw.part];
    if (!range) return;
    gl.uniform4fv(pass.uniform('uPlace'), draw.place);
    gl.uniform4fv(pass.uniform('uTint'), draw.tint);
    gl.uniform4fv(pass.uniform('uBeat'), draw.beat);
    gl.drawElements(gl.TRIANGLES, range[1], gl.UNSIGNED_SHORT, range[0] * INDEX_BYTES);
  };
  const layer = (list: DrawList, wanted: PropDraw['layer']) => {
    for (let i = 0; i < list.count; i += 1) if (list.draws[i].layer === wanted) one(list.draws[i]);
  };
  return {
    dispose: pass.dispose,
    draw({ props: list, view, pixel, daylight }: Picture) {
      pass.use();
      gl.uniform1f(pass.uniform('uScale'), header.scale);
      gl.uniform1f(pass.uniform('uCoordinates'), header.uvScale);
      gl.uniform4fv(pass.uniform('uColours'), colours);
      gl.uniform4fv(pass.uniform('uTurned'), turned);
      gl.uniform4fv(pass.uniform('uView'), view);
      gl.uniform1f(pass.uniform('uPixel'), pixel);
      gl.uniform2fv(pass.uniform('uDaylight'), daylight);
      layer(list, 'solid');
      // Clear things are laid over what is there and hide nothing behind them.
      gl.enable(gl.BLEND);
      gl.depthMask(false);
      layer(list, 'clear');
      gl.depthMask(true);
      gl.disable(gl.BLEND);
    },
  };
}

export function createModelGpu(gl: ModelGraphics, body: Geometry<BodyHeader>): ModelGpu | null {
  const bodyPass = createBodyPass(gl, body);
  if (!bodyPass) return null;
  let propsPass: ReturnType<typeof createPropsPass> = null;
  return {
    addProps(props) {
      propsPass ??= createPropsPass(gl, props);
      return propsPass !== null;
    },
    draw(picture) {
      gl.viewport(0, 0, picture.width, picture.height);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.CULL_FACE);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      bodyPass.draw(picture);
      if (picture.props.count > 0) propsPass?.draw(picture);
    },
    dispose() {
      bodyPass.dispose();
      propsPass?.dispose();
    },
  };
}
