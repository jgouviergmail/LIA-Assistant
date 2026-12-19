/**
 * Who paints a 3D companion, and when: one picture a frame at most, nothing while it is
 * hidden, the still picture whenever the graphics card lets go, one context for every still
 * portrait of a page.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { restChannelValues, type ChannelValues } from '../../rig/channels';
import type { Moment } from '../composer';
import { createLivePainter } from '../live-painter';
import { deferredPainter, type Painter } from '../painter';
import { createPortraitPainter } from '../portrait-painter';
import { STILL_STAGE } from '../scene/stage';
import { modelGraphics, picturesOf, type FakeGraphics } from './graphics';
import { publishedBytes } from './published';

const moment = (values: Partial<ChannelValues> = {}): Moment => ({
  values: { ...restChannelValues(), ...values },
  stage: STILL_STAGE,
  mark: null,
  accessory: null,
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

function stand(gl: FakeGraphics | null = modelGraphics()) {
  const canvas = document.createElement('canvas');
  document.body.append(canvas);
  const presence: boolean[] = [];
  const painter = createLivePainter(
    canvas,
    'bip3d',
    live => {
      if (presence.at(-1) !== live) presence.push(live);
    },
    () => gl
  );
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
    painter.paint(moment({ gazeX: 0.2 }));
    expect(picturesOf(gl!)).toBe(first);
    painter.paint(moment({ gazeX: 0.3 }));
    expect(picturesOf(gl!)).toBe(first + 1);
    painter.dispose();
  });

  it('asks for every frame only while something falls, and fetches the props only then', async () => {
    const { painter, gl } = stand();
    await settled();
    expect(painter.paint(moment())).toBe(false);
    expect(asked.some(url => url.endsWith('props.bin'))).toBe(false);
    expect(painter.paint(moment({ weatherRain: 0.7 }))).toBe(true);
    await settled();
    expect(asked.filter(url => url.endsWith('props.bin'))).toHaveLength(1);
    const before = gl!.drawElements.mock.calls.length;
    painter.paint(moment({ weatherRain: 0.7, ambientDrop: 0.2 }));
    // The body, then each thing the rain brings.
    expect(gl!.drawElements.mock.calls.length - before).toBeGreaterThan(5);
    expect(painter.paint(moment({ weatherCold: 0.65 }))).toBe(false);
    painter.dispose();
  });

  it('keeps still when less motion is asked for, umbrella open', async () => {
    const { painter } = stand();
    painter.setReducedMotion(true);
    await settled();
    expect(painter.paint(moment({ weatherRain: 0.7 }))).toBe(false);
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
    expect(parseFloat(canvas.style.height)).toBeCloseTo(4.45, 5);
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
    unlinked.getProgramParameter.mockReturnValue(false);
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

  it.each(['model.bin', 'props.bin'])(
    'asks again later for a %s that does not come, never at every frame',
    async file => {
      let now = 5_000;
      vi.spyOn(performance, 'now').mockImplementation(() => now);
      refused.add(`/avatars/bip3d/v1/${file}`);
      // A page keeps the files it has read: this companion opens on a page of its own.
      vi.resetModules();
      const { createLivePainter: fresh, RETRY_MS } = await import('../live-painter');
      const own = modelGraphics();
      const painter = fresh(
        document.createElement('canvas'),
        'bip3d',
        () => {},
        () => own
      );
      const requests = () => asked.filter(url => url.endsWith(file)).length;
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
      expect(things()).toBe(file === 'props.bin' ? picturesOf(own) : 0);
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
    expect(kept.gl!.getExtension).not.toHaveBeenCalled();
    const gone = stand();
    await settled();
    gone.canvas.remove();
    gone.painter.dispose();
    expect(gone.gl!.getExtension).toHaveBeenCalledWith('WEBGL_lose_context');
    gone.painter.paint(moment({ gazeX: 1 }));
    expect(picturesOf(gone.gl!)).toBe(0);
  });
});

describe('a painter still on its way', () => {
  const fake = () => ({
    paint: vi.fn(() => true),
    setVisible: vi.fn(),
    setReducedMotion: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
  });

  it('remembers the present, not the past', async () => {
    const real = fake();
    const painter = deferredPainter(async () => real satisfies Painter);
    painter.resize(20);
    painter.resize(64);
    painter.setVisible(true);
    expect(painter.paint(moment({ gazeX: 0.1 }))).toBe(false);
    const last = moment({ gazeX: 0.2 });
    painter.paint(last);
    await settled();
    expect(real.resize.mock.calls).toEqual([[64]]);
    expect(real.setReducedMotion).not.toHaveBeenCalled();
    expect(real.paint.mock.calls).toEqual([[last]]);
    expect(painter.paint(moment())).toBe(true);
  });

  it('is let go the moment it arrives on a page that has moved on', async () => {
    const real = fake();
    const painter = deferredPainter(async () => real satisfies Painter);
    painter.dispose();
    await settled();
    expect(real.dispose).toHaveBeenCalledTimes(1);
    expect(real.paint).not.toHaveBeenCalled();
  });

  it('that never comes leaves the still picture, without a word', async () => {
    const painter = deferredPainter(() => Promise.reject(new Error('offline')));
    painter.paint(moment());
    await settled();
    expect(painter.paint(moment())).toBe(false);
    painter.dispose();
  });
});

describe('the still portraits of a conversation', () => {
  const flat = () => ({ clearRect: vi.fn(), drawImage: vi.fn() });

  function sitting(count: number) {
    const contexts: FakeGraphics[] = [];
    const open = () => {
      const gl = modelGraphics();
      contexts.push(gl);
      return gl;
    };
    const drawn = flat();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(kind =>
      // jsdom has no flat context either: only what a portrait uses of it.
      kind === '2d' ? Object.assign(Object.create(CanvasRenderingContext2D.prototype), drawn) : null
    );
    const painted: number[] = [];
    const portraits = Array.from({ length: count }, (_, i) => {
      const canvas = document.createElement('canvas');
      const painter = createPortraitPainter(canvas, 'bip3d', () => painted.push(i), open);
      painter.resize(40 / 2.6);
      return { canvas, painter };
    });
    return { contexts, drawn, painted, portraits };
  }
  const frames = async (done: () => boolean) => {
    for (let i = 0; i < 200 && !done(); i += 1)
      await new Promise(resolve => requestAnimationFrame(resolve));
  };

  beforeEach(() => {
    vi.stubGlobal('CanvasRenderingContext2D', class {});
  });

  it('are all painted by one graphics context, each once', async () => {
    const { contexts, drawn, painted, portraits } = sitting(60);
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
    const { contexts, painted, portraits } = sitting(1);
    const values = { ...restChannelValues(), gazeX: 0.7 };
    portraits[0].painter.paint({ ...moment(), values });
    values.gazeX = -0.7;
    await frames(() => painted.length === 1);
    const look = contexts[0].uniform4fv.mock.calls.find(([at]) => at.name === 'uLook')?.[1];
    expect(look[0]).toBeCloseTo(0.7, 5);
    portraits[0].painter.dispose();
  });

  it('that leave before their turn are not painted', async () => {
    const { painted, portraits } = sitting(3);
    for (const { painter } of portraits) painter.paint(moment());
    portraits[1].painter.dispose();
    await frames(() => painted.length === 2);
    expect(painted.sort()).toEqual([0, 2]);
    portraits[0].painter.dispose();
    portraits[2].painter.dispose();
  });
});
