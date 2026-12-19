/**
 * The camera's one owner in a live session (ADR-299 amendment 2026-12-04).
 *
 * - turned on, it says « starting » then « on » with its stream, and whether
 *   another camera exists to switch to — only where the open one says its side;
 * - a refusal is published once, by its kind: the person said no, or there is
 *   no camera — never retried in silence;
 * - a start that lands after a stop is released at once: no light left on;
 * - switching reopens the other side; a camera that goes away is said off;
 * - a second press while one is opening opens nothing more;
 * - on a wire that carries it as a track (amendment 2026-12-18), the camera's
 *   track goes on the connection, no image is encoded, and every release takes
 *   it back; a connection that takes no camera turns it off as unavailable.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { CameraCapture, CameraCaptureOptions, CameraFacing } from '../camera-capture';
import { CAMERA_OFF, LiveCamera, type LiveCameraView } from '../session-camera';
import type { LiveVideoInput } from '../types';

const POLICY: LiveVideoInput = {
  frame_interval_ms: 1000,
  max_edge_px: 768,
  jpeg_quality: 0.7,
  resolution: 'medium',
};

/** The camera's video track, as a track wire hands it to the connection. */
const CAMERA_TRACK = { kind: 'video', id: 'camera' } as MediaStreamTrack;

/** jsdom has no MediaStream: one holding its tracks stands in, all a preview and a wire read. */
class FakeMediaStream {
  constructor(private readonly tracks: MediaStreamTrack[] = []) {}
  getVideoTracks(): MediaStreamTrack[] {
    return this.tracks;
  }
}

beforeEach(() => vi.stubGlobal('MediaStream', FakeMediaStream));
afterEach(() => vi.unstubAllGlobals());

type FakeCapture = CameraCapture & { stopped: boolean };

/** A camera the browser opened on the side asked: its stream, and whether it was released. */
function aCapture(facing: CameraFacing = 'user', facingReported = true): FakeCapture {
  const capture: FakeCapture = {
    stream: new MediaStream([CAMERA_TRACK]),
    facing,
    facingReported,
    stopped: false,
    stop() {
      capture.stopped = true;
    },
  };
  return capture;
}

interface Opened {
  options: CameraCaptureOptions;
  capture: FakeCapture;
}

function harness(
  options: {
    cameras?: number;
    asTrack?: boolean;
    attach?: (track: MediaStreamTrack | null) => Promise<void>;
  } = {}
) {
  const attached: Array<MediaStreamTrack | null> = [];
  const views: LiveCameraView[] = [];
  const opened: Opened[] = [];
  const pending: Array<{
    options: CameraCaptureOptions;
    resolve: (capture: FakeCapture) => void;
    reject: (e: unknown) => void;
  }> = [];
  const sent: ArrayBuffer[] = [];
  const camera = new LiveCamera({
    start: captureOptions =>
      new Promise<CameraCapture>((resolve, reject) => {
        pending.push({
          options: captureOptions,
          resolve: capture => {
            opened.push({ options: captureOptions, capture });
            resolve(capture);
          },
          reject,
        });
      }),
    countCameras: async () => options.cameras ?? 1,
    send: jpeg => sent.push(jpeg),
    carriesTrack: () => options.asTrack ?? false,
    attach: async track => {
      attached.push(track);
      await options.attach?.(track);
    },
    publish: view => views.push(view),
  });
  /** The browser answers the oldest pending request with a camera on the side asked. */
  const grant = async (facingReported = true) => {
    const next = pending.shift();
    if (!next) throw new Error('nothing is opening');
    const capture = aCapture(next.options.facing, facingReported);
    next.resolve(capture);
    await vi.waitFor(() => expect(views.at(-1)?.status).not.toBe('starting'));
    return capture;
  };
  const refuse = async (error: unknown) => {
    const next = pending.shift();
    if (!next) throw new Error('nothing is opening');
    next.reject(error);
    await vi.waitFor(() => expect(views.at(-1)?.status).toBe('off'));
  };
  return { camera, views, opened, pending, sent, attached, grant, refuse };
}

describe('LiveCamera', () => {
  it('says starting, then on with its stream, and whether another camera exists', async () => {
    const h = harness({ cameras: 2 });

    const turning = h.camera.turnOn(POLICY);
    expect(h.views.at(-1)).toMatchObject({ status: 'starting', stream: null });
    const capture = await h.grant();
    await turning;

    expect(h.views.at(-1)).toEqual({
      status: 'on',
      facing: 'user',
      stream: capture.stream,
      canSwitch: true,
      refusal: null,
    });
    // The images go where the session sends them.
    h.opened[0].options.onFrame?.(new ArrayBuffer(3));
    expect(h.sent).toHaveLength(1);
    // An image wire: no track is handed to the connection.
    expect(h.attached).toEqual([]);
  });

  it('offers no switch where the open camera says nothing of its side, as a desktop webcam', async () => {
    const h = harness({ cameras: 2 });

    const turning = h.camera.turnOn(POLICY);
    await h.grant(false);
    await turning;

    // Asking for « the other side » could reopen the same webcam: the browser keeps that choice.
    expect(h.views.at(-1)).toMatchObject({ status: 'on', canSwitch: false });
  });

  it.each([
    [new DOMException('no', 'NotAllowedError'), 'denied'],
    [new DOMException('none', 'NotFoundError'), 'unavailable'],
    [new Error('anything else'), 'unavailable'],
  ])('publishes a refusal once, by its kind (%s)', async (error, refusal) => {
    const h = harness();

    const turning = h.camera.turnOn(POLICY);
    await h.refuse(error);
    await turning;

    expect(h.views.at(-1)).toEqual({ ...CAMERA_OFF, refusal });
    // Nothing is retried in silence.
    expect(h.pending).toHaveLength(0);
  });

  it('releases a camera that opens after the person turned it off', async () => {
    const h = harness();

    const turning = h.camera.turnOn(POLICY);
    h.camera.stop();
    expect(h.views.at(-1)?.status).toBe('off');
    const late = h.pending.shift();
    const capture = aCapture();
    late?.resolve(capture);
    await turning;

    expect(capture.stopped).toBe(true);
    expect(h.views.at(-1)?.status).toBe('off');
  });

  it('opens nothing more on a second press while one is opening', async () => {
    const h = harness();

    void h.camera.turnOn(POLICY);
    void h.camera.turnOn(POLICY);

    expect(h.pending).toHaveLength(1);
  });

  it('switches to the other side, the first camera released', async () => {
    const h = harness({ cameras: 2 });
    const turning = h.camera.turnOn(POLICY);
    const front = await h.grant();
    await turning;

    const switching = h.camera.switchFacing(POLICY);
    expect(front.stopped).toBe(true);
    await h.grant();
    await switching;

    expect(h.opened.map(open => open.options.facing)).toEqual(['user', 'environment']);
  });

  it('is released and said interrupted when the connection its images went over is lost', async () => {
    const h = harness();
    const turning = h.camera.turnOn(POLICY);
    const capture = await h.grant();
    await turning;

    h.camera.interrupt();

    // Released at once: a reconnection must send no image the provider may refuse again.
    expect(capture.stopped).toBe(true);
    expect(h.views.at(-1)).toEqual({ ...CAMERA_OFF, refusal: 'interrupted' });
    // A camera already off has nothing to say.
    const published = h.views.length;
    h.camera.interrupt();
    expect(h.views).toHaveLength(published);
  });

  it('releases a camera still opening when the connection is lost, and says so', async () => {
    const h = harness();
    const turning = h.camera.turnOn(POLICY);

    h.camera.interrupt();
    const late = h.pending.shift();
    const capture = aCapture();
    late?.resolve(capture);
    await turning;

    expect(capture.stopped).toBe(true);
    expect(h.views.at(-1)).toMatchObject({ status: 'off', refusal: 'interrupted' });
  });

  it('is said off when the camera goes away on its own', async () => {
    const h = harness();
    const turning = h.camera.turnOn(POLICY);
    const capture = await h.grant();
    await turning;

    h.opened[0].options.onEnded();

    expect(capture.stopped).toBe(true);
    expect(h.views.at(-1)?.status).toBe('off');
    expect(h.camera.status).toBe('off');
  });

  describe('on a wire that carries it as a track (amendment 2026-12-18)', () => {
    it('hands its track to the connection, encodes no image, and takes it back when off', async () => {
      const h = harness({ asTrack: true, cameras: 2 });
      const turning = h.camera.turnOn(POLICY);
      const capture = await h.grant();
      await turning;

      expect(h.opened[0].options.onFrame).toBeUndefined();
      expect(h.attached).toEqual([CAMERA_TRACK]);
      expect(h.views.at(-1)).toMatchObject({ status: 'on', stream: capture.stream });

      h.camera.stop();

      // Off the connection, and the light off.
      expect(h.attached).toEqual([CAMERA_TRACK, null]);
      expect(capture.stopped).toBe(true);
      expect(h.views.at(-1)?.status).toBe('off');
    });

    it('is turned off as unavailable where the connection takes no camera', async () => {
      const h = harness({
        asTrack: true,
        attach: async track => {
          if (track !== null) throw new Error('live_video_unavailable');
        },
      });
      const turning = h.camera.turnOn(POLICY);
      const capture = await h.grant();
      await turning;

      expect(capture.stopped).toBe(true);
      expect(h.views.at(-1)).toEqual({ ...CAMERA_OFF, refusal: 'unavailable' });
      expect(h.attached).toEqual([CAMERA_TRACK, null]);
    });

    it('takes the track back when turned off while it was being attached', async () => {
      let carried: () => void = () => {};
      const attaching = new Promise<void>(resolve => {
        carried = resolve;
      });
      const h = harness({
        asTrack: true,
        attach: track => (track === null ? Promise.resolve() : attaching),
      });
      const turning = h.camera.turnOn(POLICY);
      const capture = aCapture();
      h.pending.shift()?.resolve(capture);
      await vi.waitFor(() => expect(h.attached).toEqual([CAMERA_TRACK]));

      h.camera.stop();
      carried();
      await turning;

      expect(h.attached).toEqual([CAMERA_TRACK, null]);
      expect(capture.stopped).toBe(true);
      expect(h.views.at(-1)?.status).toBe('off');
    });

    it('switches sides on the same connection: the old track back, the new one on', async () => {
      const h = harness({ asTrack: true, cameras: 2 });
      const turning = h.camera.turnOn(POLICY);
      const front = await h.grant();
      await turning;

      const switching = h.camera.switchFacing(POLICY);
      await h.grant();
      await switching;

      expect(front.stopped).toBe(true);
      expect(h.attached).toEqual([CAMERA_TRACK, null, CAMERA_TRACK]);
      expect(h.views.at(-1)).toMatchObject({ status: 'on', facing: 'environment' });
    });
  });
});
