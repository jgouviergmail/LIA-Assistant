/**
 * The camera of a live session, opened only when the person turns it on
 * (ADR-299 amendment 2026-12-04): a stream for the local preview, and what the
 * provider sees.
 *
 * Two ways a live model sees. Over a socket it takes IMAGES: JPEG frames at the
 * pace the API publishes (the provider's own bound — Gemini reads one frame per
 * second at most), no larger than the published edge, handed to `onFrame`. Over
 * a WebRTC connection it takes the camera's TRACK itself (amendment 2026-12-18):
 * no `onFrame`, no encoding here, the stream's video track goes on the
 * connection's sender, which `trackSendBounds` holds to the same pace and edge.
 * One capture owns its stream and, for images, its off-screen video
 * element and its canvas, and releases them all — including on a failure
 * halfway through the setup, so a refused or broken camera never leaves its
 * light on.
 *
 * Nothing here knows a provider: whoever holds the transport sends a frame or
 * carries the track. A frame is never kept: the canvas is redrawn over, and the
 * bytes belong to the callback.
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
  /** Each still image, for a wire that reads images; absent where the camera travels as a track. */
  onFrame?: (jpeg: ArrayBuffer) => void;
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

/** What a camera track's sender may send: the bounds the image wire keeps, per encoding. */
export interface TrackSendBounds {
  /** No more images a second than the published pace. */
  maxFramerate: number;
  /** The factor that brings the track's longest edge down to the published one (1 = as captured). */
  scaleResolutionDownBy: number;
}

/**
 * The bounds of a camera TRACK on its sender (ADR-299 amendment 2026-12-18): no more images
 * a second than the session's published pace, its longest edge no larger than the published
 * one, never enlarged — what the image wire keeps, applied by the encoder. The vendors read
 * about one image a second (Google: « max 1 frame per second »; OpenAI: the model « samples
 * and resizes incoming video frames »), so a faster track spends the person's data for
 * nothing. Measured 2026-12-19 in Chromium (fake camera, loopback, H.264): 640×480 at the
 * browser's 20 images a second sent 184 kbit/s, at one a second 25 kbit/s.
 */
export function trackSendBounds(
  settings: Pick<MediaTrackSettings, 'width' | 'height'>,
  policy: Pick<CameraFramePolicy, 'frame_interval_ms' | 'max_edge_px'>
): TrackSendBounds {
  const longest = Math.max(settings.width ?? 0, settings.height ?? 0);
  return {
    maxFramerate: 1000 / policy.frame_interval_ms,
    scaleResolutionDownBy: longest > policy.max_edge_px ? longest / policy.max_edge_px : 1,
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
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: false,
    // `ideal`, never `exact`: a desktop has no rear camera, and must still open one.
    video: { facingMode: { ideal: options.facing } },
  });
  const { onFrame } = options;
  if (!onFrame) return trackCapture(stream, options);
  return imageCapture(stream, options, onFrame);
}

/** Which way the opened camera faces, and whether the browser said it. */
function facingOf(
  stream: MediaStream,
  asked: CameraFacing
): Pick<CameraCapture, 'facing' | 'facingReported'> {
  // `ideal` may give another side than the one asked (a desktop has no rear camera):
  // the preview mirrors the camera that opened, not the wish.
  const reported = reportedFacing(stream);
  return { facing: reported ?? asked, facingReported: reported !== null };
}

/** The camera as a track the transport carries: the stream alone, released at stop or end. */
function trackCapture(stream: MediaStream, options: CameraCaptureOptions): CameraCapture {
  // What the model reads is detail at about one image a second: under a constrained
  // network, an encoder told so drops images before it blurs them.
  for (const track of stream.getVideoTracks()) track.contentHint = 'detail';
  let stopped = false;
  const stop = (): void => {
    if (stopped) return;
    stopped = true;
    for (const track of stream.getVideoTracks()) track.removeEventListener('ended', ended);
    releaseStream(stream);
  };
  function ended(): void {
    if (stopped) return;
    stop();
    options.onEnded();
  }
  for (const track of stream.getVideoTracks()) track.addEventListener('ended', ended);
  return { stream, ...facingOf(stream, options.facing), stop };
}

/** The camera as still images: an off-screen video drawn on a canvas at the published pace. */
async function imageCapture(
  stream: MediaStream,
  options: CameraCaptureOptions,
  onFrame: (jpeg: ArrayBuffer) => void
): Promise<CameraCapture> {
  const { policy } = options;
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
            if (!stopped) onFrame(bytes);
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
  return { stream, ...facingOf(stream, options.facing), stop };
}
