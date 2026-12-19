/**
 * The camera of a live session (ADR-299 amendment 2026-12-04).
 *
 * What the capture owes the person who turned their camera on:
 *
 * - the first picture leaves at once, then one per published interval — never
 *   faster than the provider reads, never larger than the published edge;
 * - a slow device skips a frame rather than queueing them;
 * - stopping releases the camera for good: its light goes out, and no frame of
 *   an encode in flight leaves afterwards;
 * - a setup that fails halfway releases the camera too;
 * - a camera that goes away on its own is said, once;
 * - the side reported is the side that opened, when the browser says it;
 * - a camera that travels as a TRACK (no `onFrame`, amendment 2026-12-18) is
 *   the stream alone: no video element, no canvas, no encode, released at stop.
 *
 * jsdom has no camera, decodes no video and draws on no canvas: the page's own
 * objects answer here for what the capture asks of them, and record it.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  frameSize,
  startCameraCapture,
  trackSendBounds,
  type CameraFramePolicy,
} from '../camera-capture';

const POLICY: CameraFramePolicy = { frame_interval_ms: 1000, max_edge_px: 640, jpeg_quality: 0.7 };

/** What the page's camera, video and canvas were asked, and what they answer. */
const page = {
  constraints: [] as unknown[],
  trackStopped: false,
  ended: null as (() => void) | null,
  play: (): Promise<void> => Promise.resolve(),
  paused: false,
  picture: { width: 1280, height: 720 },
  canDraw: true,
  drawn: [] as Array<{ width: number; height: number }>,
  qualities: [] as number[],
  encodes: [] as Array<(blob: Blob | null) => void>,
  /** The off-screen videos the capture created. */
  videos: [] as HTMLVideoElement[],
  /** The side the opened camera says it faces (a desktop webcam says nothing). */
  facingMode: undefined as string | undefined,
};

const track = {
  /** What the capture told an encoder of the content (a track wire's camera says « detail »). */
  contentHint: '',
  stop: () => {
    page.trackStopped = true;
  },
  addEventListener: (type: string, listener: () => void) => {
    if (type === 'ended') page.ended = listener;
  },
  removeEventListener: (type: string) => {
    if (type === 'ended') page.ended = null;
  },
  getSettings: () => (page.facingMode === undefined ? {} : { facingMode: page.facingMode }),
};
const stream = { getTracks: () => [track], getVideoTracks: () => [track] };

const undo: Array<() => void> = [];

/** Replace one member of a page object for the test, and put it back afterwards. */
function answer(target: object, name: string, descriptor: PropertyDescriptor): void {
  const previous = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { configurable: true, ...descriptor });
  undo.push(() => {
    if (previous) Object.defineProperty(target, name, previous);
    else Reflect.deleteProperty(target, name);
  });
}

/** Settle the oldest pending encode with these bytes. */
async function encoded(bytes: number[]): Promise<void> {
  const done = page.encodes.shift();
  if (!done) throw new Error('no encode is pending');
  done(new Blob([new Uint8Array(bytes)]));
  // `blob.arrayBuffer()` and the capture's own continuation.
  await vi.advanceTimersByTimeAsync(0);
}

/** The off-screen video the capture created. */
function createdVideo(): HTMLVideoElement {
  const video = page.videos[0];
  if (!video) throw new Error('no video element was created');
  return video;
}

beforeEach(() => {
  vi.useFakeTimers();
  track.contentHint = '';
  Object.assign(page, {
    constraints: [],
    trackStopped: false,
    ended: null,
    play: () => Promise.resolve(),
    paused: false,
    picture: { width: 1280, height: 720 },
    canDraw: true,
    drawn: [],
    qualities: [],
    encodes: [],
    videos: [],
    facingMode: undefined,
  });
  const create = document.createElement.bind(document);
  answer(document, 'createElement', {
    value: (tag: string) => {
      const element = create(tag);
      if (element instanceof HTMLVideoElement) page.videos.push(element);
      return element;
    },
  });
  answer(navigator, 'mediaDevices', {
    value: {
      getUserMedia: async (constraints: unknown) => {
        page.constraints.push(constraints);
        return stream;
      },
    },
  });
  answer(HTMLMediaElement.prototype, 'play', { value: () => page.play() });
  answer(HTMLMediaElement.prototype, 'pause', {
    value: () => {
      page.paused = true;
    },
  });
  answer(HTMLVideoElement.prototype, 'videoWidth', { get: () => page.picture.width });
  answer(HTMLVideoElement.prototype, 'videoHeight', { get: () => page.picture.height });
  answer(HTMLCanvasElement.prototype, 'getContext', {
    value: () =>
      page.canDraw
        ? {
            drawImage: (_source: unknown, _x: number, _y: number, width: number, height: number) =>
              page.drawn.push({ width, height }),
          }
        : null,
  });
  answer(HTMLCanvasElement.prototype, 'toBlob', {
    value: (done: (blob: Blob | null) => void, _type: string, quality: number) => {
      page.qualities.push(quality);
      page.encodes.push(done);
    },
  });
});

afterEach(() => {
  while (undo.length > 0) undo.pop()?.();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('frameSize', () => {
  it('brings the longest edge down to the bound, proportions kept', () => {
    expect(frameSize(1280, 720, 640)).toEqual({ width: 640, height: 360 });
    expect(frameSize(720, 1280, 640)).toEqual({ width: 360, height: 640 });
  });

  it('never enlarges a small picture, and sends nothing of one not decoded yet', () => {
    expect(frameSize(320, 240, 640)).toEqual({ width: 320, height: 240 });
    expect(frameSize(0, 0, 640)).toEqual({ width: 0, height: 0 });
  });
});

describe('trackSendBounds', () => {
  const BOUND = { frame_interval_ms: 1000, max_edge_px: 768 };

  it('holds a track to the published pace and brings its longest edge down to the bound', () => {
    expect(trackSendBounds({ width: 1280, height: 720 }, BOUND)).toEqual({
      maxFramerate: 1,
      scaleResolutionDownBy: 1280 / 768,
    });
    // A phone held upright: its longest edge is its height.
    expect(trackSendBounds({ width: 720, height: 1280 }, BOUND).scaleResolutionDownBy).toBe(
      1280 / 768
    );
    expect(
      trackSendBounds({ width: 1280, height: 720 }, { ...BOUND, frame_interval_ms: 2000 })
    ).toEqual({ maxFramerate: 0.5, scaleResolutionDownBy: 1280 / 768 });
  });

  it('never enlarges a small track, nor one whose size the browser does not say', () => {
    expect(trackSendBounds({ width: 640, height: 480 }, BOUND).scaleResolutionDownBy).toBe(1);
    expect(trackSendBounds({}, BOUND)).toEqual({ maxFramerate: 1, scaleResolutionDownBy: 1 });
  });
});

describe('startCameraCapture', () => {
  it('sends the first picture at once, then one per interval, at the published size', async () => {
    const frames: number[][] = [];
    const capture = await startCameraCapture({
      facing: 'environment',
      policy: POLICY,
      onFrame: jpeg => frames.push([...new Uint8Array(jpeg)]),
      onEnded: vi.fn(),
    });

    // The camera alone, the side asked for as a wish: a desktop has no rear one.
    expect(page.constraints).toEqual([
      { audio: false, video: { facingMode: { ideal: 'environment' } } },
    ]);
    expect(capture.facing).toBe('environment');
    // Decoded off-screen: muted, inline — an iPhone would otherwise open it full screen.
    const video = createdVideo();
    expect(video.muted && video.playsInline).toBe(true);
    await encoded([1]);
    expect(frames).toEqual([[1]]);
    expect(page.drawn).toEqual([{ width: 640, height: 360 }]);
    expect(page.qualities).toEqual([0.7]);

    // Not before the interval: the provider reads no faster.
    await vi.advanceTimersByTimeAsync(999);
    expect(page.encodes).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(1);
    await encoded([2]);
    expect(frames).toEqual([[1], [2]]);
    capture.stop();
  });

  it('skips a frame while the previous one is still being encoded', async () => {
    const capture = await startCameraCapture({
      facing: 'user',
      policy: POLICY,
      onFrame: vi.fn(),
      onEnded: vi.fn(),
    });

    // Three intervals pass before the first encode settles: nothing queues behind it.
    await vi.advanceTimersByTimeAsync(3000);
    expect(page.encodes).toHaveLength(1);
    await encoded([1]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(page.encodes).toHaveLength(1);
    capture.stop();
  });

  it('sends nothing while no picture is decoded yet', async () => {
    page.picture = { width: 0, height: 0 };
    const capture = await startCameraCapture({
      facing: 'user',
      policy: POLICY,
      onFrame: vi.fn(),
      onEnded: vi.fn(),
    });

    await vi.advanceTimersByTimeAsync(2000);
    expect(page.encodes).toHaveLength(0);
    page.picture = { width: 640, height: 480 };
    await vi.advanceTimersByTimeAsync(1000);
    expect(page.encodes).toHaveLength(1);
    capture.stop();
  });

  it('releases the camera on stop, and lets no frame of an encode in flight leave', async () => {
    const onFrame = vi.fn();
    const capture = await startCameraCapture({
      facing: 'user',
      policy: POLICY,
      onFrame,
      onEnded: vi.fn(),
    });

    capture.stop();
    capture.stop();

    expect(page.trackStopped).toBe(true);
    expect(page.paused).toBe(true);
    expect(createdVideo().srcObject).toBeNull();
    // The encode started before the stop settles after it: its picture goes nowhere.
    await encoded([9]);
    expect(onFrame).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(5000);
    expect(page.encodes).toHaveLength(0);
  });

  it.each([
    [
      'the video cannot play',
      () => {
        page.play = () => Promise.reject(new Error('NotAllowedError'));
      },
    ],
    [
      'the canvas cannot draw',
      () => {
        page.canDraw = false;
      },
    ],
  ])('releases the camera when %s', async (_why, breakIt) => {
    breakIt();

    await expect(
      startCameraCapture({ facing: 'user', policy: POLICY, onFrame: vi.fn(), onEnded: vi.fn() })
    ).rejects.toThrow();

    // No light left on behind a camera that never worked.
    expect(page.trackStopped).toBe(true);
  });

  it.each([
    // A phone says which way the camera that opened faces: that side, even if another was asked.
    ['environment', 'user', 'environment', true],
    // A desktop webcam says nothing: the side asked stands, and it is not known.
    [undefined, 'user', 'user', false],
  ] as const)(
    'reports the side the browser says (%s) for a %s request',
    async (said, asked, facing, reported) => {
      page.facingMode = said;
      const capture = await startCameraCapture({
        facing: asked,
        policy: POLICY,
        onFrame: vi.fn(),
        onEnded: vi.fn(),
      });

      expect({ facing: capture.facing, facingReported: capture.facingReported }).toEqual({
        facing,
        facingReported: reported,
      });
      capture.stop();
    }
  );

  it('says once that the camera went away on its own, and stops', async () => {
    const onEnded = vi.fn();
    await startCameraCapture({ facing: 'user', policy: POLICY, onFrame: vi.fn(), onEnded });
    await encoded([1]);

    const ended = page.ended;
    expect(ended).not.toBeNull();
    ended?.();
    ended?.();

    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(page.trackStopped).toBe(true);
    await vi.advanceTimersByTimeAsync(3000);
    expect(page.encodes).toHaveLength(0);
  });

  describe('as a track the connection carries (amendment 2026-12-18)', () => {
    it('is the stream alone: nothing decoded, drawn or encoded, released at stop', async () => {
      page.facingMode = 'environment';
      const capture = await startCameraCapture({
        facing: 'environment',
        policy: POLICY,
        onEnded: vi.fn(),
      });
      await vi.advanceTimersByTimeAsync(3000);

      expect(capture.stream.getVideoTracks()).toEqual([track]);
      // The model reads detail about once a second: an encoder drops images before blurring.
      expect(track.contentHint).toBe('detail');
      expect({ facing: capture.facing, facingReported: capture.facingReported }).toEqual({
        facing: 'environment',
        facingReported: true,
      });
      expect(page.videos).toHaveLength(0);
      expect(page.drawn).toHaveLength(0);
      expect(page.encodes).toHaveLength(0);

      capture.stop();
      capture.stop();
      expect(page.trackStopped).toBe(true);
      expect(page.ended).toBeNull();
    });

    it('says once that the camera went away on its own, and releases it', async () => {
      const onEnded = vi.fn();
      await startCameraCapture({ facing: 'user', policy: POLICY, onEnded });

      const ended = page.ended;
      ended?.();
      ended?.();

      expect(onEnded).toHaveBeenCalledTimes(1);
      expect(page.trackStopped).toBe(true);
    });
  });
});
