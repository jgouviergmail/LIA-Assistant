/**
 * The rig's writer for a 3D companion: the same frames, read by a painter instead of a
 * drawing made of HTML.
 *
 * The page keeps only what is really the page's: the transform that carries the picture when
 * the whole body goes far, its shade on the ground, and the night's moon behind it. Everything
 * else (body, face, garments, weather, signs, scenes) is in the picture. The painters and their
 * shapes are fetched by the first page that shows a 3D companion, by no other.
 */
import type { CreateRigWriter, RigWriter } from '../rig/writer';
import type { EyeRig } from '../rig/runtime';
import { createAmbientPropWriter } from '../rig/ambient-prop-writer';
import { createChannelPublisher } from '../rig/channel-publisher';
import type { ChannelKey } from '../rig/channels';
import type { SpiritVariant } from '@/components/spirit/catalogue';
import { prefersReducedMotion } from '@/lib/utils/motion';
import type { Wearer } from './cast';
import { bodyVariant, type ModelCharacter } from './catalogue';
import { deferredPainter, type Painter } from './painter';
import { createSignClock } from './sign-clock';
import { welcomeOf } from './stage-door';
import { createTravel } from './travel';

/** What the sheet still reads under a 3D companion: its moon. Its shade is `travel.ts`'s. */
export const MODEL_CSS_CHANNELS = ['weatherNight'] as const satisfies readonly ChannelKey[];

/** What is on screen: the still picture, a painted portrait, or the living model. `awaited`:
 * nothing for an instant, because it is about to come in by itself (`life.ts`). */
export type ModelPresence = 'picture' | 'portrait' | 'live' | 'awaited';

interface Booth {
  readonly root: HTMLElement;
  readonly rig: EyeRig | undefined;
  readonly wearer: Wearer;
  readonly say: (presence: ModelPresence) => void;
}
type Loader = (booth: Booth) => Painter;

function canvasOf(root: HTMLElement, kind: 'portrait' | 'live'): HTMLCanvasElement {
  const canvas = root.querySelector<HTMLCanvasElement>(`[data-model-canvas='${kind}']`);
  if (!canvas) throw new Error(`a 3D companion without its ${kind} canvas`);
  return canvas;
}

/** Only the floating companion has a life of its own, and a preview has none at all. */
function livesHere(root: HTMLElement): boolean {
  return root.dataset.life !== 'off' && root.closest('.lia-eyes-widget') !== null;
}

const livePainter: Loader = ({ root, rig, wearer, say }) => {
  const canvas = canvasOf(root, 'live');
  // What stands behind the living model if it goes: a portrait already painted, or the picture.
  const behind = root.dataset.model === 'portrait' ? 'portrait' : 'picture';
  const name = `${wearer.character}/${wearer.variant}`;
  const comesIn = livesHere(root) && !prefersReducedMotion() && welcomeOf(name) === 'arrives';
  if (comesIn) say('awaited');
  return deferredPainter(async () => {
    const { createLivePainter } = await import('./live-painter');
    return () =>
      createLivePainter(canvas, wearer, {
        shown: live => say(live ? 'live' : behind),
        lives: rig && livesHere(root) ? { root, rig, name, comesIn } : null,
      });
  });
};

const portraitPainter: Loader = ({ root, wearer, say }) => {
  const canvas = canvasOf(root, 'portrait');
  return deferredPainter(async () => {
    const { createPortraitPainter } = await import('./portrait-painter');
    return () => createPortraitPainter(canvas, wearer, () => say('portrait'));
  });
};

function createModelWriter(
  root: HTMLElement,
  rig: EyeRig | undefined,
  wearer: Wearer,
  load: Loader
): RigWriter {
  const travel = createTravel(root);
  const ambient = createAmbientPropWriter(root);
  const published = createChannelPublisher(root, MODEL_CSS_CHANNELS);
  const signs = createSignClock(root);
  const painter = load({
    root,
    rig,
    wearer,
    say(presence) {
      if (root.dataset.model !== presence) root.dataset.model = presence;
    },
  });
  let active = true,
    still = prefersReducedMotion();
  painter.setReducedMotion(still);
  painter.resize(parseFloat(getComputedStyle(root).fontSize) || 16);
  return {
    write(values, elapsedMs = 0) {
      if (!active) return false;
      ambient.write(values);
      published.write(values);
      const { quick, footing, face } = painter.paint({
        values,
        travel: travel.write(values),
        elapsed: elapsedMs,
        ...signs.advance(elapsedMs, still),
      });
      travel.shade(footing);
      rig?.lendFace(face);
      return quick;
    },
    setBodyFrame(box, viewport) {
      travel.setFrame(box, viewport);
      painter.resize(box.fontSize);
      painter.setRoom(box, viewport);
    },
    setVisible(visible) {
      painter.setVisible(visible);
    },
    setReducedMotion(reduced) {
      still = reduced;
      painter.setReducedMotion(reduced);
    },
    takesTurn: () => painter.takesTurn(),
    reset() {
      travel.reset();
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

/** How a companion is shown: alive, as a portrait painted once, or as its own still picture,
 * for which no file but that picture is read. */
export type ModelWay = 'live' | 'portrait' | 'picture';

const nothingToWrite: CreateRigWriter = () => ({
  write: () => false,
  setBodyFrame() {},
  setVisible() {},
  setReducedMotion() {},
  reset() {},
  dispose() {},
});

const writers = new Map<string, CreateRigWriter>();

/** One writer for each body and each way of showing it: its identity never changes, so a
 * render never binds the rig again. */
export function modelWriter(
  character: ModelCharacter,
  variant: SpiritVariant,
  way: ModelWay
): CreateRigWriter {
  if (way === 'picture') return nothingToWrite;
  const wearer: Wearer = { character, variant: bodyVariant(character, variant) };
  const name = `${character}/${wearer.variant}/${way}`;
  const known = writers.get(name);
  if (known) return known;
  const load = way === 'live' ? livePainter : portraitPainter;
  const made: CreateRigWriter = (root, rig) => createModelWriter(root, rig, wearer, load);
  writers.set(name, made);
  return made;
}
