/**
 * The living companion on its own canvas.
 *
 * It owns a graphics context and nothing that ticks: the writer calls it once for each
 * frame of the shared clock (`rig/scheduler.ts`), and it draws at most one picture for it.
 * Whatever goes wrong (no graphics card, a lost context, a file that does not come), the
 * still picture behind the canvas stays on screen.
 */
import { openNativeContext, releaseNativeContext } from '../volume/context-lifetime';
import { modelAssets, type ModelCharacter } from './catalogue';
import { createComposer, type Composer, type Moment } from './composer';
import { BODY_FRAMING, sameFraming, type Framing } from './framing';
import {
  loadBody,
  loadProps,
  type BodyHeader,
  type Geometry,
  type PropsHeader,
} from './geometry-file';
import { createModelGpu, type ModelGpu, type ModelGraphics } from './gpu';
import type { Painter } from './painter';

/** A sharper picture than this is not seen, and costs more than it shows. */
const MAX_DENSITY = 2;
const MAX_SIDE = 1024;
/** A file that did not come is asked for again after this long, never at every frame. */
export const RETRY_MS = 30_000;

/** Ask for a file until it comes; the answer may be asked for at every frame. */
function patiently<T>(load: () => Promise<T>, received: (file: T) => void) {
  let asked = false,
    notBefore = 0;
  return () => {
    if (asked || performance.now() < notBefore) return;
    asked = true;
    load().then(received, () => {
      asked = false;
      notBefore = performance.now() + RETRY_MS;
    });
  };
}

/** Give the canvas the part of the scene it must show, at the density of the screen. */
function frameCanvas(canvas: HTMLCanvasElement, framing: Framing, fontSize: number) {
  const width = framing.right - framing.left,
    height = framing.bottom - framing.top;
  const ratio = Number.isFinite(window.devicePixelRatio) ? window.devicePixelRatio : 1;
  const density = Math.min(
    fontSize * Math.min(MAX_DENSITY, Math.max(1, ratio)),
    MAX_SIDE / Math.max(width, height)
  );
  const columns = Math.max(1, Math.round(width * density)),
    rows = Math.max(1, Math.round(height * density));
  // Assigning a size empties the canvas, even when it is the same.
  if (canvas.width !== columns) canvas.width = columns;
  if (canvas.height !== rows) canvas.height = rows;
  canvas.style.left = `calc(50% + ${framing.left}em)`;
  canvas.style.top = `calc(50% + ${framing.top}em)`;
  canvas.style.width = `${width}em`;
  canvas.style.height = `${height}em`;
}

export function createLivePainter(
  canvas: HTMLCanvasElement,
  character: ModelCharacter,
  shown: (live: boolean) => void,
  openContext: (canvas: HTMLCanvasElement) => ModelGraphics | null = openNativeContext
): Painter {
  const assets = modelAssets(character);
  let active = true,
    visible = true,
    still = false,
    fontSize = 16,
    framed = false;
  let framing: Framing = BODY_FRAMING;
  let last: Moment | null = null;
  let body: Geometry<BodyHeader> | null = null,
    props: Geometry<PropsHeader> | null = null,
    composer: Composer | null = null,
    gl: ModelGraphics | null = null,
    gpu: ModelGpu | null = null;

  const start = () => {
    if (!active || gpu || !body) return;
    gl ??= openContext(canvas);
    if (!gl || gl.isContextLost()) return;
    composer ??= createComposer(body.header);
    gpu = createModelGpu(gl, body);
    if (props) gpu?.addProps(props);
    framed = false;
    composer.forget();
    repaint();
  };

  // Without its body the companion is its still picture; without its props, it is bare.
  const askBody = patiently(
    () => loadBody(assets.body),
    loaded => {
      body = loaded;
      start();
    }
  );
  const askProps = patiently(
    () => loadProps(assets.props),
    loaded => {
      props = loaded;
      if (!active || !gpu?.addProps(loaded)) return;
      composer?.forget();
      repaint();
    }
  );

  const paint = (moment: Moment): boolean => {
    last = moment;
    if (!active || !visible || document.hidden) return false;
    if (!body) askBody();
    if (!gpu || !composer) return false;
    const needs = composer.compose(moment, !still);
    if (composer.surrounding > 0) askProps();
    if (!framed || !sameFraming(needs.framing, framing)) {
      framing = needs.framing;
      frameCanvas(canvas, framing, fontSize);
      composer.forget();
      framed = true;
    }
    if (composer.changed()) {
      gpu.draw(composer.picture(canvas.width, canvas.height, framing));
      shown(true);
    }
    return needs.quick;
  };

  const repaint = () => {
    if (last) paint(last);
  };

  const lost = (event: Event) => {
    // Without this, the browser never offers the context back.
    event.preventDefault();
    gpu = null;
    shown(false);
  };
  canvas.addEventListener('webglcontextlost', lost);
  canvas.addEventListener('webglcontextrestored', start);

  askBody();

  return {
    paint,
    setVisible(next) {
      visible = next;
      if (next) repaint();
    },
    setReducedMotion(next) {
      still = next;
      composer?.forget();
      repaint();
    },
    resize(size) {
      if (size === fontSize && framed) return;
      fontSize = size;
      framed = false;
      repaint();
    },
    dispose() {
      if (!active) return;
      active = false;
      canvas.removeEventListener('webglcontextlost', lost);
      canvas.removeEventListener('webglcontextrestored', start);
      gpu?.dispose();
      gpu = null;
      shown(false);
      // The same canvas may be bound again at once; its context goes with it only when the
      // page has let go of it.
      if (!canvas.isConnected) releaseNativeContext(gl);
    },
  };
}
