/**
 * The camera of a live session, opened only when the person turns it on
 * (ADR-299 amendment 2026-12-04): a stream for the local preview, and still
 * images for the provider.
 *
 * A live model that sees takes IMAGES, not a video track: JPEG frames at the
 * pace the API publishes (the provider's own bound — Gemini reads one frame per
 * second at most), no larger than the published edge. One capture owns its
 * stream, its off-screen video element and its canvas, and releases all three —
 * including on a failure halfway through the setup, so a refused or broken
 * camera never leaves its light on.
 *
 * Nothing here knows a provider: a frame is handed to `onFrame`, and whoever
 * holds the transport sends it. A frame is never kept: the canvas is redrawn
 * over, and the bytes belong to the callback.
 */

import type { LiveVideoInput } from './types';

export type CameraFacing = 'user' | 'environment';

/** What the capture reads of the policy the API published for the session. */
export type CameraFramePolicy = Pick<
  LiveVideoInput,
  'frame_interval_ms' | 'max_edge_px' | 'jpeg_quality'
>;

export interface CameraCaptureOptions {
  facing: CameraFacing;
  policy: CameraFramePolicy;
  onFrame: (jpeg: ArrayBuffer) => void;
  /** The camera went away on its own (unplugged, permission withdrawn): the capture is stopped. */
  onEnded: () => void;
}

export interface CameraCapture {
  /** The live stream, for the local preview. */
  readonly stream: MediaStream;
  /** Which way the opened camera faces: the browser's word when it says, else the side asked. */
  readonly facing: CameraFacing;
  /**
   * The browser said which way the opened camera faces (a phone, a tablet). A
   * desktop's webcams say nothing: there, asking for « the other side » may reopen
   * the same camera, so no switch is offered.
   */
  readonly facingReported: boolean;
  /** Stop the frames and release the camera. Idempotent. */
  stop(): void;
}

const JPEG = 'image/jpeg';

/**
 * The size a frame is sent at: the source's own proportions, its longest edge
 * brought down to `maxEdge` — never enlarged.
 */
export function frameSize(
  width: number,
  height: number,
  maxEdge: number
): { width: number; height: number } {
  const longest = Math.max(width, height);
  if (longest <= 0) return { width: 0, height: 0 };
  const scale = Math.min(1, maxEdge / longest);
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

/** Whether this browser can open a camera at all (a WebView without the permission cannot). */
export function isCameraSupported(): boolean {
  return (
    typeof navigator !== 'undefined' && typeof navigator.mediaDevices?.getUserMedia === 'function'
  );
}

/**
 * How many cameras the device says it has — what decides whether a « switch
 * camera » control is worth drawing. Zero when the browser will not say.
 */
export async function countCameras(): Promise<number> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) return 0;
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.filter(device => device.kind === 'videoinput').length;
  } catch {
    return 0;
  }
}

function releaseStream(stream: MediaStream): void {
  for (const track of stream.getTracks()) track.stop();
}

/** Which way the opened camera faces, when the browser says. */
function reportedFacing(stream: MediaStream): CameraFacing | null {
  const mode = stream.getVideoTracks()[0]?.getSettings().facingMode;
  return mode === 'user' || mode === 'environment' ? mode : null;
}

export async function startCameraCapture(options: CameraCaptureOptions): Promise<CameraCapture> {
  const { policy } = options;
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: false,
    // `ideal`, never `exact`: a desktop has no rear camera, and must still open one.
    video: { facingMode: { ideal: options.facing } },
  });
  // Never drawn on the page: it only decodes the stream for the canvas.
  const video = document.createElement('video');
  const canvas = document.createElement('canvas');
  let surface: CanvasRenderingContext2D;
  try {
    video.muted = true;
    video.playsInline = true;
    video.srcObject = stream;
    await video.play();
    const context = canvas.getContext('2d');
    if (!context) throw new Error('camera_canvas_unavailable');
    surface = context;
  } catch (error) {
    video.srcObject = null;
    releaseStream(stream);
    throw error;
  }
  let timer: ReturnType<typeof setInterval> | null = null;
  let stopped = false;
  // One encode at a time: a slow device skips a frame rather than queueing them.
  let encoding = false;

  const grab = (): void => {
    if (stopped || encoding) return;
    const size = frameSize(video.videoWidth, video.videoHeight, policy.max_edge_px);
    // No picture decoded yet: the next tick will have one.
    if (size.width === 0 || size.height === 0) return;
    canvas.width = size.width;
    canvas.height = size.height;
    surface.drawImage(video, 0, 0, size.width, size.height);
    encoding = true;
    canvas.toBlob(
      blob => {
        if (!blob || stopped) {
          encoding = false;
          return;
        }
        void blob
          .arrayBuffer()
          .then(bytes => {
            if (!stopped) options.onFrame(bytes);
          })
          .finally(() => {
            encoding = false;
          });
      },
      JPEG,
      policy.jpeg_quality
    );
  };

  const stop = (): void => {
    if (stopped) return;
    stopped = true;
    if (timer !== null) clearInterval(timer);
    for (const track of stream.getVideoTracks()) track.removeEventListener('ended', ended);
    video.pause();
    video.srcObject = null;
    releaseStream(stream);
  };
  function ended(): void {
    if (stopped) return;
    stop();
    options.onEnded();
  }
  for (const track of stream.getVideoTracks()) track.addEventListener('ended', ended);
  // The first picture at once — the person just turned the camera on to show something.
  grab();
  timer = setInterval(grab, policy.frame_interval_ms);
  // `ideal` may give another side than the one asked (a desktop has no rear camera):
  // the preview mirrors the camera that opened, not the wish.
  const reported = reportedFacing(stream);
  return { stream, facing: reported ?? options.facing, facingReported: reported !== null, stop };
}
