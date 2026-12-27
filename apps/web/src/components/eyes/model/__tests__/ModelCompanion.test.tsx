/**
 * The 3D companion on the page: the same props and the same `data-*` as any other, five
 * boxes, and the rig's frames handed whole to whoever paints it.
 */
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  installSpiritBrowser,
  SpiritIntersectionObserver,
} from '@/components/spirit/__tests__/browser';
import { EyesFace, type EyesFaceProps } from '../../EyesFace';
import { ACCESSORY_DURATION_MS } from '../../expression-engine';
import { activeFrameSubscribers } from '../../rig/scheduler';
import type { Wearer } from '../cast';
import type { Moment } from '../composer';
import type { LiveOptions } from '../live-painter';
import { createSignClock } from '../sign-clock';
import { modelAssets } from '../catalogue';
import type { Shown } from '../painter';
import { MODEL_CSS_CHANNELS } from '../writer';

const studio = vi.hoisted(() => ({
  moments: [] as Moment[],
  quick: false,
  face: null as Shown['face'],
  footing: { x: 0, high: 0, wide: 1 },
  lives: [] as boolean[],
  live: [] as string[],
  say: null as ((live: boolean) => void) | null,
  portraits: 0,
}));
vi.mock('../live-painter', () => ({
  createLivePainter: (_canvas: HTMLCanvasElement, _who: Wearer, options: LiveOptions) => {
    const say = options.shown;
    studio.say = say;
    studio.lives.push(Boolean(options.lives));
    return {
      paint(moment: Moment) {
        studio.moments.push({ ...moment, values: { ...moment.values } });
        say(true);
        return { quick: studio.quick, footing: studio.footing, face: studio.face };
      },
      setVisible: (visible: boolean) => studio.live.push(`visible ${visible}`),
      setReducedMotion: (reduced: boolean) => studio.live.push(`reduced ${reduced}`),
      resize: (size: number) => studio.live.push(`size ${size}`),
      setRoom() {},
      takesTurn: () => false,
      dispose() {
        studio.live.push('disposed');
        say(false);
      },
    };
  },
}));
vi.mock('../portrait-painter', () => ({
  createPortraitPainter: (_canvas: HTMLCanvasElement, _who: Wearer, say: () => void) => ({
    paint() {
      studio.portraits += 1;
      say();
      return { quick: false, footing: studio.footing, face: null };
    },
    setRoom() {},
    takesTurn: () => false,
    setVisible() {},
    setReducedMotion() {},
    resize() {},
    dispose() {},
  }),
}));

const face = (props: Partial<EyesFaceProps> = {}) => (
  <EyesFace styleId="bip3d" variant="male" expression="neutral" gaze={null} size="xl" {...props} />
);
const rootOf = (container: HTMLElement) => container.querySelector<HTMLElement>('.lia-eyes')!;
const show = (root: HTMLElement, visible = true) => {
  const observer = SpiritIntersectionObserver.instances.find(one => one.targets.has(root));
  act(() => observer?.notify(root, visible));
};

beforeEach(() => {
  vi.useFakeTimers();
  Object.assign(studio, {
    moments: [],
    quick: false,
    face: null,
    footing: { x: 0, high: 0, wide: 1 },
    lives: [],
    live: [],
    say: null,
    portraits: 0,
  });
  installSpiritBrowser();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('a 3D companion on the page', () => {
  it('is five boxes and no drawn face, its still picture first', () => {
    const { container } = render(face());
    const root = rootOf(container);
    expect(root).toHaveAttribute('data-renderer', 'model');
    expect(root).toHaveAttribute('data-model', 'picture');
    expect(root).toHaveAttribute('aria-hidden', 'true');
    expect(root.querySelector<HTMLElement>('.lia-model-picture')?.style.backgroundImage).toContain(
      modelAssets('bip3d', 'male').still
    );
    for (const drawn of ['.lia-eye', '.lia-mouth', '.lia-head', '.lia-scarf-wrap', '.lia-emote'])
      expect(root.querySelector(drawn)).toBeNull();
    // The moon, the shadow, the stage, and its three layers.
    expect(root.querySelectorAll('*')).toHaveLength(6);
  });

  it('is the very same for both genders when its body is everyone’s: a screen has none', () => {
    const { container, rerender } = render(face({ styleId: 'cozmo3d', variant: 'male' }));
    const layers = () => rootOf(container).querySelector('.lia-body-motion')!.innerHTML;
    const male = layers();
    rerender(face({ styleId: 'cozmo3d', variant: 'female' }));
    expect(layers()).toBe(male);
    expect(rootOf(container)).toHaveAttribute('data-avatar-variant', 'female');
  });

  it('wears the body of the gender it is given when it has two', () => {
    const { container, rerender } = render(face({ variant: 'male' }));
    const picture = () =>
      rootOf(container).querySelector<HTMLElement>('.lia-model-picture')!.style.backgroundImage;
    expect(picture()).toContain(modelAssets('bip3d', 'male').still);
    rerender(face({ variant: 'female' }));
    expect(picture()).toContain(modelAssets('bip3d', 'female').still);
  });

  it('is its still picture and nothing else while a preview waits to be pointed at', async () => {
    const { container, rerender } = render(face({ life: false, animate: false }));
    const root = rootOf(container);
    await vi.dynamicImportSettled();
    expect(root).toHaveAttribute('data-model', 'picture');
    expect(root).toHaveAttribute('data-motion', 'off');
    expect(root.querySelector('canvas')).toBeNull();
    expect(studio.portraits).toBe(0);
    expect(activeFrameSubscribers()).toBe(0);
    rerender(face({ life: false, animate: true }));
    await vi.dynamicImportSettled();
    expect(root).toHaveAttribute('data-model', 'live');
    rerender(face({ life: false, animate: false }));
    expect(root).toHaveAttribute('data-model', 'picture');
  });

  it('has a life of its own on the floating widget only, and never in a preview', async () => {
    const inWidget = (life: boolean) => <div className="lia-eyes-widget">{face({ life })}</div>;
    for (const [shown, lives] of [
      [face(), false],
      [inWidget(false), false],
      [inWidget(true), true],
    ] as const) {
      const { container, unmount } = render(shown);
      show(rootOf(container));
      await vi.dynamicImportSettled();
      expect(studio.lives.at(-1)).toBe(lives);
      unmount();
    }
  });

  it('wears the face a scene lends it, then the page’s own again, the latest one', async () => {
    const { container, rerender } = render(face({ life: false }));
    show(rootOf(container));
    await vi.dynamicImportSettled();
    const curve = () => studio.moments.at(-1)!.values.mouthCurve;
    act(() => vi.advanceTimersByTime(1500));
    const neutral = curve();
    studio.face = 'sad';
    act(() => vi.advanceTimersByTime(1500));
    expect(curve()).toBeLessThan(neutral - 0.3);
    rerender(face({ life: false, expression: 'joy' }));
    act(() => vi.advanceTimersByTime(1500));
    expect(curve(), 'the scene still has the face').toBeLessThan(neutral);
    studio.face = null;
    act(() => vi.advanceTimersByTime(1500));
    expect(curve()).toBeGreaterThan(neutral + 0.2);
  });

  it('draws its shade where its feet are, smaller as they leave the ground', async () => {
    const { container } = render(face({ life: false }));
    const root = rootOf(container);
    show(root);
    await vi.dynamicImportSettled();
    const shade = (name: string) =>
      parseFloat(root.style.getPropertyValue(`--rig-body-shadow-${name}`));
    act(() => vi.advanceTimersByTime(200));
    const still = { x: shade('x'), scale: shade('scale'), opacity: shade('opacity') };
    studio.footing = { x: 0.8, high: 0.9, wide: 1 };
    studio.quick = true;
    act(() => vi.advanceTimersByTime(200));
    expect(shade('x')).toBeGreaterThan(still.x + 0.5);
    expect(shade('scale')).toBeLessThan(still.scale);
    expect(shade('opacity')).toBeLessThan(still.opacity);
  });

  it('hands every frame of the rig to its painter, and only its shadow and its moon to the sheet', async () => {
    const { container } = render(face());
    const root = rootOf(container);
    show(root);
    await vi.dynamicImportSettled();
    act(() => vi.advanceTimersByTime(200));
    expect(root).toHaveAttribute('data-model', 'live');
    expect(studio.moments.length).toBeGreaterThan(3);
    expect(activeFrameSubscribers()).toBe(1);
    const published = [...root.style].filter(name => name.startsWith('--rig-'));
    const stage = ['x', 'y', 'roll', 'sx', 'sy', 'shadow-x', 'shadow-scale', 'shadow-opacity'].map(
      name => `--rig-body-${name}`
    );
    expect(published.length).toBeLessThanOrEqual(MODEL_CSS_CHANNELS.length + stage.length);
    expect(published).not.toContain('--rig-gaze-x');
    expect(published).not.toContain('--rig-mouth-open');
  });

  it('is given every frame while something falls, the idle sampling otherwise', async () => {
    const { container } = render(face({ life: false }));
    show(rootOf(container));
    await vi.dynamicImportSettled();
    act(() => vi.advanceTimersByTime(2500));
    const count = () => {
      const before = studio.moments.length;
      act(() => vi.advanceTimersByTime(1000));
      return studio.moments.length - before;
    };
    const idle = count();
    studio.quick = true;
    count();
    expect(count()).toBeGreaterThan(idle * 1.5);
  });

  it('stops with the page: hidden, then gone', async () => {
    const { container, unmount } = render(face());
    const root = rootOf(container);
    show(root);
    await vi.dynamicImportSettled();
    show(root, false);
    expect(studio.live).toContain('visible false');
    expect(activeFrameSubscribers()).toBe(0);
    unmount();
    expect(studio.live.at(-1)).toBe('disposed');
  });

  it('shows the picture behind again when the graphics card lets go', async () => {
    const { container } = render(face());
    const root = rootOf(container);
    show(root);
    await vi.dynamicImportSettled();
    expect(root).toHaveAttribute('data-model', 'live');
    act(() => studio.say?.(false));
    expect(root).toHaveAttribute('data-model', 'picture');
  });

  it('is a portrait painted once in the history, and wakes over it under the pointer', async () => {
    const still = { life: false, animate: false, staticPose: true, size: 'sm' } as const;
    const { container, rerender } = render(face({ ...still, expression: 'joy' }));
    const root = rootOf(container);
    await vi.dynamicImportSettled();
    expect(root).toHaveAttribute('data-model', 'portrait');
    expect(root).toHaveAttribute('data-motion', 'off');
    expect(root.querySelector('[data-model-canvas="live"]')).toBeNull();
    expect(activeFrameSubscribers()).toBe(0);
    const canvas = root.querySelector('[data-model-canvas="portrait"]');

    rerender(face({ ...still, animate: true, staticPose: false, expression: 'joy' }));
    // Nothing blinks: the portrait stands until the living one has its first picture.
    expect(root).toHaveAttribute('data-model', 'portrait');
    expect(root.querySelector('[data-model-canvas="portrait"]')).toBe(canvas);
    await vi.dynamicImportSettled();
    expect(root).toHaveAttribute('data-model', 'live');

    rerender(face({ ...still, expression: 'joy' }));
    expect(root).toHaveAttribute('data-model', 'portrait');
  });

  it('carries what floats and what drips as data, counted on the clock of the rig', async () => {
    const { container, rerender } = render(face({ emote: '?', accessory: 'tear' }));
    const root = rootOf(container);
    expect(root).toHaveAttribute('data-emote', '?');
    show(root);
    await vi.dynamicImportSettled();
    act(() => vi.advanceTimersByTime(500));
    const last = studio.moments.at(-1)!;
    expect(last.mark).toMatchObject({ glyph: '?', leaving: null });
    expect(last.mark!.age).toBeGreaterThan(300);
    expect(last.accessory!.kind).toBe('tear');
    rerender(face({ emote: '?', emoteLeaving: true }));
    act(() => vi.advanceTimersByTime(100));
    expect(studio.moments.at(-1)!.mark!.leaving).toBeGreaterThan(0);
    rerender(face());
    act(() => vi.advanceTimersByTime(50));
    expect(studio.moments.at(-1)!.mark).toBeNull();
  });

  it('tells its painter when less motion is asked for', async () => {
    vi.unstubAllGlobals();
    installSpiritBrowser(true);
    const { container } = render(face());
    show(rootOf(container));
    await vi.dynamicImportSettled();
    expect(studio.live).toContain('reduced true');
  });
});

describe('the age of a sign', () => {
  const host = (data: Record<string, string>) => {
    const root = document.createElement('span');
    Object.assign(root.dataset, data);
    return root;
  };

  it('starts again with a new sign, and runs on the time it is given', () => {
    const root = host({ emote: '?' });
    const clock = createSignClock(root);
    expect(clock.advance(16, false).mark!.age).toBe(0);
    expect(clock.advance(16, false).mark!.age).toBe(16);
    expect(clock.advance(0, false).mark!.age).toBe(16);
    root.dataset.emote = '!';
    expect(clock.advance(16, false).mark!.age).toBe(0);
  });

  it('spends an accessory over its own duration, and ignores one it does not know', () => {
    const root = host({ accessory: 'sparkle' });
    const clock = createSignClock(root);
    clock.advance(0, false);
    const half = clock.advance(ACCESSORY_DURATION_MS.sparkle / 2, false);
    expect(half.accessory).toEqual({ kind: 'sparkle', share: 0.5 });
    root.dataset.accessory = 'halo';
    expect(clock.advance(0, false).accessory).toBeNull();
  });

  it('shows each sign settled when nothing may move', () => {
    const clock = createSignClock(host({ emote: 'z', emoteLeaving: 'true', accessory: 'tear' }));
    const { mark, accessory } = clock.advance(0, true);
    expect(mark!.age).toBeGreaterThan(460);
    expect(mark!.leaving).toBeNull();
    expect(accessory!.share).toBeGreaterThan(0.2);
  });
});
