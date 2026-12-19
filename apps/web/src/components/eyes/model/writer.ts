/**
 * The rig's writer for a 3D companion: the same frames, read by a painter instead of a
 * drawing made of HTML.
 *
 * The page keeps only what is really the page's: the one transform that carries the whole
 * body when it hops or leans, its shadow on the ground, and the night's moon behind it.
 * Everything else (body, face, garments, weather, signs) is in the picture. The painters and
 * their shapes are fetched by the first page that shows a 3D companion, by no other.
 */
import type { RigWriter } from '../rig/writer';
import { createAmbientPropWriter } from '../rig/ambient-prop-writer';
import { createBodyStageWriter } from '../rig/body-stage-writer';
import { createChannelPublisher } from '../rig/channel-publisher';
import type { ChannelKey } from '../rig/channels';
import { prefersReducedMotion } from '@/lib/utils/motion';
import { MODELS, type ModelCharacter } from './catalogue';
import { deferredPainter, type Painter } from './painter';
import { createSignClock } from './sign-clock';

/** What the sheet still reads under a 3D companion: its shadow and its moon. */
export const MODEL_CSS_CHANNELS = [
  'mass',
  'headYaw',
  'bodyShadowScale',
  'bodyShadowOpacity',
  'weatherNight',
] as const satisfies readonly ChannelKey[];

/** What is on screen: the still picture, a painted portrait, or the living model. */
export type ModelPresence = 'picture' | 'portrait' | 'live';

type Loader = (
  root: HTMLElement,
  character: ModelCharacter,
  say: (p: ModelPresence) => void
) => Painter;

function canvasOf(root: HTMLElement, kind: 'portrait' | 'live'): HTMLCanvasElement {
  const canvas = root.querySelector<HTMLCanvasElement>(`[data-model-canvas='${kind}']`);
  if (!canvas) throw new Error(`a 3D companion without its ${kind} canvas`);
  return canvas;
}

const livePainter: Loader = (root, character, say) => {
  const canvas = canvasOf(root, 'live');
  // What stands behind the living model if it goes: a portrait already painted, or the picture.
  const behind = root.dataset.model === 'portrait' ? 'portrait' : 'picture';
  return deferredPainter(async () => {
    const { createLivePainter } = await import('./live-painter');
    return createLivePainter(canvas, character, live => say(live ? 'live' : behind));
  });
};

const portraitPainter: Loader = (root, character, say) => {
  const canvas = canvasOf(root, 'portrait');
  return deferredPainter(async () => {
    const { createPortraitPainter } = await import('./portrait-painter');
    return createPortraitPainter(canvas, character, () => say('portrait'));
  });
};

function createModelWriter(root: HTMLElement, character: ModelCharacter, load: Loader): RigWriter {
  const stage = createBodyStageWriter(root, MODELS[character].soles);
  const ambient = createAmbientPropWriter(root);
  const published = createChannelPublisher(root, MODEL_CSS_CHANNELS);
  const signs = createSignClock(root);
  const painter = load(root, character, presence => {
    if (root.dataset.model !== presence) root.dataset.model = presence;
  });
  let active = true,
    still = prefersReducedMotion();
  painter.setReducedMotion(still);
  painter.resize(parseFloat(getComputedStyle(root).fontSize) || 16);
  return {
    write(values, elapsedMs = 0) {
      if (!active) return false;
      ambient.write(values);
      stage.write(values);
      published.write(values);
      return painter.paint({ values, stage: stage.drawn(), ...signs.advance(elapsedMs, still) });
    },
    setBodyFrame(box, viewport) {
      stage.setFrame(box, viewport);
      painter.resize(box.fontSize);
    },
    setVisible(visible) {
      painter.setVisible(visible);
    },
    setReducedMotion(reduced) {
      still = reduced;
      painter.setReducedMotion(reduced);
    },
    reset() {
      stage.reset();
      ambient.reset();
      published.reset();
    },
    dispose() {
      active = false;
      ambient.dispose();
      painter.dispose();
    },
  };
}

type WriterFactory = (root: HTMLElement) => RigWriter;
const factories = (character: ModelCharacter) => ({
  live: (root: HTMLElement) => createModelWriter(root, character, livePainter),
  still: (root: HTMLElement) => createModelWriter(root, character, portraitPainter),
});

/** One writer per character and per way of showing it; their identity never changes, so a
 * render never binds the rig again. */
export const MODEL_WRITERS: Readonly<
  Record<ModelCharacter, { readonly live: WriterFactory; readonly still: WriterFactory }>
> = { bip3d: factories('bip3d') };
