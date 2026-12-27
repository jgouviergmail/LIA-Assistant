/**
 * Who paints a 3D companion, and when: one picture a frame at most, nothing while it is
 * hidden, the still picture whenever the graphics card lets go, one context for every still
 * portrait of a page.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { restChannelValues, type ChannelValues } from '../../rig/channels';
import type { Wearer } from '../cast';
import { modelAssets } from '../catalogue';
import type { Moment } from '../composer';
import { createLivePainter } from '../live-painter';
import { AT_ITS_PLACE, deferredPainter, type Painter } from '../painter';
import { createPortraitPainter } from '../portrait-painter';
import { modelWriter } from '../writer';
import {
  frames,
  modelGraphics,
  picturesOf,
  refusing,
  slowCard,
  type FakeGraphics,
} from './graphics';
import { BIP, publishedBytes } from './published';

const assets = modelAssets(BIP.character, BIP.variant);
const moment = (values: Partial<ChannelValues> = {}): Moment => ({
  values: { ...restChannelValues(), ...values },
  travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
  mark: null,
  accessory: null,
  elapsed: 16,
});
/** Lets the files arrive and their readers run. */
const settled = () => new Promise(resolve => setTimeout(resolve, 0));

let asked: string[] = [];
let refused = new Set<string>();
beforeEach(() => {
  asked = [];
  refused = new Set();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      asked.push(url);
      return refused.has(url)
        ? new Response(null, { status: 404 })
        : new Response(publishedBytes(url));
    })
  );
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

function stand(gl: FakeGraphics | null = modelGraphics(), wearer: Wearer = BIP) {
  const canvas = document.createElement('canvas');
  document.body.append(canvas);
  const presence: boolean[] = [];
  const painter = createLivePainter(canvas, wearer, {
    shown(live) {
      if (presence.at(-1) !== live) presence.push(live);
    },
    openContext: () => gl,
  });
  painter.resize(64);
  return { canvas, painter, presence, gl };
}

describe('the living companion', () => {
  it('draws what it was last given as soon as its shape arrives, then once a change', async () => {
    const { painter, presence, gl } = stand();
    painter.paint(moment({ gazeX: 0.2 }));
    expect(picturesOf(gl!)).toBe(0);
    await settled();
    expect(presence).toEqual([true]);
    const first = picturesOf(gl!);
    painter.paint({ ...moment({ gazeX: 0.2 }), elapsed: 0 });
    expect(picturesOf(gl!)).toBe(first);
    painter.paint(moment({ gazeX: 0.3 }));
    expect(picturesOf(gl!)).toBe(first + 1);
    painter.dispose();
  });

  it('lets the page go on while the card makes its body, then shows itself at once', async () => {
    const gl = modelGraphics(),
      card = slowCard(gl);
    const { painter, presence } = stand(gl);
    painter.paint(moment());
    await settled();
    expect(painter.paint(moment({ gazeX: 0.4 }))).toBe(AT_ITS_PLACE);
    await frames(() => false, 5);
    expect(presence).toEqual([]);
    expect(picturesOf(gl)).toBe(0);
    card.done();
    // nobody has to paint again: the last face it was given is shown as soon as it can be
    await frames(() => presence.length > 0);
    expect(presence).toEqual([true]);
    expect(picturesOf(gl)).toBe(1);
    painter.dispose();
  });

  it('keeps its still picture when the card refuses its body after a while', async () => {
    const gl = modelGraphics();
    slowCard(gl);
    const { painter, presence } = stand(gl);
    painter.paint(moment());
    await settled();
    refusing(gl);
    await frames(() => gl.deleteProgram.mock.calls.length > 0);
    expect(gl.deleteProgram).toHaveBeenCalledTimes(1);
    expect(painter.paint(moment({ gazeX: 0.4 }))).toBe(AT_ITS_PLACE);
    expect(presence).toEqual([]);
    painter.dispose();
  });

  it('starts no scene before the card can draw what the scene brings', async () => {
    const stage: { ready?: () => boolean } = {};
    vi.resetModules();
    vi.doMock('../life', () => ({
      bindLife: (given: { ready: () => boolean }) => {
        stage.ready = given.ready;
        return {
          step: () => {},
          takesTurn: () => false,
          setRoom: () => {},
          setVisible: () => {},
          told: () => {},
          dispose: () => {},
        };
      },
    }));
    const { createLivePainter: fresh } = await import('../live-painter');
    const { createEyeRig } = await import('../../rig/runtime');
    const gl = modelGraphics(),
      card = slowCard(gl);
    const root = document.createElement('span');
    const painter = fresh(document.createElement('canvas'), BIP, {
      shown: () => {},
      openContext: () => gl,
      lives: { root, rig: createEyeRig(), name: 'bip', comesIn: false },
    });
    painter.paint(moment());
    await settled();
    card.done();
    await frames(() => stage.ready !== undefined);
    const isReady = () => stage.ready?.() ?? false;
    // asked for the first time, the scenes' things are on their way
    expect(isReady()).toBe(false);
    await settled();
    expect(asked).toContain(assets.theatre);
    expect(isReady()).toBe(false);
    card.done();
    expect(isReady()).toBe(true);
    painter.dispose();
    vi.doUnmock('../life');
  });

  it('says where its feet are, and asks no face of the rig by itself', async () => {
    const { painter } = stand();
    expect(painter.paint(moment())).toBe(AT_ITS_PLACE);
    await settled();
    const { footing, face } = painter.paint(moment());
    expect(Math.abs(footing.x)).toBeLessThan(0.05);
    expect(footing.high).toBe(0);
    expect(face).toBeNull();
    expect(painter.takesTurn()).toBe(false);
    painter.dispose();
  });

  it('asks for every frame only while something falls, and fetches each file only then', async () => {
    const { painter, gl } = stand();
    await settled();
    // a page reads a body once, whoever asked for it first
    const props = () => asked.filter(url => url !== assets.body);
    expect(painter.paint(moment()).quick).toBe(false);
    expect(props()).toEqual([]);
    expect(painter.paint(moment({ weatherRain: 0.7 })).quick).toBe(true);
    await settled();
    expect(props()).toEqual([assets.weather]);
    const before = gl!.drawElements.mock.calls.length;
    painter.paint(moment({ weatherRain: 0.7, ambientDrop: 0.2 }));
    // The body, then each thing the rain brings.
    expect(gl!.drawElements.mock.calls.length - before).toBeGreaterThan(5);
    expect(painter.paint(moment({ weatherCold: 0.65 })).quick).toBe(false);
    await settled();
    expect(props()).toEqual([assets.weather, assets.garments]);
    painter.dispose();
  });

  it('keeps still when less motion is asked for, umbrella open', async () => {
    const { painter } = stand();
    painter.setReducedMotion(true);
    await settled();
    expect(painter.paint(moment({ weatherRain: 0.7 })).quick).toBe(false);
    painter.dispose();
  });

  it('gives its canvas the room of the weather, at the density of the screen, within bounds', async () => {
    vi.stubGlobal('devicePixelRatio', 3);
    const { canvas, painter } = stand();
    await settled();
    painter.paint(moment());
    expect([canvas.width, canvas.height]).toEqual([435, 435]);
    expect(canvas.style.width).toBe('3.4em');
    painter.paint(moment({ weatherRain: 0.7 }));
    expect(canvas.height).toBeGreaterThan(canvas.width);
    expect(parseFloat(canvas.style.height)).toBeGreaterThan(4);
    painter.resize(400);
    painter.paint(moment({ weatherRain: 0.7 }));
    expect(Math.max(canvas.width, canvas.height)).toBeLessThanOrEqual(1024);
    painter.dispose();
  });

  it('draws nothing while it is out of sight, and catches up at once', async () => {
    const { painter, gl } = stand();
    await settled();
    painter.setVisible(false);
    const hidden = picturesOf(gl!);
    painter.paint(moment({ gazeX: 0.9 }));
    expect(picturesOf(gl!)).toBe(hidden);
    painter.setVisible(true);
    expect(picturesOf(gl!)).toBe(hidden + 1);
    painter.dispose();
  });

  it('hands the place back when its context is lost, and takes it again when it returns', async () => {
    const { canvas, painter, presence, gl } = stand();
    painter.paint(moment());
    await settled();
    const lost = new Event('webglcontextlost', { cancelable: true });
    canvas.dispatchEvent(lost);
    expect(lost.defaultPrevented).toBe(true);
    expect(presence).toEqual([true, false]);
    const during = picturesOf(gl!);
    painter.paint(moment({ gazeX: 0.5 }));
    expect(picturesOf(gl!)).toBe(during);
    canvas.dispatchEvent(new Event('webglcontextrestored'));
    expect(presence).toEqual([true, false, true]);
    painter.dispose();
  });

  it('keeps its umbrella through a lost context', async () => {
    const { canvas, painter, gl } = stand();
    painter.paint(moment({ weatherRain: 0.7 }));
    await settled();
    await settled();
    canvas.dispatchEvent(new Event('webglcontextlost', { cancelable: true }));
    const before = gl!.drawElements.mock.calls.length;
    canvas.dispatchEvent(new Event('webglcontextrestored'));
    expect(gl!.drawElements.mock.calls.length - before).toBeGreaterThan(5);
    painter.dispose();
  });

  it('never shows itself without a graphics card, with a refused program, or without its file', async () => {
    const none = stand(null);
    none.painter.paint(moment());
    const unlinked = modelGraphics();
    refusing(unlinked);
    const refusedOne = stand(unlinked);
    refusedOne.painter.paint(moment());
    await settled();
    expect(none.presence).not.toContain(true);
    expect(refusedOne.presence).not.toContain(true);
    expect(unlinked.deleteProgram).toHaveBeenCalled();
    expect(picturesOf(unlinked)).toBe(0);
    none.painter.dispose();
    refusedOne.painter.dispose();
  });

  it.each(['body', 'weather'] as const)(
    'asks again later for a %s file that does not come, never at every frame',
    async file => {
      let now = 5_000;
      vi.spyOn(performance, 'now').mockImplementation(() => now);
      refused.add(assets[file]);
      // A page keeps the files it has read: this companion opens on a page of its own.
      vi.resetModules();
      const { createLivePainter: fresh, RETRY_MS } = await import('../live-painter');
      const own = modelGraphics();
      const painter = fresh(document.createElement('canvas'), BIP, {
        shown: () => {},
        openContext: () => own,
      });
      const requests = () => asked.filter(url => url === assets[file]).length;
      const things = () => own.drawElements.mock.calls.length;
      const rainFor = async (frames: number) => {
        for (let i = 0; i < frames; i += 1) {
          painter.paint(moment({ weatherRain: 0.7, ambientDrop: i / frames }));
          await settled();
        }
      };
      await rainFor(20);
      expect(requests()).toBe(1);
      // The rain is bare without its file, and there is no one to see without the body's.
      expect(things()).toBe(file === 'weather' ? picturesOf(own) : 0);
      refused.clear();
      now += RETRY_MS - 1;
      await rainFor(3);
      expect(requests()).toBe(1);
      now += 1;
      await rainFor(3);
      expect(requests()).toBe(2);
      expect(things()).toBeGreaterThan(picturesOf(own));
      await rainFor(3);
      expect(requests()).toBe(2);
      painter.dispose();
    }
  );

  it('releases what it made, and its context only once the page has let go of the canvas', async () => {
    const kept = stand();
    await settled();
    kept.painter.dispose();
    expect(kept.gl!.deleteBuffer).toHaveBeenCalled();
    expect(kept.gl!.getExtension).not.toHaveBeenCalledWith('WEBGL_lose_context');
    const gone = stand();
    await settled();
    gone.canvas.remove();
    gone.painter.dispose();
    expect(gone.gl!.getExtension).toHaveBeenCalledWith('WEBGL_lose_context');
    gone.painter.paint(moment({ gazeX: 1 }));
    expect(picturesOf(gone.gl!)).toBe(0);
  });

  it('reads the body that was made for the gender it is given, and one body for six screens', async () => {
    const boulon = { character: 'boulon3d', variant: 'female' } as const;
    const cozmo = { character: 'cozmo3d', variant: 'male' } as const;
    const rings = { character: 'anneaux3d', variant: 'male' } as const;
    const painters = [boulon, cozmo, rings].map(one => stand(modelGraphics(), one).painter);
    for (const painter of painters) painter.paint(moment());
    await settled();
    expect(asked).toEqual(['/avatars/boulon3d/v2/female.bin', modelAssets('cozmo3d', 'male').body]);
    for (const painter of painters) painter.dispose();
  });
});

describe('a painter still on its way', () => {
  const shown = { ...AT_ITS_PLACE, quick: true };
  const fake = () => ({
    paint: vi.fn(() => shown),
    setVisible: vi.fn(),
    setReducedMotion: vi.fn(),
    resize: vi.fn(),
    setRoom: vi.fn(),
    takesTurn: vi.fn(() => true),
    dispose: vi.fn(),
  });

  it('remembers the present, not the past', async () => {
    const real = fake();
    const painter = deferredPainter(async () => (): Painter => real);
    painter.resize(20);
    painter.resize(64);
    painter.setVisible(true);
    expect(painter.takesTurn()).toBe(false);
    expect(painter.paint(moment({ gazeX: 0.1 }))).toBe(AT_ITS_PLACE);
    const last = moment({ gazeX: 0.2 });
    painter.paint(last);
    await settled();
    expect(real.resize.mock.calls).toEqual([[64]]);
    expect(real.setReducedMotion).not.toHaveBeenCalled();
    expect(real.paint.mock.calls).toEqual([[last]]);
    expect(painter.paint(moment())).toBe(shown);
    expect(painter.takesTurn()).toBe(true);
  });

  it('is never built for a page that moved on before its code came', async () => {
    // Building is not free: a live painter asks for its body the moment it exists.
    const real = fake();
    const build = vi.fn((): Painter => real);
    const painter = deferredPainter(async () => build);
    painter.paint(moment());
    painter.dispose();
    await settled();
    expect(build).not.toHaveBeenCalled();
    expect(real.paint).not.toHaveBeenCalled();
    expect(painter.paint(moment())).toBe(AT_ITS_PLACE);
  });

  it('that never comes leaves the still picture, without a word', async () => {
    const painter = deferredPainter(() => Promise.reject(new Error('offline')));
    painter.paint(moment());
    await settled();
    expect(painter.paint(moment())).toBe(AT_ITS_PLACE);
    painter.dispose();
  });

  it('that cannot start leaves the still picture, without a word', async () => {
    const painter = deferredPainter(async () => (): Painter => {
      throw new Error('no canvas');
    });
    painter.paint(moment());
    await settled();
    expect(painter.paint(moment())).toBe(AT_ITS_PLACE);
    painter.dispose();
  });

  it('a 3D companion gone before its code came reads no file', async () => {
    const root = document.createElement('span');
    root.innerHTML =
      '<canvas data-model-canvas="portrait"></canvas><canvas data-model-canvas="live"></canvas>';
    document.body.append(root);
    const live = root.querySelector<HTMLCanvasElement>('[data-model-canvas="live"]')!;
    const listen = vi.spyOn(live, 'addEventListener');
    modelWriter('bip3d', 'male', 'live')(root).dispose();
    modelWriter('bip3d', 'male', 'portrait')(root).dispose();
    await settled();
    await settled();
    expect(listen).not.toHaveBeenCalled();
    expect(asked).toEqual([]);
  });
});

describe('the still portraits of a conversation', () => {
  const flat = () => ({ clearRect: vi.fn(), drawImage: vi.fn() });

  function sitting(
    wearers: readonly Wearer[],
    prepare: (gl: FakeGraphics, canvas: HTMLCanvasElement) => void = () => {}
  ) {
    const contexts: FakeGraphics[] = [];
    const open = (canvas: HTMLCanvasElement) => {
      const gl = modelGraphics();
      prepare(gl, canvas);
      contexts.push(gl);
      return gl;
    };
    const drawn = flat();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(kind =>
      // jsdom has no flat context either: only what a portrait uses of it.
      kind === '2d' ? Object.assign(Object.create(CanvasRenderingContext2D.prototype), drawn) : null
    );
    const painted: number[] = [];
    const portraits = wearers.map((wearer, i) => {
      const canvas = document.createElement('canvas');
      const painter = createPortraitPainter(canvas, wearer, () => painted.push(i), open);
      painter.resize(40 / 2.6);
      return { canvas, painter };
    });
    return { contexts, drawn, painted, portraits };
  }
  const bips = (count: number) => Array.from({ length: count }, () => BIP);

  beforeEach(() => {
    vi.stubGlobal('CanvasRenderingContext2D', class {});
  });

  it('are all painted by one graphics context, each once', async () => {
    const { contexts, drawn, painted, portraits } = sitting(bips(60));
    for (const { painter } of portraits) painter.paint(moment({ mouthCurve: 0.8 }));
    await frames(() => painted.length === 60);
    expect(new Set(painted).size).toBe(60);
    expect(painted).toHaveLength(60);
    expect(contexts).toHaveLength(1);
    expect(picturesOf(contexts[0])).toBe(60);
    expect(drawn.drawImage).toHaveBeenCalledTimes(60);
    for (const { painter } of portraits) painter.dispose();
    // The last one to leave closes the studio.
    expect(contexts[0].getExtension).toHaveBeenCalledWith('WEBGL_lose_context');
  });

  it('keep the face they were given, though the rig reuses its table of values', async () => {
    const { contexts, painted, portraits } = sitting(bips(1));
    const values = { ...restChannelValues(), gazeX: 0.7 };
    portraits[0].painter.paint({ ...moment(), values });
    values.gazeX = -0.7;
    await frames(() => painted.length === 1);
    const look = contexts[0].uniform4fv.mock.calls.find(([at]) => at.name === 'uLook')?.[1];
    expect(look[0]).toBeCloseTo(0.7, 5);
    portraits[0].painter.dispose();
  });

  it('wait for their studio to open, and sit again once its card is given back', async () => {
    const card = { done: () => {} };
    const studios: HTMLCanvasElement[] = [];
    const { painted, portraits } = sitting(bips(2), (gl, canvas) => {
      card.done = slowCard(gl).done;
      studios.push(canvas);
    });
    for (const { painter } of portraits) painter.paint(moment());
    await frames(() => studios.length > 0);
    await frames(() => false, 5);
    expect(painted).toEqual([]);
    card.done();
    await frames(() => painted.length === 2);
    expect([...painted].sort()).toEqual([0, 1]);
    // its context lost as a portrait sits: it waits, and is painted once the card is back
    portraits[0].painter.paint(moment({ gazeX: 0.5 }));
    studios[0].dispatchEvent(new Event('webglcontextlost', { cancelable: true }));
    await frames(() => false, 5);
    expect(painted).toHaveLength(2);
    studios[0].dispatchEvent(new Event('webglcontextrestored'));
    card.done();
    await frames(() => painted.length === 3);
    expect(painted.at(-1)).toBe(0);
    for (const { painter } of portraits) painter.dispose();
  });

  it('that leave before their turn are not painted', async () => {
    const { painted, portraits } = sitting(bips(3));
    for (const { painter } of portraits) painter.paint(moment());
    portraits[1].painter.dispose();
    await frames(() => painted.length === 2);
    expect(painted.sort()).toEqual([0, 2]);
    portraits[0].painter.dispose();
    portraits[2].painter.dispose();
  });

  it('two screens that share a body each keep their own face', async () => {
    const { contexts, painted, portraits } = sitting([
      { character: 'cozmo3d', variant: 'male' },
      { character: 'traits3d', variant: 'male' },
    ]);
    for (const { painter } of portraits) painter.paint(moment());
    await frames(() => painted.length === 2);
    expect(contexts).toHaveLength(2);
    expect(asked.filter(url => url.endsWith('.bin')).length).toBeLessThanOrEqual(1);
    for (const { painter } of portraits) painter.dispose();
  });
});
