/**
 * The living companion on its own canvas.
 *
 * It owns a graphics context and nothing that ticks: the writer calls it once for each
 * frame of the shared clock (`rig/scheduler.ts`), and it draws at most one picture for it.
 * Whatever goes wrong (no graphics card, a lost context, a file that does not come), the
 * still picture behind the canvas stays on screen.
 *
 * Its life (the scenes it plays by itself, what the person's hand does to it) is fetched apart,
 * once it is seen, and only where a companion has one (`life.ts`).
 */
import type { BodyBox, BodyViewport } from '../body-motion-geometry';
import type { EyeRig } from '../rig/runtime';
import { openNativeContext, releaseNativeContext } from '../volume/context-lifetime';
import { castOf, type Wearer } from './cast';
import { modelAssets } from './catalogue';
import { createComposer, type Composer, type Moment } from './composer';
import { BODY_FRAMING, sameFraming, type Framing } from './framing';
import {
  loadBody,
  loadProps,
  type BodyHeader,
  type Geometry,
  type PropsHeader,
} from './geometry-file';
import { createModelGpu, whenMade, type ModelGpu, type ModelGraphics } from './gpu';
import type { Life } from './life';
import { AT_ITS_PLACE, type Painter, type Shown } from './painter';

/** A sharper picture than this is not seen, and costs more than it shows. */
const MAX_DENSITY = 2;
const MAX_SIDE = 1024;
/** A file that did not come is asked for again after this long, never at every frame. */
export const RETRY_MS = 30_000;

/** Ask for something until it comes; it may be asked for at every frame. */
function patiently<T>(load: () => Promise<T>, received: (it: T) => void) {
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

/** A life that does not come keeps nobody waiting longer than this. */
const COMES_WITHIN_MS = 1500;

/** The props of a companion, file after file: its garments, the weather, what its scenes use. */
const PROP_FILES = ['garments', 'weather', 'theatre'] as const;
type PropFile = (typeof PROP_FILES)[number];

export interface LiveOptions {
  readonly shown: (live: boolean) => void;
  /** Where its life is lived, and the rig it lends its faces to; `null` for a companion that
   * only performs what the rig plays (a preview, a portrait, a public page). */
  readonly lives?: {
    readonly root: HTMLElement;
    readonly rig: EyeRig;
    readonly name: string;
    /** It is about to come in by itself: nothing is shown before its life has begun. */
    readonly comesIn: boolean;
  } | null;
  readonly openContext?: (canvas: HTMLCanvasElement) => ModelGraphics | null;
}

export function createLivePainter(
  canvas: HTMLCanvasElement,
  wearer: Wearer,
  { shown, lives = null, openContext = openNativeContext }: LiveOptions
): Painter {
  const assets = modelAssets(wearer.character, wearer.variant),
    cast = castOf(wearer);
  let active = true,
    visible = true,
    still = false,
    fontSize = 16,
    framed = false;
  const born = performance.now();
  /** It is on its way in: showing it at its place first would spoil its entrance. */
  const awaited = () =>
    lives !== null &&
    lives.comesIn &&
    !life &&
    !still &&
    performance.now() - born < COMES_WITHIN_MS;
  let framing: Framing = BODY_FRAMING;
  let room: readonly [BodyBox, BodyViewport] | null = null;
  let last: Moment | null = null;
  let body: Geometry<BodyHeader> | null = null,
    composer: Composer | null = null,
    life: Life | null = null,
    gl: ModelGraphics | null = null,
    gpu: ModelGpu | null = null;
  const props = new Map<PropFile, Geometry<PropsHeader>>();

  const start = () => {
    if (!active || gpu || !body) return;
    gl ??= openContext(canvas);
    if (!gl || gl.isContextLost()) return;
    composer ??= createComposer(body, { ...cast, told: what => life?.told(what) });
    gpu = createModelGpu(gl, body, cast.look);
    for (const file of props.values()) gpu?.addProps(file);
    framed = false;
    shownWhenMade();
  };
  /** The page goes on while the card makes what it was given; then it is shown at once. */
  const shownWhenMade = () => {
    const made = gpu;
    if (!made) return;
    whenMade(
      made,
      () => active && gpu === made,
      () => {
        if (made.drawable) {
          composer?.forget();
          repaint();
          return;
        }
        // the card refused it: the still picture is what this page shows
        made.dispose();
        gpu = null;
      }
    );
  };

  // Without its body the companion is its still picture; without its props, it is bare.
  const askBody = patiently(
    () => loadBody(assets.body),
    loaded => {
      body = loaded;
      start();
    }
  );
  const arrived = (name: PropFile, file: Geometry<PropsHeader>) => {
    props.set(name, file);
    const { knot, ends, band } = file.header.places;
    if (name === 'garments' && knot && ends && band) composer?.wear({ knot, ends, band });
    if (!active || !gpu) return;
    gpu.addProps(file);
    shownWhenMade();
  };
  const askProps: Readonly<Record<PropFile, () => void>> = {
    garments: patiently(
      () => loadProps(assets.garments),
      file => arrived('garments', file)
    ),
    weather: patiently(
      () => loadProps(assets.weather),
      file => arrived('weather', file)
    ),
    theatre: patiently(
      () => loadProps(assets.theatre),
      file => arrived('theatre', file)
    ),
  };
  const askLife = patiently(
    () => import('./life'),
    ({ bindLife }) => {
      if (!active || !composer || !lives) return;
      life = bindLife({
        ...lives,
        at: room,
        theatre: composer.theatre,
        still: () => still,
        ready: () => {
          askProps.theatre();
          return props.has('theatre') && gpu !== null && !gpu.pending;
        },
      });
      life.setVisible(visible);
      repaint();
    }
  );

  /** What keeps it at its still picture for this frame, asking for what it lacks; `null`: nothing. */
  const held = (): Shown | null => {
    if (!active || !visible || document.hidden) return AT_ITS_PLACE;
    if (!body) askBody();
    if (!gpu?.drawable || !composer) return AT_ITS_PLACE;
    if (lives && !still) askLife();
    return awaited() ? { ...AT_ITS_PLACE, quick: true } : null;
  };
  /** Gives the canvas the room the picture needs, and draws it when something visible moved. */
  const show = (made: ModelGpu, composing: Composer, wanted: Framing) => {
    if (!framed || !sameFraming(wanted, framing)) {
      framing = wanted;
      frameCanvas(canvas, framing, fontSize);
      composing.forget();
      framed = true;
    }
    if (!composing.changed()) return;
    made.draw(composing.picture(canvas.width, canvas.height, framing));
    shown(true);
  };

  const paint = (moment: Moment): Shown => {
    last = moment;
    const waiting = held();
    if (waiting || !gpu || !composer) return waiting ?? AT_ITS_PLACE;
    if (!still) life?.step(moment.elapsed);
    const needs = composer.compose(moment, !still);
    for (const name of PROP_FILES) if (needs.files[name]) askProps[name]();
    show(gpu, composer, needs.framing);
    const { actor, face } = composer.theatre;
    return { quick: needs.quick, footing: actor.footing, face };
  };

  const repaint = () => {
    // what is drawn again is not a moment more
    if (last) paint({ ...last, elapsed: 0 });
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
      life?.setVisible(next);
      if (next) repaint();
    },
    setReducedMotion(next) {
      still = next;
      composer?.theatre.stop();
      composer?.forget();
      repaint();
    },
    resize(size) {
      if (size === fontSize && framed) return;
      fontSize = size;
      framed = false;
      repaint();
    },
    setRoom(...next) {
      room = next;
      life?.setRoom(...next);
    },
    takesTurn: () => !still && (life?.takesTurn() ?? false),
    dispose() {
      if (!active) return;
      active = false;
      life?.dispose();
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
