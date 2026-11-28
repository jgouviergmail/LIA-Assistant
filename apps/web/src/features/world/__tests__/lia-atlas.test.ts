import { afterEach, describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { LiaAtlas, type LiaAtlasOptions } from '../art/lia-atlas';
import { WORLD } from '../definition';
import { createSimulation } from '../simulation';
import * as rigRuntime from '@/components/eyes/rig/runtime';
import { NEUTRAL_WORLD_ACTING } from '../world-acting';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function asset(width = 800) {
  const image = new Image();
  Object.defineProperties(image, {
    naturalWidth: { value: width },
    naturalHeight: { value: 952 },
  });
  vi.stubGlobal('Image', function () {
    return image;
  });
  return image;
}

describe('LIA directional asset lifetime', () => {
  it('consumes an offscreen completion without deferring its body beat until reentry', () => {
    asset();
    const rig = rigRuntime.createEyeRig({ characterId: 'bip', allowSleep: false });
    const play = vi.spyOn(rig, 'play');
    vi.spyOn(rigRuntime, 'createEyeRig').mockReturnValue(rig);
    const atlas = new LiaAtlas();
    const frame = {
      ...NEUTRAL_WORLD_ACTING,
      state: 'success' as const,
      eventKey: 'offscreen',
      accentAlive: true,
    };
    atlas.setVisible(false);
    atlas.setActing(frame);
    atlas.setVisible(true);
    atlas.setActing(frame);
    expect(play).not.toHaveBeenCalled();
    atlas.destroy();
  });
  it('cancels an unfinished body accent on culling and on expiry after tab suspension', () => {
    asset();
    const rig = rigRuntime.createEyeRig({ characterId: 'bip', allowSleep: false });
    const settle = vi.spyOn(rig, 'settle');
    vi.spyOn(rigRuntime, 'createEyeRig').mockReturnValue(rig);
    const atlas = new LiaAtlas();
    const frame = {
      ...NEUTRAL_WORLD_ACTING,
      state: 'success' as const,
      eventKey: 'visible',
      accentAlive: true,
    };
    atlas.setActing(frame);
    for (let step = 0; step < 20; step++) rig.step(16);
    const peak = Math.abs(rig.values().bodyY);
    expect(peak).toBeGreaterThan(0.001);
    atlas.setVisible(false);
    expect(Math.abs(rig.values().bodyY)).toBeLessThan(peak / 2);
    expect(settle).toHaveBeenCalledOnce();
    atlas.setVisible(true);
    atlas.setActing({ ...frame, eventKey: 'next' });
    atlas.setActing({ ...frame, eventKey: null, accentAlive: false });
    expect(settle).toHaveBeenCalledTimes(2);
    atlas.destroy();
  });
  it('uses the real native rig and changes its pose only when expression inputs change', () => {
    asset();
    const rig = rigRuntime.createEyeRig({ characterId: 'bip', allowSleep: false });
    const setPose = vi.spyOn(rig, 'setPose');
    const play = vi.spyOn(rig, 'play');
    vi.spyOn(rigRuntime, 'createEyeRig').mockReturnValue(rig);
    const atlas = new LiaAtlas();
    const thinking = {
      ...NEUTRAL_WORLD_ACTING,
      pose: { ...NEUTRAL_WORLD_ACTING.pose, expression: 'thinking' as const },
    };
    atlas.setActing(thinking);
    atlas.setActing({ ...thinking, context: { ...thinking.context } });
    expect(setPose).toHaveBeenCalledTimes(1);
    atlas.setActing({ ...thinking, pose: { ...thinking.pose, expression: 'speaking' } });
    expect(setPose).toHaveBeenCalledTimes(2);
    atlas.setActing({
      ...NEUTRAL_WORLD_ACTING,
      eventKey: 'confirmed-once',
      state: 'success',
      accentAlive: true,
    });
    atlas.setActing({
      ...NEUTRAL_WORLD_ACTING,
      eventKey: 'confirmed-once',
      state: 'success',
      accentAlive: true,
    });
    expect(play).toHaveBeenCalledTimes(1);
    atlas.destroy();
    atlas.setActing(thinking);
    expect(setPose).toHaveBeenCalledTimes(3);
  });
  it('accounts for the decoded image, releases it and ignores a late load', () => {
    const image = asset();
    const atlas = new LiaAtlas();
    const loaded = image.onload;
    image.dispatchEvent(new Event('load'));
    expect(atlas.textureBytes).toBe(800 * 952 * 4);
    atlas.destroy();
    expect(atlas.textureBytes).toBe(0);
    expect(image.onload).toBeNull();
    expect(image.onerror).toBeNull();
    loaded?.call(image, new Event('load'));
    expect(atlas.textureBytes).toBe(0);
    atlas.destroy();
  });
  it('keeps the deterministic fallback on malformed or failed artwork', () => {
    const image = asset(640);
    const atlas = new LiaAtlas();
    image.dispatchEvent(new Event('load'));
    expect(atlas.textureBytes).toBe(0);
    image.dispatchEvent(new Event('error'));
    expect(atlas.textureBytes).toBe(0);
    atlas.destroy();
  });
});

describe("LIA's living face", () => {
  const at = { x: 400, y: 300 };
  /** A front view of LIA standing still, and an atlas whose image has loaded. */
  function living(options?: LiaAtlasOptions) {
    const image = asset();
    // jsdom draws no path: the face only needs the constructor to exist.
    vi.stubGlobal(
      'Path2D',
      class {
        constructor(_path?: string) {}
      }
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => canvasContext({}));
    const rig = rigRuntime.createEyeRig({ characterId: 'bip', allowSleep: false });
    vi.spyOn(rigRuntime, 'createEyeRig').mockReturnValue(rig);
    const atlas = new LiaAtlas(options);
    image.dispatchEvent(new Event('load'));
    const actor = { ...createSimulation(WORLD, 1).bip, walking: false, facing: 1 as const };
    const run = (from: number, to: number, reduced = false, each?: () => void) => {
      for (let time = from; time < to; time += 1 / 30) {
        expect(atlas.draw(canvasContext({}), at, actor, time, reduced)).toBe(true);
        each?.();
      }
    };
    return { atlas, rig, run };
  }

  it('blinks every few seconds on the scene clock, never as a still or under reduced motion', () => {
    const alive = living({ seed: 5 });
    const play = vi.spyOn(alive.rig, 'play');
    // The lids really close: the blink is the rig's own beat, not a drawing trick.
    let shut = 0;
    alive.run(0, 40, false, () => {
      shut = Math.max(shut, alive.rig.values().blinkL);
    });
    // One beat a blink: between a handful and a couple of dozen in forty seconds.
    expect(play.mock.calls.length).toBeGreaterThan(5);
    expect(play.mock.calls.length).toBeLessThan(24);
    expect(shut).toBeGreaterThan(0.6);
    alive.atlas.destroy();
    vi.restoreAllMocks();

    const reduced = living({ seed: 5 });
    const held = vi.spyOn(reduced.rig, 'play');
    reduced.run(0, 40, true);
    expect(held).not.toHaveBeenCalled();
    reduced.atlas.destroy();
    vi.restoreAllMocks();

    const still = living({ seed: 5, alive: false });
    const frozen = vi.spyOn(still.rig, 'play');
    still.run(0, 40);
    expect(frozen).not.toHaveBeenCalled();
    still.atlas.destroy();
  });

  it('acts a feeling for as long as it lasts, speaks while a bubble is said, and puts work first', () => {
    const { atlas, rig, run } = living({ seed: 2 });
    const setPose = vi.spyOn(rig, 'setPose');
    const last = () => setPose.mock.calls.at(-1)?.[0].expression;
    atlas.feel('love', 0, 5);
    run(0, 1);
    expect(last()).toBe('tender');
    // One of its own bubbles is being said: the mouth takes over.
    atlas.attend({ speaking: true, toward: null });
    run(1, 1.2);
    expect(last()).toBe('speaking');
    atlas.attend({ speaking: false, toward: null });
    run(1.2, 1.4);
    expect(last()).toBe('tender');
    // Real work, and the face it calls for, always come first.
    const thinking = {
      ...NEUTRAL_WORLD_ACTING,
      state: 'thinking' as const,
      pose: { ...NEUTRAL_WORLD_ACTING.pose, expression: 'thinking' as const },
    };
    atlas.setActing(thinking);
    atlas.attend({ speaking: true, toward: null });
    run(1.4, 1.6);
    expect(last()).toBe('thinking');
    atlas.setActing(NEUTRAL_WORLD_ACTING);
    atlas.attend({ speaking: false, toward: null });
    run(1.6, 1.8);
    expect(last()).toBe('tender');
    // The feeling lapses: plain eyes again.
    run(5, 5.6);
    expect(last()).toBe('neutral');
    const calls = setPose.mock.calls.length;
    run(5.6, 9);
    expect(setPose.mock.calls.length).toBe(calls);
    atlas.destroy();
  });

  it('shows its feelings over the face of its mood, which is no work, and comes back to it', () => {
    const { atlas, rig, run } = living({ seed: 3 });
    const setPose = vi.spyOn(rig, 'setPose');
    const last = () => setPose.mock.calls.at(-1)?.[0].expression;
    // Idle in the morning, or in a mood: the frame carries a face of its own.
    const morning = {
      ...NEUTRAL_WORLD_ACTING,
      pose: { ...NEUTRAL_WORLD_ACTING.pose, expression: 'attentive' as const },
    };
    atlas.setActing(morning);
    run(0, 0.2);
    expect(last()).toBe('attentive');
    atlas.feel('music', 0.2, 2);
    run(0.2, 0.5);
    expect(last()).toBe('joy');
    atlas.attend({ speaking: true, toward: null });
    run(0.5, 0.7);
    expect(last()).toBe('speaking');
    atlas.attend({ speaking: false, toward: null });
    // The feeling lapses: back to the face of the mood, not to a blank one.
    run(0.7, 3);
    expect(last()).toBe('attentive');
    atlas.destroy();
  });

  it('turns its eyes to what holds them, lets real work aim them, and looks ahead again', () => {
    const { atlas, rig, run } = living({ seed: 2 });
    const setGaze = vi.spyOn(rig, 'setGaze');
    // Somebody straight below on the screen, seen from a face turned to the lower left.
    atlas.attend({ speaking: false, toward: { x: 0, y: 80 } });
    run(0, 0.2);
    const [held, spring] = setGaze.mock.calls.at(-1)!;
    expect(held!.x).toBeGreaterThan(0.5);
    // Eyes that follow someone glide: the host says how they travel.
    expect(spring).toBeDefined();
    const aimed = { ...NEUTRAL_WORLD_ACTING, gaze: { x: -1, y: 0 } };
    atlas.setActing(aimed);
    run(0.2, 0.4);
    expect(setGaze.mock.calls.at(-1)).toEqual([{ x: -1, y: 0 }]);
    atlas.setActing(NEUTRAL_WORLD_ACTING);
    atlas.attend({ speaking: false, toward: null });
    run(0.4, 0.6);
    expect(setGaze.mock.calls.at(-1)).toEqual([null]);
    atlas.destroy();
  });
});
