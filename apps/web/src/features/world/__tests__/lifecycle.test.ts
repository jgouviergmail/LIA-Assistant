import { cosmeticPropTarget } from '../cosmetic-interactions';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createRuntime } from '../runtime';
import { WORLD } from '../definition';
import type { Camera, Quality, WorldDefinition } from '../types';
import { stepSimulation, type Simulation } from '../simulation';
import type { WorldDriver } from '../shared-simulation';
import { project, worldToScreen } from '../geometry';
import type { WorldRenderer } from '../renderer';
import type { SceneTarget } from '../scene-interactions';
import { WorldSpeech } from '../speech';
import { NEUTRAL_AMBIENCE } from '../lia-life';
import { remarkScene, type RemarkWriter } from '../lia-remarks';

const graphics = vi.hoisted(() => ({
  destroy: vi.fn(),
  render: vi.fn<(camera: Camera, sim: Simulation) => void>(),
  disconnect: vi.fn(),
  cosmetic: vi.fn(() => false),
  pick: vi.fn<() => SceneTarget | 'self' | null>(() => null),
}));
vi.mock('../renderer', () => ({
  WorldRenderer: class implements Pick<WorldRenderer, keyof WorldRenderer> {
    photoScene() {
      return null;
    }
    preparePhoto() {
      return Promise.resolve();
    }
    drawCount = 0;
    textureBytes = 0;
    activeCosmeticEffects = 0;
    reducedMotion = false;
    showRoute = true;
    setPrivateSignals() {}
    constructor(
      _canvas: HTMLCanvasElement,
      _world: WorldDefinition,
      _quality: Quality,
      _labels: { player: string; bip: string }
    ) {}
    resize(_width: number, _height: number) {}
    setQuality(_quality: Quality) {}
    setHome() {}
    setAtmosphere() {}
    setSeason() {}
    setQuarter() {}
    cosmeticTarget(id: string) {
      const prop = WORLD.props.find(item => item.id === id);
      return prop ? cosmeticPropTarget(prop) : null;
    }
    cosmeticResponse(id: string) {
      return this.cosmeticTarget(id)?.action ?? null;
    }
    feelLia() {}
    cancelCosmetic() {}
    activateCosmetic() {
      return graphics.cosmetic();
    }
    pick() {
      return graphics.pick();
    }
    setActing() {}
    render(camera: Camera, sim: Simulation) {
      graphics.render(camera, sim);
    }
    destroy() {
      graphics.destroy();
    }
  },
}));
const frames: FrameRequestCallback[] = [];
beforeEach(() => {
  frames.length = 0;
  vi.clearAllMocks();
  graphics.cosmetic.mockReturnValue(false);
  graphics.pick.mockReturnValue(null);
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
    frames.push(callback);
    return frames.length;
  });
  vi.stubGlobal('cancelAnimationFrame', vi.fn());
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {
        graphics.disconnect();
      }
    }
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe('world resource ownership', () => {
  it('keeps local gestures private, contact-preserving and paused with the native input lifetime', () => {
    let now = 10_000;
    vi.spyOn(performance, 'now').mockImplementation(() => now);
    const { runtime } = mount();
    const position = runtime.snapshot().player;
    expect(runtime.emote('wave')).toBe('accepted');
    expect(runtime.emote('laugh')).toBe('rate_limited');
    expect(runtime.snapshot().player).toEqual(position);
    // Past the gesture interval, only the pause refuses.
    now += 2100;
    runtime.setPaused(true);
    expect(runtime.emote('thanks')).toBe('unavailable');
    runtime.setPaused(false);
    expect(runtime.emote('thanks')).toBe('accepted');
    now += 2100;
    runtime.destroy();
    expect(runtime.emote('wave')).toBe('unavailable');
    const shared = mount(vi.fn(), { step: () => {} });
    expect(shared.runtime.emote('wave')).toBe('unavailable');
    shared.runtime.destroy();
  });
  it('walks to a clicked decoration before playing its reaction and never resumes a paused approach', () => {
    graphics.cosmetic.mockReturnValue(true);
    const plant = WORLD.props
      .filter(prop => cosmeticPropTarget(prop)?.action === 'plant')
      .sort(
        (a, b) =>
          Math.hypot(a.x - WORLD.spawn.x, a.y - WORLD.spawn.y) -
          Math.hypot(b.x - WORLD.spawn.x, b.y - WORLD.spawn.y)
      )[0];
    if (!plant) throw new Error('Missing authored plant');
    graphics.pick.mockReturnValue({ kind: 'object', id: plant.id });
    const { canvas, runtime } = mount();
    let time = 100;
    const click = () => {
      for (const type of ['pointerdown', 'pointerup']) {
        const event = new MouseEvent(type, { clientX: 300, clientY: 200, cancelable: true });
        Object.defineProperties(event, { pointerId: { value: 1 }, timeStamp: { value: time } });
        canvas.dispatchEvent(event);
      }
      time += 1000;
    };
    const walk = (seconds: number) => {
      for (let i = 0; i < seconds * 60 && !graphics.cosmetic.mock.calls.length; i++)
        frames.shift()?.((time += 1000 / 60));
    };
    click();
    expect(graphics.cosmetic).not.toHaveBeenCalled();
    runtime.setPaused(true);
    walk(30);
    expect(graphics.cosmetic).not.toHaveBeenCalled();
    runtime.setPaused(false);
    walk(30);
    expect(graphics.cosmetic).not.toHaveBeenCalled();
    click();
    frames.shift()?.((time += 1000 / 60));
    expect(graphics.render.mock.calls.at(-1)?.[0].following).toBe(true);
    walk(60);
    expect(graphics.cosmetic).toHaveBeenCalledTimes(1);
    runtime.destroy();
  });
  it('frames a conversation without moving authority and preserves a deliberately panned camera', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getBoundingClientRect').mockReturnValue(
      new DOMRect(0, 0, 1280, 800)
    );
    const { runtime } = mount();
    const player = runtime.snapshot().player;
    runtime.setConversationOpen(true);
    advance(61);
    const camera = graphics.render.mock.lastCall?.[0];
    if (!camera) throw new Error('No rendered camera');
    expect(worldToScreen(player, camera).x).toBeCloseTo(352, 0);
    expect(runtime.snapshot().player).toEqual(player);
    runtime.explore({ x: 20, y: 20 });
    runtime.setConversationOpen(false);
    advance(10, 1200);
    expect(camera.center).toEqual(project({ x: 20, y: 20 }));
    runtime.recenter();
    advance(61, 1400);
    expect(worldToScreen(player, camera).x).toBeCloseTo(640, 0);
    runtime.destroy();
  });
  function mount(onFailure = vi.fn(), driver?: WorldDriver) {
    const canvas = document.createElement('canvas');
    canvas.tabIndex = 0;
    document.body.append(canvas);
    const onSnapshot = vi.fn();
    const runtime = createRuntime(canvas, WORLD, {
      labels: { player: 'You', bip: 'BIP' },
      reducedMotion: false,
      onSnapshot,
      onFailure,
      driver,
    });
    return { canvas, runtime, onFailure, onSnapshot };
  }
  function advance(count: number, start = 100) {
    for (let i = 0; i < count; i++) frames.shift()?.(start + i * (1000 / 60));
  }
  it('has the quarter greet in the language it speaks, never before its words nor behind a panel', () => {
    const onGreeting = vi.fn();
    const canvas = document.createElement('canvas');
    document.body.append(canvas);
    const runtime = createRuntime(canvas, WORLD, {
      labels: { player: 'You', bip: 'BIP' },
      reducedMotion: false,
      onSnapshot: vi.fn(),
      onGreeting,
      // The person stands by the café's keeper, wherever her round about her shop takes her,
      // whatever the input says.
      driver: {
        step: (sim, dt, direction) => {
          const barista = sim.folk.find(person => person.id === 'keeper.cafe');
          if (!barista) throw new Error('the café has its keeper');
          sim.player.position = { x: barista.position.x + 1.2, y: barista.position.y + 0.4 };
          stepSimulation(sim, dt, direction);
        },
      },
    });
    advance(30, 100);
    expect(onGreeting).not.toHaveBeenCalled();
    runtime.setQuarter({
      language: 'fr',
      signs: {},
      people: { 'keeper.cafe': { name: 'Léa', greeting: 'Bonjour !' } },
    });
    runtime.setPaused(true);
    advance(30, 700);
    expect(onGreeting).not.toHaveBeenCalled();
    runtime.setPaused(false);
    advance(30, 1300);
    // Who greeted, for its cue: the words show in a bubble and are never read aloud.
    expect(onGreeting).toHaveBeenCalledExactlyOnceWith('keeper.cafe');
    runtime.destroy();
  });
  it('keeps visible shared animation fluid while private panels block local input', () => {
    const step = vi.fn<WorldDriver['step']>();
    const { runtime } = mount(vi.fn(), { step });
    runtime.setPaused(true);
    advance(61);
    expect(step.mock.calls.length).toBeGreaterThan(30);
    expect(graphics.render.mock.calls.length).toBeGreaterThanOrEqual(30);
    expect(graphics.render.mock.calls.length).toBeLessThanOrEqual(32);
    runtime.destroy();
  });
  it('keeps local scenery animated while a panel owns movement', () => {
    const { runtime } = mount();
    const initial = runtime.snapshot().player;
    runtime.setPaused(true);
    advance(61);
    expect(graphics.render.mock.lastCall?.[1].time).toBeGreaterThan(0.8);
    expect(runtime.snapshot().player).toEqual(initial);
    runtime.destroy();
  });
  it('retains fractional frame time instead of drifting below the low quality cadence', () => {
    const { runtime } = mount();
    runtime.setQuality('low');
    for (let i = 0; i < 300; i++) frames.shift()?.(100 + i * 21);
    expect(graphics.render.mock.calls.length).toBeGreaterThanOrEqual(186);
    expect(graphics.render.mock.calls.length).toBeLessThanOrEqual(190);
    runtime.destroy();
  });
  it('continues receiving shared projections while an editor pauses local input', () => {
    const step = vi.fn<WorldDriver['step']>();
    const { canvas, runtime } = mount(vi.fn(), { step });
    advance(2);
    step.mockClear();
    runtime.setPaused(true);
    canvas.focus();
    window.dispatchEvent(new KeyboardEvent('keydown', { code: 'ArrowRight' }));
    step.mockImplementation(sim => {
      sim.visitors = [];
      sim.bip.position = { x: 12, y: 13 };
    });
    advance(10, 150);
    expect(step).toHaveBeenCalled();
    expect(step.mock.calls.every(call => call[2].x === 0 && call[2].y === 0)).toBe(true);
    expect(runtime.snapshot().bip).toEqual({ x: 12, y: 13 });
    runtime.destroy();
  });
  it('keeps continuous camera gestures outside React publication until the bounded snapshot tick', () => {
    const { canvas, runtime, onSnapshot } = mount();
    advance(1);
    for (let i = 0; i < 60; i++) canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: -120 }));
    expect(onSnapshot).not.toHaveBeenCalled();
    advance(15, 117);
    expect(onSnapshot.mock.calls.length).toBeLessThanOrEqual(2);
    expect(onSnapshot.mock.lastCall?.[0].zoom).toBe(1.8);
    runtime.destroy();
  });
  it('advances a held direction, pauses without drift and resumes after visibility restoration', () => {
    const { canvas, runtime } = mount();
    runtime.explore({ x: 10, y: 10 });
    expect(runtime.snapshot().following).toBe(false);
    canvas.focus();
    window.dispatchEvent(new KeyboardEvent('keydown', { code: 'ArrowRight' }));
    const initial = runtime.snapshot().player.x;
    advance(30);
    expect(runtime.snapshot().following).toBe(true);
    expect(runtime.snapshot().player.x).toBeGreaterThan(initial);
    runtime.setPaused(true);
    const paused = runtime.snapshot().player;
    advance(10, 600);
    expect(runtime.snapshot().player).toEqual(paused);
    runtime.setPaused(false);
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    document.dispatchEvent(new Event('visibilitychange'));
    const old = frames.splice(0);
    for (const callback of old) callback(1000);
    expect(runtime.snapshot().player).toEqual(paused);
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
    document.dispatchEvent(new Event('visibilitychange'));
    advance(5, 5000);
    expect(runtime.snapshot().player).toEqual(paused);
    runtime.destroy();
  });
  it('surfaces a graphics failure once, stops the loop and frees all owned resources', () => {
    const { runtime, onFailure } = mount();
    graphics.render.mockImplementationOnce(() => {
      throw new Error('context lost');
    });
    advance(1);
    expect(onFailure).toHaveBeenCalledTimes(1);
    expect(graphics.destroy).toHaveBeenCalledTimes(1);
    advance(2);
    expect(graphics.render).toHaveBeenCalledTimes(1);
    runtime.destroy();
  });
  it('keeps invalid camera commands inert and restores follow mode explicitly', () => {
    const { runtime } = mount();
    const before = runtime.snapshot();
    runtime.zoom(Number.NaN);
    runtime.zoom(-1);
    runtime.explore({ x: Infinity, y: 2 });
    expect(runtime.snapshot()).toEqual(before);
    runtime.explore({ x: 20, y: 20 });
    expect(runtime.snapshot().following).toBe(false);
    runtime.recenter();
    expect(runtime.snapshot().following).toBe(true);
    runtime.setQuality('low');
    advance(30);
    expect(runtime.snapshot().metrics.fps).toBeLessThanOrEqual(31);
    runtime.destroy();
  });
  it('releases partial initialization if the viewport observer cannot start', () => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor() {
          throw new Error('observer unavailable');
        }
      }
    );
    const add = vi.spyOn(window, 'addEventListener'),
      remove = vi.spyOn(window, 'removeEventListener');
    const canvas = document.createElement('canvas');
    expect(() =>
      createRuntime(canvas, WORLD, {
        labels: { player: 'You', bip: 'BIP' },
        reducedMotion: false,
        onSnapshot: vi.fn(),
      })
    ).toThrow('observer unavailable');
    expect(graphics.destroy).toHaveBeenCalledTimes(1);
    for (const [name, callback] of add.mock.calls)
      expect(remove.mock.calls.some(call => call[0] === name && call[1] === callback)).toBe(true);
  });

  it('disposes all resources once and refuses retained commands after disposal', () => {
    const canvas = document.createElement('canvas');
    const notify = vi.fn();
    const runtime = createRuntime(canvas, WORLD, {
      labels: { player: 'You', bip: 'BIP' },
      reducedMotion: false,
      onSnapshot: notify,
    });
    runtime.destroy();
    runtime.destroy();
    expect(graphics.destroy).toHaveBeenCalledTimes(1);
    expect(graphics.disconnect).toHaveBeenCalledTimes(1);
    const before = runtime.snapshot();
    runtime.explore({ x: 10, y: 10 });
    runtime.callBip();
    runtime.zoom(1.2);
    expect(runtime.snapshot()).toEqual(before);
    expect(notify).not.toHaveBeenCalled();
  });
  it('asks once for the lines of its next stops and says a written line before an authored one', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getBoundingClientRect').mockReturnValue(
      new DOMRect(0, 0, 1280, 800)
    );
    const canvas = document.createElement('canvas');
    document.body.append(canvas);
    const speech = new WorldSpeech();
    speech.setActive(true);
    const ask = vi.fn<RemarkWriter['ask']>();
    const authored = vi.fn((_key: string) => 'An authored line.');
    const runtime = createRuntime(canvas, WORLD, {
      labels: { player: 'You', bip: 'LIA' },
      reducedMotion: false,
      onSnapshot: vi.fn(),
      speech,
      seed: 3,
      quip: authored,
      writer: { lotSize: 3, ask },
    });
    let now = 100;
    const scene = () => {
      const call = graphics.render.mock.lastCall;
      if (!call) throw new Error('No frame was rendered');
      return call[1];
    };
    /** Run frames with the camera on LIA: a remark is only made where it can be seen. */
    const run = (count: number, until: () => boolean = () => false) => {
      for (let frame = 0; frame < count && !until(); frame++) {
        advance(1, (now += 1000 / 60));
        runtime.explore(scene().bip.position);
      }
    };
    run(180, () => ask.mock.calls.length > 0);
    expect(ask).toHaveBeenCalledTimes(1);
    const [places, words] = ask.mock.calls[0];
    const plan = scene().life.plan;
    expect(places).toEqual([plan[0], plan[2], plan[4]]);
    expect(words).toEqual(remarkScene(NEUTRAL_AMBIENCE, 'neutral'));
    // The lot is on its way: the scene does not ask twice.
    run(240);
    expect(ask).toHaveBeenCalledTimes(1);
    runtime.offerRemarks({ [places[0]]: 'A written line.', [places[1]]: 'Another one.' });
    expect([...scene().life.scripted].sort()).toEqual([places[0], places[1]].sort());
    const said = () => speech.getSnapshot().some(line => line.text === 'A written line.');
    run(60 * 240, said);
    expect(said()).toBe(true);
    expect(speech.getSnapshot().find(line => line.text === 'A written line.')?.ambient).toBe(true);
    // Said once: the stop is no longer scripted, and no authored line spoke of a place meanwhile.
    expect(scene().life.scripted.has(places[0])).toBe(false);
    expect(authored.mock.calls.filter(([key]) => key.startsWith('haunts.'))).toEqual([]);
    // Something written still waits ahead, so nothing more was asked.
    expect(ask).toHaveBeenCalledTimes(1);
    runtime.destroy();
  });
});
