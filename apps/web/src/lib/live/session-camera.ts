/**
 * The camera of a live session (ADR-299 amendment 2026-12-04): its one owner.
 *
 * Turned on by the person alone, only on a session whose policy the API
 * published (a model that sees, a tariff that prices its images). Released at
 * every turn-off, standby, end and hidden page: a camera nobody looks at is a
 * camera nobody should have on. Its state is PUBLISHED for the screen — off,
 * starting, on with its stream for the preview — and a refused permission is
 * said once, never retried in silence.
 *
 * A start that resolves after the person changed their mind (a turn-off, a
 * standby, a switch) is released at once: the generation counter, the same
 * guard the controller keeps for its sockets.
 *
 * Where the session's transport carries the camera as a TRACK of its connection
 * (a WebRTC wire, amendment 2026-12-18), the capture encodes nothing: its track
 * is attached to the connection once open, and taken back at every release.
 */
import type { CameraCapture, CameraCaptureOptions, CameraFacing } from './camera-capture';
import type { LiveVideoInput } from './types';

/**
 * Why the camera is off against the person's wish: their refusal, no camera at all, or
 * the connection its images went over lost (`interrupted`) — turned off so that the
 * reconnection sends no image the provider may refuse again.
 */
export type CameraRefusal = 'denied' | 'unavailable' | 'interrupted';

export interface LiveCameraView {
  status: 'off' | 'starting' | 'on';
  facing: CameraFacing;
  /** The live stream for the local preview, while on. */
  stream: MediaStream | null;
  /**
   * The device has another camera, and says which way the open one faces: a
   * phone's front and back. A desktop's webcams say nothing, so asking for the
   * other side could reopen the same one: their choice stays the browser's.
   */
  canSwitch: boolean;
  /** Why the last attempt failed — cleared by the next one. */
  refusal: CameraRefusal | null;
}

export const CAMERA_OFF: LiveCameraView = {
  status: 'off',
  facing: 'user',
  stream: null,
  canSwitch: false,
  refusal: null,
};

export interface LiveCameraDeps {
  start: (options: CameraCaptureOptions) => Promise<CameraCapture>;
  countCameras: () => Promise<number>;
  /** Where an image goes: the session's transport, while the session is live. */
  send: (jpeg: ArrayBuffer) => void;
  /** The session's transport carries the camera as a track: asked at each turn-on. */
  carriesTrack: () => boolean;
  /** The camera's track onto the session's connection, or off it (null); rejects where it cannot. */
  attach: (track: MediaStreamTrack | null) => Promise<void>;
  publish: (view: LiveCameraView) => void;
}

/**
 * The browser's word for a camera the person (or a policy) refused, else « unavailable ».
 * Read by its `name` whatever its class: `getUserMedia` rejects with a `DOMException`,
 * which not every engine makes an `Error`.
 */
function refusalOf(error: unknown): CameraRefusal {
  const name =
    typeof error === 'object' && error !== null && 'name' in error ? String(error.name) : '';
  return name === 'NotAllowedError' || name === 'SecurityError' ? 'denied' : 'unavailable';
}

export class LiveCamera {
  private capture: CameraCapture | null = null;
  /** The open capture's track was handed to the connection: taken back at every release. */
  private carriedAsTrack = false;
  /** Bumped by every turn-on and every stop: a start that lands late is released. */
  private generation = 0;
  private view: LiveCameraView = CAMERA_OFF;

  constructor(private readonly deps: LiveCameraDeps) {}

  get status(): LiveCameraView['status'] {
    return this.view.status;
  }

  /** Open the camera under the session's policy; a refusal is published, never thrown. */
  async turnOn(policy: LiveVideoInput, facing: CameraFacing = this.view.facing): Promise<void> {
    if (this.view.status !== 'off') return;
    const generation = ++this.generation;
    this.set({ ...this.view, status: 'starting', facing, stream: null, refusal: null });
    const asTrack = this.deps.carriesTrack();
    let capture: CameraCapture;
    try {
      capture = await this.deps.start({
        facing,
        policy,
        ...(asTrack ? {} : { onFrame: (jpeg: ArrayBuffer) => this.deps.send(jpeg) }),
        // The camera went away on its own (unplugged, permission withdrawn).
        onEnded: () => {
          if (this.capture === capture) this.stop();
        },
      });
    } catch (error) {
      if (generation === this.generation) {
        this.set({ ...this.view, status: 'off', stream: null, refusal: refusalOf(error) });
      }
      return;
    }
    if (generation !== this.generation) {
      capture.stop();
      return;
    }
    this.capture = capture;
    if (asTrack && !(await this.carry(capture, generation))) return;
    // Asked once a camera is open: before the permission, a browser hides its devices.
    const cameras = await this.deps.countCameras();
    if (generation !== this.generation) return;
    this.set({
      status: 'on',
      facing: capture.facing,
      stream: capture.stream,
      canSwitch: cameras > 1 && capture.facingReported,
      refusal: null,
    });
  }

  /** The other camera of the device (front, back), the stream reopened on it. */
  async switchFacing(policy: LiveVideoInput): Promise<void> {
    if (this.view.status !== 'on') return;
    const next: CameraFacing = this.view.facing === 'user' ? 'environment' : 'user';
    this.stop();
    await this.turnOn(policy, next);
  }

  /** Release the camera now. Idempotent; a start in flight is released when it lands. */
  stop(): void {
    this.release(this.view.refusal);
  }

  /**
   * The connection the images went over was lost: the camera is released and the person
   * told. A reconnection then sends no image — measured in production 2026-12-04, an image
   * the provider refused closed every resumed connection again, eleven times in forty
   * seconds. The person turns the camera on again once the session is back.
   */
  interrupt(): void {
    if (this.view.status !== 'off') this.release('interrupted');
  }

  /**
   * Hand the open camera's track to the connection. False when the camera is no
   * longer this turn-on's (released meanwhile), or when the connection took no
   * camera (released as `unavailable`).
   */
  private async carry(capture: CameraCapture, generation: number): Promise<boolean> {
    const track = capture.stream.getVideoTracks()[0];
    this.carriedAsTrack = true;
    try {
      if (!track) throw new Error('camera_track_missing');
      await this.deps.attach(track);
    } catch {
      if (generation === this.generation) this.release('unavailable');
      return false;
    }
    return generation === this.generation;
  }

  private release(refusal: CameraRefusal | null): void {
    this.generation += 1;
    if (this.carriedAsTrack) {
      this.carriedAsTrack = false;
      // Off the connection, then the light off: a failure means the connection is gone.
      void this.deps.attach(null).catch(() => undefined);
    }
    this.capture?.stop();
    this.capture = null;
    if (this.view.status !== 'off' || refusal !== this.view.refusal) {
      this.set({ ...this.view, status: 'off', stream: null, refusal });
    }
  }

  private set(view: LiveCameraView): void {
    this.view = view;
    this.deps.publish(view);
  }
}
