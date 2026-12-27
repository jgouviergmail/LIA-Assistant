/**
 * The graphics side of a 3D companion: one program for its body, one for every file of props.
 * It owns what it uploads and draws one picture when it is asked to. A refusal of the graphics
 * card is an answer, not an exception: the caller keeps the still picture.
 *
 * A card takes its time to make a program, half a second for the richest body. The browsers that
 * can make it beside the page are asked whether it is done (`whenMade`), never waited for.
 */
import type { NativeContextRelease } from '../volume/context-lifetime';
import { bodyTables, type BodyKind, type Palette } from './body-paints';
import { linearColour } from './colour';
import type { FaceSpec, FaceUniform, FaceUniforms } from './faces';
import { STRIDE, type BodyHeader, type Geometry, type PropsHeader } from './geometry-file';
import type { Matrix } from './matrix';
import { paintTables } from './prop-paints';
import type { DrawList, PropDraw } from './scene/draws';
import { bodyFragment, bodyVertex, type FaceKind } from './shaders/body';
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
  | 'CW'
  | 'CCW'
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
  | 'uniform3fv'
  | 'uniform4fv'
  | 'drawElements'
  | 'viewport'
  | 'enable'
  | 'disable'
  | 'frontFace'
  | 'blendFunc'
  | 'depthMask'
  | 'clearColor'
  | 'clear'
  | 'isContextLost'
> &
  NativeContextRelease & {
    /** A program is made beside the page where a browser has this. */
    getExtension(
      name: 'KHR_parallel_shader_compile'
    ): Pick<KHR_parallel_shader_compile, 'COMPLETION_STATUS_KHR'> | null;
    /** A context lost meanwhile refuses these, whatever the newer DOM types say. */
    createProgram(): WebGLProgram | null;
    createBuffer(): WebGLBuffer | null;
  };

/** What one body is painted with, and the face it wears. */
export interface BodyLook {
  readonly palette: Palette;
  readonly face: FaceSpec;
}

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
  /** Something is still being made. */
  readonly pending: boolean;
  /** Its body may be drawn. It never may, once nothing is pending, on a card that refused it. */
  readonly drawable: boolean;
  /** Props arrive later, file after file, if they ever do: the body is drawn without them
   * until then. */
  addProps(props: Geometry<PropsHeader>): void;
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
const SHARED: readonly Attribute[] = [
  ['aPosition', 3, 'SHORT', true, 0],
  ['aBoneMaterial', 2, 'UNSIGNED_BYTE', false, 6],
  ['aNormal', 3, 'BYTE', true, 8],
  ['aSky', 1, 'UNSIGNED_BYTE', true, 11],
];
const BODY_VERTEX: readonly Attribute[] = [...SHARED, ['aMore', 4, 'UNSIGNED_BYTE', true, 12]];
const PROP_VERTEX: readonly Attribute[] = [
  ...SHARED,
  ['aCoordinates', 2, 'UNSIGNED_SHORT', true, 12],
];

/** How far the making of a program is. */
type Progress = 'coming' | 'there' | 'refused';

/** One program, with its uniforms found once; what it draws is bound by whoever uses it. */
function createProgram<Name extends string>(
  gl: ModelGraphics,
  sources: { vertex: string; fragment: string },
  layout: readonly Attribute[],
  uniforms: readonly Name[]
) {
  const program = gl.createProgram();
  if (!program) return null;
  // a browser follows what it makes once it has been asked to, never what it made before
  const beside = gl.getExtension('KHR_parallel_shader_compile');
  const shaders = [
    [gl.VERTEX_SHADER, sources.vertex],
    [gl.FRAGMENT_SHADER, sources.fragment],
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
  let known: Progress = 'coming';
  const progress = (): Progress => {
    if (known !== 'coming') return known;
    if (beside && !gl.getProgramParameter(program, beside.COMPLETION_STATUS_KHR)) return known;
    known = gl.getProgramParameter(program, gl.LINK_STATUS) ? 'there' : 'refused';
    return known;
  };
  /** Found the first time it is used: to ask sooner would be to wait for it. */
  let found: {
    attributes: readonly (readonly [at: number, attribute: Attribute])[];
    uniforms: ReadonlyMap<Name, WebGLUniformLocation | null>;
  } | null = null;
  const places = () =>
    (found ??= {
      attributes: layout.map(
        attribute => [gl.getAttribLocation(program, attribute[0]), attribute] as const
      ),
      uniforms: new Map(uniforms.map(name => [name, gl.getUniformLocation(program, name)])),
    });
  return {
    progress,
    uniform: (name: Name) => places().uniforms.get(name) ?? null,
    /** Draw with it what this mesh holds. */
    use(mesh: Mesh) {
      gl.useProgram(program);
      mesh.bind();
      for (const [location, [, size, type, normalized, offset]] of places().attributes) {
        if (location < 0) continue;
        gl.enableVertexAttribArray(location);
        gl.vertexAttribPointer(location, size, gl[type], normalized, STRIDE, offset);
      }
    },
    dispose: () => gl.deleteProgram(program),
  };
}

interface Mesh {
  bind(): void;
  dispose(): void;
}
/** The points and the triangles of one file, on the card. */
function createMesh(
  gl: ModelGraphics,
  geometry: { vertices: Uint8Array<ArrayBuffer>; triangles: Uint8Array<ArrayBuffer> }
): Mesh | null {
  const vertices = gl.createBuffer(),
    triangles = gl.createBuffer();
  const mesh: Mesh = {
    bind() {
      gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, triangles);
    },
    dispose() {
      gl.deleteBuffer(vertices);
      gl.deleteBuffer(triangles);
    },
  };
  if (!vertices || !triangles) {
    mesh.dispose();
    return null;
  }
  mesh.bind();
  gl.bufferData(gl.ARRAY_BUFFER, geometry.vertices, gl.STATIC_DRAW);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, geometry.triangles, gl.STATIC_DRAW);
  return mesh;
}

const BODY_UNIFORMS = [
  'uBones',
  'uScale',
  'uView',
  'uPixel',
  'uDaylight',
  'uColours',
  'uDeeps',
  'uEdges',
  'uFaceOn',
  'uFit',
  'uFitMore',
  'uBrowInk',
  'uLashInk',
  'uLipInk',
] as const;
const EVERY_FACE = [
  'uEyes',
  'uSockets',
  'uBrows',
  'uBrowShift',
  'uLook',
  'uGlint',
  'uStretch',
] as const satisfies readonly FaceUniform[];
const PANEL = [
  'uEyes',
  'uSockets',
  'uBrows',
  'uBrowShift',
  'uCorners',
  'uLids',
  'uHold',
  'uLip',
  'uLipMore',
  'uMouthAt',
] as const satisfies readonly FaceUniform[];
const LIPS = ['uLip', 'uLipMore', 'uTeeth', 'uMouthAt'] as const satisfies readonly FaceUniform[];
/** What each kind of face reads of a frame. */
const FACE_UNIFORMS: Readonly<Record<FaceKind, readonly FaceUniform[]>> = {
  glass: [...EVERY_FACE, 'uMouth', 'uStroke'],
  skin: [...EVERY_FACE, ...LIPS],
  panel: ['uLook', ...PANEL],
  strokes: ['uLook', ...PANEL, 'uPathLeft', 'uPathRight', 'uPen'],
};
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

/** The material that carries the face, on every body that has one drawn on its skin. */
const FACE_MATERIAL = 'face';

/** A uniform is as wide as what the rig's reading fills it with. */
function setNumbers(gl: ModelGraphics, at: WebGLUniformLocation | null, values: Float32Array) {
  if (values.length === 2) gl.uniform2fv(at, values);
  else gl.uniform4fv(at, values);
}

/** What a shader needs of a face beside its eyes. */
function restOfFit(face: FaceSpec): readonly number[] {
  if (face.kind === 'panel') return [0, 0, 0, 0];
  const lashes = face.lashes ? 1 : 0;
  return face.kind === 'skin'
    ? [face.mouthZ, face.mouthHalf, face.mouthTall, lashes]
    : [face.mouthZ, face.shutLine, 0, lashes];
}

function createBodyPass(gl: ModelGraphics, body: Geometry<BodyHeader>, look: BodyLook) {
  const { header } = body;
  const { palette, face } = look;
  const { colours, deeps, edges } = bodyTables(header.materials, palette);
  const kinds = new Set<BodyKind>(header.materials.map(name => palette[name].kind));
  const drawn: FaceKind =
    face.kind === 'panel' && face.drawing === 'stroke' ? 'strokes' : face.kind;
  const read = FACE_UNIFORMS[drawn];
  const mesh = createMesh(gl, body);
  const pass = createProgram<(typeof BODY_UNIFORMS)[number] | FaceUniform>(
    gl,
    {
      vertex: bodyVertex(header.bones.length, header.materials.length, kinds.has('neon')),
      fragment: bodyFragment([...kinds], drawn),
    },
    BODY_VERTEX,
    [...BODY_UNIFORMS, ...read]
  );
  const dispose = () => {
    mesh?.dispose();
    pass?.dispose();
  };
  if (!mesh || !pass) {
    dispose();
    return null;
  }
  const fit = new Float32Array(
    face.kind === 'panel'
      ? [face.panelZ, face.panelWide, face.panelTall, face.em]
      : [face.eyeX, face.eyeZ, face.eyeHalfWidth, face.eyeHalfHeight]
  );
  const fitMore = new Float32Array(restOfFit(face));
  const inks =
    face.kind === 'skin'
      ? ([
          ['uBrowInk', new Float32Array(linearColour(face.browInk))],
          ['uLashInk', new Float32Array(linearColour(face.lashInk))],
          ['uLipInk', new Float32Array(linearColour(face.lipInk))],
        ] as const)
      : [];
  return {
    dispose,
    progress: pass.progress,
    draw({ bones, face: seen, view, pixel, daylight }: Picture) {
      pass.use(mesh);
      gl.uniform1f(pass.uniform('uScale'), header.scale);
      gl.uniform1f(pass.uniform('uFaceOn'), header.materials.indexOf(FACE_MATERIAL));
      gl.uniform4fv(pass.uniform('uView'), view);
      gl.uniform1f(pass.uniform('uPixel'), pixel);
      gl.uniform2fv(pass.uniform('uDaylight'), daylight);
      gl.uniform4fv(pass.uniform('uColours'), colours);
      gl.uniform4fv(pass.uniform('uDeeps'), deeps);
      gl.uniform4fv(pass.uniform('uEdges'), edges);
      gl.uniform4fv(pass.uniform('uBones'), bones);
      gl.uniform4fv(pass.uniform('uFit'), fit);
      gl.uniform4fv(pass.uniform('uFitMore'), fitMore);
      for (const [name, ink] of inks) gl.uniform3fv(pass.uniform(name), ink);
      for (const name of read) setNumbers(gl, pass.uniform(name), seen[name]);
      gl.drawElements(gl.TRIANGLES, header.indices, gl.UNSIGNED_SHORT, 0);
    },
  };
}

/** The most materials one file of props may name: their program is the same for all. */
export const MOST_PROP_MATERIALS = 32;

/** Everything that surrounds the body: one program, and the mesh of each file that came. */
function createPropsPass(gl: ModelGraphics) {
  const pass = createProgram(
    gl,
    { vertex: propsVertex(MOST_PROP_MATERIALS), fragment: PROPS_FRAGMENT },
    PROP_VERTEX,
    PROP_UNIFORMS
  );
  if (!pass) return null;
  const files = new Map<
    Geometry<PropsHeader>,
    { readonly mesh: Mesh; readonly paints: ReturnType<typeof paintTables> }
  >();
  const one = ({ parts }: PropsHeader, draw: PropDraw) => {
    const range = parts[draw.part];
    if (!range) return;
    // a thing seen in a mirror shows the other side of its triangles
    gl.frontFace(reversed(draw.place) ? gl.CW : gl.CCW);
    gl.uniform4fv(pass.uniform('uPlace'), draw.place);
    gl.uniform4fv(pass.uniform('uTint'), draw.tint);
    gl.uniform4fv(pass.uniform('uBeat'), draw.beat);
    gl.drawElements(gl.TRIANGLES, range[1], gl.UNSIGNED_SHORT, range[0] * INDEX_BYTES);
  };
  return {
    progress: pass.progress,
    add(props: Geometry<PropsHeader>) {
      if (files.has(props)) return;
      const mesh = createMesh(gl, props);
      if (mesh) files.set(props, { mesh, paints: paintTables(props.header.materials) });
    },
    dispose() {
      pass.dispose();
      for (const { mesh } of files.values()) mesh.dispose();
    },
    draw({ props: list, view, pixel, daylight }: Picture, wanted: PropDraw['layer']) {
      for (const [{ header }, { mesh, paints }] of files) {
        pass.use(mesh);
        gl.uniform1f(pass.uniform('uScale'), header.scale);
        gl.uniform1f(pass.uniform('uCoordinates'), header.uvScale);
        gl.uniform4fv(pass.uniform('uColours'), paints.colours);
        gl.uniform4fv(pass.uniform('uTurned'), paints.turned);
        gl.uniform4fv(pass.uniform('uView'), view);
        gl.uniform1f(pass.uniform('uPixel'), pixel);
        gl.uniform2fv(pass.uniform('uDaylight'), daylight);
        for (let i = 0; i < list.count; i += 1)
          if (list.draws[i].layer === wanted) one(header, list.draws[i]);
      }
      gl.frontFace(gl.CCW);
    },
  };
}

/** Whether a transform turns things inside out, as a mirror does. */
function reversed(m: Readonly<Matrix>): boolean {
  const turns =
    m[0] * (m[5] * m[10] - m[6] * m[9]) -
    m[1] * (m[4] * m[10] - m[6] * m[8]) +
    m[2] * (m[4] * m[9] - m[5] * m[8]);
  return turns < 0;
}

export function createModelGpu(
  gl: ModelGraphics,
  body: Geometry<BodyHeader>,
  look: BodyLook
): ModelGpu | null {
  const bodyPass = createBodyPass(gl, body, look);
  if (!bodyPass) return null;
  /** Asked for by the first file of props; a companion in plain weather never needs it. */
  let around: ReturnType<typeof createPropsPass> = null;
  return {
    get pending() {
      return bodyPass.progress() === 'coming' || around?.progress() === 'coming';
    },
    get drawable() {
      return bodyPass.progress() === 'there';
    },
    addProps(props) {
      around ??= createPropsPass(gl);
      around?.add(props);
    },
    draw(picture) {
      gl.viewport(0, 0, picture.width, picture.height);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.CULL_FACE);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      bodyPass.draw(picture);
      if (picture.props.count === 0 || around?.progress() !== 'there') return;
      around.draw(picture, 'solid');
      // Clear things are laid over what is there and hide nothing behind them.
      gl.enable(gl.BLEND);
      gl.depthMask(false);
      around.draw(picture, 'clear');
      gl.depthMask(true);
      gl.disable(gl.BLEND);
    },
    dispose() {
      bodyPass.dispose();
      around?.dispose();
    },
  };
}

/**
 * Calls back once everything the card was making is made: at once where it made the page wait,
 * or some frames later, unless by then nobody wants it any more.
 */
export function whenMade(gpu: ModelGpu, wanted: () => boolean, made: () => void) {
  if (!wanted()) return;
  if (gpu.pending) requestAnimationFrame(() => whenMade(gpu, wanted, made));
  else made();
}
