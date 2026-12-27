/**
 * Every still portrait of a page, painted by ONE graphics context.
 *
 * A conversation shows as many faces as it has answers, and a browser keeps about sixteen
 * graphics contexts alive. So one hidden canvas draws each face in turn, once, and copies
 * it onto the portrait's own flat canvas. A still portrait costs nothing afterwards.
 */
import { openNativeContext, releaseNativeContext } from '../volume/context-lifetime';
import { castOf, type Wearer } from './cast';
import { modelAssets } from './catalogue';
import { createComposer, type Moment } from './composer';
import { BODY_FRAMING } from './framing';
import { loadBody, type BodyHeader, type Geometry } from './geometry-file';
import { createModelGpu, whenMade, type ModelGpu, type ModelGraphics } from './gpu';
import { AT_ITS_PLACE, type Painter } from './painter';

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

/** `opened` is told when it can paint: the card may take a while, and the page goes on. */
function createStudio(
  wearer: Wearer,
  body: Geometry<BodyHeader>,
  openContext: OpenContext,
  opened: () => void
) {
  const canvas = document.createElement('canvas');
  const cast = castOf(wearer),
    composer = createComposer(body, cast);
  const gl = openContext(canvas);
  let gpu: ModelGpu | null = null;
  const open = () => {
    const made = gl && createModelGpu(gl, body, cast.look);
    gpu = made;
    if (made) whenMade(made, () => gpu === made, opened);
  };
  const lost = (event: Event) => {
    event.preventDefault();
    gpu = null;
  };
  canvas.addEventListener('webglcontextlost', lost);
  canvas.addEventListener('webglcontextrestored', open);
  open();
  return {
    /** Whether who sits now is painted now. */
    get opened() {
      return gpu?.drawable ?? false;
    },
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
      canvas.removeEventListener('webglcontextrestored', open);
      gpu?.dispose();
      gpu = null;
      releaseNativeContext(gl);
    },
  };
}

/** The studio of one companion: opened by its first portrait, closed with its last one. */
function createSittings(wearer: Wearer) {
  const waiting = new Map<HTMLCanvasElement, Sitting>();
  let studio: ReturnType<typeof createStudio> | null = null;
  let guests = 0,
    frame: number | null = null;

  const pump = () => {
    frame = null;
    // closed meanwhile: who waits is painted when it opens again
    if (!studio?.opened) return;
    const until = performance.now() + SLICE_MS;
    for (const [target, sitting] of waiting) {
      waiting.delete(target);
      studio.paint(sitting);
      if (performance.now() > until) break;
    }
    if (waiting.size > 0) schedule();
  };
  const schedule = () => {
    if (studio?.opened && waiting.size > 0) frame ??= requestAnimationFrame(pump);
  };

  return {
    enter(openContext: OpenContext) {
      guests += 1;
      loadBody(modelAssets(wearer.character, wearer.variant).body).then(
        body => {
          if (guests === 0) return;
          studio ??= createStudio(wearer, body, openContext, schedule);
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

const studios = new Map<string, ReturnType<typeof createSittings>>();

export function createPortraitPainter(
  target: HTMLCanvasElement,
  wearer: Wearer,
  shown: (painted: boolean) => void,
  openContext: OpenContext = openNativeContext
): Painter {
  // six screens share one body, and each has a face of its own
  const name = `${wearer.character}/${wearer.variant}`;
  const sittings = studios.get(name) ?? createSittings(wearer);
  studios.set(name, sittings);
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
      return AT_ITS_PLACE;
    },
    setVisible() {},
    setReducedMotion() {},
    setRoom() {},
    takesTurn: () => false,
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
