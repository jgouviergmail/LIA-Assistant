/**
 * Every still portrait of a page, painted by ONE graphics context.
 *
 * A conversation shows as many faces as it has answers, and a browser keeps about sixteen
 * graphics contexts alive. So one hidden canvas draws each face in turn, once, and copies
 * it onto the portrait's own flat canvas. A still portrait costs nothing afterwards.
 */
import { openNativeContext, releaseNativeContext } from '../volume/context-lifetime';
import { modelAssets, type ModelCharacter } from './catalogue';
import { createComposer, type Moment } from './composer';
import { BODY_FRAMING } from './framing';
import { loadBody, type BodyHeader, type Geometry } from './geometry-file';
import { createModelGpu, type ModelGraphics } from './gpu';
import type { Painter } from './painter';

/** A long conversation paints its faces over several frames, this much at a time. */
const SLICE_MS = 4;
const MAX_DENSITY = 2;
const SPAN_EM = BODY_FRAMING.right - BODY_FRAMING.left;

interface Sitting {
  readonly target: HTMLCanvasElement;
  readonly side: number;
  readonly moment: Moment;
  readonly done: () => void;
}

type OpenContext = (canvas: HTMLCanvasElement) => ModelGraphics | null;

function createStudio(body: Geometry<BodyHeader>, openContext: OpenContext) {
  const canvas = document.createElement('canvas');
  const composer = createComposer(body.header);
  const gl = openContext(canvas);
  let gpu = gl && createModelGpu(gl, body);
  const lost = (event: Event) => {
    event.preventDefault();
    gpu = null;
  };
  const restored = () => {
    gpu = gl && createModelGpu(gl, body);
  };
  canvas.addEventListener('webglcontextlost', lost);
  canvas.addEventListener('webglcontextrestored', restored);
  return {
    paint({ target, side, moment, done }: Sitting) {
      const flat = target.getContext('2d');
      if (!gpu || !flat) return;
      if (canvas.width !== side) canvas.width = canvas.height = side;
      composer.compose(moment, false);
      gpu.draw(composer.picture(side, side, BODY_FRAMING));
      if (target.width !== side) target.width = target.height = side;
      else flat.clearRect(0, 0, side, side);
      flat.drawImage(canvas, 0, 0);
      done();
    },
    close() {
      canvas.removeEventListener('webglcontextlost', lost);
      canvas.removeEventListener('webglcontextrestored', restored);
      gpu?.dispose();
      releaseNativeContext(gl);
    },
  };
}

/** The studio of one character: opened by its first portrait, closed with its last one. */
function createSittings(character: ModelCharacter) {
  const waiting = new Map<HTMLCanvasElement, Sitting>();
  let studio: ReturnType<typeof createStudio> | null = null;
  let guests = 0,
    frame: number | null = null;

  const pump = () => {
    frame = null;
    const until = performance.now() + SLICE_MS;
    for (const [target, sitting] of waiting) {
      waiting.delete(target);
      studio?.paint(sitting);
      if (performance.now() > until) break;
    }
    if (waiting.size > 0) schedule();
  };
  const schedule = () => {
    if (studio) frame ??= requestAnimationFrame(pump);
  };

  return {
    enter(openContext: OpenContext) {
      guests += 1;
      loadBody(modelAssets(character).body).then(
        body => {
          if (guests === 0) return;
          studio ??= createStudio(body, openContext);
          schedule();
        },
        () => waiting.clear()
      );
    },
    sit(sitting: Sitting) {
      waiting.set(sitting.target, sitting);
      schedule();
    },
    leave(target: HTMLCanvasElement) {
      waiting.delete(target);
      guests -= 1;
      if (guests > 0) return;
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      studio?.close();
      studio = null;
    },
  };
}

const studios = new Map<ModelCharacter, ReturnType<typeof createSittings>>();

export function createPortraitPainter(
  target: HTMLCanvasElement,
  character: ModelCharacter,
  shown: (painted: boolean) => void,
  openContext: OpenContext = openNativeContext
): Painter {
  const sittings = studios.get(character) ?? createSittings(character);
  studios.set(character, sittings);
  sittings.enter(openContext);
  let active = true,
    fontSize = 16;
  let last: Moment | null = null;
  const ask = () => {
    if (!active || !last) return;
    const ratio = Number.isFinite(window.devicePixelRatio) ? window.devicePixelRatio : 1;
    const density = fontSize * Math.min(MAX_DENSITY, Math.max(1, ratio));
    sittings.sit({
      target,
      side: Math.max(1, Math.round(SPAN_EM * density)),
      moment: last,
      done: () => shown(true),
    });
  };
  return {
    paint(moment) {
      // The rig reuses its table of values: a portrait keeps the ones it was given.
      last = { ...moment, values: { ...moment.values } };
      ask();
      return false;
    },
    setVisible() {},
    setReducedMotion() {},
    resize(size) {
      if (size === fontSize) return;
      fontSize = size;
      ask();
    },
    dispose() {
      if (!active) return;
      active = false;
      sittings.leave(target);
    },
  };
}
